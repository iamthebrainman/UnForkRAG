"""
Code Tokenizer - Specialized tokenization for source code
Handles: camelCase, snake_case, symbols, operators, strings, comments, indentation
"""
import re
from typing import List, Dict, Set, Tuple, Optional


# Language-specific keywords for boosted matching
LANGUAGE_KEYWORDS = {
    'python': {'def', 'class', 'import', 'from', 'return', 'if', 'else', 'elif', 
               'for', 'while', 'try', 'except', 'with', 'as', 'yield', 'async', 
               'await', 'lambda', 'self', 'None', 'True', 'False'},
    'javascript': {'function', 'const', 'let', 'var', 'return', 'if', 'else',
                   'for', 'while', 'class', 'import', 'export', 'default',
                   'async', 'await', 'this', 'null', 'undefined', 'true', 'false'},
    'typescript': {'function', 'const', 'let', 'var', 'return', 'if', 'else',
                   'for', 'while', 'class', 'import', 'export', 'default',
                   'interface', 'type', 'enum', 'async', 'await', 'this',
                   'null', 'undefined', 'true', 'false'},
    'java': {'class', 'public', 'private', 'protected', 'static', 'void',
             'return', 'if', 'else', 'for', 'while', 'try', 'catch', 'finally',
             'new', 'this', 'super', 'import', 'package', 'interface', 'extends'},
    'go': {'func', 'package', 'import', 'return', 'if', 'else', 'for', 'range',
           'switch', 'case', 'default', 'type', 'struct', 'interface', 'var',
           'const', 'defer', 'go', 'chan', 'select', 'nil', 'true', 'false'},
    'rust': {'fn', 'let', 'mut', 'pub', 'struct', 'enum', 'impl', 'trait',
             'use', 'mod', 'return', 'if', 'else', 'for', 'while', 'loop',
             'match', 'self', 'Self', 'None', 'Some', 'Ok', 'Err'},
}

# Operators that should be preserved as tokens
OPERATORS = {
    '==', '!=', '<=', '>=', '<', '>',
    '=', '+=', '-=', '*=', '/=', '//=', '%=', '**=', '&=', '|=', '^=', '>>=', '<<=',
    '+', '-', '*', '/', '//', '%', '**',
    '&&', '||', '!', 'and', 'or', 'not',
    '&', '|', '^', '~', '<<', '>>',
    '.', '->', '::', '?.', '?.',
    '=>', '->', ':',
}

BRACKETS = {'(', ')', '[', ']', '{', '}', '<', '>'}
SYMBOLS = {';', ',', ':', '@', '#', '$', '`', '"', "'", '\\'}


def split_camel_case(token: str) -> List[str]:
    """Split camelCase and PascalCase into components."""
    token = re.sub(r'([A-Z]+)([A-Z][a-z])', r'\1_\2', token)
    token = re.sub(r'([a-z\d])([A-Z])', r'\1_\2', token)
    return [part for part in token.split('_') if part]


def split_snake_case(token: str) -> List[str]:
    """Split snake_case into components."""
    return [part for part in token.split('_') if part]


def detect_language(code: str) -> str:
    """Heuristically detect programming language from code content."""
    if re.search(r'\bdef\s+\w+\s*\(', code):
        return 'python'
    if 'import ' in code and (':' in code or 'from ' in code):
        return 'python'
    if re.search(r'\bclass\s+\w+.*:', code):
        return 'python'
    if re.search(r':\s*(string|number|boolean|void)\b', code) or 'interface ' in code:
        return 'typescript'
    if 'function ' in code or 'const ' in code or '=>' in code or 'let ' in code:
        return 'javascript'
    if re.search(r'\b(public|private|protected)\s+(class|static|void)', code):
        return 'java'
    if 'func ' in code and ('package ' in code or 'fmt.' in code):
        return 'go'
    if 'fn ' in code and ('let mut' in code or 'impl ' in code or '&self' in code):
        return 'rust'
    if re.search(r'#include\s*<', code) or 'int main(' in code:
        return 'c'
    return 'unknown'


