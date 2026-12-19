"""The whole flow for one question: search, check, route, answer."""
from dataclasses import dataclass

from google import genai
from google.genai import types

from rag import config
from rag.agents import Router
from rag.answers import REFUSAL, Answer, Answerer, GeminiAnswerer, QuoteAnswerer
from rag.documents import load_documents
from rag.embeddings import GeminiEmbedder, LocalEmbedder
from rag.search import Passage, SearchIndex


@dataclass(frozen=True)
class Result:
    agent: str
    answer: Answer
    passages: list[Passage]


class Assistant:
    def __init__(self, index: SearchIndex, router: Router, answerer: Answerer) -> None:
        self.index = index
        self.router = router
        self.answerer = answerer

    def ask(self, question: str, role: str) -> Result:
        passages = self.index.search(question, role)
        agent = self.router.route(question, role)
        if not passages or passages[0].score < config.MIN_SCORE:
            return Result(agent.department, Answer(REFUSAL), passages)
        return Result(agent.department, self.answerer.answer(question, agent, passages), passages)


def build_assistant() -> Assistant:
    """Use Gemini when a key is set, and the free local models when it isn't."""
    client = None
    if config.GEMINI_API_KEY:
        client = genai.Client(
            api_key=config.GEMINI_API_KEY, http_options=types.HttpOptions(timeout=30_000)
        )
    embedder = GeminiEmbedder(client) if client else LocalEmbedder()
    index = SearchIndex(load_documents(config.DOCUMENTS), embedder, config.QDRANT_URL)
    answerer = GeminiAnswerer(client) if client else QuoteAnswerer()
    return Assistant(index, Router(embedder), answerer)
