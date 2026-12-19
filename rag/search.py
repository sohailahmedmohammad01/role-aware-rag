"""Search the documents that a role is allowed to read."""
from dataclasses import dataclass

from fastembed import SparseTextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder
from qdrant_client import QdrantClient, models

from rag import config
from rag.chunking import chunk_text
from rag.documents import Document
from rag.embeddings import Embedder

COLLECTION = "chunks"
MODES = ("dense", "hybrid", "rerank")


@dataclass(frozen=True)
class Passage:
    source: str
    title: str
    text: str
    score: float


class SearchIndex:
    def __init__(self, documents: list[Document], embedder: Embedder, url: str = "") -> None:
        self._embedder = embedder
        self.embedder_name = embedder.name
        self._sparse = SparseTextEmbedding("Qdrant/bm25", cache_dir=config.MODEL_CACHE)
        self._reranker = TextCrossEncoder("Xenova/ms-marco-MiniLM-L-6-v2", cache_dir=config.MODEL_CACHE)
        self._client = QdrantClient(url=url) if url else QdrantClient(":memory:")
        self.chunk_count = self._build(documents)

    def _build(self, documents: list[Document]) -> int:
        rows = [
            (doc, text)
            for doc in documents
            for text in chunk_text(doc.text, config.CHUNK_SIZE, config.CHUNK_OVERLAP)
        ]
        titles, texts = [doc.title for doc, _ in rows], [text for _, text in rows]
        dense = self._embedder.embed_documents(titles, texts)
        sparse = list(self._sparse.embed(f"{title}\n{text}" for title, text in zip(titles, texts)))

        if self._client.collection_exists(COLLECTION):
            self._client.delete_collection(COLLECTION)
        self._client.create_collection(
            COLLECTION,
            vectors_config={
                "dense": models.VectorParams(size=len(dense[0]), distance=models.Distance.COSINE)
            },
            sparse_vectors_config={"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)},
        )
        self._client.upsert(
            COLLECTION,
            [
                models.PointStruct(
                    id=number,
                    vector={
                        "dense": dense[number],
                        "bm25": models.SparseVector(**sparse[number].as_object()),
                    },
                    payload={
                        "source": doc.source,
                        "title": doc.title,
                        "text": text,
                        "department": doc.department,
                        "allowed_roles": sorted(doc.allowed_roles),
                    },
                )
                for number, (doc, text) in enumerate(rows)
            ],
            wait=True,
        )
        return len(rows)

    def search(
        self,
        question: str,
        role: str,
        limit: int = config.TOP_K,
        mode: str = "rerank",
        department: str | None = None,
    ) -> list[Passage]:
        if not role:
            raise ValueError("role is required")
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")

        must = [models.FieldCondition(key="allowed_roles", match=models.MatchValue(value=role))]
        if department:
            must.append(
                models.FieldCondition(key="department", match=models.MatchValue(value=department))
            )
        allowed = models.Filter(must=must)
        wanted = config.CANDIDATES if mode == "rerank" else limit
        dense = self._embedder.embed_query(question)

        if mode == "dense":
            points = self._client.query_points(
                COLLECTION, query=dense, using="dense", query_filter=allowed, limit=wanted
            ).points
        else:
            keywords = next(iter(self._sparse.query_embed(question)))
            # The role filter is inside both searches. Text the role can't read is never
            # fetched, so it can't reach the reranker, the model or the answer.
            points = self._client.query_points(
                COLLECTION,
                prefetch=[
                    models.Prefetch(
                        query=dense, using="dense", filter=allowed, limit=config.CANDIDATES
                    ),
                    models.Prefetch(
                        query=models.SparseVector(**keywords.as_object()),
                        using="bm25",
                        filter=allowed,
                        limit=config.CANDIDATES,
                    ),
                ],
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                query_filter=allowed,
                limit=wanted,
            ).points

        passages = [
            Passage(p.payload["source"], p.payload["title"], p.payload["text"], p.score)
            for p in points
        ]
        if mode == "rerank" and passages:
            scores = self._reranker.rerank(question, [f"{p.title}\n{p.text}" for p in passages])
            passages = sorted(
                (Passage(p.source, p.title, p.text, score) for p, score in zip(passages, scores)),
                key=lambda p: p.score,
                reverse=True,
            )
        return passages[:limit]
