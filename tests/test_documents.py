import unittest
from pathlib import Path

from rag.documents import load_documents, parse_document

DOCUMENTS = Path(__file__).parent.parent / "documents"


class DocumentTests(unittest.TestCase):
    def test_loads_every_document(self):
        self.assertEqual(len(load_documents(DOCUMENTS)), 30)

    def test_salary_bands_are_only_for_hr(self):
        docs = {d.source: d for d in load_documents(DOCUMENTS)}
        self.assertEqual(docs["hr/salary-bands.md"].allowed_roles, {"hr"})

    def test_header_is_not_part_of_the_text(self):
        for doc in load_documents(DOCUMENTS):
            self.assertNotIn("allowed_roles", doc.text)

    def test_document_without_roles_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_document("---\ntitle: Secret\n---\nText", "secret.md")


if __name__ == "__main__":
    unittest.main()
