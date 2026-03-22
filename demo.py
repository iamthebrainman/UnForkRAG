"""
UnForkRAG Demo - Universal RAG for Code AND Prose

Shows how UnForkRAG handles both programming languages and natural language
using the same unified interface.
"""
import sys
import os

# Add parent dir to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from unforkrag import Client, tokenize_universal, is_prose


def demo():
    print("=" * 70)
    print("  UnForkRAG - Universal RAG Demo")
    print("  Code + Prose in One Index")
    print("=" * 70)
    
    # Create client and collection
    client = Client()
    collection = client.create_collection("demo")
    
    # === Add some CODE documents ===
    code_docs = [
        # Python
        '''def get_user_profile(user_id: int) -> dict:
    """Fetch user profile from database."""
    user = db.query("SELECT * FROM users WHERE id = ?", user_id)
    return {"name": user.name, "email": user.email}
''',
        # JavaScript  
        '''async function fetchUserData(userId) {
    const response = await fetch(`/api/users/${userId}`);
    const data = await response.json();
    return { name: data.name, email: data.email };
}
''',
        # Rust
        '''fn calculate_average(numbers: &[f64]) -> f64 {
    let sum: f64 = numbers.iter().sum();
    sum / numbers.len() as f64
}
''',
    ]
    
    # === Add some PROSE documents ===
    prose_docs = [
        """The user authentication system validates credentials against the database. 
When a user logs in, their password is hashed and compared with the stored hash.
Sessions are managed using JWT tokens that expire after 24 hours.""",

        """Our API follows REST conventions with JSON responses. All endpoints 
require authentication via Bearer tokens. Rate limiting is set to 100 requests 
per minute per user to prevent abuse.""",

        """The database schema includes users, profiles, and sessions tables.
User data is encrypted at rest using AES-256. Foreign keys maintain referential
integrity between related tables.""",
    ]
    
    # Add all documents
    print("\n📚 Adding documents...")
    
    all_docs = code_docs + prose_docs
    doc_ids = [f"code_{i}" for i in range(len(code_docs))] + \
              [f"prose_{i}" for i in range(len(prose_docs))]
    doc_types = ["python", "javascript", "rust"] + ["prose"] * 3
    
    collection.add(
        ids=doc_ids,
        documents=all_docs,
        metadatas=[{"type": t} for t in doc_types]
    )
    
    print(f"   Added {len(code_docs)} code files")
    print(f"   Added {len(prose_docs)} prose documents")
    
    # Show content type detection
    print("\n🔍 Content Type Detection:")
    for i, doc in enumerate(all_docs[:4]):
        detected = "PROSE" if is_prose(doc) else "CODE"
        actual = doc_types[i].upper()
        status = "✓" if (detected == "PROSE") == (actual == "PROSE") else "✗"
        print(f"   {status} {doc_ids[i]}: detected={detected}, actual={actual}")
    
    # === Run searches ===
    print("\n" + "=" * 70)
    print("  Search Tests")
    print("=" * 70)
    
    queries = [
        # Code-like queries
        ("get user profile", "Should find Python function"),
        ("fetch async await", "Should find JavaScript function"),
        ("calculate average numbers", "Should find Rust function"),
        
        # Prose-like queries  
        ("authentication password login", "Should find auth prose"),
        ("API REST JSON endpoints", "Should find API prose"),
        ("database schema encryption", "Should find DB prose"),
        
        # Mixed/semantic queries
        ("user data", "Should find both code and prose"),
        ("return response", "Should find code examples"),
    ]
    
    for query, description in queries:
        print(f"\n🔎 Query: '{query}'")
        print(f"   ({description})")
        
        results = collection.query(query_texts=[query], n_results=3)
        
        for i, (doc_id, score) in enumerate(zip(results['ids'][0], results['distances'][0])):
            doc_type = [m.get('type', '?') for m in results['metadatas'][0]][i]
            print(f"   {i+1}. [{doc_type}] {doc_id} (score: {score})")
    
    # === Show stats ===
    print("\n" + "=" * 70)
    print("  Index Statistics")
    print("=" * 70)
    print(f"   Total documents: {collection.count()}")
    print(f"   Corpus tokens: {len(collection.corpus_tokens)}")
    print(f"   Unique tokens: {len(collection.token_positions)}")
    
    if hasattr(collection.relations, 'gda_index') and collection.relations.gda_index:
        stats = collection.relations.gda_index.get_stats()
        print(f"\n   GDA Hash Index:")
        print(f"     Tokens: {stats['total_tokens']}")
        print(f"     Load factor: {stats['load_factor']:.6f}")
        print(f"     Collisions: {stats['collisions']}")
    
    print("\n✅ Demo complete!")
    print("   UnForkRAG handles code AND prose with unified search.")
    
    # === Interactive Shell ===
    interactive_shell(collection)
    

