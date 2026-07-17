import unittest
import os
from src.parser import parse_pdf_manual

class TestPDFParser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pdf_path = r"C:\Users\DELL\OneDrive\Desktop\Assignment\data\ct200_manual.pdf"
        if not os.path.exists(cls.pdf_path):
            raise FileNotFoundError(f"Test manual PDF not found at {cls.pdf_path}")
        cls.sections = parse_pdf_manual(cls.pdf_path)

    def test_duplicate_headings(self):
        """
        Assert that the duplicate heading name 'Error Codes' in section 4.2 and 7.1
        produces two distinct logical nodes with their respective correct parents.
        """
        # Find all nodes with heading "Error Codes"
        error_code_nodes = [s for s in self.sections if s["heading"] == "Error Codes"]
        
        self.assertEqual(len(error_code_nodes), 2, "Should find exactly two nodes named 'Error Codes'")
        
        node_4_2 = next((s for s in error_code_nodes if s["logical_id"] == "4.2"), None)
        node_7_1 = next((s for s in error_code_nodes if s["logical_id"] == "7.1"), None)
        
        self.assertIsNotNone(node_4_2, "Should find node with logical ID '4.2'")
        self.assertIsNotNone(node_7_1, "Should find node with logical ID '7.1'")
        
        self.assertEqual(node_4_2["parent_logical_id"], "4", "Parent of 4.2 should be 4 (Alarms and Safety Behavior)")
        self.assertEqual(node_7_1["parent_logical_id"], "7", "Parent of 7.1 should be 7 (Troubleshooting)")

    def test_sequence_irregularities(self):
        """
        Assert that section 3.4 (Auto Shutoff) appearing before 3.3 (Result Display and Classification)
        is handled correctly, retaining both as distinct nodes parented under section 3 (Device Operation).
        """
        node_3_3 = next((s for s in self.sections if s["logical_id"] == "3.3"), None)
        node_3_4 = next((s for s in self.sections if s["logical_id"] == "3.4"), None)
        
        self.assertIsNotNone(node_3_3, "Section 3.3 should be parsed")
        self.assertIsNotNone(node_3_4, "Section 3.4 should be parsed")
        
        self.assertEqual(node_3_3["parent_logical_id"], "3", "Parent of 3.3 should be 3 (Device Operation)")
        self.assertEqual(node_3_4["parent_logical_id"], "3", "Parent of 3.4 should be 3 (Device Operation)")

    def test_level_skipping(self):
        """
        Assert that section 2.1.1.1 (Battery Life Under Typical Use) at level 4 
        is correctly parented to 2.1 (General Specifications) at level 2.
        """
        node_2_1_1_1 = next((s for s in self.sections if s["logical_id"] == "2.1.1.1"), None)
        
        self.assertIsNotNone(node_2_1_1_1, "Section 2.1.1.1 should be parsed")
        self.assertEqual(node_2_1_1_1["level"], 4, "Level of 2.1.1.1 should be 4")
        self.assertEqual(node_2_1_1_1["parent_logical_id"], "2.1", "Parent of 2.1.1.1 should be 2.1 (General Specifications)")

if __name__ == '__main__':
    unittest.main()
