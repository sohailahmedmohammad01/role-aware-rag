"""Does the assistant know when it doesn't know? Run: python -m evaluation.refusal

Counts how often the best passage is refused, shown with a warning, or shown as an answer.
MIN_SCORE and SURE_SCORE were chosen on the "choosing" questions only.
"""
import json
import random
from pathlib import Path

from evaluation.metrics import load_questions
from evaluation.size import document
from evaluation.squad import load_articles
from rag import config
from rag.documents import load_documents
from rag.embeddings import LocalEmbedder
from rag.search import SearchIndex


def outcomes(scores: list[float]) -> dict:
    total = len(scores)
    refused = sum(score < config.MIN_SCORE for score in scores)
    sure = sum(score >= config.SURE_SCORE for score in scores)
    return {
        "questions": total,
        "refused": round(refused / total, 3),
        "not_sure": round((total - refused - sure) / total, 3),
        "sure": round(sure / total, 3),
    }


def main() -> None:
    embedder, report = LocalEmbedder(), {}

    company = SearchIndex(load_documents(config.DOCUMENTS), embedder)
    for name, files in {"choosing": ("dev", "tune"), "checking": ("test",)}.items():
        scored = [
            (q["kind"] == "answerable", company.search(q["question"], q["role"])[0].score)
            for file in files
            for q in load_questions(file)
        ]
        report[f"sample_documents_{name}"] = {
            "has_an_answer": outcomes([score for answerable, score in scored if answerable]),
            "has_no_answer": outcomes([score for answerable, score in scored if not answerable]),
        }

    chooser = random.Random(3)
    articles = load_articles()
    chooser.shuffle(articles)
    # The first 12 articles are never added, so no document answers their questions.
    missing, added = articles[:12], articles[12:]
    wikipedia = SearchIndex([document(article, 0) for article in added], embedder)

    def scores(group) -> list[float]:
        questions = chooser.sample([q for article in group for q in article.questions], 300)
        return [wikipedia.search(q.text, "hr")[0].score for q in questions]

    for name, known, unknown in (
        ("choosing", added[:18], missing[:6]),
        ("checking", added[18:], missing[6:]),
    ):
        report[f"wikipedia_{name}"] = {
            "has_an_answer": outcomes(scores(known)),
            "has_no_answer": outcomes(scores(unknown)),
        }

    text = json.dumps(report, indent=2)
    (Path(__file__).parent / "results-refusal.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
