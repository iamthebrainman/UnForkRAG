# UnForkRAG - Comprehensive Documentation

## Table of Contents

1. [Project Overview](#project-overview)
2. [Architecture](#architecture)
3. [Core Components](#core-components)
4. [API Reference](#api-reference)
5. [Training Data](#training-data)
6. [Advanced Features](#advanced-features)
7. [Testing & Validation](#testing--validation)
8. [Deployment Guide](#deployment-guide)
9. [Philosophy & Design](#philosophy--design)

---

## Project Overview

**UnForkRAG** is a small, opinionated Retrieval-Augmented Generation (RAG) toolkit designed to handle both code and prose content using a unified interface. It provides fast content indexing using a 24-bit GDA hash scheme and offers multiple API compatibility layers.

### Key Features

- **Universal Content Handling**: Processes both source code and natural language text
- **GDA 24-bit Hash**: Fast O(1) token lookups using DJB2 hash truncated to 24 bits
- **Multiple API Compatibility**: REST, ChromaDB, Qdrant, and Ollama-compatible endpoints
- **Semantic Search**: Synset expansion for improved search relevance
- **Admin Interface**: Built-in monitoring and authentication system
- **Zero External Dependencies**: Pure Python implementation (Flask optional for server)

### Version

Current version: **0.2.0**

---

## Architecture

### System Architecture Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                    UnForkRAG Server                        │
├─────────────────────────────────────────────────────────────┤
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐          │
│  │  /api/*     │  │ /chroma/*   │  │ /qdrant/*   │          │
│  │  REST API   │  │ ChromaDB    │  │ Qdrant API  │          │
│  └─────────────┘  └─────────────┘  └─────────────┘          │
│  ┌─────────────┐  ┌─────────────┐                            │
│  │ /ollama/*   │  │ /admin      │                            │
│  │ Ollama API  │  │ Monitoring  │                            │
│  └─────────────┘  └─────────────┘                            │
├─────────────────────────────────────────────────────────────┤
│                    Core Engine                               │
├─────────────────────────────────────────────────────────────┤
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐          │
│  │   Client    │  │ Collection  │  │ GDA Hash    │          │
│  │  (chroma_   │  │  (document │  │  (24-bit    │          │
│  │  compat.py) │  │   storage) │  │  indexing)  │          │
│  └─────────────┘  └─────────────┘  └─────────────┘          │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐          │
│  │   Code      │  │   Synsets   │  │  Inferred   │          │
│  │ Tokenizer   │  │ (synonym    │  │  Relations  │          │
│  │             │  │  expansion) │  │             │          │
│  └─────────────┘  └─────────────┘  └─────────────┘          │
└─────────────────────────────────────────────────────────────┘
```

### Data Flow

1. **Document Ingestion**: Documents are tokenized using the universal tokenizer
2. **Indexing**: Tokens are hashed using GDA 24-bit hash and stored with positions
3. **Query Processing**: Query tokens are expanded using synsets and matched against index
4. **Scoring**: Documents are scored based on token overlap and position proximity
5. **Results**: Ranked results returned with metadata and relevance scores

---

## Core Components

### 1. GDA Hash (`gda_hash.py`)

The GDA (Geometric Deterministic Addressing) hash system provides fast token indexing.

#### Key Features

- **24-bit Address Space**: 16,777,216 possible slots (0x000000 to 0xFFFFFF)
- **DJB2 Algorithm**: Proven hash function with good distribution
- **Open Addressing**: Linear probing for collision resolution
- **Memory Efficient**: ~48MB for full table with positions

#### API

```python
from gda_hash import gda_hash, GdaPositionIndex

# Hash a token
hash_val = gda_hash("hello")  # Returns: 9580697 (0x923099)

# Create position index
index = GdaPositionIndex(size=16_777_216)
index.add("token", position=0)
positions = index.get("token")  # Returns: [0]

# Get statistics
stats = index.get_stats()
# {
#     'total_tokens': 100,
#     'table_size': 16777216,
#     'load_factor': 0.000006,
#     'collisions': 5
# }
```

### 2. Code Tokenizer (`code_tokenizer.py`)

Universal tokenizer that handles both code and prose.

#### Features

- **Language Detection**: Auto-detects Python, JavaScript, TypeScript, Java, Go, Rust, C
- **CamelCase/Snake_Case Splitting**: Breaks identifiers into component words
- **String/Comment Extraction**: Preserves content from literals
- **Operator Preservation**: Maps operators to semantic names
- **Stopword Filtering**: Optional removal of common English words

#### API

```python
from code_tokenizer import (
    tokenize_code, tokenize_text, tokenize_universal,
    is_prose, detect_language, tokenize_code_enhanced
)

# Tokenize code
code = "def getUserName(user_id): return user.name"
tokens = tokenize_code(code)
# ['def', 'get', 'user', 'name', 'user', 'id', 'return', 'user', 'name']

# Tokenize prose
text = "The quick brown fox jumps."
tokens = tokenize_text(text)
# ['the', 'quick', 'brown', 'fox', 'jumps']

# Auto-detect and tokenize
content = "def hello(): pass"
tokens = tokenize_universal(content)  # Uses code tokenizer

# Check content type
is_prose_content = is_prose(content)  # False for code

# Detect language
lang = detect_language(code)  # 'python'

# Enhanced tokenization with structure
result = tokenize_code_enhanced(code)
# {
#     'tokens': [...],
#     'identifiers': ['getUserName', 'user_id', 'user', 'name'],
#     'keywords': ['def', 'return'],
#     'strings': [],
#     'comments': [],
#     'structure': {
#         'functions': ['getUserName'],
#         'classes': [],
#         'imports': []
#     },
#     'language': 'python'
# }
```

### 3. Chroma Compatibility (`chroma_compat.py`)

Drop-in replacement for ChromaDB client and collection interfaces.

#### API

```python
from chroma_compat import UnForkClient, UnForkCollection

# Create client
client = UnForkClient()

# Create collection
collection = client.create_collection("my_collection")

# Add documents
collection.add(
    ids=["doc1", "doc2"],
    documents=["content 1", "content 2"],
    metadatas=[{"type": "code"}, {"type": "prose"}]
)

# Query
results = collection.query(
    query_texts=["search query"],
    n_results=10
)
# Returns: {
#     'ids': [['doc1', 'doc2']],
#     'documents': [['content 1', 'content 2']],
#     'metadatas': [[{'type': 'code'}, {'type': 'prose'}]],
#     'distances': [[0.9, 0.5]]
# }

# Other operations
count = collection.count()
peek = collection.peek(limit=5)
collection.delete(ids=["doc1"])
```

### 4. Synsets (`synsets.py`)

Synonym expansion for semantic search.

#### API

```python
from synsets import Synsets, SynsetMap

# Synsets with group IDs
synsets = Synsets()
synsets.add_group(['fast', 'quick', 'rapid', 'speedy'])
synsets.add_group(['big', 'large', 'huge', 'enormous'])

# Expand a word
expanded = synsets.expand('fast')  # {'fast', 'quick', 'rapid', 'speedy'}

# Expand multiple words
words = ['fast', 'big']
expanded = synsets.expand_words(words)  # Union of all synonyms

# Load from file (Moby format: comma-separated synonyms)
count = synsets.load_from_file('synonyms.txt')

# SynsetMap - simpler alternative
synmap = SynsetMap()
synmap.add_group(['code', 'script', 'program'])
expanded = synmap.expand_word('code')  # {'code', 'script', 'program'}
```

### 5. Inferred Relations (`inferred_relations.py`)

Position-based relation inference for semantic connections.

#### API

```python
from inferred_relations import InferredRelations

# Create with GDA index
relations = InferredRelations(
    token_positions={},
    corpus_tokens=[],
    use_gda=True
)

# Add tokens
relations.add_token('hello', 0)
relations.add_token('world', 1)
relations.add_token('hello', 5)

# Get positions
positions = relations.get_positions('hello')  # [0, 5]

# Infer relations from positions
query_tokens = ['hello']
relations_list = relations.infer_relations_from_positions(
    query_tokens,
    window_size=5
)
# Returns: [
#     ('hello', 'NEXT_TO', 'world'),
#     ('hello', 'NEAR', 'next_token'),
#     ...
# ]

# Query by subject/object
subject_rels = relations.by_subject('hello')
object_rels = relations.by_object('world')
```

### 6. Paraphrase (`paraphrase.py`)

Generate sentence variants from inferred relations.

#### API

```python
from paraphrase import generate_variants
from synsets import Synsets

# Generate variants from facts
facts = [
    ('user', 'NEXT_TO', 'profile', 0, {}),
    ('profile', 'RELATED', 'database', 1, {})
]

synsets = Synsets()
synsets.add_group(['user', 'account', 'person'])

variants = generate_variants(
    facts,
    synsets=synsets,
    n_variants=3,
    include_inverse=True
)
# Returns: [
#     "User is next to profile. Profile is related to database.",
#     "Account is adjacent to profile. Database connects to profile.",
#     ...
# ]
```

---

## API Reference

### REST API (`/api/*`)

#### Health Check
```
GET /health
Response: {
    "status": "ok",
    "service": "UnForkRAG",
    "version": "0.2.0",
    "apis": ["chroma", "qdrant", "ollama", "rest"]
}
```

#### Collections
```
GET /api/collections
Response: {"collections": ["default", "my_collection"]}

POST /api/collections
Body: {"name": "new_collection"}
Response: {"name": "new_collection", "count": 0}

DELETE /api/collections/{name}
Response: {"deleted": "name"}
```

#### Documents
```
POST /api/add
Body: {
    "collection": "default",
    "documents": ["doc content"],
    "ids": ["doc1"],
    "metadatas": [{"type": "code"}]
}
Response: {"added": 1}

POST /api/search
Body: {
    "collection": "default",
    "query": "search terms",
    "n_results": 10
}
Response: {
    "query": "search terms",
    "results": [
        {
            "id": "doc1",
            "score": 0.95,
            "document": "content",
            "metadata": {"type": "code"}
        }
    ]
}
```

#### Ollama-Compatible Endpoints
```
GET /api/version
Response: {"version": "0.2.0"}

GET /api/ps
Response: {
    "models": [
        {"name": "default", "model": "default", "size": 4096}
    ]
}

POST /api/generate
Body: {
    "prompt": "What is GDA hashing?",
    "model": "default"
}
Response: {
    "model": "default",
    "prompt": "What is GDA hashing?",
    "response": "...",
    "done": True,
    "prompt_eval_count": 5,
    "eval_count": 10
}

POST /api/chat
Body: {
    "messages": [
        {"role": "user", "content": "Hello"}
    ],
    "model": "default"
}
Response: {
    "model": "default",
    "message": {
        "role": "assistant",
        "content": "Based on the context: ..."
    },
    "done": True
}

POST /api/embeddings
Body: {
    "prompt": "text to embed",
    "model": "unfork-embed"
}
Response: {
    "embedding": [0.1, -0.2, ...],  # 768 dimensions
    "model": "unfork-embed"
}
```

#### Observability
```
GET /api/observe?limit=20
Response: {
    "observations": [
        {
            "id": "uuid",
            "timestamp": "2026-02-12T16:30:00Z",
            "path": "/api/search",
            "method": "POST",
            "request": {...},
            "response": {...},
            "duration_ms": 45
        }
    ]
}

GET /api/observe/{obs_id}
Response: Single observation object

GET /api/observe/stream
# Server-Sent Events stream of new observations
```

### ChromaDB API (`/chroma/*`)

Compatible with ChromaDB REST API v1.

```
GET /chroma/api/v1/collections
POST /chroma/api/v1/collections
GET /chroma/api/v1/collections/{name}
DELETE /chroma/api/v1/collections/{name}
POST /chroma/api/v1/collections/{name}/add
POST /chroma/api/v1/collections/{name}/query
POST /chroma/api/v1/collections/{name}/get
GET /chroma/api/v1/collections/{name}/count
```

### Qdrant API (`/qdrant/*`)

Compatible with Qdrant REST API.

```
GET /qdrant/
GET /qdrant/collections
PUT /qdrant/collections/{name}
DELETE /qdrant/collections/{name}
GET /qdrant/collections/{name}
PUT /qdrant/collections/{name}/points
POST /qdrant/collections/{name}/points/search
POST /qdrant/collections/{name}/points/query
POST /qdrant/collections/{name}/points/delete
PUT /qdrant/collections/{name}/index
```

### Admin Interface (`/admin`)

```
GET /admin          # Admin dashboard (requires auth)
GET /admin/login    # Login page
POST /admin/login   # Login endpoint
GET /admin/logout   # Logout
GET /admin/change-password
POST /admin/change-password
```

Default credentials:
- Username: `admin`
- Password: `admin123`

**⚠️ IMPORTANT**: Change default password immediately after first login!

---

## Training Data

The `training/` directory contains text files used for testing and demonstration:

| File | Description | Content Type |
|------|-------------|--------------|
| `alive.txt` | Number 5 robot dialogue | Dialogue/Q&A |
| `howwethink.txt` | "How We Think" by John Dewey | Philosophy/Education |
| `inthebeginning.txt` | Philosophical lessons | Spiritual/Philosophical |
| `input.txt` | Number 5 extended dialogue | Dialogue/Q&A |
| `mega.txt` | Vessel philosophical Q&A | Philosophical Q&A |
| `selfdevelop.txt` | "Self-Development" by L.W. Rogers | Self-help/Philosophy |
| `semester1.txt` | Vessel philosophical Q&A | Philosophical Q&A |
| `story.txt` | "The Dog and the Bear" | Children's story |
| `empty.txt` | Empty test file | Test data |

### Demo Scripts

- `demo_index_directory.py`: Index and search code files in a directory
- `gda_code_index.py`: GDA hash-based code indexing demonstration
- `geometric_code_index.py`: Geometric coordinate-based indexing

---

## Advanced Features

### 1. Admin Authentication System

Located in `admin_auth.py` and `admin_config.py`.

Features:
- Session-based authentication with secure cookies
- PBKDF2 password hashing with salt
- Rate limiting (5 attempts, 15-minute lockout)
- Session timeout (1 hour default, 24 hours with "Remember Me")
- Admin access logging to `admin_access.log`

Configuration file: `admin_config.json`

Environment variables:
- `UNFORK_ENABLE_ADMIN`: Enable/disable admin (default: 1)
- `UNFORK_OBSERVE_MAX`: Max observations in memory (default: 200)

### 2. Carousel Bridge (`carousel_bridge.py`)

Optional integration with carousel-hash DLL for semantic relation lookups.

```python
from carousel_bridge import carousel

# Search for word relations
results = carousel.search_word("code", limit=10)

# Get semantic relations
relations = carousel.get_relations("function")
```

### 3. Qdrant Minimal (`Qdrant/`)

Self-contained Qdrant-compatible implementation without full dependencies.

Files:
- `qdrant_minimal.py`: Core engine (~400 lines)
- `qdrant_server.py`: Flask server (port 6333)
- `kilo_code_tutorial.py`: 5 progressive tutorials
- `moby.txt`: Moby thesaurus for synonym expansion

Usage:
```bash
python Qdrant/qdrant_server.py --port 6333
```

---

## Testing & Validation

### Test Script (`test_functionality.py`)

Comprehensive test suite covering:

1. **GDA Hash**: Hash computation and position indexing
2. **Code Tokenizer**: Tokenization, language detection, prose detection
3. **Synsets**: Synonym expansion
4. **Chroma Compatibility**: Client, collection, add, query operations
5. **Inferred Relations**: Position-based relation inference

Run tests:
```bash
python test_functionality.py
```

### Additional Test Scripts

- `test_admin_monitoring.py`: Test admin interface and monitoring
- `test_qdrant_api.py`: Comprehensive Qdrant API tests
- `quick_qdrant_test.py`: Quick functionality verification

---

## Deployment Guide

### Requirements

- Python 3.8+
- Flask (for server mode)
- requests (for test scripts)

### Installation

```bash
# Clone repository
git clone <repository-url>
cd unforkrag

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Linux/Mac
# or
.venv\Scripts\activate  # Windows

# Install dependencies (if requirements.txt exists)
pip install -r requirements.txt
# Or just Flask for server
pip install flask requests
```

### Running the Server

```bash
# Using launcher script
python run_server.py --host 127.0.0.1 --port 8000 --debug

# Or directly
python unfork_server.py --port 8000

# Or as module
python -m unforkrag.unfork_server --port 8000
```

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `UNFORK_ENABLE_ADMIN` | `1` | Enable admin interface |
| `UNFORK_OBSERVE_MAX` | `200` | Max observations to keep |

### Docker Deployment (Optional)

```dockerfile
FROM python:3.11-slim

WORKDIR /app
COPY . .

RUN pip install flask requests

EXPOSE 8000

CMD ["python", "run_server.py", "--host", "0.0.0.0", "--port", "8000"]
```

---

## Philosophy & Design

### Core Philosophy

UnForkRAG is designed around several key principles:

1. **Simplicity Over Complexity**: Pure Python, minimal dependencies
2. **Universal Handling**: One system for code and prose
3. **Deterministic Addressing**: Geometric hashing instead of learned embeddings
4. **Compatibility**: Drop-in replacement for popular vector DBs
5. **Observability**: Built-in monitoring and logging

### Design Decisions

#### Why GDA 24-bit Hash?

- **Speed**: O(1) lookups vs O(n) for dictionary scans
- **Memory**: Fixed-size table vs growing dictionaries
- **Deterministic**: Same input always produces same address
- **Collision Handling**: Open addressing with linear probing

#### Why No Embeddings?

- **No GPU Required**: Runs on CPU-only systems
- **No Training**: No model weights to load or update
- **Interpretable**: Token matches are explainable
- **Fast**: Hash computation vs matrix multiplication

#### Why Multiple APIs?

- **Ecosystem Compatibility**: Works with existing tools
- **Migration Path**: Drop-in replacement for Chroma/Qdrant
- **Flexibility**: Use the interface that fits your workflow

### The "Vessel" Concept

The training data references a "Vessel" - a philosophical AI construct that:
- Learns from clean, curated input (not toxic internet data)
- Uses graph traversal instead of massive matrix operations
- Is small (1.4MB) but efficient
- Values understanding over memorization

This reflects the project's goal: intelligent search without bloat.

---

## File Reference

### Core Files

| File | Purpose | Lines |
|------|---------|-------|
| `__init__.py` | Package exports | 24 |
| `gda_hash.py` | 24-bit GDA hash | 93 |
| `code_tokenizer.py` | Universal tokenizer | 400+ |
| `chroma_compat.py` | ChromaDB compatibility | 169 |
| `synsets.py` | Synonym expansion | 93 |
| `inferred_relations.py` | Position-based relations | 97 |
| `paraphrase.py` | Sentence variant generation | 59 |
| `unfork_server.py` | Flask server (all APIs) | 1200+ |
| `run_server.py` | Launcher script | 43 |
| `demo.py` | Interactive demo | 269 |

### Admin Files

| File | Purpose |
|------|---------|
| `admin_auth.py` | Authentication middleware |
| `admin_config.py` | User management & config |
| `admin_config.json` | Configuration storage |
| `admin_access.log` | Access log |
| `ADMIN_README.md` | Admin documentation |

### Qdrant Integration

| File | Purpose |
|------|---------|
| `Qdrant/qdrant_minimal.py` | Minimal Qdrant engine |
| `Qdrant/qdrant_server.py` | Qdrant-compatible server |
| `Qdrant/kilo_code_tutorial.py` | Tutorials |
| `Qdrant/moby.txt` | Thesaurus data |
| `Qdrant/MINIMAL_README.md` | Documentation |

### Training & Testing

| File | Purpose |
|------|---------|
| `training/*.txt` | Training data files |
| `training/demo_index_directory.py` | Directory indexing demo |
| `training/gda_code_index.py` | GDA indexing demo |
| `training/geometric_code_index.py` | Geometric indexing demo |
| `test_functionality.py` | Test suite |
| `test_admin_monitoring.py` | Admin tests |
| `test_qdrant_api.py` | Qdrant API tests |
| `quick_qdrant_test.py` | Quick tests |

---

## License

[License information would go here]

## Contributing

[Contribution guidelines would go here]

## Support

[Support information would go here]

---

*Generated for UnForkRAG v0.2.0*
