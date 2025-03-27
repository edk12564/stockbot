import os
import hashlib
import yfinance as yf
from typing import List, Dict, Any
import chromadb
from chromadb.config import Settings
from chromadb.errors import IDAlreadyExistsError
from dotenv import load_dotenv
from datetime import datetime
""
# Load environment variables
load_dotenv()

class NewsArticle:
    def __init__(self, title: str, url: str, publisher: str, content: str, publish_time: str, unique_id: str = None):
        self.title = title
        self.url = url
        self.source = publisher
        self.content = content
        self.date = publish_time
        self.id = unique_id if unique_id else self._generate_id()
    
    def _generate_id(self) -> str:
        """Generate a unique ID for the article based on content"""
        return hashlib.md5(f"{self.title}:{self.url}:{self.source}:{self.date}".encode()).hexdigest()
    
    def to_dict(self) -> Dict[str, str]:
        """Convert article to dictionary for storage"""
        return {
            "id": self.id,
            "title": self.title,
            "url": self.url,
            "source": self.source,
            "content": self.content,
            "date": self.date
        }
    
    def __str__(self) -> str:
        return f"{self.title} | {self.source} | {self.date}"


class YahooFinanceNewsCollector:
    def __init__(self):
        self.articles = []
    
    def get_company_news(self, ticker_symbol: str) -> List[NewsArticle]:
        """Get company news from Yahoo Finance API via yfinance"""
        self.articles = []
        
        try:
            # Get stock data
            ticker = yf.Ticker(ticker_symbol)
            
            # Get news articles
            news_data = ticker.news
            
            if not news_data:
                print(f"No news data available for {ticker_symbol}")
                return []
                
            # Print number of articles found for debugging
            print(f"Found {len(news_data)} news articles from Yahoo Finance API")
            
            for i, article in enumerate(news_data):
                # Skip if article is None
                if article is None:
                    continue
                    
                # Extract content and other data from the nested structure
                content_data = article.get('content', {})
                if content_data is None:
                    content_data = {}
                
                # Get title from content
                title = content_data.get('title', f'No title {i}')
                
                # Get URL - either clickThroughUrl or canonicalUrl
                url = ''
                if 'clickThroughUrl' in content_data and isinstance(content_data['clickThroughUrl'], dict) and 'url' in content_data['clickThroughUrl']:
                    url = content_data['clickThroughUrl']['url']
                elif 'canonicalUrl' in content_data and isinstance(content_data['canonicalUrl'], dict) and 'url' in content_data['canonicalUrl']:
                    url = content_data['canonicalUrl']['url']
                else:
                    url = f'https://finance.yahoo.com/{i}'
                
                # Get publisher
                publisher = 'Yahoo Finance'
                if 'provider' in content_data and isinstance(content_data['provider'], dict) and 'displayName' in content_data['provider']:
                    publisher = content_data['provider']['displayName']
                
                # Get publish date
                publish_time = 'Unknown'
                if 'pubDate' in content_data:
                    publish_time = content_data['pubDate']
                elif 'displayTime' in content_data:
                    publish_time = content_data['displayTime']
                
                # Get article content/summary
                article_content = ''
                if 'summary' in content_data and content_data['summary']:
                    article_content = content_data['summary']
                elif 'description' in content_data and content_data['description']:
                    article_content = content_data['description']
                else:
                    article_content = title
                
                # Make the ID specific to this run + company + index to avoid duplicates
                timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
                unique_id = hashlib.md5(f"{ticker_symbol}:{timestamp}:{i}:{title}".encode()).hexdigest()
                
                self.articles.append(NewsArticle(
                    title=title,
                    url=url,
                    publisher=publisher,
                    content=article_content,
                    publish_time=publish_time,
                    unique_id=unique_id
                ))
                
                # For debugging, print details of each article
                print(f"  - {title} | {publisher} | {publish_time}")
            
            return self.articles
        
        except Exception as e:
            print(f"Error getting news for {ticker_symbol}: {e}")
            import traceback
            traceback.print_exc()
            return []


