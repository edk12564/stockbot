import os
import sys
import ollama
import re
from typing import List, Dict, Any
import chromadb
import argparse

class InvestmentReportGenerator:
    def __init__(self, persist_directory: str = "chroma_db"):
        """Initialize the generator with ChromaDB connection"""
        self.persist_directory = persist_directory
        
        # Connect to vector database
        try:
            self.client = chromadb.PersistentClient(path=persist_directory)
            self.collection = self.client.get_collection("financial_news")
            print("Connected to ChromaDB")
        except Exception as e:
            print(f"Error connecting to ChromaDB: {e}")
            print("Make sure you've run stockbot.py to collect articles first")
            sys.exit(1)
        
        # Check if Ollama is running
        try:
            # Use a simple command to check if Ollama is responsive
            ollama.list()
            print("Ollama service is running")
            
            # Set model name - using the known name from CLI output
            self.model_name = "deepseek-r1:1.5b"
            print(f"Will use model: {self.model_name}")
        except Exception as e:
            print(f"Error connecting to Ollama: {e}")
            print("Make sure Ollama is running (ollama serve)")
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

Create an investment analysis report for {TICKER_NAME} based on the context above. I follow Warren Buffett's value investing philosophy of buying great companies at reasonable prices.

Please evaluate {TICKER_NAME} against these key criteria:
- Consistent revenue and earnings growth (at least 10% annually)
- Strong competitive advantages and market position
- Shareholder-friendly management (dividends, buybacks, transparent communication)
- Efficient capital allocation (high ROE, strategic acquisitions/investments)
- Conservative debt levels (debt-to-equity < 0.5)
- Reasonable valuation relative to intrinsic value

Include the following sections in your report:
1. **Company Overview**: Brief description of business model
2. **Financial Analysis**: Key metrics and trends
3. **Competitive Position**: Market share, moat, threats
4. **Management Assessment**: Leadership quality and capital allocation history
5. **Risk Factors**: What could go wrong?
6. **Valuation**: Is the current price attractive?
7. **Investment Recommendation**: Clear buy/hold/sell with confidence level

Format the report in markdown and information from the provided context and verifiable facts about {TICKER_NAME}.
"""
    
    def get_articles_for_ticker(self, ticker: str, max_articles: int = 10) -> List[Dict[str, Any]]:
        """Retrieve articles related to the ticker from ChromaDB"""
        results = self.collection.query(
            query_texts=[ticker],
            n_results=max_articles
        )
        
        articles = []
        if results["ids"][0]:
            for i in range(len(results["ids"][0])):
                articles.append({
                    "id": results["ids"][0][i],
                    "content": results["documents"][0][i],
                    "metadata": results["metadatas"][0][i],
                    "relevance": 1 - results["distances"][0][i]
                })
        
        # Sort by relevance
        articles.sort(key=lambda x: x["relevance"], reverse=True)
        return articles
    
    def format_context(self, articles: List[Dict[str, Any]]) -> str:
        """Format articles into a context string"""
        if not articles:
            return "No relevant articles found for this ticker."
        
        context = "# Financial News Context\n\n"
        for i, article in enumerate(articles, 1):
            metadata = article["metadata"]
            context += f"## Article {i}: {metadata['title']}\n"
            context += f"- Source: {metadata['source']}\n"
            context += f"- Date: {metadata['date']}\n"
            context += f"- URL: {metadata['url']}\n\n"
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
        
        if not articles:
            return f"## Error\nNo articles found for {ticker}. Please run stockbot.py first to collect news."
        
        # Format context and prepare prompt
        context = self.format_context(articles)
        prompt = self.prepare_prompt(ticker, context)
        
        print(f"Sending query to {self.model_name}. This may take a moment...")
        try:
            # Generate report using DeepSeek
            response = ollama.generate(
                model=self.model_name,
                prompt=prompt,
                stream=False
            )
            
            # Get the full response with thinking included
            full_response = response['response']
            
            # Print the full response to the logs (with thinking)
            print("\nFull model response with thinking process:")
            print("=" * 50)
            print(full_response)
            print("=" * 50)
            
            # Remove the thinking process for the final report
            # This regex pattern matches <think>...</think> blocks including newlines
            cleaned_response = re.sub(r'<think>.*?</think>\s*', '', full_response, flags=re.DOTALL)
            
            return cleaned_response
        except Exception as e:
            print(f"Error generating report: {e}")
            return f"## Error\nFailed to generate report: {e}"

def main():
    """Main function to run the investment report generator"""
    parser = argparse.ArgumentParser(description='Generate investment reports using DeepSeek')
    parser.add_argument('ticker', type=str, help='Stock ticker symbol (e.g., AAPL, MSFT)')
    args = parser.parse_args()
    
    print("Investment Report Generator")
    print("=" * 40)
    
    ticker = args.ticker.strip().upper()
    generator = InvestmentReportGenerator()
    report = generator.generate_report(ticker)
    
    # Specify the directory name
    directory_name = "Investment_Reports"

    # Create the directory
    try:
        os.mkdir(directory_name)
        print(f"Directory '{directory_name}' created successfully.")
    except FileExistsError:
        print(f"Directory '{directory_name}' already exists.")
    except PermissionError:
        print(f"Permission denied: Unable to create '{directory_name}'.")
    except Exception as e:
        print(f"An error occurred: {e}")

    # Save report to file
    filename = f"{directory_name}/{ticker}_investment_report.md"
    with open(filename, "w") as f:
        f.write(report)
    
    print(f"\nReport generated and saved to {filename}")
    print(f"\nPreview (cleaned version without thinking):\n{report[:500]}...\n")

if __name__ == "__main__":
    main() 
