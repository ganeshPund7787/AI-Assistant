from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, field_validator

from app.routers.ask import AnswerSource
from app.routers.search import DEFAULT_TOP_K, MAX_TOP_K
from app.services.document_filter import DocumentFilter, resolve_document_filter
from app.services import chat_repository, chat_service

router = APIRouter(prefix="/api/chat", tags=["chat"])


class CreateSessionResponse(BaseModel):
    success: bool
    session_id: str
    message: str


class SessionSummary(BaseModel):
    session_id: str
    title: str
    created_at: str
    message_count: int


class SessionListResponse(BaseModel):
    success: bool
    total: int
    sessions: list[SessionSummary]


class MessageRequest(DocumentFilter):
    question: str = Field(max_length=2000)
    top_k: int = Field(default=DEFAULT_TOP_K, ge=1, le=MAX_TOP_K)

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("question must not be empty")
        return value


class MessageResponse(BaseModel):
    success: bool
    session_id: str
    question: str
    # The standalone question that was used to search the documents.
    retrieval_query: str
    answer: str
    sources: list[AnswerSource]
    total_sources: int
    # The documents that were searched. None means all of them.
    searched_document_ids: list[str] | None = None


class ChatMessage(BaseModel):
    message_id: int
    role: str
    content: str
    created_at: str


class HistoryResponse(BaseModel):
    success: bool
    session_id: str
    total_messages: int
    messages: list[ChatMessage]


class DeleteSessionResponse(BaseModel):
    success: bool
    session_id: str
    message: str


def _require_session(session_id: UUID) -> str:
    if not chat_repository.session_exists(str(session_id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat session not found.")
    return str(session_id)


# Plain "def" routes run in a thread pool, so blocking calls do not freeze the server.
@router.post(
    "/sessions", response_model=CreateSessionResponse, status_code=status.HTTP_201_CREATED
)
def create_session():
    return CreateSessionResponse(
        success=True,
        session_id=chat_repository.create_session(),
        message="Chat session created.",
    )


@router.get("/sessions", response_model=SessionListResponse)
def list_sessions():
    sessions = [
        SessionSummary(
            session_id=row["session_id"],
            title=(row["first_question"] or "New chat")[:60],
            created_at=row["created_at"],
            message_count=row["message_count"],
        )
        for row in chat_repository.list_sessions()
    ]
    return SessionListResponse(success=True, total=len(sessions), sessions=sessions)


@router.post("/sessions/{session_id}/messages", response_model=MessageResponse)
def send_message(session_id: UUID, request: MessageRequest):
    session = _require_session(session_id)
    # Checked before any Gemini call. A bad filter saves nothing in the chat.
    document_ids = resolve_document_filter(request.document_id, request.document_ids)
    result = chat_service.send_message(
        session, request.question, request.top_k, document_ids
    )
    return MessageResponse(
        success=True,
        session_id=session,
        question=request.question,
        retrieval_query=result["retrieval_query"],
        answer=result["answer"],
        sources=[AnswerSource(**source) for source in result["sources"]],
        total_sources=len(result["sources"]),
        searched_document_ids=document_ids,
    )


@router.get("/sessions/{session_id}/messages", response_model=HistoryResponse)
def get_history(session_id: UUID):
    session = _require_session(session_id)
    messages = chat_repository.get_all_messages(session)
    return HistoryResponse(
        success=True,
        session_id=session,
        total_messages=len(messages),
        messages=messages,
    )


@router.delete("/sessions/{session_id}", response_model=DeleteSessionResponse)
def delete_session(session_id: UUID):
    session = _require_session(session_id)
    chat_repository.delete_session(session)
    return DeleteSessionResponse(
        success=True, session_id=session, message="Chat session deleted."
    )