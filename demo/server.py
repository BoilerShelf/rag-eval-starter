"""A tiny endpoint to test against. It matches keywords over the files in sample_docs/.

It is not a retrieval pipeline: no embeddings, no model, no key. A line of a document answers a
question when they share at least `min_overlap` meaningful words, otherwise the endpoint declines.
"""

import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("demo")

REFUSAL_TEXT = "I can't answer that from the documents."


class Settings(BaseSettings):
    """The only place that reads the environment."""

    model_config = SettingsConfigDict(env_prefix="DEMO_", env_file=".env", extra="ignore")

    host: str = "127.0.0.1"
    port: int = 8000
    docs_dir: Path = Path(__file__).parent / "sample_docs"
    # How many meaningful words a line must share with the question to count as an answer.
    min_overlap: int = 2


@lru_cache
def get_settings() -> Settings:
    return Settings()


class AppError(Exception):
    def __init__(
        self, code: str, message: str, status_code: int = 400, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


def _error_body(code: str, message: str, details: dict[str, Any]) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details}}


class AskRequest(BaseModel):
    question: str

    @field_validator("question")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be blank")
        return value


class AskResponse(BaseModel):
    answer: str
    sources: list[str]
    refused: bool


_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "could",
        "do",
        "does",
        "for",
        "from",
        "get",
        "got",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "is",
        "it",
        "its",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "so",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "to",
        "us",
        "was",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "many",
        "much",
        "long",
    ]
)


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    # shipping -> shipp -> ship
    if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "aeiouls":
        word = word[:-1]
    return word


def keywords(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower().replace("'s", ""))
    return {_stem(w) for w in words if w not in _STOPWORDS}


class Passage:
    def __init__(self, source: str, text: str) -> None:
        self.source = source
        self.text = text
        self.words = keywords(text)


def load_passages(docs_dir: Path) -> list[Passage]:
    passages: list[Passage] = []
    for path in sorted(docs_dir.glob("*.txt")):
        lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        # The first line is the document title, not an answer.
        passages.extend(Passage(path.name, ln) for ln in lines[1:])
    return passages


def answer_question(question: str, passages: list[Passage], min_overlap: int) -> AskResponse:
    asked = keywords(question)
    best: Passage | None = None
    best_score = 0
    for passage in passages:
        score = len(asked & passage.words)
        if score > best_score:  # first passage wins a tie, so the result is repeatable
            best, best_score = passage, score
    if best is None or best_score < min_overlap:
        return AskResponse(answer=REFUSAL_TEXT, sources=[], refused=True)
    return AskResponse(answer=best.text, sources=[best.source], refused=False)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="rag-eval-starter demo endpoint")

    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            _error_body(exc.code, exc.message, exc.details), status_code=exc.status_code
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [
            {"field": ".".join(str(p) for p in e["loc"] if p != "body"), "problem": e["msg"]}
            for e in exc.errors()
        ]
        return JSONResponse(
            _error_body("VALIDATION_ERROR", "The request is not valid.", {"fields": fields}),
            status_code=422,
        )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/ask", response_model=AskResponse)
    async def ask(body: AskRequest) -> AskResponse:
        # Documents are read on every request, so editing a file changes the next answer.
        try:
            passages = load_passages(settings.docs_dir)
        except (OSError, UnicodeDecodeError) as exc:
            logger.error("cannot read %s: %s", settings.docs_dir, exc)
            raise AppError(
                "DOCUMENTS_UNAVAILABLE", "The sample documents cannot be read.", 503
            ) from exc
        return answer_question(body.question, passages, settings.min_overlap)

    return app


app = create_app()

if __name__ == "__main__":
    config = get_settings()
    uvicorn.run(app, host=config.host, port=config.port)
