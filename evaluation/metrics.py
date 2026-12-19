"""Load the questions and score search results."""
import json
from pathlib import Path


def load_questions(split: str) -> list[dict]:
    return json.loads((Path(__file__).parent / f"{split}.json").read_text(encoding="utf-8"))


def first_correct_rank(question: dict, passages: list) -> int | None:
    """The position of the first passage from the right document that states the fact."""
    for rank, passage in enumerate(passages, start=1):
        if passage.source == question["source"] and question["fact"] in passage.text:
            return rank
    return None


def retrieval_scores(questions: list[dict], search) -> dict[str, float]:
    ranks = [first_correct_rank(q, search(q["question"], q["role"])) for q in questions]
    total = len(ranks)
    return {
        "hit@1": sum(rank == 1 for rank in ranks) / total,
        "hit@5": sum(rank is not None and rank <= 5 for rank in ranks) / total,
        "mrr": sum(1 / rank for rank in ranks if rank) / total,
    }
