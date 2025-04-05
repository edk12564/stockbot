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


def get_10k_filing_for_cik(cik):
    """
    Download the most recent 10-K filing for a company based on its CIK number.
    
    Args:
        cik (str): The Central Index Key (CIK) for the company
        
    Returns:
        str: The text content of the 10-K filing, or None if not found
    """
    # Ensure the CIK is formatted correctly (10 digits with leading zeros)
    formatted_cik = str(cik).zfill(10)

    os.makedirs('sec_data', exist_ok=True)
    os.makedirs('sec_data/10K', exist_ok=True)

    # SEC Edgar company filings search URL
    search_url = f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=10-K&count=1"

    # Set headers as required by SEC
    headers = {
        'User-Agent': 'StockBot Project user@example.com',
        'Accept-Encoding': 'gzip, deflate',
        'Host': 'www.sec.gov'
    }

    try:
        print(f"Searching for recent 10-K filing for CIK: {cik}")
        search_response = requests.get(search_url, headers=headers)
        search_response.raise_for_status()

        # Parse the search results
        soup = BeautifulSoup(search_response.text, 'html.parser')

        # Find the link to the filing detail page
        filing_detail_link = None
        for row in soup.select('.tableFile2 tr'):
            cells = row.find_all('td')
            # Getting only the most recent 10K
            if len(cells) >= 2 and '10-K' in cells[0].get_text():
                filing_detail_link = cells[1].find('a')['href']
                break

        if not filing_detail_link:
            print(f"No 10-K filing found for CIK: {cik}")
            return None

        # Construct the full URL to the filing detail page
        filing_detail_url = f"https://www.sec.gov{filing_detail_link}"

        # Get the filing detail page
        print(f"Accessing filing detail page: {filing_detail_url}")
        filing_detail_response = requests.get(filing_detail_url, headers=headers)
        filing_detail_response.raise_for_status()

        # Parse the filing detail page
        detail_soup = BeautifulSoup(filing_detail_response.text, 'html.parser')

        # Extract the accession number from the URL (format: XXXXXXXX-XX-XXXXXX)
        accession_number_match = re.search(r'/(\d{10}-\d{2}-\d{6})', filing_detail_url)
        if accession_number_match:
            accession_number = accession_number_match.group(1)
            # Remove dashes to match the format in the complete submission text file
            accession_number_nodash = accession_number.replace('-', '')

            # Find the link to the complete submission text file
            print(
                f"Looking for complete submission text file for accession number: {accession_number}")
            txt_url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession_number_nodash}/{accession_number}.txt"

            print(f"Downloading complete submission: {txt_url}")
            txt_response = requests.get(txt_url, headers=headers)
            txt_response.raise_for_status()

            raw_file_path = f"sec_data/10K/10K_{cik}_raw.txt"
            with open(raw_file_path, 'w+', encoding='utf-8') as file:
                file.write(txt_response.text)

            print(
                f"Successfully downloaded 10-K filing for CIK {cik} to {raw_file_path}")
            return txt_response.text
        else:
            print(f"Could not extract accession number from URL: {filing_detail_url}")

            # Fallback: Try to find the .txt file link directly
            txt_link = None
            for row in detail_soup.find_all('a', href=True):
                if '.txt' in row['href']:
                    txt_link = row['href']
                    break

            if txt_link:
                if not txt_link.startswith('http'):
                    txt_link = f"https://www.sec.gov{txt_link}"

                print(f"Downloading text file: {txt_link}")
                txt_response = requests.get(txt_link, headers=headers)
                txt_response.raise_for_status()

                # Save the raw text content to a file
                raw_file_path = f"sec_data/10K_{cik}_raw.txt"
                with open(raw_file_path, 'w', encoding='utf-8') as file:
                    file.write(txt_response.text)

                print(
                    f"Successfully downloaded 10-K filing for CIK {cik} to {raw_file_path}")
                return txt_response.text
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
    finally:
        # Add a delay to respect SEC's rate limits
        time.sleep(0.1)


# def parse_and_clean_10k(text_content, cik):
#     """
#     Parse and clean the 10-K text content.
#
#     Args:
#         text_content (str): The text content of the 10-K filing
#         cik (str): The CIK number for file naming
#
#     Returns:
#         str: The cleaned text content of the 10-K filing
#     """
#     if not text_content:
#         return None
#
#     # Extract the actual 10-K document from the complete submission
#     # 10-K submissions typically contain <DOCUMENT> tags that separate different sections
#     documents = re.findall(r'<DOCUMENT>(.*?)</DOCUMENT>', text_content, re.DOTALL)
#
#     # If no documents found, use the entire text
#     if not documents:
#         cleaned_text = text_content
#     else:
#         # Look for the 10-K document specifically
#         main_10k = None
#         for doc in documents:
#             doc_type_match = re.search(r'<TYPE>(.*?)</TYPE>', doc)
#             if doc_type_match and '10-K' in doc_type_match.group(1):
#                 main_10k = doc
#                 break
#
#         # If no 10-K document found, use the first document
#         if not main_10k and documents:
#             main_10k = documents[0]
#
#         # If still no document, use the entire text
#         if not main_10k:
#             cleaned_text = text_content
#         else:
#             # Extract the text portion from the document
#             text_match = re.search(r'<TEXT>(.*?)</TEXT>', main_10k, re.DOTALL)
#             if text_match:
#                 cleaned_text = text_match.group(1)
#             else:
#                 cleaned_text = main_10k
#
#     # Remove HTML tags if any
#     cleaned_text = re.sub(r'<[^>]*>', ' ', cleaned_text)
#
#     # Decode HTML entities (like &nbsp; and &#160;)
#     cleaned_text = html.unescape(cleaned_text)
#
#     # Clean up the text
#     # Remove multiple newlines
#     cleaned_text = re.sub(r'(\n\s*)+', '\n', cleaned_text)
#     # Remove multiple spaces
#     cleaned_text = re.sub(r' +', ' ', cleaned_text)
#     # Remove tabs
#     cleaned_text = re.sub(r'\t+', ' ', cleaned_text)
#
#     # Save the cleaned text to a file
#     output_file_path = f"sec_data/10K_{cik}_cleaned.txt"
#     with open(output_file_path, 'w', encoding='utf-8') as file:
#         file.write(cleaned_text)
#
#     print(f"Successfully saved cleaned 10-K filing to {output_file_path}")
#
#     return cleaned_text


