"""Test E: conversational RAG and chat sessions."""

from fastapi.testclient import TestClient

from app.main import app
from app.services import chat_repository, chat_service
from tests.helpers import BANK_TEXT, CAT_TEXT, FakeApiError


def test_E1_create_session(api, client):
    """Create a session -> 201, listed with title 'New chat'"""
    session_id = api.new_session()
    sessions = client.get("/api/chat/sessions").json()["sessions"]
    assert [(s["session_id"], s["title"], s["message_count"]) for s in sessions] == [(session_id, "New chat", 0)]


def test_E2_first_question(api):
    """First question -> answer with sources, question not rewritten, two messages saved"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    session_id = api.new_session()
    body = api.say(session_id, "What coat does a tabby cat have?").json()
    assert "striped coat" in body["answer"]
    assert body["retrieval_query"] == "What coat does a tabby cat have?"
    assert body["total_sources"] > 0
    messages = api.history(session_id).json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"]


def test_E3_follow_up_is_rewritten(api, fake_llm):
    """Follow-up with 'its' -> rewritten into a standalone search query using the history"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    session_id = api.new_session()
    api.say(session_id, "Tell me about the tabby cat")
    body = api.say(session_id, "What does its forehead look like?").json()
    assert len(fake_llm.rewrite_calls) == 1
    assert "Tell me about the tabby cat" in fake_llm.rewrite_calls[0][1]
    assert body["retrieval_query"] != "What does its forehead look like?"
    assert "tabby" in body["retrieval_query"]


def test_E4_unrelated_new_question_and_history_order(api):
    """Unrelated question in the same chat -> still works, history alternates user/assistant"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    session_id = api.new_session()
    api.say(session_id, "Tell me about the tabby cat")
    api.say(session_id, "What does its forehead look like?")
    assert api.say(session_id, "Explain volcano eruption temperature").status_code == 200
    roles = [m["role"] for m in api.history(session_id).json()["messages"]]
    assert roles == ["user", "assistant"] * 3


def test_E5_history_survives_app_restart(api, client):
    """Restart the app (new start-up) -> same sessions and messages"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    session_id = api.new_session()
    api.say(session_id, "Tell me about the tabby cat")
    before = api.history(session_id).json()
    with TestClient(app) as restarted:
        after = restarted.get(f"/api/chat/sessions/{session_id}/messages").json()
        assert after == before
        assert len(restarted.get("/api/chat/sessions").json()["sessions"]) == 1


def test_E6_sessions_are_isolated(api, fake_llm):
    """Two sessions -> messages and history never mix"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    first, second = api.new_session(), api.new_session()
    api.say(first, "SECRET-ALPHA tabby cat coat")
    assert api.history(second).json()["messages"] == []
    api.say(second, "What do kittens do all day?")
    assert "SECRET-ALPHA" not in "".join(call[1] for call in fake_llm.calls[2:])
    assert len(api.history(first).json()["messages"]) == 2
    assert len(api.history(second).json()["messages"]) == 2


def test_E7_delete_session_keeps_documents(api, client):
    """Delete a session -> messages gone, 404 afterwards, documents and vectors untouched"""
    document_id = api.ingest("cats.txt", CAT_TEXT.encode())
    session_id = api.new_session()
    api.say(session_id, "Tell me about the tabby cat")
    vectors = len(api.vectors(document_id)["ids"])
    assert client.delete(f"/api/chat/sessions/{session_id}").status_code == 200
    assert api.history(session_id).status_code == 404
    assert client.get("/api/chat/sessions").json()["sessions"] == []
    assert client.get(f"/api/documents/{document_id}").status_code == 200
    assert len(api.vectors(document_id)["ids"]) == vectors


def test_E8_failed_answer_saves_nothing(api, fake_llm):
    """Gemini fails while answering -> error returned, chat history unchanged"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    session_id = api.new_session()
    api.say(session_id, "Tell me about the tabby cat")
    before = api.history(session_id).json()["messages"]
    fake_llm.fail_with = FakeApiError(429, "quota")
    assert api.say(session_id, "And its coat?").status_code == 429
    assert api.history(session_id).json()["messages"] == before


def test_E9_invalid_session_and_input(api):
    """Unknown session 404, malformed id 422, blank question 422"""
    unknown = "11111111-1111-4111-8111-111111111111"
    assert api.say(unknown, "hello").status_code == 404
    assert api.history("not-a-uuid").status_code == 422
    session_id = api.new_session()
    assert api.say(session_id, "   ").status_code == 422


def test_E10_history_limit(api, fake_llm):
    """Many messages -> the prompt contains at most CHAT_HISTORY_LIMIT history lines"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    session_id = api.new_session()
    for number in range(8):
        api.say(session_id, f"Question {number} about tabby cat coat")
    human = fake_llm.answer_calls[-1][1]
    history = human.split("<chat_history>")[1].split("</chat_history>")[0]
    lines = [line for line in history.splitlines() if line.startswith(("User:", "Assistant:"))]
    assert len(lines) == chat_service.HISTORY_LIMIT
    assert "Question 7" not in history  # the current question is not part of the history


def test_E11_session_titles_and_order(api, client):
    """Titles are the first question cut to 60 characters, newest session first"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    first = api.new_session()
    api.say(first, "tabby " + "x" * 100)
    second = api.new_session()
    sessions = client.get("/api/chat/sessions").json()["sessions"]
    assert [s["session_id"] for s in sessions] == [second, first]
    assert len(sessions[1]["title"]) == 60 and sessions[1]["title"].startswith("tabby")


def test_E12_follow_up_with_document_filter(api, fake_llm):
    """Filter active during a follow-up -> both answers use only the chosen document"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    bank = api.ingest("bank.txt", BANK_TEXT.encode())
    session_id = api.new_session()
    first = api.say(session_id, "Tell me about a loan and the tabby cat", document_id=bank).json()
    second = api.say(session_id, "What about its interest?", document_id=bank).json()
    for body in (first, second):
        assert body["total_sources"] > 0
        assert {s["document_id"] for s in body["sources"]} == {bank}
        assert body["searched_document_ids"] == [bank]
    assert len(fake_llm.rewrite_calls) == 1


def test_E13_bad_filter_saves_nothing_and_skips_gemini(api, fake_llm):
    """Unknown document filter in chat -> 422, nothing saved, Gemini not called"""
    session_id = api.new_session()
    response = api.say(session_id, "hello", document_id="11111111-1111-4111-8111-111111111111")
    assert response.status_code == 422
    assert api.history(session_id).json()["messages"] == []
    assert fake_llm.calls == []


def test_E14_database_failure_is_clean(api, monkeypatch):
    """SQLite fails when a chat request starts -> 500 with a generic message, no SQL text leaked"""
    api.ingest("cats.txt", CAT_TEXT.encode())
    session_id = api.new_session()
    import sqlite3

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(chat_repository, "get_connection", broken)
    response = api.say(session_id, "tabby")
    assert response.status_code == 500
    assert "disk I/O" not in response.text
