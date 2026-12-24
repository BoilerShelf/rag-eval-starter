import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI

from demo.server import Settings, create_app

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DOCS = ROOT / "demo" / "sample_docs"
SAMPLE_TESTS = ROOT / "examples" / "tests.yaml"
EXAMPLE_CONFIG = ROOT / "examples" / "config.example.yaml"


@contextmanager
def serve(app: FastAPI):
    """Run an app on a free local port in a thread, so tests make real HTTP calls."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("test server did not start")
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()


@pytest.fixture(scope="session")
def demo_url():
    with serve(create_app(Settings(docs_dir=SAMPLE_DOCS))) as url:
        yield url


@pytest.fixture
def closed_port_url():
    """A URL on a port where nothing listens."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return f"http://127.0.0.1:{port}/ask"
