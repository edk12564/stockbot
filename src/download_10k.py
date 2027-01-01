"""Step 5 of the pipeline: download the latest 10-K of each screened company.

Reads sec_data/screen_results.csv. Writes sec_data/10K/ and the ChromaDB collection `10K-latest`.
"""
import html
import json
import os
import re
import time
import traceback

import chromadb
import pandas as pd
import requests
from bs4 import BeautifulSoup
from unidecode import unidecode

from config import require

SCREEN_RESULTS_PATH = "sec_data/screen_results.csv"
SEC_TIMEOUT_SECONDS = 30
SEC_SLEEP_SECONDS = 0.1
SEARCH_ROW_COUNT = 40
MAX_CHUNK_CHARS = 6000

PAGE_BREAK_PATTERN = re.compile(
    r'<[a-z][a-z0-9]*\b[^>]*(?:page-break-(?:after|before)\s*:\s*always'
    r'|break-(?:after|before)\s*:\s*page)[^>]*>'
    r'|<page>',
    re.IGNORECASE,
)


def sec_get(url, headers):
    """Send one request to sec.gov and obey the SEC rate limit."""
    try:
        return requests.get(url, headers=headers, timeout=SEC_TIMEOUT_SECONDS)
    finally:
        time.sleep(SEC_SLEEP_SECONDS)


def is_amendment(form):
    """Tell if a form type is an amendment."""
    return form.endswith("/A")


def find_filing_detail_link(soup):
    """Find the link to the most recent original 10-K in the search results."""
    fallback_link = None
    for row in soup.select('.tableFile2 tr'):
        cells = row.find_all('td')
        if len(cells) < 2:
            continue
        form = cells[0].get_text().strip().upper()
        anchor = cells[1].find('a')
        if anchor is None or is_amendment(form):
            continue
        if form == '10-K':
            return anchor['href']
        if form.startswith('10-K') and fallback_link is None:
            fallback_link = anchor['href']
    return fallback_link


def select_10k_document(text_content):
    """Pick the 10-K document out of a full submission."""
    documents = re.findall(r'<DOCUMENT>.*?</DOCUMENT>', text_content, re.DOTALL)
    if not documents:
        return text_content

    doc_types = []
    for doc in documents:
        type_match = re.search(r'<TYPE>([^\n<]*)', doc)
        doc_types.append(type_match.group(1).strip().upper() if type_match else '')

    for doc, doc_type in zip(documents, doc_types):
        if doc_type == '10-K':
            return doc
    for doc, doc_type in zip(documents, doc_types):
        if doc_type.startswith('10-K') and not is_amendment(doc_type):
            return doc
    return documents[0]


def split_long_chunk(text, max_chars=MAX_CHUNK_CHARS):
    """Split long text into smaller parts at a paragraph or sentence border."""
    parts = []
    text = text.strip()
    while len(text) > max_chars:
        window = text[:max_chars]
        minimum = max_chars // 2
        cut = window.rfind('\n')
        if cut < minimum:
            sentence_ends = [m.end() for m in re.finditer(r'[.!?](?=\s)', window)]
            cut = sentence_ends[-1] if sentence_ends else -1
        if cut < minimum:
            cut = window.rfind(' ')
        if cut < minimum:
            cut = max_chars
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    parts.append(text)
    return [part for part in parts if part]


def save_raw_filing(cik, text):
    """Save the 10-K document to disk without the exhibits."""
    main_document = select_10k_document(text)
    raw_file_path = f"sec_data/10K/10K_{cik}_raw.txt"
    with open(raw_file_path, 'w', encoding='utf-8') as file:
        file.write(main_document)
    print(f"Successfully downloaded 10-K filing for CIK {cik} to {raw_file_path}")
    return main_document


def get_10k_filing_for_cik(cik):
    """Download the most recent 10-K of one company from SEC EDGAR."""
    formatted_cik = str(cik).zfill(10)

    os.makedirs('sec_data', exist_ok=True)
    os.makedirs('sec_data/10K', exist_ok=True)

    search_url = f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=10-K&count={SEARCH_ROW_COUNT}"

    headers = {
        'User-Agent': require("SEC_USER_AGENT"),
        'Accept-Encoding': 'gzip, deflate',
        'Host': 'www.sec.gov'
    }

    try:
        print(f"Searching for recent 10-K filing for CIK: {cik}")
        search_response = sec_get(search_url, headers)
        search_response.raise_for_status()

        soup = BeautifulSoup(search_response.text, 'html.parser')

        filing_detail_link = find_filing_detail_link(soup)

        if not filing_detail_link:
            print(f"No 10-K filing found for CIK: {cik}")
            return None

        filing_detail_url = f"https://www.sec.gov{filing_detail_link}"

        print(f"Accessing filing detail page: {filing_detail_url}")
        filing_detail_response = sec_get(filing_detail_url, headers)
        filing_detail_response.raise_for_status()

        detail_soup = BeautifulSoup(filing_detail_response.text, 'html.parser')

        accession_number_match = re.search(r'/(\d{10}-\d{2}-\d{6})', filing_detail_url)
        if accession_number_match:
            accession_number = accession_number_match.group(1)
            accession_number_nodash = accession_number.replace('-', '')

            print(
                f"Looking for complete submission text file for accession number: {accession_number}")
            txt_url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession_number_nodash}/{accession_number}.txt"

            print(f"Downloading complete submission: {txt_url}")
            txt_response = sec_get(txt_url, headers)
            txt_response.raise_for_status()

            return save_raw_filing(cik, txt_response.text)
        else:
            print(f"Could not extract accession number from URL: {filing_detail_url}")

            txt_link = None
            for row in detail_soup.find_all('a', href=True):
                if '.txt' in row['href']:
                    txt_link = row['href']
                    break

            if txt_link:
                if not txt_link.startswith('http'):
                    txt_link = f"https://www.sec.gov{txt_link}"

                print(f"Downloading text file: {txt_link}")
                txt_response = sec_get(txt_link, headers)
                txt_response.raise_for_status()

                return save_raw_filing(cik, txt_response.text)
            else:
                print(f"Could not find text file for CIK: {cik}")
                return None

    except requests.exceptions.RequestException as e:
        print(f"Error downloading 10-K filing for CIK {cik}: {str(e)}")
        traceback.print_exc()
        return None
    except Exception as e:
        print(f"Unexpected error processing 10-K filing for CIK {cik}: {str(e)}")
        traceback.print_exc()
        return None


