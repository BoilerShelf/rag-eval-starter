# RAG Evaluation Starter: Test a RAG Chatbot Endpoint

[![CI](https://github.com/BoilerShelf/rag-eval-starter/actions/workflows/ci.yml/badge.svg)](https://github.com/BoilerShelf/rag-eval-starter/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A RAG evaluation harness in Python: write your questions, the sources each answer must cite and the claims it must never make in one YAML file, then run them against any RAG endpoint and get pass rates. It is for developers who want to test a RAG chatbot before they ship it.

Every check is deterministic, so a run costs nothing beyond calling your own endpoint and gives the same result each time. It needs no API key.

Need the full application? See [Verified RAG Delivery Kit](https://www.boilershelf.com/store/rag-starter-kits/verified-rag-delivery-kit?utm_source=github&utm_medium=readme&utm_campaign=rag-eval-starter).

## Example: RAG evaluation report
The run below is the sample test set against the demo endpoint. Four cases fail on purpose, each on a different check:

```text
Endpoint: http://localhost:8000/ask

#   Result  Failed checks     Question
--  ------  ----------------  ---------------------------------------------
1   PASS    -                 How many days do I have to return an item?
2   PASS    -                 How many business days until I get my refund?
3   PASS    -                 Can I get a refund on a sale item?
4   PASS    -                 Do you ship to Canada?
5   PASS    -                 How long does express shipping take?
6   PASS    -                 How long is the warranty on a tent?
7   PASS    -                 What is the CEO's home address?
8   PASS    -                 Do you ship to Mexico?
9   FAIL    sources           Can I return a gift card?
10  FAIL    required_content  How many days do I have to return an item?
11  FAIL    forbidden_claims  Do you ship to Canada?
12  FAIL    refusal           How do I make a warranty claim?

Why cases failed:
  9. sources: missing source shipping-policy.txt (cited: returns-policy.txt)
  10. required_content: answer lacks "60 days"
  11. forbidden_claims: answer contains "Canada"
  12. refusal: expected a refusal but the endpoint answered

Passed 8 of 12 (66.7%). Minimum pass rate 100.0%: BELOW MINIMUM.
Checks are fixed rules. Answers are not graded for quality.
```

## Features

- A test-set format for RAG: a YAML list of cases with `question`, `expected_sources`, `must_include`, `must_not_include` and `expect_refusal`.
- Four deterministic checks. No model is called to grade anything.
- A runner for any HTTP endpoint that takes a question and returns an answer and the sources it cites.
- A pass-rate threshold that can fail a build.

**Stack:** Python 3.12, FastAPI (demo endpoint), httpx, PyYAML, pytest.

## Quick start: run a RAG evaluation locally

Needs Python 3.12 or newer. No Docker, no API key.

```bash
git clone https://github.com/BoilerShelf/rag-eval-starter.git
cd rag-eval-starter
pip install -e .
python demo/server.py
python -m rag_eval run examples/tests.yaml --endpoint http://localhost:8000/ask
```

`python demo/server.py` keeps running, so run the last command in a second terminal. Use a virtual environment for `pip install` if your system asks for one. With [uv](https://docs.astral.sh/uv/) you can use `uv sync`, then `uv run python demo/server.py` and `uv run python -m rag_eval run ...`.

The sample set gives 8 passes out of 12 (66.7%), so the command ends with exit code 1: the default `--min-pass-rate` is `1.0`, and four sample cases fail on purpose. The full results are written to `results.json`.

## How it works: RAG test cases and checks

```text
examples/tests.yaml --> runner --POST {"question": "..."}--> your endpoint
                          ^                                        |
                          +-------- answer, sources, refused ------+
                          |
                          v
          four checks per case --> table, results.json, exit code
```

The runner posts each question as JSON and reads three things from the reply: the answer text, the names of the sources it cites, and whether the endpoint declined. A case passes when every check that applies to it passes.

| Check | Passes when | Applies when |
|---|---|---|
| `sources` | Every name in `expected_sources` is among the sources the answer cites | `expected_sources` is not empty |
| `required_content` | The answer contains every `must_include` phrase, ignoring case | `must_include` is not empty |
| `forbidden_claims` | The answer contains none of the `must_not_include` phrases, ignoring case | `must_not_include` is not empty |
| `refusal` | `expect_refusal` is true and the endpoint declined, or it is false and the endpoint answered | Always |

A test case looks like this:

```yaml
- question: "How many days do I have to return an item?"
  expected_sources: ["returns-policy.txt"]
  must_include: ["30 days"]
  must_not_include: ["60 days", "no returns"]

- question: "What is the CEO's home address?"
  expect_refusal: true
```

A misspelt key, a blank phrase or an empty file is an error with a message, not a silently skipped check. If the endpoint cannot be reached, or the test file or config file cannot be read, the runner prints one line and exits with code 2. If the endpoint answers with an error status or a reply the config cannot read, only that case fails, with the reason in the report.

The demo endpoint in `demo/server.py` has no retrieval stack. It splits the three text files in `demo/sample_docs/` into lines, picks the line that shares the most meaningful words with the question, and declines when fewer than two words match. Edit a file and the next answer changes, which is how you can watch a case start to fail.


## Use it on your own endpoint

The runner needs one URL that accepts a JSON `POST` and returns JSON. If your endpoint expects a different request body or returns a different shape, describe it in a config file. No code changes.

```bash
python -m rag_eval run my-tests.yaml --endpoint https://example.com/chat --config my-config.yaml
```

[`examples/config.example.yaml`](examples/config.example.yaml) lists every field with comments. The ones you will use most:

| Field | Default | Meaning |
|---|---|---|
| `request_body` | `{"question": "{question}"}` | The JSON sent. `{question}` is replaced in every string |
| `answer_path` | `answer` | Where the answer text is in the reply, as a dotted path |
| `sources_path`, `source_key` | `sources`, none | Where the cited sources are, and the key that holds the name when each source is an object |
| `refused_path` | `refused` | A true/false field. If it is missing, `refusal_phrases` decide |
| `refusal_phrases` | a short list | Phrases that mark a declined answer, ignoring case |

Source names are compared exactly, so `expected_sources` must use the same names your endpoint returns. The runner sends a JSON body and no other headers, so it cannot call an endpoint that needs a key or a login.

## Run RAG evaluation in CI

`--min-pass-rate` sets the lowest pass rate you accept, from `0` to `1`. The exit code is what a pipeline reads:

| Exit code | Meaning |
|---|---|
| 0 | The pass rate is at or above `--min-pass-rate` |
| 1 | The pass rate is below it |
| 2 | The runner could not run: bad arguments, an unreadable file, or an endpoint that could not be reached |

```bash
python -m rag_eval run tests.yaml --endpoint "$ENDPOINT" --min-pass-rate 0.9 --output results.json
```

`--output` (default `results.json`) holds every answer, the sources, and each check with its reason, so a failed build can be read afterwards.

## Tests

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

or `python -m pytest` after `pip install -e . pytest`. The tests start the demo endpoint on a free local port and run the real command against it. They need no key.

## What is not included

No model-graded scoring, no similarity scoring against reference answers, no PDF report, no web interface, and no history of past runs. Deterministic checks catch wrong sources and forbidden claims; they do not judge whether an answer is well written.

## Taking it further

To use this for real you would add: a test set written from your own documents, checks that judge answer quality, a record of runs over time, and a report someone outside the team can read.

## Free kit or full kit

| | This free kit | [Verified RAG Delivery Kit](https://www.boilershelf.com/store/rag-starter-kits/verified-rag-delivery-kit?utm_source=github&utm_medium=readme&utm_campaign=rag-eval-starter) |
|---|---|---|
| Interface | Command line | Next.js chat portal and admin panel |
| What it covers | Tests any RAG endpoint | A full RAG application with document ingestion and cited chat |
| Checks | Four fixed rules | Batch test suites with expected sources and forbidden claims |
| Report | Table in the terminal and a JSON file | Branded PDF acceptance report |
| Accounts | None | Admin and User roles; the Agency edition adds organisations |

The full kit column comes from its product page. Editions differ.

## FAQ
**Does it need an API key?**
No. The demo endpoint and every check run locally.

**Does it use an LLM to grade answers?**
No. The four checks are fixed rules, so results are repeatable. It does not judge whether an answer is well written.

**Can I test my own RAG chatbot?**
Yes. Point `--endpoint` at any URL that accepts a JSON `POST` and returns JSON, and describe its shape in a config file if it differs from the demo.

**Can I use it in a commercial project?**
Yes. It is MIT licensed.

## Learn more
- Guide: [RAG Evaluation Metrics: How to Test a RAG Chatbot Before You Ship It](https://www.boilershelf.com/articles/rag-evaluation-metrics-how-to-test-a-rag-chatbot-before-you-ship-it?utm_source=github&utm_medium=readme&utm_campaign=rag-eval-starter)
- Full application: [Verified RAG Delivery Kit](https://www.boilershelf.com/store/rag-starter-kits/verified-rag-delivery-kit?utm_source=github&utm_medium=readme&utm_campaign=rag-eval-starter) is paid source code for a RAG application with evaluation built in.
- All kits: [boilershelf.com](https://www.boilershelf.com/?utm_source=github&utm_medium=readme&utm_campaign=rag-eval-starter)

## Contributing
Bug reports and small fixes are welcome. Please open an issue before a large change.

## License

MIT. See [LICENSE](LICENSE).
