"""How to talk to an endpoint: request body, where the answer is in the response, refusal phrases."""

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from rag_eval.errors import EvalError

QUESTION_MARKER = "{question}"


class EndpointConfig(BaseModel):
    """Defaults match the demo endpoint. A config file overrides any field."""

    model_config = ConfigDict(extra="forbid")

    # Any JSON value. Every string in it has "{question}" replaced by the question.
    request_body: Any = {"question": QUESTION_MARKER}
    # Dotted paths into the JSON response. A number indexes a list: "data.items.0.text".
    answer_path: str = "answer"
    sources_path: str | None = "sources"
    # When the sources are objects, the key that holds the source name.
    source_key: str | None = None
    # A boolean at this path decides refusal. If it is absent or not a boolean, the phrases decide.
    refused_path: str | None = "refused"
    refusal_phrases: list[str] = [
        "i can't answer",
        "i cannot answer",
        "i don't know",
        "i do not know",
        "not able to answer",
    ]
    timeout_seconds: float = 10.0

    @field_validator("timeout_seconds")
    @classmethod
    def _positive(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("must be greater than 0")
        return value


def load_config(path: Path | None) -> EndpointConfig:
    if path is None:
        return EndpointConfig()
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise EvalError(f"Cannot read the config file {path}: {exc.strerror or exc}") from exc
    except yaml.YAMLError as exc:
        raise EvalError(f"The config file {path} is not valid YAML: {exc}") from exc
    if raw is None:
        return EndpointConfig()
    if not isinstance(raw, dict):
        raise EvalError(f"The config file {path} must be a YAML mapping.")
    try:
        return EndpointConfig.model_validate(raw)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        raise EvalError(f"The config file {path} is not valid: {problems}") from exc
