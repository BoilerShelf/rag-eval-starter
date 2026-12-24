"""Posts each question to the endpoint and runs the checks on what comes back."""

from dataclasses import dataclass, field
from typing import Any

import httpx

from rag_eval.cases import Case
from rag_eval.checks import CheckResult, run_checks
from rag_eval.config import QUESTION_MARKER, EndpointConfig
from rag_eval.errors import EvalError


@dataclass
class CaseResult:
    case: Case
    answer: str = ""
    sources: list[str] = field(default_factory=list)
    refused: bool = False
    checks: list[CheckResult] = field(default_factory=list)
    # Set when the endpoint replied but the reply could not be read. The case then fails.
    error: str | None = None

    @property
    def passed(self) -> bool:
        return self.error is None and all(c.status != "fail" for c in self.checks)


class _Missing(Exception):
    pass


def extract(data: Any, path: str) -> Any:
    """Follow a dotted path. A number indexes a list, a name picks a key."""
    current = data
    for part in path.split("."):
        if isinstance(current, list):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                raise _Missing(path) from None
        elif isinstance(current, dict) and part in current:
            current = current[part]
        else:
            raise _Missing(path)
    return current


def build_body(template: Any, question: str) -> Any:
    if isinstance(template, str):
        return template.replace(QUESTION_MARKER, question)
    if isinstance(template, dict):
        return {key: build_body(value, question) for key, value in template.items()}
    if isinstance(template, list):
        return [build_body(value, question) for value in template]
    return template


def _read_sources(data: Any, config: EndpointConfig) -> list[str]:
    if config.sources_path is None:
        return []
    try:
        raw = extract(data, config.sources_path)
    except _Missing:
        # An endpoint that omits the field cites nothing. A wrong path shows up as failed source checks.
        return []
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError(f"sources at '{config.sources_path}' is not a list")
    names: list[str] = []
    for item in raw:
        if isinstance(item, dict):
            if config.source_key is None:
                raise ValueError("a source is an object, so set source_key in the config file")
            try:
                names.append(str(item[config.source_key]))
            except KeyError:
                raise ValueError(f"a source has no '{config.source_key}' key") from None
        else:
            names.append(str(item))
    return names


def _is_refusal(data: Any, answer: str, config: EndpointConfig) -> bool:
    if config.refused_path is not None:
        try:
            flag = extract(data, config.refused_path)
        except _Missing:
            flag = None
        if isinstance(flag, bool):
            return flag
    lowered = answer.casefold()
    return any(phrase.casefold() in lowered for phrase in config.refusal_phrases)


def _evaluate(case: Case, response: httpx.Response, config: EndpointConfig) -> CaseResult:
    result = CaseResult(case=case)
    if response.status_code >= 400:
        result.error = f"the endpoint returned HTTP {response.status_code}"
        return result
    try:
        data = response.json()
    except ValueError:
        result.error = "the response is not JSON"
        return result
    try:
        answer = extract(data, config.answer_path)
    except _Missing:
        result.error = f"no answer found at '{config.answer_path}' in the response"
        return result
    if not isinstance(answer, str):
        result.error = f"the value at '{config.answer_path}' is not text"
        return result
    try:
        sources = _read_sources(data, config)
    except ValueError as exc:
        result.error = str(exc)
        return result
    result.answer = answer
    result.sources = sources
    result.refused = _is_refusal(data, answer, config)
    result.checks = run_checks(case, answer, sources, result.refused)
    return result


def run_cases(
    cases: list[Case],
    endpoint: str,
    config: EndpointConfig,
    client: httpx.Client | None = None,
) -> list[CaseResult]:
    if not endpoint.startswith(("http://", "https://")):
        raise EvalError(f"The endpoint must start with http:// or https://, got '{endpoint}'.")
    owned = client is None
    http = client or httpx.Client()
    results: list[CaseResult] = []
    try:
        for case in cases:
            body = build_body(config.request_body, case.question)
            try:
                response = http.post(endpoint, json=body, timeout=config.timeout_seconds)
            except httpx.TransportError as exc:
                # No reply at all: nothing else will work either, so stop instead of failing every case.
                raise EvalError(
                    f"Cannot reach {endpoint}: {exc or type(exc).__name__}. Is the endpoint running?"
                ) from exc
            results.append(_evaluate(case, response, config))
    finally:
        if owned:
            http.close()
    return results
