"""HTTP service. It trusts only a signed token from the gateway, never a role in the request."""
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Annotated

import jwt
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.genai.errors import APIError
from httpx import HTTPError
from pydantic import BaseModel, Field, ValidationError

from rag.assistant import build_assistant

ISSUER, AUDIENCE = "role-aware-rag-gateway", "rag-service"
ROLES = {"employee", "hr", "finance", "engineering"}
log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    secret = os.getenv("JWT_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("Set JWT_SECRET to at least 32 characters")
    app.state.secret = secret
    app.state.assistant = build_assistant()
    yield


app = FastAPI(title="Role-aware RAG service", lifespan=lifespan)


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class Reply(BaseModel):
    answer: str
    refused: bool
    agent: str
    sources: list[str]
    answered_by: str


def current_role(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))],
) -> str:
    unauthorized = HTTPException(401, "Sign in again", {"WWW-Authenticate": "Bearer"})
    if credentials is None:
        raise unauthorized
    try:
        claims = jwt.decode(
            credentials.credentials,
            request.app.state.secret,
            algorithms=["HS256"],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["exp", "sub", "role"]},
        )
    except jwt.InvalidTokenError:
        raise unauthorized from None
    if claims["role"] not in ROLES:
        raise HTTPException(403, "This role can't use the assistant")
    return claims["role"]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/ask")
def ask(body: Question, role: Annotated[str, Depends(current_role)], request: Request) -> Reply:
    assistant = request.app.state.assistant
    started = time.perf_counter()
    try:
        result = assistant.ask(body.question, role)
    except (APIError, HTTPError, ValidationError) as error:
        log.error("model call failed: %s", type(error).__name__)
        raise HTTPException(503, "The assistant is unavailable. Try again shortly.") from None
    answer = result.answer
    # The question itself is not logged, because it can contain personal details.
    log.info(
        "ask role=%s agent=%s refused=%s sources=%s ms=%.0f tokens=%d/%d",
        role, result.agent, answer.refused, ",".join(answer.citations),
        (time.perf_counter() - started) * 1000, answer.input_tokens, answer.output_tokens,
    )
    return Reply(
        answer=answer.text,
        refused=answer.refused,
        agent=result.agent,
        sources=answer.citations,
        answered_by=assistant.answerer.name,
    )
