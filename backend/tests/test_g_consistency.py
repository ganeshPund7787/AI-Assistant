"""Test G: data consistency between SQLite, the uploads folder and ChromaDB."""

import json
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.routers import documents as documents_router
from app.services import chat_repository, document_repository, document_storage, vector_store_service
from tests.helpers import BANK_TEXT, CAT_TEXT

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_G1_metadata_matches_files_on_disk(api, client):
    """Every document -> its SQLite size and type match the stored file"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    api.ingest("bank.txt", BANK_TEXT.encode())
    for document in client.get("/api/documents").json()["documents"]:
        path = document_storage.UPLOAD_DIR / document["stored_filename"]
        assert path.is_file()
        assert path.stat().st_size == document["file_size"]
        assert path.suffix == f".{document['file_type']}"
        assert path.stem == document["document_id"]


def test_G2_vectors_belong_to_the_right_document(api, client):
    """All vectors -> each belongs to a known document with the correct file name"""
    names = {api.ingest("cats.txt", CAT_TEXT.encode()): "cats.txt", api.ingest("bank.txt", BANK_TEXT.encode()): "bank.txt"}
    stored = api.vectors()
    assert stored["ids"]
    for vector_id, metadata in zip(stored["ids"], stored["metadatas"]):
        assert metadata["document_id"] in names
        assert vector_id.startswith(metadata["document_id"])
        assert metadata["source_filename"] == names[metadata["document_id"]]


def test_G3_delete_removes_record_file_and_vectors(api, client):
    """Delete one document -> its record, file and vectors are gone, the other is untouched"""
    cats = api.ingest("cats.txt", CAT_TEXT.encode())
    bank = api.ingest("bank.txt", BANK_TEXT.encode())
    bank_vectors = len(api.vectors(bank)["ids"])
    assert client.delete(f"/api/documents/{cats}").status_code == 200
    assert api.vectors(cats)["ids"] == []
    assert not (document_storage.UPLOAD_DIR / f"{cats}.txt").exists()
    assert document_repository.get_document(cats) is None
    assert len(api.vectors(bank)["ids"]) == bank_vectors
    assert (document_storage.UPLOAD_DIR / f"{bank}.txt").exists()


def test_G4_restart_keeps_documents_and_search(api, client):
    """Restart the app -> documents listed and search still finds them"""
    document_id = api.ingest("cats.txt", CAT_TEXT.encode())
    before = client.get("/api/documents").json()
    vector_store_service._get_store.cache_clear()  # forces ChromaDB to reopen from disk
    with TestClient(app) as restarted:
        assert restarted.get("/api/documents").json() == before
        results = restarted.post("/api/search", json={"query": "tabby cat"}).json()["results"]
        assert results and results[0]["document_id"] == document_id


def test_G5_data_survives_a_new_process(api):
    """A separate Python process opens the same folders -> sees the document and its vectors"""
    document_id = api.ingest("cats.txt", CAT_TEXT.encode())
    expected_vectors = len(api.vectors(document_id)["ids"])
    script = f"""
import json
from pathlib import Path
from app.services import document_repository as r, vector_store_service as v
r.DATA_DIR = Path({str(document_repository.DATA_DIR)!r})
r.DB_PATH = Path({str(document_repository.DB_PATH)!r})
v.CHROMA_DIR = Path({str(vector_store_service.CHROMA_DIR)!r})
docs = r.list_documents()
print(json.dumps({{"documents": [d["document_id"] for d in docs], "vectors": v._collection().count()}}))
"""
    done = subprocess.run(
        [sys.executable, "-c", script], cwd=BACKEND_DIR, capture_output=True, text=True, timeout=120
    )
    assert done.returncode == 0, done.stderr[-500:]
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["documents"] == [document_id]
    assert result["vectors"] == expected_vectors


def test_G6_old_upload_is_imported_at_start(client):
    """A file already in the uploads folder without a record -> imported when the app starts"""
    document_storage.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    legacy_id = str(uuid.uuid4())
    (document_storage.UPLOAD_DIR / f"{legacy_id}.txt").write_text("An older upload.", encoding="utf-8")
    with TestClient(app) as restarted:
        ids = [d["document_id"] for d in restarted.get("/api/documents").json()["documents"]]
    assert legacy_id in ids


def test_G7_status_follows_processing(api, client):
    """Status goes uploaded -> processed after embedding"""
    document_id = api.upload_ok("cats.txt", CAT_TEXT.encode())
    status_of = lambda: client.get(f"/api/documents/{document_id}").json()["document"]["processing_status"]
    assert status_of() == "uploaded"
    api.embed(document_id)
    assert status_of() == "processed"


def test_G8_chat_messages_are_removed_with_session(api, client):
    """Delete a session -> its rows are gone from SQLite (foreign key cascade or explicit delete)"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    session_id = api.new_session()
    api.say(session_id, "tabby cat")
    client.delete(f"/api/chat/sessions/{session_id}")
    with document_repository.get_connection() as connection:
        left = connection.execute("SELECT COUNT(*) FROM chat_messages").fetchone()[0]
    assert left == 0


def test_G9_message_for_unknown_session_is_rejected_by_database(client):
    """Insert a message for a session that does not exist -> refused (foreign keys are on)"""
    with pytest.raises(HTTPException) as error:
        chat_repository.add_exchange(str(uuid.uuid4()), "q", "a")
    assert error.value.status_code == 500


def test_G10_failed_vector_delete_keeps_the_record(api, client, monkeypatch):
    """Vector deletion fails -> 500, record and file stay, the delete can be retried"""
    document_id = api.ingest("cats.txt", CAT_TEXT.encode())
    real_delete = documents_router.delete_document_vectors

    def broken(_):
        raise HTTPException(500, "Could not delete the document vectors.")

    monkeypatch.setattr(documents_router, "delete_document_vectors", broken)
    assert client.delete(f"/api/documents/{document_id}").status_code == 500
    assert client.get(f"/api/documents/{document_id}").status_code == 200
    assert (document_storage.UPLOAD_DIR / f"{document_id}.txt").exists()

    monkeypatch.setattr(documents_router, "delete_document_vectors", real_delete)
    assert client.delete(f"/api/documents/{document_id}").status_code == 200
    assert api.vectors(document_id)["ids"] == []


@pytest.mark.xfail(
    strict=True,
    reason="ISSUE-2: POST /extract sets status 'processed' although no vectors exist, so the UI shows Ready",
)
def test_G11_extract_alone_does_not_mark_document_ready(api, client):
    """Extract text without embedding -> status must stay 'uploaded' (it becomes 'processed' today)"""
    document_id = api.upload_ok("cats.txt", CAT_TEXT.encode())
    client.post(f"/api/documents/{document_id}/extract")
    assert client.get(f"/api/documents/{document_id}").json()["document"]["processing_status"] == "uploaded"
