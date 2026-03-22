"""
Kilo Code Tutorial: Using MinimalUnForkEngine for Semantic Search

This tutorial demonstrates how to use the minimal UnFork engine to:
1. Index your codebase
2. Search for similar code patterns
3. Generate code context for kilo code tutorials

No external dependencies beyond Python's standard library.

Easter Egg: Run with `python kilo_code_tutorial.py easter` to find a surprise!
"""

import sys
from qdrant_minimal import MinimalUnForkEngine, is_likely_code, CodeVectorStore


def tutorial_1_basic_search():
    """Tutorial 1: Basic semantic search."""
    print("\n" + "=" * 60)
    print("TUTORIAL 1: Basic Semantic Search")
    print("=" * 60)
    
    engine = MinimalUnForkEngine()
    
    # Add some code examples
    code_samples = [
        """
def fibonacci(n):
    if n <= 1:
        return n
    return fibonacci(n-1) + fibonacci(n-2)
        """,
        """
def linear_search(arr, target):
    for i, val in enumerate(arr):
        if val == target:
            return i
    return -1
        """,
        """
def binary_search(arr, target):
    left, right = 0, len(arr) - 1
    while left <= right:
        mid = (left + right) // 2
        if arr[mid] == target:
            return mid
        elif arr[mid] < target:
            left = mid + 1
        else:
            right = mid - 1
    return -1
        """,
    ]
    
    # Index the code
    for i, code in enumerate(code_samples):
        engine.add_code(code, language='python')
    
    # Search with terms that actually appear in the code
    query = "search target return"
    results = engine.search(query, k=2)
    
    print(f"\nQuery: '{query}'")
    print(f"\nFound {len(results)} results:")
    for i, result in enumerate(results, 1):
        print(f"\n  Result {i} (score: {result['score']:.1f}):")
        print(f"    ID: {result['id']}")
        print(f"    Preview: {result['text'][:80]}...")


def tutorial_2_mixed_content():
    """Tutorial 2: Mixing code and prose."""
    print("\n" + "=" * 60)
    print("TUTORIAL 2: Mixed Code + Prose Indexing")
    print("=" * 60)
    
    engine = MinimalUnForkEngine()
    
    # Add documentation
    docs = [
        "Authentication is the process of verifying a user's identity.",
        "Authorization checks what a user is allowed to do.",
        "JWT tokens are stateless and contain encoded claims.",
    ]
    
    # Add code
    code = """
def authenticate_user(username, password):
    user = database.find_user(username)
    if user and check_password(user.password_hash, password):
        token = generate_jwt_token(user.id)
        return {'status': 'ok', 'token': token}
    return {'status': 'error', 'message': 'Invalid credentials'}
    """
    
    engine.add_documents(docs)
    engine.add_code(code, language='python')
    
    # Search across both
    query = "user authentication token"
    results = engine.search(query, k=3)
    
    print(f"\nQuery: '{query}'")
    print(f"\nFound {len(results)} results:")
    for i, result in enumerate(results, 1):
        preview = result['text'][:100]
        is_code = is_likely_code(result['text'])
        type_label = "(code)" if is_code else "(prose)"
        print(f"\n  {i}. {type_label} Score: {result['score']:.1f}")
        print(f"     {preview}...")


def tutorial_3_codebase_indexing():
    """Tutorial 3: Index an entire codebase directory."""
    print("\n" + "=" * 60)
    print("TUTORIAL 3: Codebase Indexing")
    print("=" * 60)
    
    import os
    
    engine = MinimalUnForkEngine()
    
    # Example: Index files from a directory
    # In real usage, you'd use:
    # for root, dirs, files in os.walk('/path/to/project'):
    #     for file in files:
    #         if file.endswith('.py'):
    #             with open(os.path.join(root, file)) as f:
    #                 engine.add_code(f.read(), language='python')
    
    # For this demo, we'll use hardcoded examples
    example_files = {
        'auth.py': """
class AuthManager:
    def login(self, username, password):
        user = self.db.find_user(username)
        if user and user.verify_password(password):
            return self.create_session(user)
        return None
        """,
        'database.py': """
class Database:
    def __init__(self, connection_string):
        self.conn = connect(connection_string)
    
    def query(self, sql):
        cursor = self.conn.cursor()
        cursor.execute(sql)
        return cursor.fetchall()
        """,
        'utils.py': """
def hash_password(password):
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt())

def verify_password(password, hashed):
    return bcrypt.checkpw(password.encode(), hashed)
        """,
    }
    
    for filename, code in example_files.items():
        engine.add_code(code, language='python')
    
    # Search the indexed codebase
    query = "password hashing security"
    results = engine.search_code(query, k=2)
    
    print(f"\nQuery: '{query}'")
    print(f"\nFound {len(results)} code files:")
    for i, result in enumerate(results, 1):
        print(f"\n  {i}. Score: {result['score']:.1f}")
        print(f"     {result['text'][:100]}...")


def tutorial_4_kilo_code_context():
    """Tutorial 4: Generate context for kilo code tutorials."""
    print("\n" + "=" * 60)
    print("TUTORIAL 4: Kilo Code Context Generation")
    print("=" * 60)
    
    engine = MinimalUnForkEngine()
    
    # Index tutorial fragments
    tutorials = [
        ("intro", "Start with Python basics: variables, functions, loops."),
        ("functions", "Functions are reusable blocks of code. Use def to define them."),
        ("loops", "For and while loops let you repeat code multiple times."),
        ("classes", "Classes bundle data and methods together for OOP."),
        ("decorators", "Decorators are functions that modify other functions."),
    ]
    
    for title, content in tutorials:
        engine.add_documents([content], ids=[title])
    
    # Generate context for a lesson
    lesson_topic = "how to create and use functions"
    context = engine.search(lesson_topic, k=2)
    
    print(f"\nGenerating context for: '{lesson_topic}'")
    print(f"\nRetrieved {len(context)} relevant materials:")
    for i, item in enumerate(context, 1):
        print(f"\n  {i}. [{item['id']}] Score: {item['score']:.1f}")
        print(f"     {item['text']}")
    
    print("\n\nThis context could be used to:")
    print("  - Populate a lesson introduction")
    print("  - Suggest prerequisites")
    print("  - Auto-generate related exercises")


def tutorial_5_performance():
    """Tutorial 5: Performance benchmarking."""
    print("\n" + "=" * 60)
    print("TUTORIAL 5: Performance Benchmarking")
    print("=" * 60)
    
    import time
    
    engine = MinimalUnForkEngine()
    
    # Add many documents
    print("\nAdding 1000 code snippets...")
    start = time.time()
    
    for i in range(1000):
        code = f"""
def function_{i}():
    '''Function {i}'''
    result = {i} * 2
    return result
        """
        engine.add_code(code, language='python')
    
    add_time = time.time() - start
    print(f"  ✓ Added in {add_time:.3f}s ({1000/add_time:.0f} docs/sec)")
    
    # Search performance
    print("\nSearching...")
    start = time.time()
    for _ in range(10):
        engine.search("function", k=5)
    search_time = (time.time() - start) / 10
    
    print(f"  ✓ Average search: {search_time*1000:.1f}ms")
    print(f"  ✓ No embedding model needed!")
    
    # Memory usage
    stats = engine.store.stats()
    print(f"\nStore statistics:")
    for key, value in stats.items():
        print(f"  {key}: {value}")


if __name__ == '__main__':
    # Run all tutorials
    tutorial_1_basic_search()
    tutorial_2_mixed_content()
    tutorial_3_codebase_indexing()
    tutorial_4_kilo_code_context()
    tutorial_5_performance()
    
    print("\n" + "=" * 60)
    print("All tutorials complete!")
    print("=" * 60)


# ============================================================================
# EASTER EGG: Hidden Tutorial (try: python kilo_code_tutorial.py easter)
# ============================================================================

def tutorial_easter_egg():
    """Easter Egg: The Moby Connection 🐋
    
    Did you know? The Moby thesaurus has 22,748 words!
    Let's search for something special...
    """
    print("\n" + "=" * 60)
    print("🐋 EASTER EGG: The Moby Connection")
    print("=" * 60)
    
    engine = MinimalUnForkEngine()
    
    # Add whale-related content
    texts = [
        "Moby Dick is a great white whale, the largest cetacean in the ocean.",
        "Whales are magnificent marine mammals that sing and communicate.",
        "The whale thesaurus contains synonyms for thousands of words.",
        "Herman Melville wrote about a legendary whale hunter and his obsession.",
        "Cetaceans include whales, dolphins, and porpoises.",
    ]
    
    for text in texts:
        engine.add_documents([text])
    
    # Search for whale-related terms
    query = "whale cetacean ocean"
    results = engine.search(query, k=3)
    
    print(f"\nQuery: '{query}'")
    print(f"\n🐋 Found {len(results)} whale facts:\n")
    for i, result in enumerate(results, 1):
        print(f"  {i}. {result['text']}")
        print(f"     (Relevance: {result['score']:.1f}/10)")
        print()
    
    print("💡 Pro tip: This semantic search is powered by the Moby thesaurus")
    print("   (22,748 words of synonyms, no neural network needed!)")
    print("\n🎉 You found the Easter egg! Well done!\n")


if __name__ == '__main__' and len(sys.argv) > 1 and sys.argv[1] == 'easter':
    tutorial_easter_egg()
