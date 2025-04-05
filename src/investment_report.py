import os
import sys
import ollama
from typing import List, Dict, Any
import chromadb
import argparse
import pandas as pd
import glob
from datetime import datetime

class SECDataAnalyzer:
    def __init__(self, sec_data_dir: str = "sec_data/screened_company_fundamentals"):
        """Initialize the SEC data analyzer"""
        self.sec_data_dir = sec_data_dir
        self.metric_data = {}
        self._load_sec_data()

    def _load_sec_data(self):
        """Load all SEC metric CSV files"""
        # Get the most recent timestamp from filenames
        csv_files = glob.glob(os.path.join(self.sec_data_dir, "*.csv"))
        if not csv_files:
            print("No SEC data files found in sec_data directory")
            return

        # Group files by metric
        for file in csv_files:
            metric_name = os.path.basename(file).split('_')[0]
            try:
                df = pd.read_csv(file)
                # Convert date columns to datetime
                df['end_date'] = pd.to_datetime(df['end_date'])
                df['filed_date'] = pd.to_datetime(df['filed_date'])
                self.metric_data[metric_name] = df
                print(f"Loaded {metric_name} data with {len(df)} records")
            except Exception as e:
                print(f"Error loading {metric_name} data: {e}")

    def get_company_financials(self, ticker: str) -> Dict[str, Any]:
        """Get all financial data for a specific company"""
        company_data = {}

        for metric, df in self.metric_data.items():
            company_df = df[df['ticker'] == ticker].copy()
            if not company_df.empty:
                # Sort by date and get the last 10 years of data
                company_df = company_df.sort_values('end_date', ascending=False)
                company_data[metric] = company_df.to_dict('records')

        return company_data

    def format_financial_context(self, ticker: str) -> str:
        """Format financial data into a context string"""
        company_data = self.get_company_financials(ticker)
        if not company_data:
            return "No financial data available for this company."

        context = "# Historical Financial Analysis\n\n"

        # Add overview of available metrics
        context += "## Available Financial Metrics\n"
        for metric in company_data.keys():
            context += f"- {metric}\n"
        context += "\n"

        # Add detailed data for each metric
        for metric, data in company_data.items():
            context += f"## {metric}\n"
            context += "| Date | Value | Form | Filed Date |\n"
            context += "|------|-------|------|------------|\n"

            for record in data:
                context += f"| {record['end_date'].strftime('%Y-%m-%d')} | "
                context += f"{record['value']:,.2f} | {record['form']} | {record['filed_date'].strftime('%Y-%m-%d')} |\n"

            context += "\n"

        return context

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

        # Initialize SEC data analyzer
        self.sec_analyzer = SECDataAnalyzer()

        # Check if Ollama is running and DeepSeek is available
        try:
            # Try to generate a simple response to verify model availability
            response = ollama.generate(
                model="deepseek-r1:1.5b",
                prompt="Test",
                stream=False
            )
            print("DeepSeek model is available")
        except Exception as e:
            print(f"Error connecting to Ollama: {e}")
            print("Make sure Ollama is running (ollama serve) and deepseek-r1:1.5b is installed")
            sys.exit(1)

        # Load the improved prompt template
        self.prompt_template = self._load_prompt_template()

    def _load_prompt_template(self) -> str:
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

    def get_articles_for_ticker(self, ticker: str, max_articles: int = 3) -> List[Dict[str, Any]]:
        """Retrieve articles related to the ticker from ChromaDB"""
        queries = ["Sales", "Business background", "Lawsuits", "Competition", "Pension", "Risks",
                   "Debt structure", "Competitive Position", "Growth and Efficiency", "Future goals"]
        results = self.collection.query(
            query_texts=queries,
            n_results=max_articles,
            where={"ticker": ticker}
        )

        articles = []
        if results["ids"]:
            for i in range(len(queries)):
                for j in range(max_articles):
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
        financial_context = self.sec_analyzer.format_financial_context(ticker)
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
        articles = self.get_articles_for_ticker(ticker)
        print(f"Found {len(articles)} relevant articles")

        # Format context and prepare prompt
        context = self.format_context(ticker, articles)
        prompt = self.prepare_prompt(ticker, context)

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
    for idx in screen_df.index:
        row_df = screen_df.loc[[idx]]
        ticker = row_df["ticker"].iloc[0]
        # parser = argparse.ArgumentParser(description='Generate investment reports using DeepSeek')
        # parser.add_argument('ticker', type=str, help='Stock ticker symbol (e.g., AAPL, MSFT)')
        # args = parser.parse_args()

        print("Enhanced Investment Report Generator")
        print("=" * 40)

        # ticker = args.ticker.strip().upper()
        generator = InvestmentReportGenerator()
        report = generator.generate_report(ticker)

        # Save report to file
        filename = f"sec_data/screened_company_investment_reports/{ticker}_investment_report.md"
        with open(filename, "w") as f:
            f.write(report)

        print(f"\nReport generated and saved to {filename}")
        print(f"\nPreview:\n{report[:500]}...\n")

if __name__ == "__main__":
    main()
