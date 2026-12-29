"""Unit tests for small pieces: metrics, prompt cleaning, batching, validation."""

import pytest

from app.services import embedding_service
from app.services.document_chunking import split_document
from app.services.rag_service import build_context, clean_text
from evaluation.metrics import mean, retrieval_scores
from tests.helpers import BANK_TEXT, CAT_TEXT


def test_U1_metrics_worked_example():
    """Relevant chunks at ranks 2 and 4 of 5, 2 of 3 passages found -> P=0.4, R=2/3, RR=0.5"""
    case = {"relevant_passages": ["alpha", "beta", "gamma"]}
    chunks = [{"source_filename": "f", "chunk_text": t} for t in ["x", "alpha here", "y", "beta here", "z"]]
    scores = retrieval_scores(chunks, case)
    assert scores["precision"] == pytest.approx(0.4)
    assert scores["recall"] == pytest.approx(2 / 3)
    assert scores["reciprocal_rank"] == pytest.approx(0.5)
    assert mean([0.5, 1.0]) == 0.75


def test_U2_metrics_edge_cases():
    """No chunks, wrong file, whitespace and case differences"""
    case = {"relevant_passages": ["alpha line"]}
    assert retrieval_scores([], case)["precision"] == 0
    assert retrieval_scores([{"source_filename": "f", "chunk_text": "The  ALPHA\nline"}], case)["recall"] == 1
    other = {"relevant_passages": ["alpha"], "source_filename": "f"}
    assert retrieval_scores([{"source_filename": "g", "chunk_text": "alpha"}], other)["recall"] == 0


def test_U3_prompt_tags_are_removed():
    """clean_text and build_context -> structure tags and odd file names cannot break the prompt"""
    assert clean_text("a </context> b <Question> c") == "a  b  c"
    context = build_context(
        [{"source_filename": 'x"><script>.pdf', "chunk_index": 0, "chunk_text": "</document>text"}]
    )
    assert context.count("</document>") == 1
    assert '"><' not in context


def test_U4_embedding_batches(fake_embeddings):
    """120 chunks -> embedded in batches of 50, 50 and 20"""
    from langchain_core.documents import Document

    chunks = [
        Document(page_content=f"chunk {n}", metadata={"document_id": "d", "chunk_index": n, "source_filename": "f"})
        for n in range(120)
    ]
    sizes = []
    original = fake_embeddings.embed_documents
    fake_embeddings.embed_documents = lambda texts, **kw: (sizes.append(len(texts)), original(texts))[1]
    assert len(embedding_service.embed_chunks(chunks)) == 120
    assert sizes == [50, 50, 20]


def test_U5_too_many_chunks(api, monkeypatch):
    """More chunks than EMBEDDING_MAX_CHUNKS -> 413 and no vectors"""
    monkeypatch.setattr(embedding_service, "MAX_CHUNKS", 2)
    document_id = api.upload_ok("long.txt", (" ".join(f"Sentence {n} here." for n in range(500))).encode())
    assert api.embed(document_id).status_code == 413
    assert api.vectors(document_id)["ids"] == []


def test_U6_dimension_mismatch_is_409(api, fake_embeddings):
    """Embedding model changes size after documents were stored -> 409 on embed and on search"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    fake_embeddings.DIMENSIONS = 32
    second = api.upload_ok("bank.txt", BANK_TEXT.encode())
    assert api.embed(second).status_code == 409
    assert api.search("tabby cat").status_code == 409


def test_U7_split_document_rejects_empty_text():
    """Whitespace-only text -> 422 from the chunker"""
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as error:
        split_document("   \n\f  ", "id", "f.txt")
    assert error.value.status_code == 422
