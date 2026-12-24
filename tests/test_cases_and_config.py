from pathlib import Path

import pytest

from rag_eval.cases import load_cases
from rag_eval.config import EndpointConfig, load_config
from rag_eval.errors import EvalError

from .conftest import SAMPLE_TESTS


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "t.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_sample_file_loads_twelve_cases():
    assert len(load_cases(SAMPLE_TESTS)) == 12


def test_defaults(tmp_path):
    (case,) = load_cases(write(tmp_path, '- question: "hi"\n'))
    assert case.expected_sources == [] and case.expect_refusal is False


@pytest.mark.parametrize(
    "text",
    [
        "",  # empty
        "question: hi\n",  # not a list
        "- just a string\n",
        "- {question: ''}\n",  # blank question
        "- {question: hi, must_includ: [x]}\n",  # misspelt key
        "- {question: hi, must_include: ['']}\n",  # blank phrase
        "- {question: hi, expect_refusal: maybe}\n",
        "- [unclosed\n",
    ],
)
def test_bad_test_files_give_a_clear_error(tmp_path, text):
    with pytest.raises(EvalError):
        load_cases(write(tmp_path, text))


def test_missing_test_file(tmp_path):
    with pytest.raises(EvalError, match="Cannot read"):
        load_cases(tmp_path / "nope.yaml")


def test_config_defaults_and_override(tmp_path):
    assert load_config(None) == EndpointConfig()
    cfg = load_config(write(tmp_path, "answer_path: data.reply\n"))
    assert cfg.answer_path == "data.reply" and cfg.sources_path == "sources"


@pytest.mark.parametrize("text", ["- a list\n", "answr_path: x\n", "timeout_seconds: 0\n"])
def test_bad_config_files(tmp_path, text):
    with pytest.raises(EvalError):
        load_config(write(tmp_path, text))
