"""Which chunk size finds the most answers? Run: python -m evaluation.chunks

Bigger chunks hold more text, so hit@5 alone would always favour them. Here every size gets
the same amount of text to work with: the reranker reads 1,200 words, and the answer has to
appear in the first 240 words returned.
The size is chosen on the "choosing" articles. The "checking" articles only confirm it.
"""
import json
import random
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

from evaluation.metrics import first_correct_rank, load_questions
from evaluation.size import correct_chunks, document
from evaluation.squad import load_articles
from rag import config
from rag.documents import load_documents
from rag.embeddings import LocalEmbedder
from rag.search import SearchIndex

BUDGET = 240
RERANKED = 1200
SIZES = (30, 60, 120, 240)  # Each chunk repeats a quarter of the one before it.


def score(ranks: list[int | None], size: int) -> dict:
    allowed = BUDGET // size
    return {
        "questions": len(ranks),
        "answer_in_first_chunk": round(sum(r == 1 for r in ranks) / len(ranks), 3),
        "answer_in_first_240_words": round(sum(bool(r) and r <= allowed for r in ranks) / len(ranks), 3),
    }


def test(size: int) -> dict:
    config.CHUNK_SIZE, config.CHUNK_OVERLAP = size, size // 4
    config.CANDIDATES = RERANKED // size
    limit, embedder, result = BUDGET // size, LocalEmbedder(), {}

    company = SearchIndex(load_documents(config.DOCUMENTS), embedder)
    questions = [q for f in ("dev", "tune") for q in load_questions(f) if q["kind"] == "answerable"]
    result["sample_documents_choosing"] = score(
        [first_correct_rank(q, company.search(q["question"], q["role"], limit=limit)) for q in questions],
        size,
    )

    chooser = random.Random(5)
    articles = load_articles()
    chooser.shuffle(articles)
    articles = articles[:16]
    index = SearchIndex([document(article, 0) for article in articles], embedder)
    for name, group in (("choosing", articles[:8]), ("checking", articles[8:])):
        by_name = {article.name: article for article in group}
        ranks = []
        for q in chooser.sample([q for article in group for q in article.questions], 100):
            right = correct_chunks(by_name[q.article], q)
            found = index.search(q.text, "hr", limit=limit)
            ranks.append(next((n for n, p in enumerate(found, 1) if p.text in right), None))
        result[f"wikipedia_{name}"] = score(ranks, size)
    return result


def main() -> None:
    with ProcessPoolExecutor(len(SIZES), mp_context=get_context("spawn")) as pool:
        report = {f"{s} words": r for s, r in zip(SIZES, pool.map(test, SIZES), strict=True)}
    text = json.dumps(report, indent=2)
    (Path(__file__).parent / "results-chunks.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
