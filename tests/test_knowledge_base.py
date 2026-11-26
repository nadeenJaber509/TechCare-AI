"""Offline metadata and passage-count checks for the TechCare demo knowledge base."""
import re
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "data" / "knowledge_base"
FILES = ["store_faq.md", "warranty_policy.md", "returns_policy.md", "repair_services.md", "safe_troubleshooting.md"]

class TestKnowledgeBase(unittest.TestCase):
    def test_files_and_passage_metadata(self):
        all_ids = []
        for filename in FILES:
            text = (BASE / filename).read_text(encoding="utf-8")
            self.assertIn("FICTIONAL TECHCARE DEMO POLICY", text)
            self.assertIn("**Version:** 0.1.0", text)
            self.assertIn("**Last updated:** 2026-11-26", text)
            matches = re.findall(r"\*\*source_id:\*\* `([^`]+)`", text)
            self.assertEqual(len(matches), 3, filename)
            self.assertEqual(text.count("**English:**"), 3)
            self.assertEqual(text.count("**العربية:**"), 3)
            all_ids += matches
        self.assertEqual(len(all_ids), 15)
        self.assertEqual(len(all_ids), len(set(all_ids)))

if __name__ == "__main__":
    unittest.main()
