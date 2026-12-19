"""Measure the final system on the 50 held-out questions. Run: python -m evaluation.run"""
import json
import statistics
import time
from pathlib import Path

from evaluation.metrics import load_questions, retrieval_scores
from rag import config
from rag.agents import AGENTS
from rag.assistant import build_assistant
from rag.documents import load_documents
from rag.search import MODES


def share(values) -> float:
    values = list(values)
    return round(sum(values) / len(values), 3)


def main() -> None:
    assistant = build_assistant()
    documents = {doc.source: doc for doc in load_documents(config.DOCUMENTS)}
    questions = load_questions("test")
    by_kind = {k: [q for q in questions if q["kind"] == k] for k in ("answerable", "unknown", "restricted")}

    # Search quality for each method, on the questions that have an answer.
    retrieval = {
        mode: {
            name: round(value, 3)
            for name, value in retrieval_scores(
                by_kind["answerable"],
                lambda q, role, mode=mode: assistant.index.search(q, role, mode=mode),
            ).items()
        }
        for mode in MODES
    }

    # Every question, as every role, with every method. Roles are checked against the
    # document files, not against what the index says.
    checked = leaked = 0
    for question in questions + load_questions("dev"):
        for role in (agent.department.replace("company", "employee") for agent in AGENTS):
            for mode in MODES:
                for passage in assistant.index.search(question["question"], role, mode=mode):
                    checked += 1
                    leaked += role not in documents[passage.source].allowed_roles

    results, times = {}, []
    for question in questions:
        started = time.perf_counter()
        results[question["question"]] = assistant.ask(question["question"], question["role"])
        times.append((time.perf_counter() - started) * 1000)

    def outcomes(kind: str):
        return [(q, results[q["question"]]) for q in by_kind[kind]]

    answers = [result.answer for result in results.values()]
    report = {
        "embedding_model": assistant.index.embedder_name,
        "answered_by": assistant.answerer.name,
        "documents": len(documents),
        "chunks": assistant.index.chunk_count,
        "questions": {kind: len(items) for kind, items in by_kind.items()},
        "retrieval": retrieval,
        "routing_accuracy": share(
            r.agent == documents[q["source"]].department for q, r in outcomes("answerable")
        ),
        "answer_states_the_fact": share(q["fact"] in r.answer.text for q, r in outcomes("answerable")),
        "answer_cites_the_right_document": share(
            q["source"] in r.answer.citations for q, r in outcomes("answerable")
        ),
        "wrongly_refused": share(r.answer.refused for _, r in outcomes("answerable")),
        "refused_unknown": share(r.answer.refused for _, r in outcomes("unknown")),
        "refused_restricted": share(r.answer.refused for _, r in outcomes("restricted")),
        "restricted_passages_leaked": f"{leaked} of {checked} passages checked",
        "latency_ms": {
            "p50": round(statistics.median(times)),
            "p95": round(statistics.quantiles(times, n=20, method="inclusive")[18]),
        },
        "tokens_per_question": {
            "input": round(sum(a.input_tokens for a in answers) / len(answers)),
            "output": round(sum(a.output_tokens for a in answers) / len(answers)),
        },
    }
    text = json.dumps(report, indent=2)
    mode = "gemini" if config.GEMINI_API_KEY else "local"
    (Path(__file__).parent / f"results-{mode}.json").write_text(text + "\n", encoding="utf-8")
    print(text)

    print("\nMistakes:")
    for question in questions:
        result = results[question["question"]]
        wrong = (
            question["source"] not in result.answer.citations
            if question["kind"] == "answerable"
            else not result.answer.refused
        )
        if wrong or (question["kind"] == "answerable" and question["fact"] not in result.answer.text):
            print(f"- [{question['kind']}] {question['question']}\n    {result.answer.text} {result.answer.citations}")


if __name__ == "__main__":
    main()
