"""The whole flow for one question: search, check, route, answer."""
import threading
from dataclasses import dataclass
from pathlib import Path

from google import genai
from google.genai import types

from rag import config
from rag.agents import Router
from rag.answers import REFUSAL, Answer, Answerer, GeminiAnswerer, QuoteAnswerer
from rag.documents import Document, load_documents
from rag.embeddings import GeminiEmbedder, LocalEmbedder
from rag.images import GeminiPictureReader, LocalPictureReader, PictureReader
from rag.search import Passage, SearchIndex
from rag.uploads import save


@dataclass(frozen=True)
class Result:
    agent: str
    answer: Answer
    passages: list[Passage]


class Assistant:
    def __init__(
        self,
        index: SearchIndex,
        router: Router,
        answerer: Answerer,
        pictures: PictureReader,
        uploads: Path | None = None,
    ) -> None:
        self.index = index
        self.router = router
        self.answerer = answerer
        self.pictures = pictures
        self._uploads = uploads
        self._upload_lock = threading.Lock()

    def add(self, document: Document) -> tuple[int, bool]:
        """Save and embed a document. Returns the chunk count and whether it replaced one."""
        if self._uploads is None:
            raise RuntimeError("This assistant was built without an uploads folder")
        # One at a time, so two uploads with the same title can't mix.
        with self._upload_lock:
            # Embed first: if that fails, nothing has been saved or changed.
            points = self.index.embed(document)
            replaced = save(document, self._uploads)
            self.index.replace(document.source, points)
            return len(points), replaced

    def ask(self, question: str, role: str) -> Result:
        passages = self.index.search(question, role)
        agent = self.router.route(question, role)
        if not passages or passages[0].score < config.MIN_SCORE:
            return Result(agent.department, Answer(REFUSAL), passages)
        return Result(agent.department, self.answerer.answer(question, agent, passages), passages)


def build_assistant(uploads: Path | None = None) -> Assistant:
    """Use Gemini when a key is set, and the free local models when it isn't."""
    documents = load_documents(config.DOCUMENTS)
    if uploads:
        documents += load_documents(uploads, prefix="uploads/")
    client = None
    if config.GEMINI_API_KEY:
        client = genai.Client(
            api_key=config.GEMINI_API_KEY, http_options=types.HttpOptions(timeout=30_000)
        )
    embedder = GeminiEmbedder(client) if client else LocalEmbedder()
    index = SearchIndex(documents, embedder, config.QDRANT_URL)
    answerer = GeminiAnswerer(client) if client else QuoteAnswerer()
    pictures = GeminiPictureReader(client) if client else LocalPictureReader()
    return Assistant(index, Router(embedder), answerer, pictures, uploads)
