from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator

from app.routers.search import DEFAULT_TOP_K, MAX_TOP_K
from app.services.document_filter import DocumentFilter, resolve_document_filter
from app.services.rag_service import answer_question

router = APIRouter(prefix="/api", tags=["ask"])


class AskRequest(DocumentFilter):
    question: str = Field(max_length=2000)
    top_k: int = Field(default=DEFAULT_TOP_K, ge=1, le=MAX_TOP_K)

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("question must not be empty")
        return value


class AnswerSource(BaseModel):
    document_id: str
    source_filename: str
    chunk_index: int
    similarity_score: float | None


class AskResponse(BaseModel):
    success: bool
    question: str
    answer: str
    sources: list[AnswerSource]
    total_sources: int
    # The documents that were searched. None means all of them.
    searched_document_ids: list[str] | None = None


# A plain "def" route runs in a thread pool, so the blocking API calls do not
# freeze the server.
@router.post("/ask", response_model=AskResponse)
def ask(request: AskRequest):
    # Checked first, so a bad filter never costs a Gemini call.
    document_ids = resolve_document_filter(request.document_id, request.document_ids)
    result = answer_question(request.question, request.top_k, document_ids)
    return AskResponse(
        success=True,
        question=request.question,
        answer=result["answer"],
        sources=[AnswerSource(**source) for source in result["sources"]],
        total_sources=len(result["sources"]),
        searched_document_ids=document_ids,
    )