"""
MINIMAL UNFORK QDRANT — Self-Contained Core

Extracted from the full TheWord engine for lean kilo code tutorials.
Provides position hashing, semantic search, and code awareness without
external dependencies beyond what's in unforkrag.

This is a lightweight stub that provides:
- Basic position hash indexing
- Semantic similarity via token matching
- Code detection
- Vector store compatible API
"""

import re
import time
from typing import List, Dict, Optional, Tuple, Set
from collections import defaultdict
import random
import os

# Try to import the advanced tokenizer from unforkrag
try:
    from code_tokenizer import (
        tokenize_code, tokenize_text, tokenize_universal as adv_tokenize_universal,
        is_prose as adv_is_prose, detect_language, tokenize_code_enhanced,
        compute_code_similarity
    )
    HAS_ADVANCED_TOKENIZER = True
except ImportError:
    HAS_ADVANCED_TOKENIZER = False

# ============================================================================
# MINIMAL POSITION HASH SYSTEM (from gda_hash concept)
# ============================================================================

class PositionHash:
    """Fast token-to-position mapping using sparse hash dictionary."""
    
    def __init__(self, max_slots: int = 16777215):
        self.max_slots = max_slots
        self.slots = defaultdict(list)  # Sparse: only allocate slots as needed
        self.token_count = 0
    
    def _djb2_hash(self, token: str) -> int:
        """DJB2 hash truncated to 24 bits."""
        h = 5381
        for c in token:
            h = ((h << 5) + h) + ord(c)
        return (h & 0xFFFFFF) % self.max_slots
    
    def add(self, token: str, position: int):
        """Add a token at a position."""
        slot = self._djb2_hash(token)
        self.slots[slot].append((token, position))
        self.token_count += 1
    
    def get_positions(self, token: str) -> List[int]:
        """Get all positions for a token."""
        slot = self._djb2_hash(token)
        return [pos for tok, pos in self.slots.get(slot, []) if tok == token]
    
    def get_nearby_tokens(self, token: str, radius: int = 3) -> Set[str]:
        """Get tokens in nearby hash slots (fuzzy matching)."""
        nearby = set()
        slot = self._djb2_hash(token)
        for offset in range(-radius, radius + 1):
            s = (slot + offset) % self.max_slots
            for tok, _ in self.slots.get(s, []):
                nearby.add(tok)
        return nearby


# ============================================================================
# SEMANTIC SIMILARITY (minimal synonym expansion)
# ============================================================================

class MinimalSynonymExpander:
    """Synonym graph using Moby thesaurus + fallback core synonyms."""
    
    # Load Moby thesaurus if available
    _MOBY_CACHE = None
    
    CORE_SYNONYMS = {
        'code': {'code', 'script', 'program', 'source'},
        'function': {'function', 'method', 'routine', 'procedure'},
        'class': {'class', 'object', 'type', 'struct'},
        'data': {'data', 'information', 'content', 'value'},
        'search': {'search', 'find', 'query', 'lookup'},
        'error': {'error', 'bug', 'fault', 'issue'},
        'fast': {'fast', 'quick', 'rapid', 'speedy'},
        'memory': {'memory', 'ram', 'storage', 'heap'},
        'api': {'api', 'endpoint', 'interface', 'service'},
    }
    
    @classmethod
    def _load_moby(cls):
        """Load Moby thesaurus from moby.txt if available."""
        if cls._MOBY_CACHE is not None:
            return cls._MOBY_CACHE
        
        moby_dict = {}
        moby_path = os.path.join(os.path.dirname(__file__), 'moby.txt')
        
        if not os.path.exists(moby_path):
            cls._MOBY_CACHE = moby_dict
            return moby_dict
        
        try:
            print("[*] Loading Moby thesaurus...")
            with open(moby_path, 'r', encoding='utf-8', errors='ignore') as f:
                for i, line in enumerate(f):
                    line = line.strip()
                    if not line or line.startswith('#'):
                        continue
                    
                    # Moby format: word,synonym1,synonym2,...
                    parts = line.split(',')
                    if len(parts) > 1:
                        main_word = parts[0].lower().strip()
                        # Store as set for fast lookup
                        synonyms = frozenset(p.lower().strip() for p in parts[1:] if p.strip())
                        if synonyms:
                            moby_dict[main_word] = synonyms
                    
                    if (i + 1) % 10000 == 0:
                        print(f"  ... loaded {i + 1} entries", end='\r')
            
            print(f"[✓] Moby thesaurus loaded: {len(moby_dict)} words")
        except Exception as e:
            print(f"[WARN] Could not load Moby thesaurus: {e}")
        
        cls._MOBY_CACHE = moby_dict
        return moby_dict
    
    @classmethod
    def expand(cls, word: str) -> Set[str]:
        """Return synonyms for a word (Moby first, then core)."""
        word = word.lower()
        
        # Try Moby first (comprehensive)
        moby = cls._load_moby()
        if word in moby:
            # Moby stores as frozenset, convert back to set and include original word
            syns = set(moby[word])
            return {word} | syns
        
        # Fall back to core synonyms
        for key, syns in cls.CORE_SYNONYMS.items():
            if word in syns:
                return syns
        return {word}