def interactive_shell(collection):
    """Interactive shell for adding documents and searching."""
    print("\n" + "=" * 70)
    print("  Interactive Shell")
    print("=" * 70)
    print("Commands:")
    print("  /add <id>     - Add a new document (multi-line, end with blank line)")
    print("  /file <path>  - Import a file")
    print("  /search <q>   - Search for documents")
    print("  /stats        - Show index statistics")
    print("  /list         - List all document IDs")
    print("  /quit         - Exit")
    print("  <text>        - Quick search (no command prefix)")
    print()
    
    doc_counter = collection.count()
    
    while True:
        try:
            line = input("unfork> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nBye!")
            break
        
        if not line:
            continue
        
        # Commands
        if line.lower() == '/quit' or line.lower() == '/exit':
            print("Bye!")
            break
        
        elif line.lower() == '/stats':
            print(f"  Documents: {collection.count()}")
            print(f"  Corpus tokens: {len(collection.corpus_tokens)}")
            print(f"  Unique tokens: {len(collection.token_positions)}")
            if hasattr(collection.relations, 'gda_index') and collection.relations.gda_index:
                stats = collection.relations.gda_index.get_stats()
                print(f"  GDA tokens: {stats['total_tokens']}, collisions: {stats['collisions']}")
        
        elif line.lower() == '/list':
            ids = list(collection.doc_store.keys())
            print(f"  {len(ids)} documents: {', '.join(ids[:20])}")
            if len(ids) > 20:
                print(f"    ... and {len(ids) - 20} more")
        
        elif line.lower().startswith('/add'):
            parts = line.split(maxsplit=1)
            if len(parts) > 1:
                doc_id = parts[1]
            else:
                doc_counter += 1
                doc_id = f"doc_{doc_counter}"
            
            print(f"  Enter text for '{doc_id}' (blank line to finish):")
            lines = []
            while True:
                try:
                    l = input("  | ")
                    if not l:
                        break
                    lines.append(l)
                except (EOFError, KeyboardInterrupt):
                    break
            
            if lines:
                text = "\n".join(lines)
                content_type = "PROSE" if is_prose(text) else "CODE"
                collection.add(ids=[doc_id], documents=[text], metadatas=[{"type": content_type.lower()}])
                tokens = len(tokenize_universal(text))
                print(f"  ✓ Added '{doc_id}' ({content_type}, {tokens} tokens)")
            else:
                print("  (cancelled)")
        
        elif line.lower().startswith('/file'):
            parts = line.split(maxsplit=1)
            if len(parts) < 2:
                print("  Usage: /file <path>")
                continue
            
            filepath = parts[1].strip().strip('"').strip("'")
            if not os.path.exists(filepath):
                print(f"  ✗ File not found: {filepath}")
                continue
            
            try:
                with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                    text = f.read()
                doc_id = os.path.basename(filepath)
                content_type = "PROSE" if is_prose(text) else "CODE"
                collection.add(ids=[doc_id], documents=[text], metadatas=[{"type": content_type.lower(), "path": filepath}])
                tokens = len(tokenize_universal(text))
                print(f"  ✓ Imported '{doc_id}' ({content_type}, {tokens} tokens, {len(text)} chars)")
            except Exception as e:
                print(f"  ✗ Error: {e}")
        
        elif line.lower().startswith('/search'):
            query = line[7:].strip()
            if not query:
                print("  Usage: /search <query>")
                continue
            do_search(collection, query)
        
        else:
            # Quick search (no command prefix)
            do_search(collection, line)


def do_search(collection, query):
    """Execute search and display results."""
    results = collection.query(query_texts=[query], n_results=5)
    
    if not results['ids'][0]:
        print("  No results.")
        return
    
    print(f"  Results for '{query}':")
    for i, (doc_id, score) in enumerate(zip(results['ids'][0], results['distances'][0])):
        meta = results['metadatas'][0][i] if results['metadatas'][0] else {}
        doc_type = meta.get('type', '?')
        doc_preview = collection.doc_store.get(doc_id, "")[:60].replace('\n', ' ')
        print(f"  {i+1}. [{doc_type}] {doc_id} (score: {score})")
        print(f"     {doc_preview}...")
    print()


if __name__ == '__main__':
    demo()
