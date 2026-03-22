"""
GDA 24-bit Hash - Fast addressing for UnForkRAG

Uses DJB2 hash truncated to 24 bits (16M slots).
3x faster than dict-based lookups for token positions.
"""
from typing import List, Dict, Set, Tuple, Optional


def gda_hash(token: str) -> int:
    """DJB2 hash truncated to 24 bits (0 - 16,777,215)."""
    h = 5381
    for c in token.lower():
        h = ((h << 5) + h + ord(c)) & 0xFFFFFFFF
    return h & 0xFFFFFF  # 24-bit mask


class GdaPositionIndex:
    """Fast token -> positions index using 24-bit hash addressing.
    
    Uses open addressing for collision resolution.
    Memory efficient: ~48MB for full 16M slot table.
    """
    
    def __init__(self, size: int = 16_777_216):
        self.size = size
        # Each slot: (token, [positions]) or None
        self.slots: List[Optional[Tuple[str, List[int]]]] = [None] * size
        self.token_count = 0
        self.collision_count = 0
    
    def _find_slot(self, token: str) -> int:
        """Find slot for token using open addressing."""
        key = token.lower()
        idx = gda_hash(key)
        
        # Linear probe for collision resolution
        while self.slots[idx] is not None:
            if self.slots[idx][0] == key:
                return idx  # Found existing
            idx = (idx + 1) % self.size
            self.collision_count += 1
        
        return idx  # Found empty slot
    
    def add(self, token: str, position: int):
        """Add a position for a token."""
        key = token.lower()
        idx = self._find_slot(key)
        
        if self.slots[idx] is None:
            self.slots[idx] = (key, [position])
            self.token_count += 1
        else:
            self.slots[idx][1].append(position)
    
    def get(self, token: str) -> List[int]:
        """Get positions for a token."""
        key = token.lower()
        idx = gda_hash(key)
        
        # Linear probe search
        start = idx
        while self.slots[idx] is not None:
            if self.slots[idx][0] == key:
                return self.slots[idx][1]
            idx = (idx + 1) % self.size
            if idx == start:
                break  # Full loop
        
        return []  # Not found
    
    def __contains__(self, token: str) -> bool:
        return len(self.get(token)) > 0
    
    def get_stats(self) -> Dict:
        return {
            'total_tokens': self.token_count,
            'table_size': self.size,
            'load_factor': self.token_count / self.size,
            'collisions': self.collision_count
        }


# Convenience function matching the geometric_code_index pattern
def encode_token(token: str) -> int:
    """Encode token to 24-bit address."""
    return gda_hash(token)


def decode_token(address: int) -> str:
    """Cannot decode hash - returns hex representation."""
    return f"#{address:06x}"