def extract_strings(code: str) -> Tuple[str, List[str]]:
    """Extract string literals from code, replacing with placeholders."""
    strings = []
    
    def replace_triple(match):
        strings.append(match.group(1))
        return f' __STRING_{len(strings)-1}__ '
    
    code = re.sub(r'"""(.*?)"""', replace_triple, code, flags=re.DOTALL)
    code = re.sub(r"'''(.*?)'''", replace_triple, code, flags=re.DOTALL)
    
    def replace_string(match):
        # Only use group(1) - the regex only has one capturing group
        strings.append(match.group(1))
        return f' __STRING_{len(strings)-1}__ '
    
    # Match strings with separate regex calls (each has only one group)
    code = re.sub(r'"((?:[^"\\]|\\.)*)"', replace_string, code)
    code = re.sub(r"'((?:[^'\\]|\\.)*)'", replace_string, code)
    code = re.sub(r'`((?:[^`\\]|\\.)*)`', replace_string, code)
    
    return code, strings


def extract_comments(code: str) -> Tuple[str, List[str]]:
    """Extract comments from code, replacing with placeholders."""
    comments = []
    
    def replace_block(match):
        comments.append(match.group(1))
        return f' __COMMENT_{len(comments)-1}__ '
    
    code = re.sub(r'/\*(.*?)\*/', replace_block, code, flags=re.DOTALL)
    
    def replace_line(match):
        comments.append(match.group(1))
        return f' __COMMENT_{len(comments)-1}__ '
    
    code = re.sub(r'//(.*)$', replace_line, code, flags=re.MULTILINE)
    code = re.sub(r'#(.*)$', replace_line, code, flags=re.MULTILINE)
    
    return code, comments


def tokenize_code(code: str, preserve_structure: bool = True) -> List[str]:
    """Tokenize source code into searchable tokens."""
    tokens = []
    
    code_clean, strings = extract_strings(code)
    code_clean, comments = extract_comments(code_clean)
    
    for s in strings:
        string_tokens = re.findall(r'[a-zA-Z_][a-zA-Z0-9_]*', s)
        tokens.extend([t.lower() for t in string_tokens if len(t) > 1])
    
    for c in comments:
        comment_tokens = re.findall(r'[a-zA-Z_][a-zA-Z0-9_]*', c)
        tokens.extend([t.lower() for t in comment_tokens if len(t) > 1])
    
    identifiers = re.findall(r'[a-zA-Z_][a-zA-Z0-9_]*', code_clean)
    
    for ident in identifiers:
        tokens.append(ident.lower())
        if re.search(r'[a-z][A-Z]', ident):
            parts = split_camel_case(ident)
            tokens.extend([p.lower() for p in parts if len(p) > 1])
        if '_' in ident:
            parts = split_snake_case(ident)
            tokens.extend([p.lower() for p in parts if len(p) > 1])
    
    numbers = re.findall(r'\b\d+(?:\.\d+)?\b', code_clean)
    tokens.extend(numbers)
    
    if preserve_structure:
        for op in OPERATORS:
            if op in code_clean:
                op_name = {
                    '==': 'equals', '!=': 'not_equals', '<=': 'less_equal',
                    '>=': 'greater_equal', '&&': 'and', '||': 'or',
                    '=>': 'arrow', '->': 'arrow', '::': 'scope',
                }.get(op)
                if op_name:
                    tokens.append(op_name)
    
    return tokens


