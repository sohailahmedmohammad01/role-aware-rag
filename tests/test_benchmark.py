import unittest

from evaluation import pictures, size
from evaluation.squad import Article, Question

WORDS = [f"w{number}" for number in range(200)]


def question(start, end):
    return Question("?", "A", " ".join(WORDS[start : end + 1]), start, end)


class BenchmarkTests(unittest.TestCase):
    """A wrong scorer would make every published number wrong."""

    def setUp(self):
        self.article = Article("A", "A", [" ".join(WORDS[:90]), " ".join(WORDS[90:])], [])

    def test_only_chunks_with_the_whole_answer_count(self):
        for start, end in ((0, 0), (50, 52), (44, 61), (89, 91), (199, 199)):
            chunks = size.correct_chunks(self.article, question(start, end))
            for chunk in chunks:
                self.assertIn(" ".join(WORDS[start : end + 1]), chunk)
        # Words 45 to 59 are in the first and the second chunk.
        self.assertEqual(len(size.correct_chunks(self.article, question(50, 52))), 2)
        self.assertEqual(len(size.correct_chunks(self.article, question(10, 12))), 1)

    def test_a_misread_answer_does_not_count(self):
        q = question(30, 30)
        for word, expected in (("w30", 1), ("W30,", 1), ("wE0", 0)):
            text = " ".join(["extra", *WORDS[:30], word, *WORDS[31:]])
            alignment = pictures.Alignment(self.article.text, text)
            self.assertEqual(alignment.place(30), 31)
            self.assertEqual(len(pictures.correct_chunks(text, q, alignment)), expected)

    def test_the_answer_must_be_at_the_marked_place(self):
        # The answer is also near the end, but that chunk doesn't answer the question.
        text = " ".join([*WORDS[:190], "w10", *WORDS[191:]])
        chunks = pictures.correct_chunks(text, question(10, 10), pictures.Alignment(self.article.text, text))
        self.assertEqual([chunk.split()[0] for chunk in chunks], ["w0"])


if __name__ == "__main__":
    unittest.main()
