import os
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
    print("###################calling a function")
    return f


@log
def _load_prompt_template() -> str:
    """Load the prompt template from improved_prompt.md or fallback to company-info.md"""
    # First try loading from improved_prompt.md
    try:
        prompt_path = os.path.join(os.path.dirname(__file__), "improved_prompt.md")
        with open(prompt_path, "r") as f:
            template = f.read()
            print("Loaded improved prompt template from improved_prompt.md")
            return template
    except Exception as e:
        print(f"Error loading improved prompt template: {e}")

    # Fall back to company-info.md
    try:
        with open("company-info.md", "r") as f:
            template = f.read()
            print("Loaded original prompt template from company-info.md")
            return template
    except Exception as e:
        print(f"Error loading original prompt template: {e}")
        print("Using default template as fallback")

        # Default template as last resort
        return """{CONTEXT}

Create a comprehensive investment analysis report for {TICKER_NAME} based on the provided context. I follow Warren Buffett's value investing philosophy of buying great companies at reasonable prices.

Please evaluate {TICKER_NAME} against these key criteria:
1. **Financial Health**:
- Analyze the 10-year historical trends in assets, liabilities, and cash flows
- Evaluate debt levels and service capacity
- Assess working capital management (current assets vs liabilities)
- Review operating cash flow trends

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

Include the following sections in your report:
1. **Executive Summary**: Key findings and investment thesis
2. **Company Overview**: Business model and competitive position
3. **Financial Analysis**: Detailed analysis of historical financial data
4. **Growth and Efficiency**: Analysis of growth metrics and operational efficiency
5. **Risk Assessment**: Key risks and mitigation strategies
6. **Valuation Analysis**: Current valuation and historical context
7. **Investment Recommendation**: Clear buy/hold/sell with confidence level

Format the report in markdown and use only information from the provided context and verifiable facts about {TICKER_NAME}.
"""


class InvestmentReportGenerator:
    def __init__(self, persist_directory: str = "chroma_db"):
        """Initialize the generator with ChromaDB connection"""
        self.persist_directory = persist_directory

        # Connect to vector database
        try:
            self.client = chromadb.PersistentClient(path=persist_directory)
            self.collection = self.client.get_collection("10K-latest")
            print("Connected to ChromaDB")
        except Exception as e:
            print(f"Error connecting to ChromaDB: {e}")
            print("Make sure you've run download_10k.py to collect articles first")
            sys.exit(1)

        # Check if Ollama is running and DeepSeek is available
        try:
            # Try to generate a simple response to verify model availability
            response = ollama.generate(
                model="deepseek-r1:7b",
                prompt="Test",
                stream=False
            )
            print("DeepSeek model is available")
        except Exception as e:
            print(f"Error connecting to Ollama: {e}")
            print(
                "Make sure Ollama is running (ollama serve) and deepseek-r1:1.5b is installed")
            sys.exit(1)

        # Load the improved prompt template
        self.prompt_template = _load_prompt_template()

    @staticmethod
    def format_financial_context(ticker: str) -> str:
        """Format financial data into a context string"""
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
        """Retrieve articles related to the ticker from ChromaDB"""
        queries = ["Sales", "Business background", "Lawsuits", "Competition", "Pension",
                   "Risks",
                   "Debt structure", "Competitive Position", "Growth and Efficiency",
                   "Future goals"]
        results = self.collection.query(
            query_texts=queries,
            n_results=max_articles,
            where={"ticker": ticker}
        )

        articles = []
        if results["ids"]:
            for i in range(len(queries)):
                for j in range(len(results["ids"][i])):
                    articles.append({
                        "id": results["ids"][i][j],
                        "content": results["documents"][i][j],
                        "metadata": results["metadatas"][i][j],
                        "relevance": 1 - results["distances"][i][j]
                    })

        # Sort by relevance
        articles.sort(key=lambda x: x["relevance"], reverse=True)
        return articles[:20]

    def format_context(self, ticker: str, articles: List[Dict[str, Any]]) -> str:
        """Format articles and financial data into a context string"""
        context = "# Investment Analysis Context\n\n"

        # Add financial data context
        financial_context = self.format_financial_context(ticker)
        context += financial_context + "\n"

        # Add news articles context
        if articles:
            context += "# Relevant information from 10K\n\n"
            for i, article in enumerate(articles, 1):
                metadata = article["metadata"]
                context += f"## From Page {i}: {metadata['page']}\n"
                context += f"{article['content']}\n\n"
                context += "---\n\n"

        return context

    def prepare_prompt(self, ticker: str, context: str) -> str:
        """Prepare the full prompt by replacing placeholders"""
        prompt = self.prompt_template.replace("{CONTEXT}", context)
        prompt = prompt.replace("{TICKER_NAME}", ticker)
        return prompt

    def generate_report(self, ticker: str) -> str:
        """Generate investment report for the specified ticker"""
        print(f"Generating investment report for {ticker}...")

        # Retrieve articles
        print(f"Retrieving articles about {ticker} from database...")
        articles = self.get_vecdb_context_for_ticker(ticker)
        print(f"Found {len(articles)} relevant articles")

        # Format context and prepare prompt
        context = self.format_context(ticker, articles)
        prompt = self.prepare_prompt(ticker, context)

        print(prompt)
        print("Sending query to DeepSeek. This may take a moment...")
        try:
            # Generate report using DeepSeek
            response = ollama.generate(
                model="deepseek-r1:7b",
                prompt=prompt,
                stream=False
            )
            return response['response']
        except Exception as e:
            print(f"Error generating report: {e}")
            return f"## Error\nFailed to generate report: {e}"


def main():
    screen_df = pd.read_csv("sec_data/screen_results.csv")
    for idx in screen_df.index[:1]:
        row_df = screen_df.loc[[idx]]
        ticker = row_df["ticker"].iloc[0]
        # parser = argparse.ArgumentParser(description='Generate investment reports using DeepSeek')
        # parser.add_argument('ticker', type=str, help='Stock ticker symbol (e.g., AAPL, MSFT)')
        # args = parser.parse_args()

        print("Enhanced Investment Report Generator")
        print("=" * 40)

        # ticker = args.ticker.strip().upper()
        generator = InvestmentReportGenerator()
        try:
            report = generator.generate_report(ticker)
        except Exception as e:
            traceback.print_exc()
            continue

        # Save report to file
        filename = f"sec_data/screened_company_investment_reports/{ticker}_investment_report.md"
        with open(filename, "w") as f:
            f.write(report)

        print(f"\nReport generated and saved to {filename}")
        print(f"\nPreview:\n{report[:500]}...\n")


if __name__ == "__main__":
    main()
