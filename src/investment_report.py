"""Pipeline step. Writes an investment report for each screened company.

Reads the screen results, the company fundamentals, and the 10-K pages in ChromaDB.
Writes one Markdown report for each ticker with the Ollama model.
Then the model writes a short summary of each report for the result email.
"""
import os
import re
import sys
import traceback

import ollama
from typing import List, Dict, Any
import chromadb
import argparse
import pandas as pd
import glob
from datetime import datetime


def log(f):
    """Print a notice when a function gets this decorator."""
    print("###################calling a function")
    return f


STYLE_RULES = """Style: write in Simplified Technical English (ASD-STE100).
- Use the active voice. Say who does what.
- Use 20 words or fewer in each sentence. Give one idea in each sentence.
- Use the present tense for facts. Use simple, common words.
- Use the same word for the same thing each time.
- Do not use idioms, metaphors, or vague words such as "robust", "strong", or "significant".
- Do not use "may", "might", or "could" for a fact. State what the data shows.
- Be extremely concise. Do not repeat a point. Do not add an introduction or a closing paragraph.
"""

SUMMARY_WORD_LIMIT = 500


def _load_summary_template() -> str:
    """Return the prompt template for the email summary of one report."""
    return """{REPORT}

Write the email summary of {TICKER_NAME} from the report above. The reader is a value investor who decides in one minute if the company deserves more study.

Write these six lines, each with its label, in this order:
Case: the reason that the company could be a good investment.
Value trap: yes, no, or not clear, and the reason.
Why it is cheap: the most probable reasons for the low price.
Strengths: the competitive strengths that facts support.
Weaknesses: the competitive weaknesses and the largest risks.
Events: the important events that the report gives, each with its year. If the report gives none, write "None in the 10-K."

Rules:
- Use only the report above. Do not add a fact.
- Keep each number as the report gives it.
- The limit is """ + str(SUMMARY_WORD_LIMIT) + """ words for the six lines together. Shorter is better.
- Write plain text. Do not use markdown, headings, or bullets.

""" + STYLE_RULES


def limit_words(text: str, limit: int) -> str:
    """Cut the text to the word limit."""
    words = text.split(" ")
    kept, count = [], 0
    for word in words:
        count += len(word.split())
        if count > limit:
            break
        kept.append(word)
    return " ".join(kept).rstrip()


@log
def _load_prompt_template() -> str:
    """Return the prompt template for the report."""
    return """{CONTEXT}

Write an investment report for {TICKER_NAME} for a value investor. The investor looks for good businesses that the market prices too low, and wants to avoid a company that is cheap because it is in trouble.

{TICKER_NAME} passed a screen for a high cash return on assets, a low price to cash flow, low investment spending, a low interest cost, and a low price to cost of sales. So the stock looks cheap on cash flow. The main question of the report is why.

Facts about the financial data:
- Each "_last_10years" list holds the last values from the 10-K filings, oldest first. The last value is the latest. A value can occur two times.
- "operating_cash_flow" is cash from operations. "market_cap" is the market value today, in US dollars.
- "sales" is the cost of goods sold, not revenue. The data has no revenue and no profit.
- "free_cash_flow" and "total_debt" are empty. Do not use them.

Rules:
- Use only the context above. Do not use what you remember about the company, its competitors, or its stock price.
- Each number in the report must be in the context. After each claim, give the source: (financial data) or (10-K page N).
- If the context does not answer a point, write "Not in the data". Do not guess and do not fill the gap.
- Do not compare with other companies. Do not give a price target.
- Show the arithmetic for each value that you calculate.

Use these sections, in this order:

## Verdict
One of: "Probably undervalued", "Probably a value trap", "Cannot tell from the data". Then two sentences with the main reason.

## Why it is cheap
List the most probable reasons that the market prices this company low. Look for: sales or cash flow that falls, one unusual year, dependence on few customers or one product, lawsuits, debt that comes due, pension duties, regulation, a weak industry, and doubts about management. For each reason, give the evidence, say if the problem is temporary or permanent, and say what must happen for the price to recover. If the context shows no reason, say so.

## The business
What the company sells, who buys it, and how it makes money. Five sentences or fewer.

## Cash flow quality
The trend of the operating cash flow and of the cash return on assets across the list. Say if the latest year is normal or unusual next to the earlier years, because the screen used only the latest year. Name each one-time item that the 10-K reports.

## Balance sheet and survival
Liabilities against assets, current assets, the interest cost against the cash flow, and each duty that the 10-K names, such as debt, leases, pensions, and legal claims. Say if the company can get through two bad years.

## Competitive strength and risks
The advantages that the 10-K supports with facts, and the three largest risks. Separate a fact from a claim of the management.

## Important events
The events of the latest year that the 10-K reports and that change the value of the company, each with its date. Examples: an acquisition, a sale of a unit, a restructuring, a large lawsuit, a change of management, a new debt. The context ends at the date of the 10-K. Say so.

## Valuation and margin of safety
The price to cash flow with the latest year, and again with the average operating cash flow of the list. Say how far the cash flow can fall before the stock stops being cheap.

## What to check before buying
The facts that an investor needs and that the context does not hold, for example revenue, profit, news after the 10-K, and the number of shares.

""" + STYLE_RULES + """
Format the report in markdown.
"""


