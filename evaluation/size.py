"""Does search stay accurate and fast as the collection grows? Run: python -m evaluation.size"""
import json
import random
import statistics
import time
from pathlib import Path

from evaluation.squad import WORDS_PER_PAGE, Article, Question, load_articles
from rag import config
from rag.chunking import chunk_text
from rag.documents import Document
from rag.embeddings import LocalEmbedder
from rag.search import MODES, SearchIndex

PAGE_STEPS = (50, 100, 250)
HELD_OUT = 4  # Articles that are never added, so their questions have no answer.


def document(article: Article, number: int) -> Document:
    # Every other article is for HR only. HR can read everything, employees only half.
    roles = {"hr"} if number % 2 else {"hr", "employee"}
    return Document(f"company/{article.name}.md", article.title, frozenset(roles), article.text)


def correct_chunks(article: Article, question: Question) -> set[str]:
    """The exact chunks that contain the whole answer, at the place it was marked."""
    step = config.CHUNK_SIZE - config.CHUNK_OVERLAP
    chunks = chunk_text(article.text, config.CHUNK_SIZE, config.CHUNK_OVERLAP)
    return {
        text
        for number, text in enumerate(chunks)
        if number * step <= question.start and question.end < number * step + config.CHUNK_SIZE
    }


def measure(index: SearchIndex, articles: dict[str, Article], questions: list, mode: str) -> dict:
    ranks, times, refused = [], [], 0
    for question in questions:
        started = time.perf_counter()
        passages = index.search(question.text, "hr", mode=mode)
        times.append((time.perf_counter() - started) * 1000)
        right = correct_chunks(articles[question.article], question)
        ranks.append(next((n for n, p in enumerate(passages, 1) if p.text in right), None))
        refused += mode == "rerank" and passages[0].score < config.MIN_SCORE
    total = len(questions)
    result = {
        "hit@1": round(sum(rank == 1 for rank in ranks) / total, 3),
        "hit@5": round(sum(rank is not None for rank in ranks) / total, 3),
        "mrr": round(sum(1 / rank for rank in ranks if rank) / total, 3),
        "p50_ms": round(statistics.median(times)),
        "p95_ms": round(statistics.quantiles(times, n=20, method="inclusive")[18]),
    }
    if mode == "rerank":
        result["wrongly_refused"] = round(refused / total, 3)
    return result


def main() -> None:
    chooser = random.Random(1)
    everything = load_articles()
    chooser.shuffle(everything)
    held_out, articles = everything[:HELD_OUT], everything[HELD_OUT:]
    by_name = {article.name: article for article in articles}
    documents = [document(article, number) for number, article in enumerate(articles)]

    # Start with about 50 pages. The same 200 questions are asked again at every size, so the
    # only thing that changes is how much other text there is to search.
    index, words, seconds, added, fixed, steps = None, 0, 0.0, 0, [], {}
    targets = [*PAGE_STEPS, None]
    while targets:
        while added < len(documents) and (targets[0] is None or words < targets[0] * WORDS_PER_PAGE):
            doc, started = documents[added], time.perf_counter()
            if index is None:
                index = SearchIndex([doc], LocalEmbedder())
                chunks = index.chunk_count
            else:
                points = index.embed(doc)
                index.replace(doc.source, points)
                chunks += len(points)
            seconds += time.perf_counter() - started
            words += len(doc.text.split())
            added += 1
        if not fixed:
            pool = [q for article in articles[:added] for q in article.questions]
            fixed = chooser.sample(pool, 200)
        pages = round(words / WORDS_PER_PAGE)
        steps[f"{pages} pages"] = {
            "documents": added, "chunks": chunks, "minutes_to_add": round(seconds / 60, 1),
            **measure(index, by_name, fixed, "rerank"),
        }
        print(f"{pages} pages:", steps[f"{pages} pages"], flush=True)
        targets.pop(0)

    sample = chooser.sample([q for article in articles for q in article.questions], 500)
    full = {mode: measure(index, by_name, sample, mode) for mode in MODES}
    print(json.dumps(full), flush=True)

    unknown = chooser.sample([q for article in held_out for q in article.questions], 100)
    refused = sum(index.search(q.text, "hr")[0].score < config.MIN_SCORE for q in unknown)

    secret = {doc.source for doc in documents if "employee" not in doc.allowed_roles}
    found = [p for q in sample for p in index.search(q.text, "employee")]
    report = {
        "data": "SQuAD 1.1 development set",
        "embedding_model": LocalEmbedder.name,
        "words_per_page": WORDS_PER_PAGE,
        "same_200_questions_at_each_size": steps,
        "500_questions_at_full_size": full,
        "refused_when_no_document_has_the_answer": refused / len(unknown),
        "restricted_passages_leaked": f"{sum(p.source in secret for p in found)} of {len(found)}",
    }
    text = json.dumps(report, indent=2)
    (Path(__file__).parent / "results-size.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
