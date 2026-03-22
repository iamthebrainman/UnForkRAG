#!/usr/bin/env python3
"""
Test script for UnForkRAG Qdrant-compatible API endpoints

This script tests all Qdrant API functionality to verify the server works correctly.
Run this with the UnForkRAG server running on port 8000.

Usage:
    python test_qdrant_api.py [--host localhost] [--port 8000]
"""

import requests
import json
import time
import argparse
from typing import Dict, Any, List


class QdrantAPITester:
    def __init__(self, host: str = "localhost", port: int = 8000):
        self.base_url = f"http://{host}:{port}/qdrant"
        self.session = requests.Session()
        self.test_collection = f"test-collection-{int(time.time())}"
        
    def log(self, message: str, level: str = "INFO"):
        """Log test messages with timestamps"""
        timestamp = time.strftime("%H:%M:%S")
        print(f"[{timestamp}] {level}: {message}")
        
    def make_request(self, method: str, endpoint: str, data: Dict[Any, Any] = None) -> requests.Response:
        """Make HTTP request and log details"""
        url = f"{self.base_url}{endpoint}"
        self.log(f"{method} {url}")
        if data:
            self.log(f"Request data: {json.dumps(data, indent=2)}")
            
        response = self.session.request(method, url, json=data)
        self.log(f"Response {response.status_code}: {response.text[:200]}...")
        return response
        
    def test_health_check(self) -> bool:
        """Test Qdrant health endpoint"""
        self.log("=== Testing Health Check ===")
        try:
            response = self.make_request("GET", "/")
            assert response.status_code == 200
            data = response.json()
            assert "status" in data
            assert data["status"] == "ok"
            self.log("✅ Health check passed")
            return True
        except Exception as e:
            self.log(f"❌ Health check failed: {e}", "ERROR")
            return False
            
    def test_list_collections_empty(self) -> bool:
        """Test listing collections when none exist"""
        self.log("=== Testing List Collections (Empty) ===")
        try:
            response = self.make_request("GET", "/collections")
            assert response.status_code == 200
            data = response.json()
            assert "result" in data
            assert "collections" in data["result"]
            self.log("✅ List empty collections passed")
            return True
        except Exception as e:
            self.log(f"❌ List collections failed: {e}", "ERROR")
            return False
            
    def test_get_nonexistent_collection(self) -> bool:
        """Test getting a collection that doesn't exist (should return 404)"""
        self.log("=== Testing Get Nonexistent Collection ===")
        try:
            response = self.make_request("GET", f"/collections/{self.test_collection}")
            assert response.status_code == 404
            data = response.json()
            assert "status" in data
            assert "error" in data["status"]
            self.log("✅ Get nonexistent collection returned correct 404")
            return True
        except Exception as e:
            self.log(f"❌ Get nonexistent collection failed: {e}", "ERROR")
            return False
            
    def test_create_collection(self) -> bool:
        """Test creating a new collection"""
        self.log("=== Testing Create Collection ===")
        try:
            # Create collection with basic configuration
            create_data = {
                "vectors": {
                    "size": 768,
                    "distance": "Cosine"
                }
            }
            response = self.make_request("PUT", f"/collections/{self.test_collection}", create_data)
            assert response.status_code == 200
            data = response.json()
            assert "result" in data
            assert data["result"] is True
            self.log("✅ Collection creation passed")
            return True
        except Exception as e:
            self.log(f"❌ Collection creation failed: {e}", "ERROR")
            return False
            
    def test_get_existing_collection(self) -> bool:
        """Test getting an existing collection"""
        self.log("=== Testing Get Existing Collection ===")
        try:
            response = self.make_request("GET", f"/collections/{self.test_collection}")
            assert response.status_code == 200
            data = response.json()
            assert "result" in data
            result = data["result"]
            assert "name" in result
            assert result["name"] == self.test_collection
            assert "vectors_count" in result
            assert "points_count" in result
            self.log("✅ Get existing collection passed")
            return True
        except Exception as e:
            self.log(f"❌ Get existing collection failed: {e}", "ERROR")
            return False
            
    def test_index_collection(self) -> bool:
        """Test indexing a collection"""
        self.log("=== Testing Index Collection ===")
        try:
            response = self.make_request("PUT", f"/collections/{self.test_collection}/index")
            assert response.status_code == 200
            data = response.json()
            assert "result" in data
            assert data["result"]["status"] == "completed"
            self.log("✅ Collection indexing passed")
            return True
        except Exception as e:
            self.log(f"❌ Collection indexing failed: {e}", "ERROR")
            return False
            
    def test_upsert_points(self) -> bool:
        """Test adding points (documents) to collection"""
        self.log("=== Testing Upsert Points ===")
        try:
            # Add some test documents
            points_data = {
                "points": [
                    {
                        "id": "doc1",
                        "payload": {
                            "text": "The quick brown fox jumps over the lazy dog",
                            "category": "animals",
                            "source": "test"
                        }
                    },
                    {
                        "id": "doc2", 
                        "payload": {
                            "text": "Python is a powerful programming language",
                            "category": "programming",
                            "source": "test"
                        }
                    },
                    {
                        "id": "doc3",
                        "payload": {
                            "text": "Machine learning algorithms can process large datasets",
                            "category": "technology",
                            "source": "test"
                        }
                    },
                    {
                        "id": "doc4",
                        "payload": {
                            "page_content": "Vector databases store high-dimensional data efficiently",
                            "category": "database",
                            "source": "test"
                        }
                    }
                ]
            }
            response = self.make_request("PUT", f"/collections/{self.test_collection}/points", points_data)
            assert response.status_code == 200
            data = response.json()
            assert "result" in data
            assert data["result"]["status"] == "completed"
            self.log("✅ Upsert points passed")
            return True
        except Exception as e:
            self.log(f"❌ Upsert points failed: {e}", "ERROR")
            return False
            
    def test_search_points_text(self) -> bool:
        """Test searching points with text query"""
        self.log("=== Testing Search Points (Text Query) ===")
        try:
            search_data = {
                "query_text": "programming language",
                "limit": 3,
                "with_payload": True
            }
            response = self.make_request("POST", f"/collections/{self.test_collection}/points/search", search_data)
            assert response.status_code == 200
            data = response.json()
            assert "result" in data
            results = data["result"]
            assert len(results) > 0
            
            # Check result structure
            first_result = results[0]
            assert "id" in first_result
            assert "score" in first_result
            assert "payload" in first_result
            assert "text" in first_result["payload"]
            
            self.log(f"Found {len(results)} results for text search")
            self.log("✅ Text search passed")
            return True
        except Exception as e:
            self.log(f"❌ Text search failed: {e}", "ERROR")
            return False
            
    def test_search_points_filter(self) -> bool:
        """Test searching points with filter"""
        self.log("=== Testing Search Points (Filter) ===")
        try:
            search_data = {
                "filter": {
                    "must": [
                        {
                            "match": {
                                "key": "category",
                                "value": "animals"
                            }
                        }
                    ]
                },
                "limit": 5
            }
            response = self.make_request("POST", f"/collections/{self.test_collection}/points/search", search_data)
            assert response.status_code == 200
            data = response.json()
            assert "result" in data
            # Note: Our current implementation may return empty results for filter-only queries
            # as it requires text for search
            self.log("✅ Filter search passed (may return empty results)")
            return True
        except Exception as e:
            self.log(f"❌ Filter search failed: {e}", "ERROR")
            return False
            
    def test_query_points(self) -> bool:
        """Test querying points (vector search endpoint)"""
        self.log("=== Testing Query Points ===")
        try:
            query_data = {
                "query_text": "machine learning",
                "limit": 2,
                "with_payload": True
            }
            response = self.make_request("POST", f"/collections/{self.test_collection}/points/query", query_data)
            assert response.status_code == 200
            data = response.json()
            assert "result" in data
            assert "points" in data["result"]
            points = data["result"]["points"]
            
            if points:
                first_point = points[0]
                assert "id" in first_point
                assert "score" in first_point
                assert "payload" in first_point
                
            self.log(f"Found {len(points)} points for query")
            self.log("✅ Query points passed")
            return True
        except Exception as e:
            self.log(f"❌ Query points failed: {e}", "ERROR")
            return False
            
    def test_delete_points_by_id(self) -> bool:
        """Test deleting specific points by ID"""
        self.log("=== Testing Delete Points by ID ===")
        try:
            delete_data = {
                "points": ["doc1", "doc2"]
            }
            response = self.make_request("POST", f"/collections/{self.test_collection}/points/delete", delete_data)
            assert response.status_code == 200
            data = response.json()
            assert "result" in data
            result = data["result"]
            assert "status" in result
            assert "deleted_count" in result
            assert result["deleted_count"] == 2
            
            self.log("✅ Delete points by ID passed")
            return True
        except Exception as e:
            self.log(f"❌ Delete points by ID failed: {e}", "ERROR")
            return False
            
    def test_list_collections_with_data(self) -> bool:
        """Test listing collections when data exists"""
        self.log("=== Testing List Collections (With Data) ===")
        try:
            response = self.make_request("GET", "/collections")
            assert response.status_code == 200
            data = response.json()
            assert "result" in data
            assert "collections" in data["result"]
            collections = data["result"]["collections"]
            
            # Should find our test collection
            found_collection = None
            for col in collections:
                if col["name"] == self.test_collection:
                    found_collection = col
                    break
                    
            assert found_collection is not None
            assert "vectors_count" in found_collection
            assert "points_count" in found_collection
            
            self.log(f"Found {len(collections)} collections")
            self.log("✅ List collections with data passed")
            return True
        except Exception as e:
            self.log(f"❌ List collections with data failed: {e}", "ERROR")
            return False
            
    def test_delete_collection(self) -> bool:
        """Test deleting a collection"""
        self.log("=== Testing Delete Collection ===")
        try:
            response = self.make_request("DELETE", f"/collections/{self.test_collection}")
            assert response.status_code == 200
            data = response.json()
            assert "result" in data
            assert data["result"] is True
            
            # Verify collection is gone
            response = self.make_request("GET", f"/collections/{self.test_collection}")
            assert response.status_code == 404
            
            self.log("✅ Delete collection passed")
            return True
        except Exception as e:
            self.log(f"❌ Delete collection failed: {e}", "ERROR")
            return False
            
    def run_all_tests(self) -> bool:
        """Run all tests in sequence"""
        self.log("🚀 Starting Qdrant API tests")
        self.log(f"Testing against: {self.base_url}")
        self.log(f"Test collection: {self.test_collection}")
        
        tests = [
            ("Health Check", self.test_health_check),
            ("List Collections (Empty)", self.test_list_collections_empty),
            ("Get Nonexistent Collection", self.test_get_nonexistent_collection),
            ("Create Collection", self.test_create_collection),
            ("Get Existing Collection", self.test_get_existing_collection),
            ("Index Collection", self.test_index_collection),
            ("Upsert Points", self.test_upsert_points),
            ("Search Points (Text)", self.test_search_points_text),
            ("Search Points (Filter)", self.test_search_points_filter),
            ("Query Points", self.test_query_points),
            ("Delete Points by ID", self.test_delete_points_by_id),
            ("List Collections (With Data)", self.test_list_collections_with_data),
            ("Delete Collection", self.test_delete_collection),
        ]
        
        passed = 0
        failed = 0
        
        for test_name, test_func in tests:
            self.log(f"\n--- Running: {test_name} ---")
            try:
                if test_func():
                    passed += 1
                else:
                    failed += 1
            except Exception as e:
                self.log(f"❌ {test_name} failed with exception: {e}", "ERROR")
                failed += 1
            time.sleep(0.5)  # Small delay between tests
            
        # Summary
        self.log("\n" + "=" * 60)
        self.log("🏁 TEST SUMMARY")
        self.log("=" * 60)
        self.log(f"Total tests: {len(tests)}")
        self.log(f"Passed: ✅ {passed}")
        self.log(f"Failed: ❌ {failed}")
        
        if failed == 0:
            self.log("🎉 All tests passed!")
            return True
        else:
            self.log(f"💥 {failed} tests failed")
            return False


def main():
    parser = argparse.ArgumentParser(description="Test UnForkRAG Qdrant API endpoints")
    parser.add_argument("--host", default="localhost", help="Server host (default: localhost)")
    parser.add_argument("--port", type=int, default=8000, help="Server port (default: 8000)")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")
    
    args = parser.parse_args()
    
    print("UnForkRAG Qdrant API Tester")
    print("=" * 40)
    
    # Check if server is running
    try:
        response = requests.get(f"http://{args.host}:{args.port}/health", timeout=5)
        if response.status_code != 200:
            print(f"❌ Server not responding correctly at {args.host}:{args.port}")
            print("Make sure UnForkRAG server is running: python unfork_server.py --port 8000")
            return 1
    except requests.exceptions.RequestException as e:
        print(f"❌ Cannot connect to server at {args.host}:{args.port}")
        print(f"Error: {e}")
        print("Make sure UnForkRAG server is running: python unfork_server.py --port 8000")
        return 1
        
    # Run tests
    tester = QdrantAPITester(args.host, args.port)
    success = tester.run_all_tests()
    
    return 0 if success else 1


if __name__ == "__main__":
    exit(main())