def chunk_10k_by_page(text_content, cik, ticker):
    """Split the 10-K into clean text pages and save them for the vector database."""
    if not text_content:
        return None

    try:
        main_10k = select_10k_document(text_content)
        text_match = re.search(r'<TEXT>(.*?)</TEXT>', main_10k, re.DOTALL)
        main_document = text_match.group(1) if text_match else main_10k

        chunks_dir = f"sec_data/10K"
        os.makedirs(chunks_dir, exist_ok=True)

        pages = PAGE_BREAK_PATTERN.split(main_document)

        chunks = []

        for i, page in enumerate(pages):
            if not page or not page.strip():
                continue

            cleaned_page = re.sub(r'<[^>]*>', ' ', page)
            cleaned_page = html.unescape(cleaned_page)
            cleaned_page = unidecode(cleaned_page)
            cleaned_page = re.sub(r'(\n\s*)+', '\n', cleaned_page)
            cleaned_page = re.sub(r' +', ' ', cleaned_page)
            cleaned_page = re.sub(r'\t+', ' ', cleaned_page)
            chunks.extend(split_long_chunk(cleaned_page))

        chunks_file = os.path.join(chunks_dir, f"{cik}.json")
        with open(chunks_file, "w+") as file:
            json.dump({"metadata": {"ticker": ticker}, "chunks": chunks}, file)

        print(f"Successfully chunked the 10-K into {len(chunks)} pages/chunks")
        return chunks

    except Exception as e:
        print(f"Error chunking 10-K filing by page: {str(e)}")
        traceback.print_exc()
        return None


def get_and_parse_10k_for_cik(cik, ticker):
    """Download the 10-K of one company and split it into pages."""
    text_content = get_10k_filing_for_cik(cik)

    if not text_content:
        return None

    return chunk_10k_by_page(text_content, cik, ticker)


def load_to_vev(cik, ticker):
    """Load the saved pages of one company into the vector database."""
    persist_directory = "chroma_db"
    client = chromadb.PersistentClient(path=persist_directory)
    collection = client.get_or_create_collection("10K-latest")

    try:
        with open(f"sec_data/10K/{cik}.json", "r") as file:
            data = json.load(file)

            total_chunks = len(data['chunks'])
            if total_chunks == 0:
                raise RuntimeError("the 10-K has 0 chunks")

            collection.delete(where={"ticker": ticker})

            max_batch_size = 150

            for i in range(0, total_chunks, max_batch_size):
                end_idx = min(i + max_batch_size, total_chunks)
                batch_chunks = data['chunks'][i:end_idx]

                batch_ids = [f"{ticker}-{cik}-{j + 1}" for j in range(i, end_idx)]
                batch_metadata = [{"page": str(j + 1), "ticker": ticker, "cik": cik}
                                  for j in range(i, end_idx)]

                collection.add(
                    ids=batch_ids,
                    documents=batch_chunks,
                    metadatas=batch_metadata
                )

                print(f"Added batch {i // max_batch_size + 1} for CIK {cik}: chunks {i + 1}-{end_idx}")

    except FileNotFoundError:
        traceback.print_exc()


def log_ticker_error(cik, ticker, error):
    """Add one error line for a ticker to the error log."""
    with open("error.txt", "a") as file:
        file.write(f"download_10k: {error}, {cik}, {ticker}\n")


def main():
    """Download and load the 10-K of each screened company."""
    if not os.path.exists(SCREEN_RESULTS_PATH):
        raise SystemExit(f"{SCREEN_RESULTS_PATH} does not exist. Run src/screener.py first.")
    require("SEC_USER_AGENT")

    ciks = pd.read_csv(SCREEN_RESULTS_PATH, usecols=["cik", "ticker"],
                       dtype={"ticker": str}, keep_default_na=False).set_index("cik")
    print(ciks.head(10))
    os.makedirs("sec_data/10K", exist_ok=True)

    loaded = 0
    for cik, row in ciks.iterrows():
        ticker = row["ticker"]
        try:
            if get_and_parse_10k_for_cik(cik, ticker) is None:
                raise RuntimeError("no 10-K filing downloaded")
            load_to_vev(cik, ticker)
            loaded += 1
        except Exception as e:
            print(f"Error for {ticker}: {e}")
            log_ticker_error(cik, ticker, e)

    print(f"Loaded the 10-K of {loaded} of {len(ciks)} tickers")
    if len(ciks) > 0 and loaded == 0:
        raise SystemExit("No 10-K filing was loaded for any ticker. See error.txt.")


if __name__ == "__main__":
    main()
