"""
UnForkRAG Universal API Server

One server, multiple API flavors:
- /chroma/*     - ChromaDB-compatible endpoints
- /qdrant/*     - Qdrant-compatible endpoints  
- /ollama/*     - Ollama embedding endpoints
- /api/*        - Simple REST API

All backed by the same UnForkRAG engine with GDA 24-bit hash.

Usage:
    python unfork_server.py [--port 8000]
"""
import os
import sys
import json
import argparse
from typing import Dict, List, Optional
from flask import Flask, request, jsonify, Response, stream_with_context, redirect, url_for
import functools
import time
import uuid
from collections import deque

# Add parent for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from unforkrag import Client, tokenize_universal, is_prose
from unforkrag.gda_hash import gda_hash

app = Flask('unfork')

# Global UnForkRAG client
unfork_client = Client()

# Import admin authentication
try:
    from admin_auth import init_admin_auth
    from admin_config import admin_config
    admin_auth = init_admin_auth(app)
    print("[OK] Admin authentication enabled")
except (ImportError, Exception) as e:
    admin_auth = None
    print(f"[WARN] Admin authentication disabled: {e}")


# Simple in-memory observability log for recent requests/responses
# Keep a bounded deque so memory stays predictable; can be tuned via
# UNFORK_OBSERVE_MAX env var.
OBSERVE_MAX = int(os.environ.get('UNFORK_OBSERVE_MAX', 200))
observe_log = deque(maxlen=OBSERVE_MAX)


def _now_iso():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def add_observation(path: str, method: str, request_data, response_data, duration: float):
    """Append an observation entry to the in-memory log."""
    entry = {
        'id': str(uuid.uuid4()),
        'timestamp': _now_iso(),
        'path': path,
        'method': method,
        'request': request_data,
        'response': response_data,
        'duration_ms': int(duration * 1000)
    }
    observe_log.append(entry)
    return entry