# ============================================================================
# CODE DETECTION & TOKENIZATION
# ============================================================================

def is_likely_code(text: str, threshold: int = 3) -> bool:
    """Heuristically detect if text is source code."""
    if HAS_ADVANCED_TOKENIZER:
        return not adv_is_prose(text)
    
    # Fallback basic detection
    if not text or len(text) < 20:
        return False
    
    code_patterns = [
        r'\bdef\s+\w+\s*\(',
        r'\bfunction\s+\w+\s*\(',
        r'\bclass\s+\w+',
        r'\bimport\s+[\w.]+',
        r'\bconst\s+\w+\s*=',
        r'let\s+\w+\s*=',
        r'var\s+\w+\s*=',
        r'=>',
        r'\bif\s*\([^)]+\)',
        r'\breturn\s+',
        r';\s*$',
        r'[a-z]+[A-Z][a-z]+',
        r'\w+_\w+',
        r'//.*$',
        r'#.*$',
    ]
    
    score = sum(1 for pattern in code_patterns if re.search(pattern, text, re.MULTILINE))
    
    symbols = len(re.findall(r'[{}()\[\];:=<>+\-*/&|!]', text))
    if symbols / max(len(text), 1) > 0.05:
        score += 2
    
    return score >= threshold


def tokenize_universal(text: str) -> List[str]:
    """Universal tokenizer for code and prose (uses advanced tokenizer if available)."""
    if HAS_ADVANCED_TOKENIZER:
        return adv_tokenize_universal(text)
    
    # Fallback basic tokenizer
    # Remove comments
    text = re.sub(r'//.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'#.*$', '', text, flags=re.MULTILINE)
    
    # Split on whitespace and punctuation
    tokens = re.findall(r'\b\w+\b', text.lower())
    return [t for t in tokens if len(t) > 1]


# ============================================================================
# MINIMAL VECTOR STORE (API-compatible)
# ============================================================================

class MinimalVectorStore:
    """Vector store API using hash-based semantic search instead of embeddings."""
    
    def __init__(self):
        self.documents: List[str] = []
        self.metadata: List[Dict] = []
        self.doc_ids: List[str] = []
        self.index = PositionHash()
        self.synonym_expander = MinimalSynonymExpander()
        self._token_cache = {}  # Cache tokens for each document
    
    def add(self, texts: List[str], metadata: Optional[List[Dict]] = None,
            ids: Optional[List[str]] = None):
        """Add documents to the store."""
        if ids is None:
            ids = [f"doc_{i}" for i in range(len(texts))]
        
        if metadata is None:
            metadata = [{} for _ in texts]
        
        for doc_id, text, meta in zip(ids, texts, metadata):
            idx = len(self.documents)
            self.documents.append(text)
            self.metadata.append(meta)
            self.doc_ids.append(doc_id)
            
            # Tokenize and cache
            tokens = tokenize_universal(text)
            self._token_cache[idx] = tokens
            
            # Index tokens with positions
            for pos, token in enumerate(tokens):
                self.index.add(token, pos)
    
    def search(self, query: str, k: int = 5, filter_metadata: Optional[Dict] = None) -> List[Dict]:
        """Search for documents by semantic similarity (optimized)."""
        query_tokens = tokenize_universal(query)
        scores = defaultdict(float)
        
        # Cache synonym expansions to avoid repeated lookups
        synonym_cache = {}
        for token in query_tokens:
            synonym_cache[token] = self.synonym_expander.expand(token)
        
        # Score documents based on token overlap
        for doc_idx in range(len(self.documents)):
            doc_tokens = set(self._token_cache[doc_idx])
            
            for token in query_tokens:
                # Direct match (highest score)
                if token in doc_tokens:
                    scores[doc_idx] += 1.0
                else:
                    # Synonym match (lower score)
                    for syn in synonym_cache[token]:
                        if syn in doc_tokens:
                            scores[doc_idx] += 0.5
                            break  # Only count once per synonym set
        
        # Filter by metadata if provided
        if filter_metadata:
            scores = {
                doc_idx: score
                for doc_idx, score in scores.items()
                if all(
                    self.metadata[doc_idx].get(k) == v
                    for k, v in filter_metadata.items()
                )
            }
        
        # Return top-k
        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:k]
        return [
            {
                'id': self.doc_ids[doc_idx],
                'text': self.documents[doc_idx],
                'metadata': self.metadata[doc_idx],
                'score': score
            }
            for doc_idx, score in ranked
        ]
    
    def get(self, doc_ids: List[str]) -> List[Dict]:
        """Retrieve documents by ID."""
        results = []
        for doc_id in doc_ids:
            try:
                idx = self.doc_ids.index(doc_id)
                results.append({
                    'id': doc_id,
                    'text': self.documents[idx],
                    'metadata': self.metadata[idx]
                })
            except ValueError:
                pass
        return results
    
    def delete(self, doc_ids: List[str]):
        """Delete documents by ID (simplified)."""
        for doc_id in doc_ids:
            try:
                idx = self.doc_ids.index(doc_id)
                self.documents[idx] = None
                self.doc_ids[idx] = None
            except ValueError:
                pass
    
    def stats(self) -> Dict:
        """Return store statistics."""
        return {
            'num_documents': len([d for d in self.documents if d]),
            'num_tokens': self.index.token_count,
            'memory_mb': 0  # placeholder
        }