def tokenize_code_enhanced(code: str, language: Optional[str] = None) -> Dict:
    """Enhanced tokenization returning structured token info."""
    if language is None:
        language = detect_language(code)
    
    result = {
        'tokens': [],
        'identifiers': [],
        'keywords': [],
        'strings': [],
        'comments': [],
        'structure': {'functions': [], 'classes': [], 'imports': []},
        'language': language
    }
    
    code_clean, strings = extract_strings(code)
    code_clean, comments = extract_comments(code_clean)
    
    result['strings'] = strings
    result['comments'] = comments
    
    lang_keywords = LANGUAGE_KEYWORDS.get(language, set())
    identifiers = re.findall(r'[a-zA-Z_][a-zA-Z0-9_]*', code_clean)
    
    for ident in identifiers:
        ident_lower = ident.lower()
        
        if ident in lang_keywords or ident_lower in lang_keywords:
            result['keywords'].append(ident)
        else:
            result['identifiers'].append(ident)
        
        result['tokens'].append(ident_lower)
        
        if re.search(r'[a-z][A-Z]', ident):
            parts = split_camel_case(ident)
            result['tokens'].extend([p.lower() for p in parts if len(p) > 1])
        
        if '_' in ident:
            parts = split_snake_case(ident)
            result['tokens'].extend([p.lower() for p in parts if len(p) > 1])
    
    # Extract structural elements based on language
    if language == 'python':
        result['structure']['functions'] = re.findall(r'def\s+(\w+)\s*\(', code)
        result['structure']['classes'] = re.findall(r'class\s+(\w+)', code)
        result['structure']['imports'] = re.findall(r'(?:from|import)\s+([\w.]+)', code)
    elif language in ('javascript', 'typescript'):
        result['structure']['functions'] = (
            re.findall(r'function\s+(\w+)\s*\(', code) +
            re.findall(r'(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\(', code) +
            re.findall(r'(\w+)\s*:\s*\([^)]*\)\s*=>', code)
        )
        result['structure']['classes'] = re.findall(r'class\s+(\w+)', code)
        result['structure']['imports'] = re.findall(r"(?:import|from)\s+['\"]([^'\"]+)['\"]", code)
    elif language == 'java':
        result['structure']['functions'] = re.findall(r'(?:public|private|protected)?\s*(?:static\s+)?(?:\w+)\s+(\w+)\s*\(', code)
        result['structure']['classes'] = re.findall(r'class\s+(\w+)', code)
        result['structure']['imports'] = re.findall(r'import\s+([\w.]+)', code)
    elif language == 'go':
        result['structure']['functions'] = re.findall(r'func\s+(?:\([^)]+\)\s+)?(\w+)\s*\(', code)
        result['structure']['imports'] = re.findall(r'"([\w./]+)"', code)
    elif language == 'rust':
        result['structure']['functions'] = re.findall(r'fn\s+(\w+)\s*[<(]', code)
        result['structure']['classes'] = re.findall(r'struct\s+(\w+)', code) + re.findall(r'enum\s+(\w+)', code)
        result['structure']['imports'] = re.findall(r'use\s+([\w:]+)', code)
    
    for func in result['structure']['functions']:
        result['tokens'].append(func.lower())
        if '_' in func:
            result['tokens'].extend([p.lower() for p in split_snake_case(func) if len(p) > 1])
        elif re.search(r'[a-z][A-Z]', func):
            result['tokens'].extend([p.lower() for p in split_camel_case(func) if len(p) > 1])
    
    for cls in result['structure']['classes']:
        result['tokens'].append(cls.lower())
    
    return result


# Common English stopwords to optionally filter
STOPWORDS = {
    'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
    'of', 'with', 'by', 'from', 'as', 'is', 'was', 'are', 'were', 'been',
    'be', 'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could',
    'should', 'may', 'might', 'must', 'shall', 'can', 'this', 'that', 'these',
    'those', 'it', 'its', 'they', 'them', 'their', 'he', 'she', 'him', 'her',
    'his', 'hers', 'we', 'us', 'our', 'you', 'your', 'i', 'me', 'my', 'mine',
    'what', 'which', 'who', 'whom', 'how', 'when', 'where', 'why', 'if', 'then',
    'so', 'than', 'too', 'very', 'just', 'also', 'only', 'now', 'here', 'there',
    'all', 'any', 'both', 'each', 'few', 'more', 'most', 'other', 'some', 'such',
    'no', 'nor', 'not', 'own', 'same', 'about', 'into', 'through', 'during',
    'before', 'after', 'above', 'below', 'between', 'under', 'again', 'further',
    'once', 'because', 'while', 'although', 'though', 'unless', 'until', 'however'
}


