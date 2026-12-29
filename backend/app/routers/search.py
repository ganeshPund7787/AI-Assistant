from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator

from app.services.document_filter import DocumentFilter, resolve_document_filter
from app.services.retrieval_service import search_documents

router = APIRouter(prefix="/api", tags=["search"])

DEFAULT_TOP_K = 5
MAX_TOP_K = 20


class SearchRequest(DocumentFilter):
    query: str = Field(max_length=2000)
    top_k: int = Field(default=DEFAULT_TOP_K, ge=1, le=MAX_TOP_K)

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("query must not be empty")
        return value


class SearchResult(BaseModel):
    chunk_text: str
    document_id: str
    source_filename: str
    chunk_index: int
    # Cosine similarity (1 - cosine distance). Higher means more similar.
    similarity_score: float | None
    # Raw distance from ChromaDB. Lower means more similar.
    distance: float


class SearchResponse(BaseModel):
    success: bool
    query: str
    total_results: int
    results: list[SearchResult]
    message: str
    # The documents that were searched. None means all of them.
    searched_document_ids: list[str] | None = None


# A plain "def" route runs in a thread pool, so the blocking API calls do not
# freeze the server.
@router.post("/search", response_model=SearchResponse)
def search(request: SearchRequest):
    # Checked first, so a bad filter never costs a Gemini call.
    document_ids = resolve_document_filter(request.document_id, request.document_ids)
    results = search_documents(request.query, request.top_k, document_ids)
    return SearchResponse(
        success=True,
        query=request.query,
        total_results=len(results),
        results=[SearchResult(**result) for result in results],
        message=(
            "Search completed."
            if results
            else "No documents have been indexed yet. Embed a document first."
        ),
        searched_document_ids=document_ids,
    )