# ============================================================================
# CODE-SPECIFIC VECTOR STORE
# ============================================================================

class CodeVectorStore(MinimalVectorStore):
    """Vector store optimized for source code indexing."""
    
    def add_code(self, code: str, language: Optional[str] = None,
                 doc_id: Optional[str] = None, metadata: Optional[Dict] = None):
        """Add code with structure awareness."""
        if metadata is None:
            metadata = {'type': 'code', 'language': language or 'unknown'}
        else:
            metadata.setdefault('type', 'code')
            metadata.setdefault('language', language or 'unknown')
        
        if doc_id is None:
            doc_id = f"code_{len(self.documents)}"
        
        self.add([code], metadata=[metadata], ids=[doc_id])
    
    def search_code(self, query: str, k: int = 5) -> List[Dict]:
        """Search only code documents."""
        return self.search(query, k=k, filter_metadata={'type': 'code'})


# ============================================================================
# MINIMAL TRANSITIVE REASONER (stub for multi-hop)
# ============================================================================

class MinimalTransitiveReasoner:
    """Stub for multi-hop reasoning on semantic graphs."""
    
    def __init__(self):
        self.graph = defaultdict(list)
    
    def add_relation(self, source: str, relation: str, target: str):
        """Add a relation triple."""
        self.graph[source].append((relation, target))
    
    def find_chain(self, start: str, target: str, max_depth: int = 3) -> List:
        """Find a path from start to target."""
        from collections import deque
        visited = set()
        queue = deque([(start, [])])
        
        while queue:
            current, path = queue.popleft()
            if current in visited or len(path) >= max_depth:
                continue
            visited.add(current)
            
            if current == target:
                return path
            
            for rel, next_node in self.graph.get(current, []):
                queue.append((next_node, path + [(current, rel, next_node)]))
        
        return []


# ============================================================================
# MAIN ENGINE (minimal TheWordEngine stub)
# ============================================================================

class MinimalUnForkEngine:
    """Minimal stub of TheWordEngine for kilo code tutorials."""
    
    def __init__(self):
        self.store = CodeVectorStore()
        self.reasoner = MinimalTransitiveReasoner()
    
    def add_documents(self, texts: List[str], metadata: Optional[List[Dict]] = None, ids: Optional[List[str]] = None):
        """Add documents to the engine."""
        self.store.add(texts, metadata=metadata, ids=ids)
    
    def add_code(self, code: str, language: Optional[str] = None):
        """Add code to the engine."""
        self.store.add_code(code, language=language)
    
    def search(self, query: str, k: int = 5) -> List[Dict]:
        """Search for documents."""
        return self.store.search(query, k=k)
    
    def search_code(self, query: str, k: int = 5) -> List[Dict]:
        """Search for code documents."""
        return self.store.search_code(query, k=k)


# ============================================================================
# EXPORTS
# ============================================================================

__all__ = [
    'MinimalVectorStore',
    'CodeVectorStore',
    'MinimalUnForkEngine',
    'MinimalTransitiveReasoner',
    'is_likely_code',
    'tokenize_universal',
    'PositionHash',
]
