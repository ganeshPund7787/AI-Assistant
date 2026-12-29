"""Test C: semantic search and document filters."""

from tests.helpers import BANK_TEXT, CAT_TEXT

UNKNOWN = "11111111-1111-4111-8111-111111111111"


def test_C1_relevant_result_ranks_first(api):
    """Search for something in a document -> the best chunk is from that document"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    api.ingest("bank.txt", BANK_TEXT.encode())
    results = api.search("tabby cat striped coat").json()["results"]
    assert results[0]["source_filename"] == "cats.txt"
    assert "tabby" in results[0]["chunk_text"]


def test_C2_unrelated_query_scores_lower(api):
    """An unrelated query -> still returns the nearest chunks but with a much lower score"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    related = api.search("tabby cat striped coat").json()["results"][0]["similarity_score"]
    unrelated = api.search("quantum chromodynamics gluon").json()["results"][0]["similarity_score"]
    assert unrelated < related / 2


def test_C3_top_k_changes_result_count(api):
    """Different top_k -> that many results, capped by what is stored"""
    api.ingest("long.txt", (" ".join(f"Fact {n} about cats and topic {n}." for n in range(200))).encode())
    assert api.search("cats", top_k=1).json()["total_results"] == 1
    assert api.search("cats", top_k=3).json()["total_results"] == 3
    assert api.search("cats", top_k=20).json()["total_results"] <= 20


def test_C4_top_k_validation(api):
    """top_k 0 and 21 -> 422"""
    assert api.search("cats", top_k=0).status_code == 422
    assert api.search("cats", top_k=21).status_code == 422


def test_C5_blank_query_rejected(api):
    """Blank query -> 422"""
    assert api.search("   ").status_code == 422


def test_C6_empty_index(api):
    """Search with nothing indexed -> 200, no results, helpful message"""
    body = api.search("anything").json()
    assert body["total_results"] == 0
    assert "indexed" in body["message"]


def test_C7_filter_one_document(api):
    """document_id filter -> every result is from that document"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    bank = api.ingest("bank.txt", BANK_TEXT.encode())
    # The question matches the cats document best, so an ignored filter would show it.
    body = api.search("tabby cat striped coat purr", top_k=20, document_id=bank).json()
    assert body["total_results"] > 0
    assert {r["document_id"] for r in body["results"]} == {bank}
    assert body["searched_document_ids"] == [bank]


def test_C8_filter_multiple_documents(api):
    """document_ids filter -> results only from the chosen documents"""
    cats = api.ingest("cats.txt", CAT_TEXT.encode())
    bank = api.ingest("bank.txt", BANK_TEXT.encode())
    other = api.ingest("other.txt", b"Volcanoes erupt molten rock and ash.")
    # The question matches the excluded document best.
    body = api.search("volcanoes erupt molten rock ash", top_k=20, document_ids=[cats, bank]).json()
    assert body["total_results"] > 0
    assert {r["document_id"] for r in body["results"]} == {cats, bank}
    assert other not in {r["document_id"] for r in body["results"]}


def test_C9_filter_errors(api):
    """Unknown id, bad id, both fields, empty list -> 422, never silently ignored"""
    real = api.ingest("cats.txt", CAT_TEXT.encode())
    assert api.search("x", document_id=UNKNOWN).status_code == 422
    assert api.search("x", document_ids=[real, UNKNOWN]).status_code == 422
    assert api.search("x", document_id="nope").status_code == 422
    assert api.search("x", document_id=real, document_ids=[real]).status_code == 422
    assert api.search("x", document_ids=[]).status_code == 422


def test_C10_filter_on_not_indexed_document(api):
    """A document that was never embedded -> 409 naming the file"""
    raw = api.upload_ok("raw.txt", CAT_TEXT.encode())
    response = api.search("cats", document_id=raw)
    assert response.status_code == 409
    assert "raw.txt" in response.json()["detail"]


def test_C11_search_after_delete(api, client):
    """Delete a document -> its vectors are gone and search never returns it"""
    cats = api.ingest("cats.txt", CAT_TEXT.encode())
    api.ingest("bank.txt", BANK_TEXT.encode())
    assert client.delete(f"/api/documents/{cats}").status_code == 200
    assert api.vectors(cats)["ids"] == []
    results = api.search("tabby cat", top_k=20).json()["results"]
    assert cats not in {r["document_id"] for r in results}
    assert api.search("x", document_id=cats).status_code == 422


def test_C12_no_filter_still_works(api):
    """Old-style request without filter fields -> 200 and searched_document_ids is null"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    body = api.search("cat").json()
    assert body["success"] is True
    assert body["searched_document_ids"] is None
