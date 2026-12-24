"""The test-set file: a YAML list of cases."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from rag_eval.errors import EvalError


class Case(BaseModel):
    # A misspelt key (for example `must_includ`) is an error, not a silently skipped check.
    model_config = ConfigDict(extra="forbid")

    question: str
    expected_sources: list[str] = []
    must_include: list[str] = []
    must_not_include: list[str] = []
    expect_refusal: bool = False

    @field_validator("question")
    @classmethod
    def _question_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be blank")
        return value

    @field_validator("expected_sources", "must_include", "must_not_include")
    @classmethod
    def _no_blank_items(cls, value: list[str]) -> list[str]:
        # A blank phrase is contained in every answer, so it would hide a mistake.
        if any(not item.strip() for item in value):
            raise ValueError("entries must not be blank")
        return value


def load_cases(path: Path) -> list[Case]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise EvalError(f"Cannot read the test file {path}: {exc.strerror or exc}") from exc
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise EvalError(f"The test file {path} is not valid YAML: {exc}") from exc
    if not isinstance(raw, list) or not raw:
        raise EvalError(f"The test file {path} must be a YAML list with at least one case.")
    cases: list[Case] = []
    for number, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise EvalError(f"Case {number} in {path} must be a mapping with a question.")
        try:
            cases.append(Case.model_validate(item))
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(str(p) for p in e['loc']) or 'case'}: {e['msg']}" for e in exc.errors()
            )
            raise EvalError(f"Case {number} in {path} is not valid: {problems}") from exc
    return cases
