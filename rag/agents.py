"""Specialist agents, and the router that picks one for each question."""
from dataclasses import dataclass

from rag.embeddings import Embedder


@dataclass(frozen=True)
class Agent:
    department: str
    description: str
    instructions: str


AGENTS = (
    Agent(
        "company",
        "General policies for every employee: leave, expenses, remote work, insurance, training, "
        "performance reviews, joining, the office, passwords and data protection.",
        "You help every employee with company policies. Give the rule first, then any deadline.",
    ),
    Agent(
        "hr",
        "Confidential HR work: salary bands, pay reviews, bonuses, hiring, interviews, grievances, "
        "improvement plans and employees leaving.",
        "You help the HR team. Say who must approve a step when the passages mention it.",
    ),
    Agent(
        "finance",
        "Finance work: budgets, revenue forecasts, vendor payments, invoices, refunds, company "
        "cards and month-end accounting.",
        "You help the finance team. Copy amounts and dates exactly, and never round them.",
    ),
    Agent(
        "engineering",
        "Engineering work: incidents, deployments, APIs, databases, backups, code review and "
        "secrets.",
        "You help engineers. Give steps in the order they must be done.",
    ),
)


class Router:
    """Pick the agent whose description is closest in meaning to the question."""

    def __init__(self, embedder: Embedder) -> None:
        vectors = embedder.embed_documents(
            [agent.department for agent in AGENTS], [agent.description for agent in AGENTS]
        )
        self._embedder = embedder
        self._agents = list(zip(AGENTS, vectors, strict=True))

    def route(self, question: str, role: str) -> Agent:
        # Only agents this role can use are considered, so the choice never hints that
        # another department has an answer.
        usable = [(a, v) for a, v in self._agents if a.department in ("company", role)]
        query = self._embedder.embed_query(question)
        return max(usable, key=lambda pair: sum(x * y for x, y in zip(query, pair[1])))[0]