class InvestmentReportGenerator:
    """Write an investment report for a ticker from its fundamentals and its 10-K."""

    def __init__(self, persist_directory: str = "chroma_db"):
        """Connect to the vector database and to the report model."""
        self.persist_directory = persist_directory

        try:
            self.client = chromadb.PersistentClient(path=persist_directory)
            self.collection = self.client.get_collection("10K-latest")
            print("Connected to ChromaDB")
        except Exception as e:
            print(f"Error connecting to ChromaDB: {e}")
            print("Make sure you've run download_10k.py to collect articles first")
            sys.exit(1)

        self.ollama_client = ollama.Client(host=os.getenv("OLLAMA_HOST") or None)

        self.model = os.getenv("OLLAMA_MODEL") or DEFAULT_MODEL

        try:
            response = self.ollama_client.generate(
                model=self.model,
                prompt="Test",
                stream=False
            )
            print(f"Model {self.model} is available")
        except Exception as e:
            print(f"Error connecting to Ollama: {e}")
            print(
                f"Make sure Ollama is running (ollama serve) and {self.model} is installed")
            sys.exit(1)

        self.prompt_template = _load_prompt_template()

        self.num_ctx = read_num_ctx()
        self.think_arguments = read_think_arguments()
        self.max_prompt_chars = (self.num_ctx - ANSWER_TOKENS) * CHARS_PER_TOKEN

    @staticmethod
    def format_financial_context(ticker: str) -> str:
        """Return the saved fundamentals of one company as text."""
        with open(f"sec_data/screened_company_fundamentals/{ticker}.csv", "r") as file:
            company_data = file.read()

            if not company_data:
                raise Exception(
                    "No financial data available for this company. Load data with screener.py first")

            context = "# Historical Financial Analysis\n\n"
            context += company_data
            return company_data
        raise Exception(
            f"No financial data available for  {ticker}. Load data with screener.py first")

    def get_vecdb_context_for_ticker(self, ticker: str, max_articles: int = 3) -> List[
        Dict[str, Any]]:
        """Find the 10-K pages of one company that matter most for the report."""
        queries = ["Sales", "Business background", "Lawsuits", "Competition", "Pension",
                   "Risks",
                   "Debt structure", "Competitive Position", "Growth and Efficiency",
                   "Future goals", "Decline in revenue or demand",
                   "Dependence on major customers", "Impairment and restructuring charges",
                   "Liquidity and capital resources", "Acquisitions and divestitures",
                   "Subsequent events"]
        results = self.collection.query(
            query_texts=queries,
            n_results=max_articles,
            where={"ticker": ticker}
        )

        best_by_id = {}
        if results["ids"]:
            for i in range(len(results["ids"])):
                for j in range(len(results["ids"][i])):
                    article = {
                        "id": results["ids"][i][j],
                        "content": results["documents"][i][j],
                        "metadata": results["metadatas"][i][j],
                        "relevance": 1 - results["distances"][i][j]
                    }
                    known = best_by_id.get(article["id"])
                    if known is None or article["relevance"] > known["relevance"]:
                        best_by_id[article["id"]] = article
        articles = list(best_by_id.values())

        articles.sort(key=lambda x: x["relevance"], reverse=True)
        return articles[:20]

    def format_context(self, ticker: str, articles: List[Dict[str, Any]]) -> str:
        """Join the fundamentals and the 10-K pages into one context text."""
        context = "# Investment Analysis Context\n\n"

        financial_context = self.format_financial_context(ticker)
        context += financial_context + "\n"

        if articles:
            context += "# Relevant information from 10K\n\n"
            for i, article in enumerate(articles, 1):
                metadata = article["metadata"]
                context += f"## From Page {i}: {metadata['page']}\n"
                context += f"{article['content']}\n\n"
                context += "---\n"

        return context

    def prepare_prompt(self, ticker: str, context: str) -> str:
        """Fill the prompt template with the context and the ticker."""
        prompt = self.prompt_template.replace("{CONTEXT}", context)
        prompt = prompt.replace("{TICKER_NAME}", ticker)
        return prompt

    def fit_articles(self, ticker: str, articles: List[Dict[str, Any]]) -> List[
        Dict[str, Any]]:
        """Keep the most relevant 10-K pages that fit in the context size of the model."""
        kept = []
        for article in articles:
            prompt = self.prepare_prompt(ticker, self.format_context(ticker, kept + [article]))
            if len(prompt) <= self.max_prompt_chars:
                kept.append(article)
        print(f"Dropped {len(articles) - len(kept)} of {len(articles)} chunks "
              f"to fit num_ctx={self.num_ctx}")
        return kept

    def generate_report(self, ticker: str) -> str:
        """Write the investment report for one ticker with the model."""
        print(f"Generating investment report for {ticker}...")

        print(f"Retrieving articles about {ticker} from database...")
        articles = self.get_vecdb_context_for_ticker(ticker)
        print(f"Found {len(articles)} relevant articles")
        if not articles:
            raise RuntimeError("0 chunks of the 10-K in ChromaDB")

        articles = self.fit_articles(ticker, articles)
        if not articles:
            raise RuntimeError(f"no 10-K chunk fits in num_ctx={self.num_ctx}")

        context = self.format_context(ticker, articles)
        prompt = self.prepare_prompt(ticker, context)

        print(prompt)
        print(f"Sending query to {self.model}. This may take a moment...")
        response = self.ollama_client.generate(
            model=self.model,
            prompt=prompt,
            stream=False,
            options={"num_ctx": self.num_ctx},
            **self.think_arguments
        )
        report = response['response']
        if not report or not report.strip():
            raise RuntimeError("the model response is empty")
        return report

    def generate_summary(self, ticker: str, report: str) -> str:
        """Write the short email summary of one report with the model."""
        prompt = _load_summary_template().replace("{REPORT}", report[:self.max_prompt_chars])
        prompt = prompt.replace("{TICKER_NAME}", ticker)
        print(f"Sending the summary query for {ticker} to {self.model}...")
        response = self.ollama_client.generate(
            model=self.model,
            prompt=prompt,
            stream=False,
            options={"num_ctx": self.num_ctx},
            **self.think_arguments
        )
        return limit_words((response['response'] or "").strip(), SUMMARY_WORD_LIMIT)