def log_api(func):
    """Decorator to log requests and responses for API endpoints."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        start = time.time()
        req_json = None
        try:
            req_json = request.get_json(silent=True)
        except Exception:
            req_json = None

        rv = func(*args, **kwargs)

        duration = time.time() - start

        # Try to extract response JSON/dict from return value
        resp_obj = None
        try:
            body = rv[0] if isinstance(rv, tuple) else rv
            if hasattr(body, 'get_json'):
                resp_obj = body.get_json()
            else:
                resp_obj = body
        except Exception:
            try:
                # Fallback: if rv is already a dict
                resp_obj = dict(rv)
            except Exception:
                resp_obj = None

        add_observation(request.path, request.method, req_json, resp_obj, duration)

        return rv

    return wrapper

# ============================================================================
# SIMPLE REST API (/api/*)
# ============================================================================

@app.route('/', methods=['GET'])
@app.route('/health', methods=['GET'])
def health():
    """Health check"""
    return jsonify({
        'status': 'ok',
        'service': 'UnForkRAG',
        'version': '0.2.0',
        'apis': ['chroma', 'qdrant', 'ollama', 'rest']
    })


@app.route('/api/collections', methods=['GET'])
def api_list_collections():
    """List all collections"""
    return jsonify({
        'collections': unfork_client.list_collections()
    })


@app.route('/api/collections', methods=['POST'])
def api_create_collection():
    """Create a collection"""
    data = request.json or {}
    name = data.get('name', 'default')
    col = unfork_client.create_collection(name, get_or_create=True)
    return jsonify({'name': name, 'count': col.count()})


@app.route('/api/collections/<name>', methods=['DELETE'])
def api_delete_collection(name):
    """Delete a collection"""
    unfork_client.delete_collection(name)
    return jsonify({'deleted': name})


@app.route('/api/add', methods=['POST'])
def api_add():
    """Add documents to a collection"""
    data = request.json
    collection_name = data.get('collection', 'default')
    documents = data.get('documents', [])
    ids = data.get('ids', [f'doc_{i}' for i in range(len(documents))])
    metadatas = data.get('metadatas', None)
    
    col = unfork_client.create_collection(collection_name, get_or_create=True)
    col.add(ids=ids, documents=documents, metadatas=metadatas)
    return jsonify({'added': len(ids)})


@app.route('/api/search', methods=['POST'])
def api_search():
    """Search a collection"""
    data = request.json
    collection_name = data.get('collection', 'default')
    query = data.get('query', '')
    n_results = data.get('n_results', data.get('limit', 10))
    
    try:
        col = unfork_client.get_collection(collection_name)
    except ValueError:
        return jsonify({'error': f'Collection {collection_name} not found'}), 404
    
    results = col.query(query_texts=[query], n_results=n_results)
    
    return jsonify({
        'query': query,
        'results': [
            {
                'id': doc_id,
                'score': score,
                'document': doc,
                'metadata': meta
            }
            for doc_id, score, doc, meta in zip(
                results['ids'][0],
                results['distances'][0],
                results['documents'][0],
                results['metadatas'][0]
            )
        ]
    })


# ============================================================================
# OLLAMA-COMPATIBLE API (/api/*)
# ============================================================================

@app.route('/api/version', methods=['GET'])
def api_version():
    """Ollama: Get version information"""
    return jsonify({'version': '0.2.0'})


@app.route('/api/ps', methods=['GET'])
@log_api
def api_ps():
    """Ollama: List running models/processes"""
    # Return list of loaded models from UnForkRAG collections
    models = []
    for collection_name in unfork_client.list_collections():
        try:
            col = unfork_client.get_collection(collection_name)
            models.append({
                'name': collection_name,
                'model': collection_name,
                'size': col.count() * 1024,  # Pseudo-size based on document count
                'expires_at': '',
                'expires_in': 0,
                'until': ''
            })
        except:
            pass
    
    return jsonify({'models': models})


@app.route('/api/generate', methods=['POST'])
@log_api
def api_generate():
    """Ollama: Generate text completions"""
    data = request.json
    prompt = data.get('prompt', '')
    model = data.get('model', 'unfork')
    stream = data.get('stream', False)
    
    # Use the model name as collection name, default to 'default'
    collection_name = model if model != 'unfork' else 'default'
    
    try:
        col = unfork_client.get_collection(collection_name)
        # Use the prompt as a search query to find relevant context
        results = col.query(query_texts=[prompt], n_results=3)
        
        # Build a response based on search results
        context = ""
        if results['documents'] and results['documents'][0]:
            context = " ".join(results['documents'][0][:2])  # Use top 2 matches
        
        response = f"{prompt}\n{context}" if context else prompt
        
    except ValueError:
        # Collection not found, return prompt as-is
        response = prompt
    
    return jsonify({
        'model': model,
        'prompt': prompt,
        'response': response,
        'done': True,
        'context': [],
        'total_duration': 0,
        'load_duration': 0,
        'prompt_eval_count': len(tokenize_universal(prompt)),
        'prompt_eval_duration': 0,
        'eval_count': len(tokenize_universal(response)),
        'eval_duration': 0
    })


@app.route('/api/chat', methods=['POST'])
@log_api
def api_chat():
    """Ollama: Chat completions endpoint"""
    data = request.json
    messages = data.get('messages', [])
    model = data.get('model', 'unfork')
    stream = data.get('stream', False)
    
    # Extract the last user message as the query
    last_message = ""
    for msg in reversed(messages):
        if msg.get('role') == 'user':
            last_message = msg.get('content', '')
            break
    
    collection_name = model if model != 'unfork' else 'default'
    
    try:
        col = unfork_client.get_collection(collection_name)
        # Search for relevant documents
        results = col.query(query_texts=[last_message], n_results=3)
        
        # Build context from search results
        context = ""
        if results['documents'] and results['documents'][0]:
            context = " ".join(results['documents'][0][:2])
        
        response_text = f"Based on the context: {context}" if context else "I don't have relevant context for this query."
        
    except ValueError:
        response_text = "Collection not found. Please create a collection first."
    
    return jsonify({
        'model': model,
        'message': {
            'role': 'assistant',
            'content': response_text
        },
        'done': True,
        'total_duration': 0,
        'load_duration': 0,
        'prompt_eval_count': len(tokenize_universal(last_message)),
        'prompt_eval_duration': 0,
        'eval_count': len(tokenize_universal(response_text)),
        'eval_duration': 0
    })


@app.route('/api/embeddings', methods=['POST'])
@log_api
def api_embeddings():
    """Ollama: Generate embeddings"""
    data = request.json
    prompt = data.get('prompt', data.get('input', ''))
    model = data.get('model', 'unfork-embed')
    
    if isinstance(prompt, list):
        # Batch embeddings request
        embeddings = []
        for text in prompt:
            tokens = tokenize_universal(text)
            emb = [0.0] * 768
            for i, tok in enumerate(tokens[:768]):
                emb[i] = (gda_hash(tok) / 16777215.0) * 2 - 1  # Normalize to [-1, 1]
            embeddings.append(emb)
        return jsonify({
            'embeddings': embeddings,
            'model': model
        })
    else:
        # Single embedding request
        tokens = tokenize_universal(prompt)
        emb = [0.0] * 768
        for i, tok in enumerate(tokens[:768]):
            emb[i] = (gda_hash(tok) / 16777215.0) * 2 - 1
        return jsonify({
            'embedding': emb,
            'embeddings': [emb],
            'model': model
        })


# ============================================================================
# OBSERVABILITY
# ============================================================================


@app.route('/api/observe', methods=['GET'])
@log_api
def api_observe_list():
    """List recent API observations. Query param `limit` controls number of entries (default 20). """
    try:
        limit = int(request.args.get('limit', 20))
    except Exception:
        limit = 20
    # Return most recent first
    items = list(observe_log)[-limit:]
    items.reverse()
    return jsonify({'observations': items})


@app.route('/api/observe/<obs_id>', methods=['GET'])
@log_api
def api_observe_get(obs_id):
    """Get a single observation by id."""
    for item in observe_log:
        if item.get('id') == obs_id:
            return jsonify(item)
    return jsonify({'error': 'observation not found'}), 404


@app.route('/api/observe/stream', methods=['GET'])
@log_api
def api_observe_stream():
    """Server-Sent Events stream of new observations. Clients should connect
    and keep the connection open to receive new observations as they arrive.
    """

    def gen():
        sent = set()
        # Send existing backlog first
        for item in list(observe_log):
            sent.add(item['id'])
            yield f"id: {item['id']}\ndata: {json.dumps(item)}\n\n"

        # Then stream new items
        while True:
            new_items = [it for it in list(observe_log) if it['id'] not in sent]
            if new_items:
                for it in new_items:
                    sent.add(it['id'])
                    yield f"id: {it['id']}\ndata: {json.dumps(it)}\n\n"

            time.sleep(1.0)

    return Response(stream_with_context(gen()), mimetype='text/event-stream')


@app.route('/admin', methods=['GET'])
def admin_ui():
    """Admin UI with authentication"""
    # Check if admin is enabled
    if os.environ.get('UNFORK_ENABLE_ADMIN', '1') != '1':
        return jsonify({'error': 'admin UI disabled'}), 404
    
    # Check if admin auth is available
    if admin_auth is None:
        return jsonify({'error': 'Admin authentication not available'}), 500
    
    # Check if user is authenticated
    session_id = request.cookies.get('admin_session')
    if not session_id or not admin_auth._is_session_valid(session_id):
        return redirect('/admin/login')
    
    # Get current user for enhanced UI
    user = admin_auth._get_current_user()
    username = user.get('username', 'admin') if user else 'admin'
    
    html = f'''<!doctype html>
<html lang="en">
    <head>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <title>UnForkRAG Admin — Observability</title>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; background: #0f172a; color: #e2e8f0; }}
            header {{ background: linear-gradient(135deg, #1e3a8a 0%, #1e40af 100%); color: white; padding: 16px 24px; display: flex; justify-content: space-between; align-items: center; box-shadow: 0 4px 12px rgba(0,0,0,0.3); }}
            header h2 {{ margin: 0; font-size: 1.5em; font-weight: 600; }}
            header .user-info {{ font-size: 0.9em; opacity: 0.9; margin-top: 4px; }}
            .container {{ display: flex; height: calc(100vh - 70px); }}
            .sidebar {{ width: 220px; background: #1e293b; border-right: 1px solid #334155; overflow-y: auto; display: flex; flex-direction: column; }}
            .sidebar-section {{ border-bottom: 1px solid #334155; }}
            .sidebar-section:last-child {{ border-bottom: none; }}
            .sidebar-header {{ padding: 12px 16px; font-weight: 600; font-size: 0.8em; text-transform: uppercase; letter-spacing: 0.5px; color: #94a3b8; }}
            .sidebar-tab {{ padding: 12px 16px; cursor: pointer; border-left: 3px solid transparent; transition: all 0.2s; font-size: 0.95em; color: #cbd5e1; display: flex; align-items: center; justify-content: space-between; }}
            .sidebar-tab:hover {{ background: #334155; color: #f1f5f9; }}
            .sidebar-tab.active {{ background: #1e40af; color: white; border-left-color: #3b82f6; }}
            .ignore-badge {{ background: #ef4444; color: white; padding: 2px 6px; border-radius: 3px; font-size: 0.7em; font-weight: 600; }}
            .main-content {{ flex: 1; display: flex; flex-direction: column; overflow: hidden; }}
            .controls {{ background: #1e293b; padding: 16px; border-bottom: 1px solid #334155; display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }}
            .controls label {{ display: flex; align-items: center; gap: 6px; color: #cbd5e1; font-size: 0.9em; }}
            .controls input[type=text] {{ padding: 6px 10px; background: #0f172a; border: 1px solid #475569; border-radius: 4px; color: #e2e8f0; flex: 1; min-width: 200px; }}
            .controls input[type=number] {{ width: 80px; padding: 6px 10px; background: #0f172a; border: 1px solid #475569; border-radius: 4px; color: #e2e8f0; }}
            .controls button {{ background: #3b82f6; color: white; border: none; padding: 8px 14px; border-radius: 4px; cursor: pointer; font-size: 0.9em; transition: background 0.2s; }}
            .controls button:hover {{ background: #2563eb; }}
            .controls button.secondary {{ background: #64748b; }}
            .controls button.secondary:hover {{ background: #475569; }}
            .controls button.danger {{ background: #ef4444; }}
            .controls button.danger:hover {{ background: #dc2626; }}
            .controls button:disabled {{ opacity: 0.5; cursor: not-allowed; }}
            .content-area {{ flex: 1; overflow-y: auto; padding: 16px; }}
            .observations-list {{ display: flex; flex-direction: column; gap: 12px; }}
            .observation-item {{ background: #1e293b; border: 1px solid #334155; border-radius: 6px; overflow: hidden; transition: all 0.2s; cursor: pointer; }}
            .observation-item:hover {{ border-color: #475569; box-shadow: 0 4px 12px rgba(59, 130, 246, 0.1); }}
            .observation-item.ignored {{ opacity: 0.6; border-color: #475569; }}
            .observation-header {{ padding: 12px 14px; display: flex; align-items: center; gap: 12px; background: #0f172a; position: relative; }}
            .action-buttons {{ position: absolute; right: 12px; top: 50%; transform: translateY(-50%); display: flex; gap: 6px; opacity: 0; transition: opacity 0.2s; }}
            .observation-item:hover .action-buttons {{ opacity: 1; }}
            .action-btn {{ background: #475569; color: #e2e8f0; border: none; padding: 4px 8px; border-radius: 3px; cursor: pointer; font-size: 0.75em; transition: background 0.2s; }}
            .action-btn:hover {{ background: #64748b; }}
            .action-btn.ignore {{ background: #f87171; }}
            .action-btn.ignore:hover {{ background: #ef4444; }}
            .action-btn.unignore {{ background: #60a5fa; }}
            .action-btn.unignore:hover {{ background: #3b82f6; }}
            .service-dot {{ width: 12px; height: 12px; border-radius: 50%; flex-shrink: 0; }}
            .dot-admin {{ background: #8b5cf6; }}
            .dot-api {{ background: #10b981; }}
            .dot-system {{ background: #f59e0b; }}
            .dot-chroma {{ background: #ec4899; }}
            .dot-qdrant {{ background: #06b6d4; }}
            .dot-ollama {{ background: #f97316; }}
            .observation-summary {{ flex: 1; display: grid; grid-template-columns: 1fr 1fr 1fr auto; gap: 16px; align-items: center; }}
            .summary-item {{ display: flex; flex-direction: column; gap: 2px; }}
            .summary-label {{ font-size: 0.75em; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.5px; }}
            .summary-value {{ font-weight: 500; color: #e2e8f0; }}
            .expand-icon {{ color: #64748b; transition: transform 0.2s; font-size: 1.2em; }}
            .observation-item.expanded .expand-icon {{ transform: rotate(180deg); color: #3b82f6; }}
            .observation-details {{ display: none; padding: 0; background: #0f172a; border-top: 1px solid #334155; }}
            .observation-item.expanded .observation-details {{ display: block; padding: 14px; }}
            .detail-section {{ margin-bottom: 14px; }}
            .detail-section:last-child {{ margin-bottom: 0; }}
            .detail-title {{ font-weight: 600; color: #3b82f6; font-size: 0.9em; margin-bottom: 6px; text-transform: uppercase; letter-spacing: 0.5px; }}
            .detail-content {{ font-family: "Monaco", "Courier New", monospace; font-size: 0.8em; background: #1e293b; padding: 10px; border-radius: 4px; color: #a1f3e8; max-height: 300px; overflow-y: auto; word-break: break-all; white-space: pre-wrap; }}
            .nav-links {{ display: flex; gap: 12px; }}
            .nav-links a {{ color: white; text-decoration: none; padding: 8px 14px; border-radius: 4px; background: rgba(255,255,255,0.1); font-size: 0.9em; transition: background 0.2s; }}
            .nav-links a:hover {{ background: rgba(255,255,255,0.2); }}
            .status-badge {{ display: inline-block; padding: 3px 8px; border-radius: 3px; font-size: 0.75em; font-weight: 600; text-transform: uppercase; letter-spacing: 0.3px; }}
            .status-success {{ background: #10b98117; color: #6ee7b7; }}
            .status-warning {{ background: #f59e0b17; color: #fcd34d; }}
            .status-error {{ background: #ef444417; color: #fca5a5; }}
            .status-info {{ background: #3b82f617; color: #93c5fd; }}
            .empty-state {{ text-align: center; padding: 40px 20px; color: #64748b; }}
            .empty-state-icon {{ font-size: 3em; margin-bottom: 12px; opacity: 0.5; }}
            .filter-input-group {{ display: flex; gap: 8px; align-items: center; padding: 12px 16px; border-bottom: 1px solid #334155; }}
            .filter-input-group input {{ flex: 1; padding: 6px 10px; background: #0f172a; border: 1px solid #475569; border-radius: 4px; color: #e2e8f0; font-size: 0.9em; }}
            .filter-input-group button {{ padding: 6px 12px; font-size: 0.85em; }}
            ::-webkit-scrollbar {{ width: 8px; height: 8px; }}
            ::-webkit-scrollbar-track {{ background: #0f172a; }}
            ::-webkit-scrollbar-thumb {{ background: #475569; border-radius: 4px; }}
            ::-webkit-scrollbar-thumb:hover {{ background: #64748b; }}
        </style>
    </head>
    <body>
        <header>
            <div>
                <h2>UnForkRAG Admin — Observability</h2>
                <div class="user-info">Logged in as: <strong>{username}</strong></div>
            </div>
            <div class="nav-links">
                <a href="/admin/change-password">Change Password</a>
                <a href="/admin/logout">Logout</a>
            </div>
        </header>

        <div class="container">
            <div class="sidebar">
                <div class="filter-input-group">
                    <input type="text" id="filterInput" placeholder="Filter by path..." />
                </div>
                <div class="sidebar-section">
                    <div class="sidebar-header">📊 Views</div>
                    <div class="sidebar-tab active" data-filter="all">All Events</div>
                    <div class="sidebar-tab" data-filter="admin">🔐 Admin</div>
                    <div class="sidebar-tab" data-filter="api">⚙️ API</div>
                    <div class="sidebar-tab" data-filter="chroma">🎨 Chroma</div>
                    <div class="sidebar-tab" data-filter="qdrant">🔍 Qdrant</div>
                    <div class="sidebar-tab" data-filter="ollama">🤖 Ollama</div>
                    <div class="sidebar-tab" data-filter="system">⚡ System</div>
                </div>
                <div class="sidebar-section">
                    <div class="sidebar-header">🔕 Ignored Paths</div>
                    <div id="ignoredList"></div>
                    <div style="padding: 12px 16px;">
                        <button id="clearIgnoreBtn" class="secondary" style="width: 100%; font-size: 0.85em; padding: 6px;">Clear All</button>
                    </div>
                </div>
            </div>

            <div class="main-content">
                <div class="controls">
                    <label>Limit: <input id="limit" type="number" value="50" min="1" max="200" /></label>
                    <button id="refresh">🔄 Refresh</button>
                    <button id="viewerToggle">👁️ Start Viewer</button>
                    <label><input id="autorefresh" type="checkbox" /> Auto Refresh (3s)</label>
                    <div style="margin-left: auto; font-size: 0.85em; color: #64748b;">
                        Admin Enabled: <code id="enabled" style="color: #3b82f6; font-weight: 600;"></code>
                    </div>
                </div>

                <div class="content-area">
                    <div class="observations-list" id="observations"></div>
                </div>
            </div>
        </div>

        <script>
            const enabled = {1 if os.environ.get('UNFORK_ENABLE_ADMIN', '1') == '1' else 0};
            document.getElementById('enabled').textContent = enabled ? '✓ YES' : '✗ NO';

            let allObservations = [];
            let ignoredPaths = JSON.parse(localStorage.getItem('ignoredPaths') || '[]');
            let currentFilter = 'all';
            let currentPathFilter = '';

            function saveIgnoredPaths() {{
                localStorage.setItem('ignoredPaths', JSON.stringify(ignoredPaths));
                updateIgnoredList();
                renderObservations(currentFilter);
            }}

            function updateIgnoredList() {{
                const list = document.getElementById('ignoredList');
                if (ignoredPaths.length === 0) {{
                    list.innerHTML = '<div style="padding: 12px 16px; color: #64748b; font-size: 0.85em;">No ignored paths</div>';
                    return;
                }}
                list.innerHTML = ignoredPaths.map((path, idx) => `
                    <div class="sidebar-tab" style="padding: 8px 12px; font-size: 0.85em; border: none; background: #334155;">
                        <span title="${{escapeHtml(path)}}" style="flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">${{escapeHtml(path.substring(0, 20))}}</span>
                        <button class="action-btn unignore" onclick="removeIgnored(${{idx}})" style="margin-left: 6px;">✕</button>
                    </div>
                `).join('');
            }}

            function removeIgnored(idx) {{
                ignoredPaths.splice(idx, 1);
                saveIgnoredPaths();
            }}

            function isIgnored(path) {{
                return ignoredPaths.some(p => path.includes(p));
            }}

            function toggleIgnore(path) {{
                const idx = ignoredPaths.indexOf(path);
                if (idx >= 0) {{
                    ignoredPaths.splice(idx, 1);
                }} else {{
                    ignoredPaths.push(path);
                }}
                saveIgnoredPaths();
            }}

            function getServiceType(path) {{
                if (path.startsWith('/admin')) return 'admin';
                if (path.startsWith('/chroma')) return 'chroma';
                if (path.startsWith('/qdrant')) return 'qdrant';
                if (path.startsWith('/ollama')) return 'ollama';
                if (path.startsWith('/api')) return 'api';
                return 'system';
            }}

            function getDotClass(serviceType) {{
                const dotMap = {{
                    admin: 'dot-admin',
                    api: 'dot-api',
                    system: 'dot-system',
                    chroma: 'dot-chroma',
                    qdrant: 'dot-qdrant',
                    ollama: 'dot-ollama'
                }};
                return dotMap[serviceType] || 'dot-system';
            }}

            function getStatusBadge(path, duration) {{
                const isError = duration > 500;
                const isWarning = duration > 100 && duration <= 500;
                let statusClass = 'status-info';
                let statusText = '✓ OK';
                if (isError) {{
                    statusClass = 'status-error';
                    statusText = '⚠ SLOW';
                }} else if (isWarning) {{
                    statusClass = 'status-warning';
                    statusText = '⏱ MEDIUM';
                }}
                return `<span class="status-badge ${{statusClass}}">${{statusText}}</span>`;
            }}

            function formatDate(iso) {{
                const d = new Date(iso);
                return d.toLocaleTimeString() + ' ' + d.toLocaleDateString();
            }}

            function escapeHtml(s) {{
                return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
            }}

            function formatJson(obj) {{
                return JSON.stringify(obj, null, 2);
            }}

            function renderObservations(filter) {{
                let filtered = filter === 'all' ? allObservations : allObservations.filter(o => getServiceType(o.path) === filter);
                
                // Apply path filter
                if (currentPathFilter) {{
                    const searchLower = currentPathFilter.toLowerCase();
                    filtered = filtered.filter(o => o.path.toLowerCase().includes(searchLower) || JSON.stringify(o.request).toLowerCase().includes(searchLower));
                }}

                const container = document.getElementById('observations');
                
                if (filtered.length === 0) {{
                    container.innerHTML = '<div class="empty-state"><div class="empty-state-icon">🔭</div><p>No observations matching filters</p></div>';
                    return;
                }}

                container.innerHTML = filtered.map(r => {{
                    const ignored = isIgnored(r.path);
                    return `
                    <div class="observation-item ${{ignored ? 'ignored' : ''}}">
                        <div class="observation-header">
                            <div class="service-dot ${{getDotClass(getServiceType(r.path))}}"></div>
                            <div class="observation-summary">
                                <div class="summary-item">
                                    <span class="summary-label">Time</span>
                                    <span class="summary-value">${{formatDate(r.timestamp)}}</span>
                                </div>
                                <div class="summary-item">
                                    <span class="summary-label">Method & Path</span>
                                    <span class="summary-value">${{r.method}} <strong>${{r.path}}</strong></span>
                                </div>
                                <div class="summary-item">
                                    <span class="summary-label">Duration</span>
                                    <span class="summary-value">${{r.duration_ms}}ms</span>
                                </div>
                                <div class="summary-item" style="justify-self: end;">
                                    ${{getStatusBadge(r.path, r.duration_ms)}}
                                </div>
                            </div>
                            <div class="action-buttons">
                                <button class="action-btn ${{ignored ? 'unignore' : 'ignore'}}" onclick="toggleIgnore('${{escapeHtml(r.path)}}'); event.stopPropagation();">
                                    ${{ignored ? '👁️ Unignore' : '🔕 Ignore'}}
                                </button>
                            </div>
                            <div class="expand-icon">⌄</div>
                        </div>
                        <div class="observation-details">
                            <div class="detail-section">
                                <div class="detail-title">📤 Request</div>
                                <div class="detail-content">${{escapeHtml(formatJson(r.request || {{}}))}}</div>
                            </div>
                            <div class="detail-section">
                                <div class="detail-title">📥 Response</div>
                                <div class="detail-content">${{escapeHtml(formatJson(r.response || {{}}))}}</div>
                            </div>
                            <div class="detail-section">
                                <div class="detail-title">🔗 ID</div>
                                <div class="detail-content" style="font-family: monospace; color: #cbd5e1;">${{escapeHtml(r.id)}}</div>
                            </div>
                        </div>
                    </div>
                    `;
                }}).join('');

                // Add click handlers for expansion
                document.querySelectorAll('.observation-item').forEach(item => {{
                    item.querySelector('.observation-header').onclick = (e) => {{
                        if (e.target.tagName !== 'BUTTON') {{
                            item.classList.toggle('expanded');
                        }}
                    }};
                }});
            }}

            async function load() {{
                const limit = parseInt(document.getElementById('limit').value) || 50;
                try {{
                    const res = await fetch('/api/observe?limit=' + limit);
                    const body = await res.json();
                    allObservations = (body.observations || []).reverse().filter(o => !isIgnored(o.path));
                    renderObservations(currentFilter);
                }} catch (e) {{
                    console.error('Failed to load observations:', e);
                }}
            }}

            // Sidebar filtering
            document.querySelectorAll('.sidebar-tab[data-filter]').forEach(tab => {{
                tab.onclick = () => {{
                    document.querySelectorAll('.sidebar-tab[data-filter]').forEach(t => t.classList.remove('active'));
                    tab.classList.add('active');
                    currentFilter = tab.dataset.filter;
                    renderObservations(currentFilter);
                }};
            }});

            // Path filtering
            document.getElementById('filterInput').onkeyup = (e) => {{
                currentPathFilter = e.target.value;
                renderObservations(currentFilter);
            }};

            // Clear ignore list
            document.getElementById('clearIgnoreBtn').onclick = () => {{
                if (confirm('Clear all ignored paths?')) {{
                    ignoredPaths = [];
                    saveIgnoredPaths();
                }}
            }};

            // Viewer (SSE)
            let evtSource = null;
            function startViewer() {{
                if (evtSource) return;
                evtSource = new EventSource('/api/observe/stream');
                evtSource.onmessage = (e) => {{
                    try {{
                        const item = JSON.parse(e.data);
                        if (!isIgnored(item.path)) {{
                            allObservations.unshift(item);
                            renderObservations(currentFilter);
                        }}
                    }} catch (err) {{
                        console.error('Invalid SSE payload', err);
                    }}
                }};
                evtSource.onerror = (e) => console.error('SSE error', e);
                document.getElementById('viewerToggle').textContent = '⏸️ Stop Viewer';
            }}

            function stopViewer() {{
                if (!evtSource) return;
                evtSource.close();
                evtSource = null;
                document.getElementById('viewerToggle').textContent = '👁️ Start Viewer';
            }}

            document.getElementById('viewerToggle').onclick = function() {{
                if (evtSource) stopViewer(); else startViewer();
            }};

            document.getElementById('refresh').onclick = load;
            document.getElementById('autorefresh').onchange = function(e) {{
                if (e.target.checked) {{
                    window._admin_refresh = setInterval(load, 3000);
                }} else {{
                    clearInterval(window._admin_refresh);
                }}
            }};

            // Initial render
            updateIgnoredList();
            load();
        </script>
    </body>
</html>
        '''
    
    return Response(html, mimetype='text/html')


@app.route('/chroma/api/v1/collections', methods=['GET'])
def chroma_list_collections():
    """ChromaDB: List collections"""
    collections = []
    for name in unfork_client.list_collections():
        col = unfork_client.get_collection(name)
        collections.append({
            'name': name,
            'id': f'unfork-{hash(name) & 0xFFFFFFFF:08x}',
            'metadata': {}
        })
    return jsonify(collections)


@app.route('/chroma/api/v1/collections', methods=['POST'])
def chroma_create_collection():
    """ChromaDB: Create collection"""
    data = request.json
    name = data.get('name', 'default')
    metadata = data.get('metadata', {})
    get_or_create = data.get('get_or_create', False)
    
    col = unfork_client.create_collection(name, metadata=metadata, get_or_create=get_or_create)
    return jsonify({
        'name': name,
        'id': f'unfork-{hash(name) & 0xFFFFFFFF:08x}',
        'metadata': metadata
    })


@app.route('/chroma/api/v1/collections/<name>', methods=['GET'])
def chroma_get_collection(name):
    """ChromaDB: Get collection"""
    try:
        col = unfork_client.get_collection(name)
        return jsonify({
            'name': name,
            'id': f'unfork-{hash(name) & 0xFFFFFFFF:08x}',
            'metadata': {}
        })
    except ValueError:
        return jsonify({'error': f'Collection {name} not found'}), 404


@app.route('/chroma/api/v1/collections/<name>', methods=['DELETE'])
def chroma_delete_collection(name):
    """ChromaDB: Delete collection"""
    unfork_client.delete_collection(name)
    return jsonify({'deleted': True})


@app.route('/chroma/api/v1/collections/<name>/add', methods=['POST'])
def chroma_add(name):
    """ChromaDB: Add documents"""
    data = request.json
    col = unfork_client.create_collection(name, get_or_create=True)
    
    col.add(
        ids=data.get('ids', []),
        documents=data.get('documents', []),
        metadatas=data.get('metadatas', None),
        embeddings=data.get('embeddings', None)  # Ignored - we don't use embeddings
    )
    return jsonify({'added': len(data.get('ids', []))})


@app.route('/chroma/api/v1/collections/<name>/query', methods=['POST'])
def chroma_query(name):
    """ChromaDB: Query collection"""
    data = request.json
    
    try:
        col = unfork_client.get_collection(name)
    except ValueError:
        return jsonify({'error': f'Collection {name} not found'}), 404
    
    results = col.query(
        query_texts=data.get('query_texts', data.get('query_embeddings')),
        n_results=data.get('n_results', 10),
        where=data.get('where'),
        include=data.get('include', ['documents', 'metadatas', 'distances'])
    )
    
    return jsonify(results)


@app.route('/chroma/api/v1/collections/<name>/get', methods=['POST'])
def chroma_get(name):
    """ChromaDB: Get documents by ID"""
    data = request.json
    
    try:
        col = unfork_client.get_collection(name)
    except ValueError:
        return jsonify({'error': f'Collection {name} not found'}), 404
    
    results = col.get(
        ids=data.get('ids'),
        where=data.get('where'),
        limit=data.get('limit')
    )
    return jsonify(results)


@app.route('/chroma/api/v1/collections/<name>/count', methods=['GET'])
def chroma_count(name):
    """ChromaDB: Count documents"""
    try:
        col = unfork_client.get_collection(name)
        return jsonify({'count': col.count()})
    except ValueError:
        return jsonify({'error': f'Collection {name} not found'}), 404


# ============================================================================
# QDRANT-COMPATIBLE API (/qdrant/*)
# ============================================================================

@app.route('/qdrant/', methods=['GET'])
@app.route('/qdrant/healthz', methods=['GET'])
def qdrant_health():
    """Qdrant: Health check"""
    return jsonify({'status': 'ok', 'version': '1.0.0-unfork'})


@app.route('/qdrant/collections', methods=['GET'])
def qdrant_list_collections():
    """Qdrant: List collections"""
    collections = []
    for name in unfork_client.list_collections():
        col = unfork_client.get_collection(name)
        collections.append({
            'name': name,
            'vectors_count': col.count(),
            'points_count': col.count()
        })
    return jsonify({'result': {'collections': collections}})


@app.route('/qdrant/collections/<name>', methods=['PUT'])
def qdrant_create_collection(name):
    """Qdrant: Create collection"""
    unfork_client.create_collection(name, get_or_create=True)
    return jsonify({'result': True})


@app.route('/qdrant/collections/<name>', methods=['DELETE'])
def qdrant_delete_collection(name):
    """Qdrant: Delete collection"""
    unfork_client.delete_collection(name)
    return jsonify({'result': True})


@app.route('/qdrant/collections/<name>', methods=['GET'])
def qdrant_get_collection(name):
    """Qdrant: Get collection info"""
    try:
        col = unfork_client.get_collection(name)
        return jsonify({
            'result': {
                'name': name,
                'vectors_count': col.count(),
                'points_count': col.count(),
                'status': 'green'
            }
        })
    except ValueError:
        return jsonify({
            'time': 0.0,
            'status': {'error': f'Not found: Collection `{name}` doesn\'t exist!'},
        }), 404


@app.route('/qdrant/collections/<name>/points', methods=['PUT'])
def qdrant_upsert_points(name):
    """Qdrant: Upsert points (add documents)"""
    data = request.json
    points = data.get('points', [])
    
    col = unfork_client.create_collection(name, get_or_create=True)
    
    ids = []
    documents = []
    metadatas = []
    
    for point in points:
        point_id = str(point.get('id', len(ids)))
        ids.append(point_id)
        
        payload = point.get('payload', {})
        # Extract text from common payload fields
        text = payload.get('text', payload.get('content', payload.get('document', '')))
        if not text and 'page_content' in payload:
            text = payload['page_content']
        documents.append(text)
        metadatas.append(payload)
    
    if documents:
        col.add(ids=ids, documents=documents, metadatas=metadatas)
    
    return jsonify({'result': {'status': 'completed'}, 'status': 'ok'})


@app.route('/qdrant/collections/<name>/index', methods=['PUT'])
def qdrant_index_collection(name):
    """Qdrant: Index collection (build/optimize index)"""
    try:
        col = unfork_client.get_collection(name)
        # In our implementation, indexing happens automatically as documents are added
        # This endpoint is mainly for compatibility with Qdrant clients
        return jsonify({'result': {'status': 'completed'}, 'status': 'ok'})
    except ValueError:
        return jsonify({
            'time': 0.0,
            'status': {'error': f'Not found: Collection `{name}` doesn\'t exist!'},
        }), 404


@app.route('/qdrant/collections/<name>/points/search', methods=['POST'])
@log_api
def qdrant_search(name):
    """Qdrant: Search points"""
    data = request.json
    
    # Log the actual search request for debugging
    print(f"🔍 QDRANT SEARCH REQUEST in collection '{name}': {data}")
    
    try:
        col = unfork_client.get_collection(name)
    except ValueError:
        return jsonify({
            'time': 0.0,
            'status': {'error': f'Not found: Collection `{name}` doesn\'t exist!'},
        }), 404
    
    # Qdrant sends vector, but we need text - check for filter or payload hints
    query_text = ""
    
    # Check for explicit query_text parameter first
    if 'query_text' in data:
        query_text = str(data['query_text'])
    
    # Check for filter-based queries
    elif 'filter' in data:
        filter_data = data.get('filter', {})
        if 'must' in filter_data:
            for cond in filter_data['must']:
                if 'match' in cond:
                    query_text = str(cond['match'].get('value', ''))
                    break
    
    # Check for query parameter (our extension) only if it's a string
    elif 'query' in data:
        query = data.get('query')
        if isinstance(query, str):
            query_text = query
        elif isinstance(query, list):
            # Vector query - we can't use this for text search
            query_text = ""
    
    limit = data.get('limit', data.get('top', 10))
    
    if not query_text:
        # No text query - return empty
        return jsonify({'result': []})
    
    results = col.query(query_texts=[query_text], n_results=limit)
    
    qdrant_results = []
    for doc_id, score, doc, meta in zip(
        results['ids'][0],
        results['distances'][0],
        results['documents'][0],
        results['metadatas'][0]
    ):
        qdrant_results.append({
            'id': doc_id,
            'score': score,
            'payload': {**meta, 'text': doc},
            'vector': None
        })
    
    return jsonify({'result': qdrant_results})


@app.route('/qdrant/collections/<collection>/points/query', methods=['POST'])
@log_api
def query_points(collection):
    """Qdrant: Query points (vector search)"""
    data = request.get_json()
    
    # Log the actual query request for debugging
    print(f"🔍 QDRANT QUERY REQUEST in collection '{collection}': {data}")
    
    try:
        col = unfork_client.get_collection(collection)
    except ValueError:
        return jsonify({
            'time': 0.0,
            'status': {'error': f'Not found: Collection `{collection}` doesn\'t exist!'},
        }), 404
    
    # Extract query parameters
    query_text = ""
    
    # Check for explicit query_text parameter first
    if 'query_text' in data:
        query_text = str(data['query_text'])
    
    # Also check for filter-based queries
    elif 'filter' in data:
        filter_data = data.get('filter', {})
        if 'must' in filter_data:
            for cond in filter_data['must']:
                if 'match' in cond:
                    query_text = str(cond['match'].get('value', ''))
                    break
    
    # Fallback to query parameter only if it's a string
    elif 'query' in data:
        query = data.get('query')
        if isinstance(query, str):
            query_text = query
        # If query is a vector (list), we can't use it for text search
        # In a real vector DB this would be vector similarity search
        # For now, we'll return empty results
        elif isinstance(query, list):
            query_text = ""
    
    limit = data.get('limit', 10)
    with_payload = data.get('with_payload', True)
    
    if not query_text:
        # No text query provided - return empty result
        return jsonify({'result': {'points': []}})
    
    # Perform search
    results = col.query(query_texts=[query_text], n_results=limit)
    
    # Format results according to Qdrant API
    points = []
    for doc_id, score, doc, meta in zip(
        results['ids'][0],
        results['distances'][0],
        results['documents'][0],
        results['metadatas'][0]
    ):
        point = {
            'id': doc_id,
            'score': score,
            'vector': None  # We don't store vectors
        }
        
        if with_payload:
            # Include payload data
            payload = {**meta, 'text': doc}
            point['payload'] = payload
        
        points.append(point)
    
    return jsonify({'result': {'points': points}})


@app.route('/qdrant/collections/<collection>/points/delete', methods=['POST'])
def delete_points(collection):
    """Qdrant: Delete points by IDs or filter"""
    data = request.get_json()
    
    try:
        col = unfork_client.get_collection(collection)
    except ValueError:
        return jsonify({
            'time': 0.0,
            'status': {'error': f'Not found: Collection `{collection}` doesn\'t exist!'},
        }), 404
    
    deleted_count = 0
    
    # Handle deletion by point IDs
    if 'points' in data:
        point_ids = data['points']
        if isinstance(point_ids, list):
            col.delete(ids=point_ids)
            deleted_count = len(point_ids)
    
    # Handle deletion by filter (simplified - we'll delete all documents for now)
    elif 'filter' in data:
        # For now, we'll implement a simple filter that matches document content
        filter_data = data['filter']
        if 'must' in filter_data:
            for cond in filter_data['must']:
                if 'match' in cond and 'key' in cond['match'] and 'value' in cond['match']:
                    key = cond['match']['key']
                    value = cond['match']['value']
                    # Simple implementation: delete all documents (would need more sophisticated filtering)
                    # For now, we'll just return an error indicating filter deletion isn't fully implemented
                    return jsonify({'status': {'error': 'Filter-based deletion not fully implemented'}}), 501
    
    return jsonify({
        'result': {
            'operation_id': int(time.time()),
            'status': 'acknowledged',
            'deleted_count': deleted_count
        }
    })


# ============================================================================
# OLLAMA-COMPATIBLE API (/ollama/*)
# ============================================================================

@app.route('/ollama/', methods=['GET'])
def ollama_root():
    """Ollama: Health check"""
    return jsonify({'status': 'ok'})


@app.route('/ollama/api/tags', methods=['GET'])
def ollama_tags():
    """Ollama: List available models"""
    return jsonify({
        'models': [
            {
                'name': 'nomic-embed-text',
                'modified_at': '2024-01-01T00:00:00Z',
                'size': 274301616,
                'digest': 'unfork-gda-24bit'
            },
            {
                'name': 'unfork-embed',
                'modified_at': '2026-02-02T00:00:00Z',
                'size': 1024,
                'digest': 'unfork-native'
            }
        ]
    })


@app.route('/ollama/api/embeddings', methods=['POST'])
@log_api
def ollama_embeddings():
    """Ollama: Generate embeddings (returns GDA hash as pseudo-embedding)"""
    data = request.json
    prompt = data.get('prompt', '')
    
    # Log the actual embedding request for debugging
    print(f"🔍 OLLAMA EMBEDDINGS REQUEST: {prompt}")
    
    if isinstance(prompt, list):
        # Batch request
        embeddings = []
        for p in prompt:
            tokens = tokenize_universal(p)
            # Create pseudo-embedding from GDA hashes
            emb = [0.0] * 768
            for i, tok in enumerate(tokens[:768]):
                emb[i] = (gda_hash(tok) / 16777215.0) * 2 - 1  # Normalize to [-1, 1]
            embeddings.append(emb)
        return jsonify({
            'embeddings': embeddings,
            'model': data.get('model', 'unfork-embed')
        })
    else:
        # Single request
        tokens = tokenize_universal(prompt)
        emb = [0.0] * 768
        for i, tok in enumerate(tokens[:768]):
            emb[i] = (gda_hash(tok) / 16777215.0) * 2 - 1
        return jsonify({
            'embeddings': [emb],
            'embedding': emb,
            'model': data.get('model', 'unfork-embed')
        })


@app.route('/ollama/api/embed', methods=['POST'])
@log_api
def ollama_embed():
    """Ollama: Alternative embedding endpoint (newer API)"""
    data = request.json
    input_data = data.get('input', data.get('prompt', ''))
    
    # Log the actual query content for debugging
    print(f"🔍 OLLAMA EMBED REQUEST: {input_data}")
    
    if isinstance(input_data, list):
        embeddings = []
        for text in input_data:
            tokens = tokenize_universal(text)
            emb = [0.0] * 768
            for i, tok in enumerate(tokens[:768]):
                emb[i] = (gda_hash(tok) / 16777215.0) * 2 - 1
            embeddings.append(emb)
        return jsonify({
            'embeddings': embeddings,
            'model': data.get('model', 'unfork-embed')
        })
    else:
        tokens = tokenize_universal(input_data)
        emb = [0.0] * 768
        for i, tok in enumerate(tokens[:768]):
            emb[i] = (gda_hash(tok) / 16777215.0) * 2 - 1
        return jsonify({
            'embeddings': [emb],
            'embedding': emb,
            'model': data.get('model', 'unfork-embed')
        })


# ============================================================================
# CAROUSEL-HASH INTEGRATION - Semantic Bubble Interface Backend
# ============================================================================

# Import carousel bridge
try:
    from carousel_bridge import carousel
    print("[OK] Carousel-hash bridge loaded")
except ImportError as e:
    print(f"[WARN] Carousel-hash bridge failed to import: {e}")
    carousel = None


@app.route('/search', methods=['GET'])
@log_api
def search():
    """Search for words - used by Semantic Bubble Interface"""
    query = request.args.get('q', '').strip()
    limit = request.args.get('limit', 10, type=int)
    
    if not query:
        return jsonify({'error': 'Query required'}), 400
    
    # For now, just tokenize and return the query words
    words = tokenize_universal(query)
    
    results = []
    for word in words[:limit]:
        results.append({
            'word': word,
            'frequency': 1,
            'color': 'red'  # Will be assigned by frontend
        })
    
    return jsonify({
        'query': query,
        'results': results,
        'total': len(results)
    })


@app.route('/relations', methods=['POST'])
@log_api
def relations():
    """Get semantic relations between words"""
    data = request.json or {}
    words = data.get('words', [])
    
    if not words:
        return jsonify({'error': 'Words required'}), 400
    
    # Mock implementation - in a real system this would query carousel-hash
    relations = []
    
    for i, word1 in enumerate(words):
        for j, word2 in enumerate(words):
            if i < j:
                # Simulate relation strength based on word similarity
                relations.append({
                    'from': word1,
                    'to': word2,
                    'type': '0x0001',  # IS relation
                    'strength': 0.5 + (i * j / len(words) ** 2)
                })
    
    return jsonify({
        'words': words,
        'relations': relations
    })


@app.route('/stats', methods=['GET'])
@log_api
def stats():
    """Get statistics about the carousel-hash index"""
    if not carousel or not carousel.loaded:
        return jsonify({
            'status': 'carousel-hash unavailable',
            'words': 0,
            'relations': 0
        })
    
    return jsonify({
        'status': 'ok',
        'words': 0,  # Would query carousel-hash
        'relations': 0,
        'version': '0.1.0'
    })


# ============================================================================
# MAIN
# ============================================================================

def main():
    parser = argparse.ArgumentParser(description='UnForkRAG Universal API Server')
    parser.add_argument('--port', type=int, default=8000, help='Port to run on (default: 8000)')
    parser.add_argument('--host', default='127.0.0.1', help='Host to bind to')
    parser.add_argument('--debug', action='store_true', help='Enable debug mode')
    args = parser.parse_args()
    
    print("=" * 60)
    print("  UnForkRAG Universal API Server")
    print("=" * 60)
    print(f"\n[START] Starting on http://{args.host}:{args.port}")
    print("\nAPI Endpoints:")
    print(f"  REST:       http://{args.host}:{args.port}/api/*")
    print(f"  Chroma:     http://{args.host}:{args.port}/chroma/api/v1/*")
    print(f"  Qdrant:     http://{args.host}:{args.port}/qdrant/*")
    print(f"  Ollama:     http://{args.host}:{args.port}/ollama/api/*")
    print(f"  Carousel:   http://{args.host}:{args.port}/search, /relations, /stats")
    print(f"  Admin:      http://{args.host}:{args.port}/admin")
    print("\nAdmin Credentials:")
    print("  Username: admin")
    print("  Password: admin123")
    print("  Change password after first login!")
    print("\nPress Ctrl+C to stop.\n")
    
    # Admin authentication is already initialized above
    if admin_auth is not None:
        print("[OK] Admin authentication enabled")
    else:
        print("[WARN] Admin authentication not available")

    
    app.run(host=args.host, port=args.port, debug=args.debug)


if __name__ == '__main__':
    main()
