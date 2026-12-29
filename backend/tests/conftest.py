"""Shared test setup.

Every test gets its own empty uploads folder and SQLite file. ChromaDB uses one
temporary folder for the whole run and is emptied before each test. Gemini is
replaced by fakes, and the real Gemini classes are blocked, so a test can never
make a real (paid) API call and never touches your own data.
"""

import os
from collections import defaultdict

import pytest

os.environ.setdefault("GOOGLE_API_KEY", "test-key-not-used")
os.environ["CHAT_HISTORY_LIMIT"] = "10"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import (  # noqa: E402
    document_repository,
    document_storage,
    embedding_service,
    llm_service,
    vector_store_service,
)
from tests.helpers import FakeEmbeddings, FakeLLM  # noqa: E402


class _RealGeminiBlocked:
    def __init__(self, *args, **kwargs):
        raise AssertionError("A test tried to create a real Gemini client.")


@pytest.fixture(scope="session")
def chroma_dir(tmp_path_factory):
    path = tmp_path_factory.mktemp("chroma")
    vector_store_service.CHROMA_DIR = path
    vector_store_service._get_store.cache_clear()
    return path


@pytest.fixture(autouse=True)
def isolated_app(tmp_path, monkeypatch, chroma_dir):
    monkeypatch.setattr(document_storage, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(document_repository, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(document_repository, "DB_PATH", tmp_path / "data" / "documents.db")
    monkeypatch.setattr(embedding_service, "GoogleGenerativeAIEmbeddings", _RealGeminiBlocked)
    monkeypatch.setattr(llm_service, "ChatGoogleGenerativeAI", _RealGeminiBlocked)

    # Empty the shared vector collection before every test.
    collection = vector_store_service._collection()
    existing = collection.get(include=[])["ids"]
    if existing:
        collection.delete(ids=existing)
    yield


@pytest.fixture
def fake_embeddings(monkeypatch):
    fake = FakeEmbeddings()
    monkeypatch.setattr(embedding_service, "_get_client", lambda: fake)
    return fake


@pytest.fixture
def fake_llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(llm_service, "_get_llm", lambda: fake)
    return fake


@pytest.fixture
def client(fake_embeddings, fake_llm):
    # The "with" block runs the app start-up code, like uvicorn does.
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def api(client):
    """Small helpers on top of the test client."""

    class Api:
        def upload(self, name, data, content_type="application/octet-stream"):
            return client.post("/api/documents/upload", files={"file": (name, data, content_type)})

        def upload_ok(self, name, data):
            response = self.upload(name, data)
            assert response.status_code == 201, response.text
            return response.json()["document_id"]

        def embed(self, document_id):
            return client.post(f"/api/documents/{document_id}/embeddings")

        def ingest(self, name, data):
            document_id = self.upload_ok(name, data)
            response = self.embed(document_id)
            assert response.status_code == 200, response.text
            return document_id

        def search(self, query, **body):
            return client.post("/api/search", json={"query": query, **body})

        def ask(self, question, **body):
            return client.post("/api/ask", json={"question": question, **body})

        def new_session(self):
            response = client.post("/api/chat/sessions")
            assert response.status_code == 201
            return response.json()["session_id"]

        def say(self, session_id, question, **body):
            return client.post(
                f"/api/chat/sessions/{session_id}/messages", json={"question": question, **body}
            )

        def history(self, session_id):
            return client.get(f"/api/chat/sessions/{session_id}/messages")

        def vectors(self, document_id=None):
            collection = vector_store_service._collection()
            where = {"document_id": document_id} if document_id else None
            return collection.get(where=where, include=["metadatas"])

    return Api()


# ---- Test report: tests/report.md is rewritten after every run -----------------

_results = defaultdict(dict)


def pytest_runtest_logreport(report):
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        if hasattr(report, "wasxfail"):
            outcome = "KNOWN ISSUE" if report.skipped else "FAIL"
        else:
            outcome = "PASS" if report.passed else "BLOCKED" if report.skipped else "FAIL"
        _results[report.nodeid] = {
            "outcome": outcome,
            "error": getattr(report, "wasxfail", "")
            or ((str(report.longrepr).strip().splitlines() or [""])[-1][:200] if not report.passed else ""),
        }


def pytest_sessionfinish(session):
    rows = []
    for item in session.items:
        result = _results.get(item.nodeid)
        if not result:
            continue
        doc = (item.function.__doc__ or "").strip().replace("\n", " ")
        scenario, _, expected = doc.partition("->")
        test_id = item.name.split("_")[1] if item.name.count("_") > 1 else item.name
        rows.append((test_id, item.module.__name__.split(".")[-1], scenario.strip(), expected.strip(), result))
    if not rows:
        return
    passed = sum(1 for r in rows if r[4]["outcome"] == "PASS")
    failed = sum(1 for r in rows if r[4]["outcome"] == "FAIL")
    blocked = sum(1 for r in rows if r[4]["outcome"] == "BLOCKED")
    known = sum(1 for r in rows if r[4]["outcome"] == "KNOWN ISSUE")
    lines = [
        "# Automated test report",
        "",
        f"Total: {len(rows)} | Passed: {passed} | Failed: {failed} | Blocked: {blocked} | Known issues: {known}",
        "",
        "Gemini is mocked in these tests. They prove the application logic, not the quality of real Gemini answers.",
        "",
        "| ID | Area | Scenario | Expected | Status | Error |",
        "|---|---|---|---|---|---|",
    ]
    for test_id, area, scenario, expected, result in rows:
        error = result["error"].replace("|", "/")
        lines.append(f"| {test_id} | {area} | {scenario} | {expected} | {result['outcome']} | {error} |")
    try:
        (session.config.rootpath / "tests" / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass
