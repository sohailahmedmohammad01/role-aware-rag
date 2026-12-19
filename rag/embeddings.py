"""Turn text into vectors, either with a free local model or with Gemini."""
from typing import Protocol

from fastembed import TextEmbedding
from google import genai
from google.genai import types

from rag import config


class Embedder(Protocol):
    name: str

    def embed_documents(self, titles: list[str], texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class LocalEmbedder:
    name = "BAAI/bge-small-en-v1.5"

    def __init__(self) -> None:
        self._model = TextEmbedding(self.name, cache_dir=config.MODEL_CACHE)

    def embed_documents(self, titles: list[str], texts: list[str]) -> list[list[float]]:
        joined = [f"{title}\n{text}" for title, text in zip(titles, texts, strict=True)]
        return [vector.tolist() for vector in self._model.embed(joined)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()


class GeminiEmbedder:
    DIMENSIONS = 768
    BATCH = 50

    def __init__(self, client: genai.Client) -> None:
        self.name = config.GEMINI_EMBEDDING_MODEL
        self._client = client

    def _embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.BATCH):
            batch = texts[start : start + self.BATCH]
            result = self._client.models.embed_content(
                model=self.name,
                # One Content per text. A plain list of strings would return a single
                # combined vector with gemini-embedding-2.
                contents=[types.Content(parts=[types.Part(text=text)]) for text in batch],
                config=types.EmbedContentConfig(output_dimensionality=self.DIMENSIONS),
            )
            if len(result.embeddings or []) != len(batch):
                raise RuntimeError("Gemini did not return one vector for each text")
            vectors += [embedding.values for embedding in result.embeddings]
        return vectors

    # gemini-embedding-2 takes the task as a text prefix instead of a parameter.
    def embed_documents(self, titles: list[str], texts: list[str]) -> list[list[float]]:
        return self._embed(
            [f"title: {title} | text: {text}" for title, text in zip(titles, texts, strict=True)]
        )

    def embed_query(self, text: str) -> list[float]:
        return self._embed([f"task: search result | query: {text}"])[0]