DEFAULT_MODEL = "gemma4:12b"
SCREEN_RESULTS_PATH = "sec_data/screen_results.csv"
REPORTS_DIR = "sec_data/screened_company_investment_reports"
SUMMARIES_DIR = "sec_data/screened_company_email_summaries"
DEFAULT_NUM_CTX = 16384
CHARS_PER_TOKEN = 4
ANSWER_TOKENS = 2000
SAFE_TICKER = re.compile(r"[A-Za-z0-9.\-]+")


def read_num_ctx():
    """Read the context size of the model from the environment."""
    value = os.getenv("OLLAMA_NUM_CTX", "").strip()
    if not value:
        return DEFAULT_NUM_CTX
    if not value.isdigit() or int(value) <= ANSWER_TOKENS:
        raise SystemExit(f"OLLAMA_NUM_CTX must be an integer larger than {ANSWER_TOKENS} or empty.")
    return int(value)


def read_think_arguments():
    """Read the reasoning setting of the model from the environment. Empty leaves the model default."""
    value = os.getenv("OLLAMA_THINK", "").strip().lower()
    if not value:
        return {}
    if value in ("true", "on", "1"):
        return {"think": True}
    if value in ("false", "off", "0"):
        return {"think": False}
    raise SystemExit("OLLAMA_THINK must be true, false, or empty.")


