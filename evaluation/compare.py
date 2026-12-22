"""Compare search methods on the tuning questions. Run: python -m evaluation.compare"""
from evaluation.metrics import load_questions, retrieval_scores
from rag import config
from rag.agents import Router
from rag.documents import load_documents
from rag.embeddings import LocalEmbedder
from rag.search import MODES, SearchIndex


def main() -> None:
    embedder = LocalEmbedder()
    index = SearchIndex(load_documents(config.DOCUMENTS), embedder)
    router = Router(embedder)
    questions = [q for q in load_questions("dev") if q["kind"] == "answerable"]

    def show(name: str, search) -> None:
        s = retrieval_scores(questions, search)
        print(f"{name:18} hit@1 {s['hit@1']:.2f}  hit@5 {s['hit@5']:.2f}  MRR {s['mrr']:.2f}")

    for mode in MODES:
        show(mode, lambda q, role, mode=mode: index.search(q, role, mode=mode))
    show(
        "rerank + routing",
        lambda q, role: index.search(q, role, department=router.route(q, role).department),
    )


if __name__ == "__main__":
    main()
