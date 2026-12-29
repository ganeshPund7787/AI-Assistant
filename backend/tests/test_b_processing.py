
"""Test B: extraction, chunking, embedding and storage in ChromaDB."""

from app.services.document_chunking import CHUNK_OVERLAP, CHUNK_SIZE
from tests.helpers import CAT_TEXT, FakeApiError, make_pdf

LONG_TEXT = " ".join(f"Sentence number {n} talks about topic {n} in some detail." for n in range(1, 120))


def test_B1_extract_txt(api, client):
    """Extract a TXT -> text equals the file content"""
    document_id = api.upload_ok("notes.txt", CAT_TEXT.encode())
    body = client.post(f"/api/documents/{document_id}/extract").json()
    assert body["extracted_text"] == CAT_TEXT
    assert body["total_pages"] is None
    assert body["character_count"] == len(CAT_TEXT)


def test_B2_extract_pdf_pages(api, client):
    """Extract a 2-page PDF -> both pages' text, page count 2"""
    document_id = api.upload_ok("two.pdf", make_pdf(["Alpha page text.", "Bravo page text."]))
    body = client.post(f"/api/documents/{document_id}/extract").json()
    assert body["total_pages"] == 2
    assert "Alpha page text." in body["extracted_text"]
    assert "Bravo page text." in body["extracted_text"]


def test_B3_extract_marks_status_processed(api, client):
    """Successful extraction -> status processed"""
    document_id = api.upload_ok("notes.txt", CAT_TEXT.encode())
    client.post(f"/api/documents/{document_id}/extract")
    assert client.get(f"/api/documents/{document_id}").json()["document"]["processing_status"] == "processed"


def test_B4_extract_blank_pdf_fails(api, client):
    """PDF without text -> 422 and status failed"""
    document_id = api.upload_ok("blank.pdf", make_pdf([""]))
    assert client.post(f"/api/documents/{document_id}/extract").status_code == 422
    assert client.get(f"/api/documents/{document_id}").json()["document"]["processing_status"] == "failed"


def test_B5_extract_corrupt_pdf_fails(api, client):
    """PDF with valid header/footer but broken body -> 422, not a crash"""
    document_id = api.upload_ok("broken.pdf", b"%PDF-1.4\nthis is garbage\n%%EOF\n")
    assert client.post(f"/api/documents/{document_id}/extract").status_code == 422


def test_B6_chunk_count_and_size(api, client):
    """A long text -> several chunks, none longer than the chunk size, numbered from 0"""
    document_id = api.upload_ok("long.txt", LONG_TEXT.encode())
    body = client.post(f"/api/documents/{document_id}/chunks").json()
    expected_minimum = len(LONG_TEXT) // CHUNK_SIZE
    assert body["total_chunks"] >= expected_minimum
    assert body["total_chunks"] <= 2 * (len(LONG_TEXT) // (CHUNK_SIZE - CHUNK_OVERLAP) + 1)
    assert [c["chunk_index"] for c in body["chunks"]] == list(range(body["total_chunks"]))
    assert all(0 < c["character_count"] <= CHUNK_SIZE for c in body["chunks"])


def test_B7_chunk_overlap(api, client):
    """Consecutive chunks -> the start of each chunk repeats the end of the previous one"""
    document_id = api.upload_ok("long.txt", LONG_TEXT.encode())
    chunks = [c["chunk_text"] for c in client.post(f"/api/documents/{document_id}/chunks").json()["chunks"]]
    assert len(chunks) > 2
    for previous, current in zip(chunks, chunks[1:]):
        start = current[:40]
        position = previous.rfind(start)
        assert position != -1, "next chunk does not start inside the previous chunk"
        assert len(previous) - position <= CHUNK_OVERLAP + 5


def test_B8_short_text_single_chunk(api, client):
    """A short text -> exactly one chunk"""
    document_id = api.upload_ok("short.txt", b"Only one short sentence here.")
    assert client.post(f"/api/documents/{document_id}/chunks").json()["total_chunks"] == 1


def test_B9_embeddings_stored(api, client, fake_embeddings):
    """Embed a document -> one vector per chunk, status processed"""
    document_id = api.upload_ok("long.txt", LONG_TEXT.encode())
    chunk_count = client.post(f"/api/documents/{document_id}/chunks").json()["total_chunks"]
    body = api.embed(document_id).json()
    assert body["total_chunks"] == body["total_embeddings"] == body["stored_vectors"] == chunk_count
    assert body["embedding_dimensions"] == fake_embeddings.DIMENSIONS
    assert len(api.vectors(document_id)["ids"]) == chunk_count
    assert client.get(f"/api/documents/{document_id}").json()["document"]["processing_status"] == "processed"


def test_B10_vector_metadata(api):
    """Stored vectors -> ids are <document_id>_<n> and metadata names the right document and file"""
    document_id = api.ingest("long.txt", LONG_TEXT.encode())
    stored = api.vectors(document_id)
    assert stored["ids"]
    for vector_id, metadata in zip(stored["ids"], stored["metadatas"]):
        assert vector_id == f"{document_id}_{metadata['chunk_index']}"
        assert metadata["document_id"] == document_id
        assert metadata["source_filename"] == "long.txt"
        assert metadata["character_count"] > 0


def test_B11_embedding_twice_does_not_duplicate(api):
    """Embed the same document twice -> same number of vectors"""
    document_id = api.ingest("long.txt", LONG_TEXT.encode())
    before = len(api.vectors(document_id)["ids"])
    assert api.embed(document_id).status_code == 200
    assert len(api.vectors(document_id)["ids"]) == before


def test_B12_embedding_failure_marks_failed(api, client, fake_embeddings):
    """Gemini embedding error 429 -> API 429, status failed, no vectors stored"""
    document_id = api.upload_ok("notes.txt", CAT_TEXT.encode())
    fake_embeddings.fail_with = FakeApiError(429, "RESOURCE_EXHAUSTED quota")
    assert api.embed(document_id).status_code == 429
    assert client.get(f"/api/documents/{document_id}").json()["document"]["processing_status"] == "failed"
    assert api.vectors(document_id)["ids"] == []


def test_B13_embedding_retry_after_failure(api, client, fake_embeddings):
    """Retry after a failed embedding -> works and status becomes processed"""
    document_id = api.upload_ok("notes.txt", CAT_TEXT.encode())
    fake_embeddings.fail_with = FakeApiError(500, "server error")
    assert api.embed(document_id).status_code == 502
    fake_embeddings.fail_with = None
    assert api.embed(document_id).status_code == 200
    assert client.get(f"/api/documents/{document_id}").json()["document"]["processing_status"] == "processed"


def test_B14_embedding_unknown_document(client):
    """Embed an unknown document id -> 404"""
    assert client.post("/api/documents/11111111-1111-4111-8111-111111111111/embeddings").status_code == 404