def is_prose(content: str) -> bool:
    """Detect if content is plain prose vs code."""
    lines = content.strip().split('\n')[:50]  # Sample first 50 lines
    
    code_indicators = 0
    prose_indicators = 0
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
        # Code indicators
        if re.match(r'^(def |class |function |import |from |const |let |var |fn |func |pub |#include)', line):
            code_indicators += 2
        if re.search(r'[{};]\s*$', line):
            code_indicators += 1
        if re.search(r'^\s*(if|for|while|return|try|except|catch)\s*[\(:]', line):
            code_indicators += 1
        if re.search(r'[=!<>]=|->|=>|\|\||&&', line):
            code_indicators += 1
        # Prose indicators
        if re.match(r'^[A-Z][a-z]', line) and line.endswith(('.', '?', '!', ':')):
            prose_indicators += 2
        if len(line.split()) > 8 and not re.search(r'[{};()=]', line):
            prose_indicators += 1
        if re.search(r'\b(the|and|of|to|in|is|that|for|with|as)\b', line.lower()):
            prose_indicators += 0.5
    
    return prose_indicators > code_indicators


def tokenize_text(text: str, remove_stopwords: bool = False, min_length: int = 2) -> List[str]:
    """
    Tokenize plain English text for RAG.
    
    Args:
        text: Plain text content
        remove_stopwords: Whether to filter common stopwords
        min_length: Minimum token length to include
    
    Returns:
        List of lowercase tokens
    """
    tokens = []
    
    # Extract all word-like tokens
    words = re.findall(r"[a-zA-Z][a-zA-Z']*[a-zA-Z]|[a-zA-Z]", text)
    
    for word in words:
        word_lower = word.lower().replace("'", "")
        
        if len(word_lower) < min_length:
            continue
        
        if remove_stopwords and word_lower in STOPWORDS:
            continue
        
        tokens.append(word_lower)
        
        # Also split compound words if they look like identifiers
        if '_' in word:
            parts = split_snake_case(word)
            tokens.extend([p.lower() for p in parts if len(p) >= min_length])
        elif re.search(r'[a-z][A-Z]', word):
            parts = split_camel_case(word)
            tokens.extend([p.lower() for p in parts if len(p) >= min_length])
    
    # Also extract numbers as potential tokens (years, versions, etc.)
    numbers = re.findall(r'\b\d{1,4}\b', text)
    tokens.extend(numbers)
    
    return tokens


def tokenize_universal(content: str, content_type: Optional[str] = None) -> List[str]:
    """
    Universal tokenizer - auto-detects code vs prose.
    
    Args:
        content: Text or code content
        content_type: Optional hint - 'code', 'prose', or None for auto-detect
    
    Returns:
        List of tokens appropriate for the content type
    """
    if content_type == 'code':
        return tokenize_code(content)
    elif content_type == 'prose':
        return tokenize_text(content, remove_stopwords=False)
    else:
        # Auto-detect
        if is_prose(content):
            return tokenize_text(content, remove_stopwords=False)
        else:
            return tokenize_code(content)


def compute_code_similarity(tokens1: List[str], tokens2: List[str], 
                           boost_identifiers: bool = True) -> float:
    """Compute similarity between two token sets."""
    if not tokens1 or not tokens2:
        return 0.0
    
    set1 = set(tokens1)
    set2 = set(tokens2)
    
    intersection = len(set1 & set2)
    union = len(set1 | set2)
    
    if union == 0:
        return 0.0
    
    base_score = intersection / union
    
    if boost_identifiers:
        all_keywords = set()
        for lang_kw in LANGUAGE_KEYWORDS.values():
            all_keywords.update(kw.lower() for kw in lang_kw)
        
        ident_matches = len((set1 - all_keywords) & (set2 - all_keywords))
        if ident_matches > 0:
            base_score += 0.1 * ident_matches / max(len(set1 - all_keywords), 1)
    
    return min(1.0, base_score)


if __name__ == '__main__':
    sample = '''
def getUserName(user_id: int) -> str:
    """Get the username for a given user ID."""
    if user_id in cache:
        return cache[user_id]
    result = db.query("SELECT name FROM users WHERE id = ?", user_id)
    return result.name
'''
    result = tokenize_code_enhanced(sample)
    print(f"Language: {result['language']}")
    print(f"Tokens: {result['tokens'][:20]}")
    print(f"Functions: {result['structure']['functions']}")