class VectorDatabase:
    def __init__(self, persist_directory: str = "chroma_db"):
        self.persist_directory = persist_directory
        self.client = chromadb.PersistentClient(path=persist_directory)
        
        # Create collection if it doesn't exist
        try:
            self.collection = self.client.get_collection("financial_news")
            print("Using existing collection 'financial_news'")
        except Exception as e:
            print(f"Creating new collection 'financial_news'")
            self.collection = self.client.create_collection("financial_news")
    
    def add_articles(self, articles: List[NewsArticle]):
        """Add articles to the vector database"""
        if not articles:
            print("No articles to add to database")
            return
            
        # Check for duplicate IDs
        ids = [article.id for article in articles]
        if len(ids) != len(set(ids)):
            print("Warning: Duplicate IDs detected")
            unique_ids = set()
            unique_articles = []
            for i, article in enumerate(articles):
                if article.id not in unique_ids:
                    unique_ids.add(article.id)
                    unique_articles.append(article)
                else:
                    # Create new article with modified ID
                    new_id = hashlib.md5(f"{article.id}:{i}:{datetime.now().timestamp()}".encode()).hexdigest()
                    print(f"  Fixing duplicate ID: {article.id} -> {new_id}")
                    new_article = NewsArticle(
                        title=article.title,
                        url=article.url,
                        publisher=article.source,
                        content=article.content,
                        publish_time=article.date,
                        unique_id=new_id
                    )
                    unique_articles.append(new_article)
            articles = unique_articles
            ids = [article.id for article in articles]
        
        # Check which IDs already exist in the database
        existing_ids = set()
        try:
            for article_id in ids:
                try:
                    result = self.collection.get(ids=[article_id])
                    if result['ids']:
                        existing_ids.add(article_id)
                except:
                    pass
        except Exception as e:
            print(f"Error checking existing IDs: {e}")
            
        # Filter out articles with existing IDs
        if existing_ids:
            print(f"Skipping {len(existing_ids)} articles that already exist in the database")
            new_articles = [a for a in articles if a.id not in existing_ids]
            articles = new_articles
            ids = [article.id for article in articles]
            
        if not articles:
            print("No new articles to add")
            return
            
        documents = [article.content for article in articles]
        metadatas = [{"title": article.title, 
                      "url": article.url, 
                      "source": article.source, 
                      "date": article.date} 
                     for article in articles]
        
        try:
            self.collection.add(
                ids=ids,
                documents=documents,
                metadatas=metadatas
            )
            print(f"Added {len(articles)} articles to the database")
        except Exception as e:
            print(f"Error adding articles to database: {e}")
    
    def search(self, query: str, n_results: int = 5) -> List[Dict[str, Any]]:
        """Search for articles related to a query"""
        results = self.collection.query(
            query_texts=[query],
            n_results=n_results
        )
        
        if not results["ids"][0]:
            return []
            
        return [
            {
                "id": results["ids"][0][i],
                "document": results["documents"][0][i],
                "metadata": results["metadatas"][0][i],
                "distance": results["distances"][0][i]
            }
            for i in range(len(results["ids"][0]))
        ]


def main():
    print("Yahoo Finance News Collector and Vector Database")
    company_symbol = input("Enter company ticker symbol (e.g., AAPL, MSFT): ").strip().upper()
    
    print(f"\nFetching news for {company_symbol} from Yahoo Finance...")
    collector = YahooFinanceNewsCollector()
    articles = collector.get_company_news(company_symbol)
    
    if not articles:
        print("\nNo articles found for this ticker symbol.")
        return
    
    print(f"\nFound {len(articles)} articles from Yahoo Finance")
    
    print("\nStoring articles in vector database...")
    db = VectorDatabase()
    db.add_articles(articles)
    
    print("\nArticles stored successfully!")
    
    # Let user perform searches
    while True:
        search_query = input("\nSearch for news (or type 'exit' to quit): ")
        if search_query.lower() == 'exit':
            break
            
        results = db.search(search_query)
        
        if not results:
            print("No results found for your query.")
            continue
            
        print(f"\nTop {len(results)} results:")
        for i, result in enumerate(results, 1):
            print(f"{i}. {result['metadata']['title']} | {result['metadata']['source']} | {result['metadata']['date']}")
            print(f"   URL: {result['metadata']['url']}")
            print(f"   Relevance: {1 - result['distance']:.2f}")
            print(f"   Summary: {result['document'][:150]}...")
            print()


if __name__ == "__main__":
    main() 