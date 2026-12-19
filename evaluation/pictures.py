"""How much accuracy is lost when text has to be read from pictures?

The same articles are added four times, through the same code that uploads use, and the same
questions are asked each time. Run: python -m evaluation.pictures
"""
import io
import json
import random
import re
import time
from difflib import SequenceMatcher
from pathlib import Path

from docx import Document as WordDocument
from docx.shared import Inches
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from evaluation.size import document
from evaluation.squad import Article, Question, load_articles
from rag import config
from rag.chunking import chunk_text
from rag.documents import Document
from rag.embeddings import LocalEmbedder
from rag.images import LocalPictureReader
from rag.search import SearchIndex
from rag.uploads import read_file

ARTICLES = 6
QUESTIONS_EACH = 40
MAX_ARTICLE_WORDS = 8_000  # So that its scan stays under the limit of 20 pages.
PAGE = (1240, 1754)  # A4 at 150 dots per inch.


def simple(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def draw_pages(text: str) -> list[Image.Image]:
    """Print the text on white pages, in 12 point."""
    try:
        font = ImageFont.truetype("Times New Roman.ttf", 25)
    except OSError:
        font = ImageFont.load_default(25)
    lines = []
    for paragraph in text.split("\n\n"):
        line = ""
        for word in paragraph.split():
            if line and font.getlength(f"{line} {word}") > PAGE[0] - 200:
                lines.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        lines += [line, ""]
    pages = []
    for first in range(0, len(lines), 46):
        page = Image.new("RGB", PAGE, "white")
        draw = ImageDraw.Draw(page)
        for number, line in enumerate(lines[first : first + 46]):
            draw.text((100, 100 + number * 33), line, font=font, fill="black")
        pages.append(page)
    return pages


def make_poor(page: Image.Image) -> Image.Image:
    """A crooked, blurred, grey, noisy copy at 100 dots per inch."""
    page = page.convert("L").rotate(1.5, Image.Resampling.BICUBIC, fillcolor=255)
    page = page.resize((827, 1169)).filter(ImageFilter.GaussianBlur(0.6))
    page = Image.blend(page, Image.effect_noise(page.size, 60), 0.2)
    out = io.BytesIO()
    page.save(out, "JPEG", quality=40)
    return Image.open(out).convert("RGB")


def as_pdf(pages: list[Image.Image], dpi: int) -> bytes:
    out = io.BytesIO()
    pages[0].save(out, "PDF", save_all=True, append_images=pages[1:], resolution=dpi)
    return out.getvalue()


def as_word(paragraphs: list[str], pages: list[Image.Image]) -> bytes:
    word = WordDocument()
    for paragraph in paragraphs:
        word.add_paragraph(paragraph)
    for page in pages:
        picture = io.BytesIO()
        page.save(picture, "PNG")
        word.add_picture(picture, width=Inches(6))
    out = io.BytesIO()
    word.save(out)
    return out.getvalue()


def files(article: Article) -> dict[str, bytes]:
    pages = draw_pages(article.text)
    return {
        "Word file with normal text": as_word(article.paragraphs, []),
        "Clean scan (PDF)": as_pdf(pages, 150),
        "Poor scan (PDF)": as_pdf([make_poor(page) for page in pages], 100),
        "Pictures inside a Word file": as_word([], pages),
    }


class Alignment:
    """Find where each word of the original text ended up in the text that was read."""

    def __init__(self, original: str, found: str) -> None:
        self.found = found.split()
        before = [simple(word) for word in original.split()]
        after = [simple(word) for word in self.found]
        blocks = SequenceMatcher(None, before, after, autojunk=False).get_matching_blocks()
        self._places = {b.a + n: b.b + n for b in blocks for n in range(b.size)}
        self.words_read = len(self._places) / len(before)

    def place(self, word: int) -> int:
        """The position of a word. A misread word is placed after the last one that was read."""
        steps = 0
        while word - steps >= 0 and word - steps not in self._places:
            steps += 1
        return self._places.get(word - steps, -1) + steps


def correct_chunks(text: str, question: Question, alignment: Alignment) -> set[str]:
    """Chunks at the marked place in the article that also have the answer spelled correctly."""
    start, end = alignment.place(question.start), alignment.place(question.end)
    step = config.CHUNK_SIZE - config.CHUNK_OVERLAP
    return {
        chunk
        for number, chunk in enumerate(chunk_text(text, config.CHUNK_SIZE, config.CHUNK_OVERLAP))
        if number * step <= start
        and end < number * step + config.CHUNK_SIZE
        and simple(question.answer) in simple(chunk)
    }


def main() -> None:
    chooser = random.Random(2)
    everything = load_articles()
    short = [article for article in everything if len(article.text.split()) <= MAX_ARTICLE_WORDS]
    chosen = chooser.sample(short, ARTICLES)
    questions = [(a, q) for a in chosen for q in chooser.sample(a.questions, QUESTIONS_EACH)]
    uploads = {article.name: files(article) for article in chosen}
    pages = sum(len(draw_pages(article.text)) for article in chosen)

    # The other articles stay in the collection as normal text, so there is a lot to search.
    index = SearchIndex([document(a, 0) for a in everything], LocalEmbedder())
    reader, report = LocalPictureReader(), {}
    for kind in next(iter(uploads.values())):
        texts, alignments, seconds = {}, {}, 0.0
        for article in chosen:
            started = time.perf_counter()
            text = read_file(uploads[article.name][kind], reader).text
            seconds += time.perf_counter() - started
            doc = document(article, 0)
            doc = Document(doc.source, doc.title, doc.allowed_roles, text)
            index.replace(doc.source, index.embed(doc))
            texts[article.name], alignments[article.name] = text, Alignment(article.text, text)

        ranks, refused = [], 0
        for article, question in questions:
            right = correct_chunks(texts[article.name], question, alignments[article.name])
            passages = index.search(question.text, "hr")
            ranks.append(next((n for n, p in enumerate(passages, 1) if p.text in right), None))
            refused += passages[0].score < config.MIN_SCORE
        words = sum(len(a.text.split()) for a in chosen)
        read = sum(alignments[a.name].words_read * len(a.text.split()) for a in chosen)
        report[kind] = {
            "words_read_correctly": round(read / words, 3),
            "hit@1": round(sum(rank == 1 for rank in ranks) / len(ranks), 3),
            "hit@5": round(sum(rank is not None for rank in ranks) / len(ranks), 3),
            "wrongly_refused": round(refused / len(ranks), 3),
            "seconds_to_read_a_page": round(seconds / pages, 2),
        }
        print(kind, report[kind], flush=True)

    result = {
        "data": "SQuAD 1.1 development set",
        "articles_read_from_pictures": ARTICLES,
        "pages": pages,
        "questions": len(questions),
        "other_articles_in_the_collection": len(everything) - ARTICLES,
        "results": report,
    }
    text = json.dumps(result, indent=2)
    (Path(__file__).parent / "results-pictures.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
