"""Search the documents that a role is allowed to read."""
import threading
import uuid
from contextlib import nullcontext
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
        # In-process Qdrant can't handle a search during a write. A Qdrant server can.
        self._lock = nullcontext() if url else threading.Lock()
        points = [point for document in documents for point in self.embed(document)]
        self._create(points)
        self.chunk_count = len(points)

    def embed(self, document: Document) -> list[models.PointStruct]:
        """Embed a document once. Its roles are stored next to every chunk."""
        texts = chunk_text(document.text, config.CHUNK_SIZE, config.CHUNK_OVERLAP)
        dense = self._embedder.embed_documents([document.title] * len(texts), texts)
        sparse = self._sparse.embed([f"{document.title}\n{text}" for text in texts])
        return [
            models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{document.source}#{number}")),
                vector={"dense": vector, "bm25": models.SparseVector(**keywords.as_object())},
                payload={
                    "source": document.source,
                    "title": document.title,
                    "text": text,
                    "department": document.department,
                    "allowed_roles": sorted(document.allowed_roles),
                },
            )
            for number, (text, vector, keywords) in enumerate(zip(texts, dense, sparse, strict=True))
        ]

    def _create(self, points: list[models.PointStruct]) -> None:
        if self._client.collection_exists(COLLECTION):
            self._client.delete_collection(COLLECTION)
        size = len(points[0].vector["dense"])
        self._client.create_collection(
            COLLECTION,
            vectors_config={"dense": models.VectorParams(size=size, distance=models.Distance.COSINE)},
            sparse_vectors_config={"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)},
        )
        self._client.upsert(COLLECTION, points, wait=True)

    def replace(self, source: str, points: list[models.PointStruct]) -> None:
        """Add the chunks of a document, removing any earlier version of it."""
        same_source = models.Filter(
            must=[models.FieldCondition(key="source", match=models.MatchValue(value=source))]
        )
        with self._lock:
            # The old version goes first, so a role that loses access loses it at once.
            self._client.delete(COLLECTION, models.FilterSelector(filter=same_source), wait=True)
            self._client.upsert(COLLECTION, points, wait=True)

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
            query = {"query": dense, "using": "dense"}
        else:
            keywords = next(iter(self._sparse.query_embed(question)))
            # The role filter is inside both searches. Text the role can't read is never
            # fetched, so it can't reach the reranker, the model or the answer.
            query = {
                "query": models.FusionQuery(fusion=models.Fusion.RRF),
                "prefetch": [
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
            }
        with self._lock:
            points = self._client.query_points(
                COLLECTION, **query, query_filter=allowed, limit=wanted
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