def chunk_10k_by_page(text_content, cik, ticker):
    """
    Chunk the 10-K content by page breaks and save each chunk to a separate file.
    
    Args:
        text_content (str): The text content of the 10-K filing
        cik (str): The CIK number for file naming
        company_name (str): Optional company name for metadata
        
    Returns:
        list: A list of dictionaries containing chunk information for vector database usage
    """
    if not text_content:
        return None

    try:
        # Extract the actual 10-K document from the complete submission
        # 10-K submissions typically contain <DOCUMENT> tags that separate different sections
        documents = re.findall(r'<DOCUMENT>(.*?)</DOCUMENT>', text_content, re.DOTALL)

        # If no documents found, use the entire text
        if not documents:
            main_document = text_content
        else:
            # Look for the 10-K document specifically
            main_10k = None
            for doc in documents:
                doc_type_match = re.search(r'<TYPE>(.*?)</TYPE>', doc)
                if doc_type_match and '10-K' in doc_type_match.group(1):
                    main_10k = doc
                    break

            # If no 10-K document found, use the first document
            if not main_10k and documents:
                main_10k = documents[0]

            # If still no document, use the entire text
            if not main_10k:
                main_document = text_content
            else:
                # Extract the text portion from the document
                text_match = re.search(r'<TEXT>(.*?)</TEXT>', main_10k, re.DOTALL)
                if text_match:
                    main_document = text_match.group(1)
                else:
                    main_document = main_10k

        # Create a directory for the chunked files
        chunks_dir = f"sec_data/10K"
        os.makedirs(chunks_dir, exist_ok=True)

        # Split by page break marker
        page_break_pattern = r'<hr\s+style="page-break-after:always"/?>(<hr>)?'
        pages = re.split(page_break_pattern, main_document)

        chunks = []

        for i, page in enumerate(pages):
            # Skip empty pages
            if not page or not page.strip():
                continue

            # Clean the page content
            # Remove HTML tags
            cleaned_page = re.sub(r'<[^>]*>', ' ', page)
            # Decode HTML entities
            cleaned_page = html.unescape(cleaned_page)
            cleaned_page = unidecode(cleaned_page)
            # Clean up the text
            cleaned_page = re.sub(r'(\n\s*)+', '\n', cleaned_page)
            cleaned_page = re.sub(r' +', ' ', cleaned_page)
            cleaned_page = re.sub(r'\t+', ' ', cleaned_page)
            # Add chunk info to the list
            chunks.append(cleaned_page)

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
    """
    Download, parse, and clean the 10-K filing for a company based on its CIK number.
    
    Args:
        cik (str): The Central Index Key (CIK) for the company
        
    Returns:
        str: The cleaned text content of the 10-K filing, or None if not found
    """
    # Download the 10-K filing

    text_content = get_10k_filing_for_cik(cik)

    if not text_content:
        return None

    # Parse and clean the 10-K filing
    return chunk_10k_by_page(text_content, cik, ticker)


def load_to_vev(cik, ticker):
    persist_directory = "chroma_db"
    client = chromadb.PersistentClient(path=persist_directory)
    collection = client.get_or_create_collection("10K-latest")

    try:
        with open(f"sec_data/10K/{cik}.json", "r") as file:
            data = json.load(file)

            # Calculate total chunks
            total_chunks = len(data['chunks'])

            # Define max batch size (stay under ChromaDB's limit)
            max_batch_size = 150

            # Process in batches
            for i in range(0, total_chunks, max_batch_size):
                # Get the current batch
                end_idx = min(i + max_batch_size, total_chunks)
                batch_chunks = data['chunks'][i:end_idx]

                # Create IDs and metadata for this batch
                batch_ids = [f"{cik}-{j + 1}" for j in range(i, end_idx)]
                batch_metadata = [{"page": str(j + 1), "ticker": ticker, "cik": cik}
                                  for j in range(i, end_idx)]

                # Add this batch to the collection
                collection.add(
                    ids=batch_ids,
                    documents=batch_chunks,
                    metadatas=batch_metadata
                )

                print(f"Added batch {i // max_batch_size + 1} for CIK {cik}: chunks {i + 1}-{end_idx}")

    except FileNotFoundError:
        traceback.print_exc()


if __name__ == "__main__":
    ciks = pd.read_csv("sec_data/screen_results.csv").set_index("cik")
    print(ciks.head(10))
    for cik, row in ciks.iterrows():
        get_and_parse_10k_for_cik(cik, row["ticker"])
        load_to_vev(cik, row["ticker"])
