"""Step 6 of the pipeline: write an investment report for each screened company.

Reads the screen results, the company fundamentals, and the 10-K pages in ChromaDB.
Writes one Markdown report for each ticker with the Ollama model.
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


@log
def _load_prompt_template() -> str:
    """Return the prompt template for the report."""
    return """{CONTEXT}

Create a comprehensive investment analysis report for {TICKER_NAME} based on the provided context. Reference numbers from the financial data provided as well as context from 10K, and link back to the reference when making claims.
I follow Warren Buffett's value investing philosophy of buying great companies at reasonable prices.

Please evaluate {TICKER_NAME} against these key criteria:
1. **Financial Health**:
- Analyze the 10-year historical trends in assets, liabilities, and cash flows
- Evaluate debt levels and service capacity
- Assess working capital management (current assets vs liabilities)
- Review operating cash flow trends
- Review cash flows and return on assets 

2. **Growth and Efficiency**:
- Analyze revenue growth trends
- Evaluate cost management and profit margins
- Assess capital allocation efficiency
- Review share-based compensation trends

3. **Competitive Position**:
- Market share and industry position
- Competitive advantages and moat
- Threats and risks
- Management quality and track record

4. **Valuation**:
- Current valuation metrics
- Historical valuation trends
- Comparison with industry peers
- Margin of safety assessment

Format the report in markdown and use only information from the provided context and verifiable facts about {TICKER_NAME}.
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
                   "Future goals"]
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
            options={"num_ctx": self.num_ctx}
        )
        report = response['response']
        if not report or not report.strip():
            raise RuntimeError("the model response is empty")
        return report


DEFAULT_MODEL = "gemma4:12b"
SCREEN_RESULTS_PATH = "sec_data/screen_results.csv"
REPORTS_DIR = "sec_data/screened_company_investment_reports"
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


def main():
    """Write a report file for each screened ticker."""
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

        print(f"\nReport generated and saved to {filename}")
        print(f"\nPreview:\n{report[:500]}...\n")

    print(f"Wrote {written} of {len(tickers)} reports")
    if written == 0:
        raise SystemExit("No report was written for any ticker. See error.txt.")


if __name__ == "__main__":
    main()
