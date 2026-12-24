import shutil

import httpx
import pytest

from demo.server import REFUSAL_TEXT, Settings, create_app, keywords

from .conftest import SAMPLE_DOCS, serve


def ask(client: httpx.Client, question: str) -> dict:
    response = client.post("/ask", json={"question": question})
    assert response.status_code == 200
    return response.json()


@pytest.fixture
def make_client():
    """Start the demo app with the given settings and return a client for it."""
    stack = []

    def make(**settings) -> httpx.Client:
        settings.setdefault("docs_dir", SAMPLE_DOCS)
        cm = serve(create_app(Settings(**settings)))
        url = cm.__enter__()
        client = httpx.Client(base_url=url)
        stack.append((cm, client))
        return client

    yield make
    for cm, client in stack:
        client.close()
        cm.__exit__(None, None, None)


@pytest.fixture
def client(make_client):
    return make_client()


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_answers_from_the_matching_line_and_names_the_file(client):
    body = ask(client, "How many days do I have to return an item?")
    assert body == {
        "answer": "You have 30 days to return an item after it is delivered.",
        "sources": ["returns-policy.txt"],
        "refused": False,
    }


def test_declines_when_nothing_matches(client):
    assert ask(client, "What is the CEO's home address?") == {
        "answer": REFUSAL_TEXT,
        "sources": [],
        "refused": True,
    }


def test_one_shared_word_is_not_enough(client):
    assert ask(client, "Do you ship to Mexico?")["refused"] is True


def test_same_question_same_answer(client):
    q = "How long is the warranty on a tent?"
    assert ask(client, q) == ask(client, q)


def test_title_line_is_not_an_answer(client):
    assert ask(client, "Returns policy")["refused"] is True


def test_keywords_ignore_stopwords_and_simple_endings():
    assert keywords("Shipping ships shipped") == {"ship"}
    assert keywords("the days of a return") == {"day", "return"}


def test_min_overlap_setting_changes_the_decision(make_client):
    strict = make_client(min_overlap=4)
    assert ask(strict, "How many days do I have to return an item?")["refused"] is True


@pytest.mark.parametrize("body", [{}, {"question": "   "}, {"question": 5}])
def test_invalid_request_uses_the_error_shape(client, body):
    response = client.post("/ask", json=body)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR" and "fields" in error["details"]


def test_missing_folder_means_no_documents_so_everything_is_declined(make_client, tmp_path):
    gone = make_client(docs_dir=tmp_path / "missing")
    assert ask(gone, "How many days do I have to return an item?")["refused"] is True


@pytest.mark.parametrize(
    "make_bad", [lambda p: p.mkdir(), lambda p: p.write_bytes(b"\xff\xfe\x00bad")]
)
def test_unreadable_document_uses_the_error_shape(make_client, tmp_path, make_bad):
    make_bad(tmp_path / "bad.txt")  # a folder, or a file that is not UTF-8
    response = make_client(docs_dir=tmp_path).post("/ask", json={"question": "anything at all"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DOCUMENTS_UNAVAILABLE"


def test_documents_are_read_on_every_request(make_client, tmp_path):
    shutil.copytree(SAMPLE_DOCS, tmp_path / "docs")
    local = make_client(docs_dir=tmp_path / "docs")
    q = "How many days do I have to return an item?"
    assert "30 days" in ask(local, q)["answer"]
    path = tmp_path / "docs" / "returns-policy.txt"
    path.write_text(path.read_text().replace("30 days", "60 days"))
    assert "60 days" in ask(local, q)["answer"]


def test_a_tie_goes_to_the_first_file_and_first_line(make_client, tmp_path):
    (tmp_path / "b.txt").write_text("Title\nBlue cars park slowly.\n")
    (tmp_path / "a.txt").write_text("Title\nBlue cars drive fast.\nBlue cars sink.\n")
    body = ask(make_client(docs_dir=tmp_path), "blue cars")
    assert body["answer"] == "Blue cars drive fast." and body["sources"] == ["a.txt"]
