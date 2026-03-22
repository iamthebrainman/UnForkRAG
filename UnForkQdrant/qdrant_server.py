"""
UnForkQdrant Simplified Server

A minimal Qdrant-compatible API server for kilo code tutorials.
Runs on port 6333 by default (Qdrant standard).

Uses MinimalUnForkEngine instead of the full TheWord system to avoid
massive external dependencies.

Usage:
    python qdrant_server.py --port 6333
"""

from flask import Flask, request, jsonify
from qdrant_minimal import MinimalUnForkEngine, is_likely_code
import argparse
import sys

app = Flask('unfork-qdrant')
engine = MinimalUnForkEngine()

# ============================================================================
# QDRANT-COMPATIBLE API
# ============================================================================

@app.route('/', methods=['GET'])
@app.route('/health', methods=['GET'])
def health():
    """Health check."""
    return jsonify({
        'status': 'ok',
        'service': 'UnForkQdrant (Minimal)',
        'version': '0.1.0'
    })


@app.route('/collections', methods=['GET'])
def list_collections():
    """List collections (stub)."""
    return jsonify({
        'result': {
            'collections': [
                {
                    'name': 'default',
                    'vectors_count': len(engine.store.documents),
                    'points_count': len(engine.store.documents)
                }
            ]
        }
    })


@app.route('/collections/default/points/search', methods=['POST'])
def search():
    """Search for similar points (Qdrant API)."""
    data = request.json
    query_text = data.get('query', '')
    limit = data.get('limit', 10)
    
    if not query_text:
        return jsonify({'result': []}), 400
    
    results = engine.search(query_text, k=limit)
    
    qdrant_results = [
        {
            'id': r['id'],
            'score': r['score'],
            'payload': {
                'text': r['text'],
                **r['metadata']
            }
        }
        for r in results
    ]
    
    return jsonify({'result': qdrant_results})


@app.route('/collections/default/points', methods=['PUT'])
def upsert_points():
    """Upsert points (add documents)."""
    data = request.json
    points = data.get('points', [])
    
    for point in points:
        doc_id = str(point.get('id', len(engine.store.documents)))
        payload = point.get('payload', {})
        text = payload.get('text', '')
        
        if text:
            engine.add_documents([text], ids=[doc_id])
    
    return jsonify({
        'result': {
            'status': 'completed'
        }
    })


# ============================================================================
# EXTENSION: Simple REST API
# ============================================================================

@app.route('/api/add', methods=['POST'])
def api_add():
    """Add documents."""
    data = request.json
    texts = data.get('texts', data.get('documents', []))
    metadata = data.get('metadata', None)
    
    if texts:
        engine.add_documents(texts, metadata=metadata)
    
    return jsonify({'added': len(texts)})


@app.route('/api/search', methods=['POST'])
def api_search():
    """Search documents."""
    data = request.json
    query = data.get('query', '')
    k = data.get('k', data.get('limit', 5))
    
    results = engine.search(query, k=k)
    return jsonify({'results': results})


@app.route('/api/stats', methods=['GET'])
def api_stats():
    """Get store statistics."""
    return jsonify(engine.store.stats())


# ============================================================================
# MAIN
# ============================================================================

def main():
    parser = argparse.ArgumentParser(description='UnForkQdrant Minimal Server')
    parser.add_argument('--port', type=int, default=6333, help='Port to run on')
    parser.add_argument('--host', default='127.0.0.1', help='Host to bind to')
    parser.add_argument('--debug', action='store_true', help='Enable debug mode')
    args = parser.parse_args()
    
    print("=" * 60)
    print("  UnForkQdrant Minimal Server")
    print("=" * 60)
    print(f"\n🚀 Starting on http://{args.host}:{args.port}")
    print(f"\nQdrant API: http://{args.host}:{args.port}/collections/default/*")
    print(f"REST API:   http://{args.host}:{args.port}/api/*")
    print("\nPress Ctrl+C to stop.\n")
    
    app.run(host=args.host, port=args.port, debug=args.debug)


if __name__ == '__main__':
    main()