def read_max_tickers():
    """Read the limit on the number of reports from the environment."""
    value = os.getenv("REPORT_MAX_TICKERS", "").strip()
    if not value:
        return None
    if not value.isdigit() or int(value) < 1:
        raise SystemExit("REPORT_MAX_TICKERS must be a positive integer or empty.")
    return int(value)


def log_ticker_error(ticker, error):
    """Add one error line for a ticker to the error log."""
    with open("error.txt", "a") as file:
        file.write(f"investment_report: {error}, {ticker}\n")


def write_summary(generator, ticker, report):
    """Write the email summary of one report. Remove the old summary when the model gives none."""
    path = f"{SUMMARIES_DIR}/{ticker}.md"
    try:
        summary = generator.generate_summary(ticker, report)
    except Exception as e:
        summary = ""
        log_ticker_error(ticker, e)
    if not summary:
        print(f"No email summary for {ticker}")
        if os.path.exists(path):
            os.remove(path)
        return
    os.makedirs(SUMMARIES_DIR, exist_ok=True)
    with open(path, "w") as f:
        f.write(summary)


def main():
    """Write a report file and an email summary for each screened ticker."""
    if not os.path.exists(SCREEN_RESULTS_PATH):
        raise SystemExit(f"{SCREEN_RESULTS_PATH} does not exist. Run src/screener.py first.")
    max_tickers = read_max_tickers()
    tickers = pd.read_csv(SCREEN_RESULTS_PATH, usecols=["ticker"], dtype={"ticker": str},
                          keep_default_na=False)["ticker"].tolist()[:max_tickers]

    print("Enhanced Investment Report Generator")
    print("=" * 40)

    if not tickers:
        print("The screen result has 0 rows. No report to write.")
        return

    generator = InvestmentReportGenerator()
    os.makedirs(REPORTS_DIR, exist_ok=True)

    written = 0
    for ticker in tickers:
        if not SAFE_TICKER.fullmatch(ticker):
            print(f"Skipped ticker {ticker!r}: it is not safe for a file path")
            log_ticker_error(ticker, "ticker is not safe for a file path")
            continue
        try:
            report = generator.generate_report(ticker)
        except Exception as e:
            traceback.print_exc()
            log_ticker_error(ticker, e)
            continue

        filename = f"{REPORTS_DIR}/{ticker}_investment_report.md"
        with open(filename, "w") as f:
            f.write(report)
        written += 1

        write_summary(generator, ticker, report)

        print(f"\nReport generated and saved to {filename}")
        print(f"\nPreview:\n{report[:500]}...\n")

    print(f"Wrote {written} of {len(tickers)} reports")
    if written == 0:
        raise SystemExit("No report was written for any ticker. See error.txt.")


if __name__ == "__main__":
    main()
