import argparse
import chromadb
import json
from typing import List, Dict, Any


class ChromaDBCLI:
    def __init__(self, persist_directory: str = "chroma_db"):
        self.persist_directory = persist_directory
        try:
            self.client = chromadb.PersistentClient(path=persist_directory)
            print(f"Connected to ChromaDB at '{persist_directory}'")
        except Exception as e:
            print(f"Error connecting to ChromaDB: {e}")
            exit(1)
    
    def list_collections(self) -> List[str]:
        """List all collections in the database"""
        # In ChromaDB v0.6.0+, list_collections only returns collection names
        return self.client.list_collections()
    
    def get_collection_stats(self, collection_name: str) -> Dict[str, Any]:
        """Get basic stats for a collection"""
        try:
            collection = self.client.get_collection(collection_name)
            count = collection.count()
            return {
                "name": collection_name,
                "count": count
            }
        except Exception as e:
            print(f"Error getting collection stats: {e}")
            return {"name": collection_name, "error": str(e)}
    
    def query_collection(self, collection_name: str, query_text: str, n_results: int = 5) -> List[Dict[str, Any]]:
        """Query a collection for documents similar to the query text"""
        try:
            collection = self.client.get_collection(collection_name)
            results = collection.query(
                query_texts=[query_text],
                n_results=n_results
            )
            
            if not results["ids"][0]:
                return []
                
            return [
                {
                    "id": results["ids"][0][i],
                    "document": results["documents"][0][i],
                    "metadata": results["metadatas"][0][i] if results["metadatas"] and results["metadatas"][0] else {},
                    "distance": results["distances"][0][i] if results["distances"] else None
                }
                for i in range(len(results["ids"][0]))
            ]
        except Exception as e:
            print(f"Error querying collection: {e}")
            return []


def main():
    parser = argparse.ArgumentParser(description='ChromaDB CLI - Simple query tool for ChromaDB')
    subparsers = parser.add_subparsers(dest='command', help='Command to run')
    
    # List collections command
    subparsers.add_parser('list', help='List all collections')
    
    # Get collection stats command
    stats_parser = subparsers.add_parser('stats', help='Get collection stats')
    stats_parser.add_argument('collection', help='Collection name')
    
    # Query command
    query_parser = subparsers.add_parser('query', help='Query collection')
    query_parser.add_argument('collection', help='Collection name')
    query_parser.add_argument('query_text', help='Text to search for')
    query_parser.add_argument('-n', '--num-results', type=int, default=5, 
                              help='Number of results to return (default: 5)')
    query_parser.add_argument('-f', '--format', choices=['text', 'json'], default='text',
                              help='Output format (default: text)')
    
    # Parse arguments
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    # Initialize ChromaDB client
    db_cli = ChromaDBCLI()
    
    if args.command == 'list':
        collections = db_cli.list_collections()
        if collections:
            print("Collections:")
            for i, name in enumerate(collections, 1):
                print(f"  {i}. {name}")
        else:
            print("No collections found.")
    
    elif args.command == 'stats':
        stats = db_cli.get_collection_stats(args.collection)
        if 'error' in stats:
            print(f"Error: {stats['error']}")
        else:
            print(f"Collection: {stats['name']}")
            print(f"Count: {stats['count']} documents")
    
    elif args.command == 'query':
        results = db_cli.query_collection(
            args.collection, 
            args.query_text,
            args.num_results
        )
        
        if not results:
            print("No results found.")
            return
        
        if args.format == 'json':
            print(json.dumps(results, indent=2))
        else:
            print(f"\nFound {len(results)} results for '{args.query_text}':")
            for i, result in enumerate(results, 1):
                print(f"\nResult {i}:")
                print(f"  ID: {result['id']}")
                if result.get('metadata'):
                    for key, value in result['metadata'].items():
                        print(f"  {key.capitalize()}: {value}")
                if result.get('distance') is not None:
                    print(f"  Relevance: {1 - result['distance']:.2f}")
                print(f"\n  Content: {result['document'][:150]}...")


if __name__ == "__main__":
    main() 