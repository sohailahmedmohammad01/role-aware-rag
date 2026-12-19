import unittest
from pathlib import Path

from rag.chunking import chunk_text
from rag.documents import load_documents

DOCUMENTS = Path(__file__).parent.parent / "documents"


class ChunkingTests(unittest.TestCase):
    def test_chunks_overlap(self):
        self.assertEqual(chunk_text("a b c d e f g", size=4, overlap=1), ["a b c d", "d e f g"])

    def test_last_chunk_can_be_shorter(self):
        self.assertEqual(chunk_text("a b c d e", size=3, overlap=1), ["a b c", "c d e"])
        self.assertEqual(chunk_text("a b c d e f", size=3, overlap=1), ["a b c", "c d e", "e f"])

    def test_no_overlap(self):
        self.assertEqual(chunk_text("a b c d", size=2, overlap=0), ["a b", "c d"])

    def test_short_text_is_one_chunk(self):
        self.assertEqual(chunk_text("a b", size=4, overlap=1), ["a b"])

    def test_empty_text_has_no_chunks(self):
        self.assertEqual(chunk_text("  \n "), [])

    def test_bad_settings_are_rejected(self):
        for size, overlap in [(0, 0), (4, -1), (4, 4), (4, 5)]:
            with self.subTest(size=size, overlap=overlap), self.assertRaises(ValueError):
                chunk_text("a b c", size=size, overlap=overlap)

    def test_real_documents_lose_no_words(self):
        for doc in load_documents(DOCUMENTS):
            with self.subTest(source=doc.source):
                chunks = [c.split() for c in chunk_text(doc.text, size=60, overlap=15)]
                rebuilt = chunks[0] + [word for chunk in chunks[1:] for word in chunk[15:]]
                self.assertEqual(rebuilt, doc.text.split())
                self.assertTrue(all(len(chunk) <= 60 for chunk in chunks))


if __name__ == "__main__":
    unittest.main()
