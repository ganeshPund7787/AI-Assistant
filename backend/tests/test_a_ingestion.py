
"""Test A: document upload, validation, metadata and listing."""

from app.services import document_storage
from tests.helpers import CAT_TEXT, make_pdf

MB = 1024 * 1024


def test_A1_upload_valid_pdf(api, client):
    """Upload a valid PDF -> 201 with id, name, size and type pdf"""
    data = make_pdf(["Hello PDF world."])
    response = api.upload("report.pdf", data)
    body = response.json()
    assert response.status_code == 201
    assert body["filename"] == "report.pdf"
    assert body["file_type"] == "pdf"
    assert body["file_size"] == len(data)


def test_A2_upload_valid_txt(api):
    """Upload a valid TXT -> 201 and the file exists on disk under its id"""
    response = api.upload("notes.txt", CAT_TEXT.encode())
    assert response.status_code == 201
    stored = document_storage.UPLOAD_DIR / f"{response.json()['document_id']}.txt"
    assert stored.read_bytes() == CAT_TEXT.encode()


def test_A3_upload_empty_file(api):
    """Upload an empty file -> 400, nothing saved"""
    response = api.upload("empty.txt", b"")
    assert response.status_code == 400
    assert not list(document_storage.UPLOAD_DIR.glob("*"))


def test_A4_upload_unsupported_extension(api):
    """Upload a .docx file -> 415"""
    assert api.upload("letter.docx", b"PK\x03\x04 fake").status_code == 415


def test_A4b_upload_fake_pdf_content(api):
    """A .pdf file that is really plain text -> 415"""
    assert api.upload("fake.pdf", b"just some text").status_code == 415


def test_A4c_upload_binary_renamed_txt(api):
    """A binary file renamed to .txt -> 415"""
    assert api.upload("image.txt", bytes(range(0, 40)) * 5).status_code == 415


def test_A4d_upload_pdf_renamed_txt(api):
    """A real PDF renamed to .txt -> 415"""
    assert api.upload("sneaky.txt", make_pdf(["text"])).status_code == 415


def test_A5_upload_over_size_limit(api):
    """Upload 10 MB + 1 byte -> 413, nothing saved"""
    response = api.upload("big.txt", b"a" * (10 * MB + 1))
    assert response.status_code == 413
    assert not list(document_storage.UPLOAD_DIR.glob("*"))


def test_A5b_upload_exactly_size_limit(api):
    """Upload exactly 10 MB -> accepted"""
    assert api.upload("limit.txt", b"a" * (10 * MB)).status_code == 201


def test_A6_upload_same_document_twice(api, client):
    """Same file twice -> two separate records with different ids (no duplicate detection yet)"""
    first = api.upload_ok("same.txt", CAT_TEXT.encode())
    second = api.upload_ok("same.txt", CAT_TEXT.encode())
    assert first != second
    documents = client.get("/api/documents").json()["documents"]
    assert len(documents) == 2
    assert len(list(document_storage.UPLOAD_DIR.glob("*.txt"))) == 2


def test_A7_metadata_and_listing(api, client):
    """Uploaded documents appear in the list and by id with correct metadata -> fields match"""
    document_id = api.upload_ok("notes.txt", CAT_TEXT.encode())
    listing = client.get("/api/documents").json()
    assert listing["total"] == 1
    single = client.get(f"/api/documents/{document_id}").json()["document"]
    assert single == listing["documents"][0]
    assert single["original_filename"] == "notes.txt"
    assert single["file_size"] == len(CAT_TEXT.encode())
    assert single["processing_status"] == "uploaded"


def test_A8_filename_path_is_stripped(api, client):
    """A filename with folders ../../x.txt -> stored only as x.txt, nothing outside uploads"""
    document_id = api.upload_ok("../../evil/x.txt", CAT_TEXT.encode())
    assert client.get(f"/api/documents/{document_id}").json()["document"]["original_filename"] == "x.txt"
    assert [p.name for p in document_storage.UPLOAD_DIR.parent.rglob("x.txt")] == []


def test_A9_delete_document(api, client):
    """Delete a document -> record and file gone, second delete is 404"""
    document_id = api.upload_ok("notes.txt", CAT_TEXT.encode())
    assert client.delete(f"/api/documents/{document_id}").status_code == 200
    assert client.get(f"/api/documents/{document_id}").status_code == 404
    assert not list(document_storage.UPLOAD_DIR.glob("*"))
    assert client.delete(f"/api/documents/{document_id}").status_code == 404


def test_A10_invalid_document_id(client):
    """GET /api/documents/not-a-uuid -> 422"""
    assert client.get("/api/documents/not-a-uuid").status_code == 422


def test_A11_listing_is_newest_first(api, client):
    """Two uploads -> the newest one is listed first"""
    api.upload_ok("one.txt", b"first document")
    second = api.upload_ok("two.txt", b"second document")
    assert client.get("/api/documents").json()["documents"][0]["document_id"] == second