import unittest
import os
import json
from fastapi.testclient import TestClient
from src.main import app
from src.database import SessionLocal, init_db, DocumentVersion, TreeNode
from src.parser import ingest_document_version

class TestFastAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Initialize DB and ingest manuals
        init_db()
        db = SessionLocal()
        try:
            # Ingest both versions
            ingest_document_version(db, r"C:\Users\DELL\OneDrive\Desktop\Assignment\data\ct200_manual.pdf", "v1")
            ingest_document_version(db, r"C:\Users\DELL\OneDrive\Desktop\Assignment\data\ct200_manual_v2.pdf", "v2")
        finally:
            db.close()
        cls.client = TestClient(app)

    def test_1_browse_api(self):
        # 1. List top level
        response = self.client.get("/nodes?version=v1")
        self.assertEqual(response.status_code, 200)
        nodes = response.json()
        self.assertGreater(len(nodes), 0)
        # Check that Title Page is listed
        self.assertTrue(any(n["logical_id"] == "0" for n in nodes))
        self.assertTrue(any(n["logical_id"] == "1" for n in nodes))

        # 2. Get specific node
        response = self.client.get("/nodes/2.1?version=v1")
        self.assertEqual(response.status_code, 200)
        node = response.json()
        self.assertEqual(node["heading"], "General Speciﬁcations")
        self.assertGreater(len(node["children"]), 0)
        self.assertEqual(node["children"][0]["logical_id"], "2.1.1.1")

        # 3. Search nodes
        response = self.client.get("/nodes/search?query=battery&version=v1")
        self.assertEqual(response.status_code, 200)
        results = response.json()
        self.assertGreater(len(results), 0)
        self.assertEqual(results[0]["logical_id"], "2.1.1.1")

        # 4. Node Diff
        response = self.client.get("/nodes/2.1.1.1/diff?version1=v1&version2=v2")
        self.assertEqual(response.status_code, 200)
        diff_info = response.json()
        self.assertEqual(diff_info["status"], "modified")
        self.assertTrue(diff_info["changed"])
        self.assertIn("300", diff_info["diff"])
        self.assertIn("250", diff_info["diff"])

    def test_2_selection_and_generation_and_staleness(self):
        # 1. Create selection pinned to v1
        selection_data = {
            "name": "Battery and Inflation Specs",
            "version": "v1",
            "logical_ids": ["2.1.1.1", "3.2"]
        }
        response = self.client.post("/selections", json=selection_data)
        self.assertEqual(response.status_code, 200)
        selection = response.json()
        self.assertEqual(selection["name"], "Battery and Inflation Specs")
        self.assertEqual(selection["version"], "v1")
        selection_id = selection["id"]

        # 2. Generate QA test cases (will use heuristic fallback if API key is not set, which is fine and expected)
        response = self.client.post(f"/selections/{selection_id}/generate")
        self.assertEqual(response.status_code, 200)
        generation = response.json()
        self.assertEqual(generation["selection_id"], selection_id)
        self.assertGreater(len(generation["test_cases"]), 0)

        # 3. Retrieve test cases against v1 (should be is_stale = False)
        response = self.client.get(f"/selections/{selection_id}/test-cases?check_against_version=v1")
        self.assertEqual(response.status_code, 200)
        test_cases_v1 = response.json()
        for tc in test_cases_v1:
            self.assertFalse(tc["is_stale"], f"Test case {tc['id']} should not be stale in version v1")

        # 4. Retrieve test cases against v2 (should be is_stale = True because 2.1.1.1 and 3.2 text changed in v2)
        response = self.client.get(f"/selections/{selection_id}/test-cases?check_against_version=v2")
        self.assertEqual(response.status_code, 200)
        test_cases_v2 = response.json()
        
        # Verify that they are flagged as stale
        has_stale = False
        for tc in test_cases_v2:
            if tc["is_stale"]:
                has_stale = True
                self.assertIsNotNone(tc["stale_reason"])
                self.assertIn("2.1.1.1", tc["stale_reason"])
        self.assertTrue(has_stale, "Should have marked test cases as stale in v2")

        # 5. Retrieve test cases by node ID
        response = self.client.get("/nodes/2.1.1.1/test-cases?check_against_version=v2")
        self.assertEqual(response.status_code, 200)
        node_cases = response.json()
        self.assertGreater(len(node_cases), 0)
        self.assertTrue(node_cases[0]["is_stale"])

if __name__ == '__main__':
    unittest.main()
