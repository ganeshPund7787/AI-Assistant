import logging
import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv
from fastapi import HTTPException, status
from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings

# Reads backend/.env (or a parent folder's .env). Real environment variables win.
load_dotenv()

logger = logging.getLogger(__name__)

# Configuration. Model and dimensions can be changed from .env without code changes.
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "gemini-embedding-001")
EMBEDDING_DIMENSIONS = int(os.getenv("EMBEDDING_DIMENSIONS") or 0) or None
TASK_TYPE = "RETRIEVAL_DOCUMENT"
QUERY_TASK_TYPE = "RETRIEVAL_QUERY"
BATCH_SIZE = 50  # The Gemini API accepts at most 100 texts per request.
MAX_CHUNKS = int(os.getenv("EMBEDDING_MAX_CHUNKS") or 500)


@dataclass
class EmbeddedChunk:
    document_id: str
    chunk_index: int
    chunk_text: str
    source_filename: str
    embedding: list[float]


@lru_cache(maxsize=1)
def _get_client() -> GoogleGenerativeAIEmbeddings:
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "GOOGLE_API_KEY is not configured on the server.",
        )
    return GoogleGenerativeAIEmbeddings(
        model=EMBEDDING_MODEL,
        google_api_key=api_key,
        task_type=TASK_TYPE,
        output_dimensionality=EMBEDDING_DIMENSIONS,
        vertexai=False,  # Gemini Developer API, not Vertex AI
    )


def _error_code(error: BaseException | None) -> int | None:
    """Find an HTTP status code anywhere in the exception chain."""
    while error is not None:
        code = getattr(error, "code", None)
        if isinstance(code, int):
            return code
        error = error.__cause__ or error.__context__
    return None


def _to_http_error(error: Exception) -> HTTPException:
    code = _error_code(error)
    message = str(error).lower()
    if code == 429 or "resource_exhausted" in message or "quota" in message:
        return HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Gemini rate limit or quota reached. Wait a minute and try again.",
        )
    if code in (400, 401, 403) and ("api key" in message or "permission" in message):
        return HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "Gemini rejected the API key. Check GOOGLE_API_KEY.",
        )
    return HTTPException(
        status.HTTP_502_BAD_GATEWAY, "The embedding service returned an error."
    )


def embed_chunks(chunks: list[Document]) -> list[EmbeddedChunk]:
    """Embed document chunks. Returns one result per chunk, in the same order."""
    if not chunks:
        raise HTTPException(422, "There are no chunks to embed.")
    if len(chunks) > MAX_CHUNKS:
        raise HTTPException(
            413,
            f"The document has {len(chunks)} chunks; the limit is {MAX_CHUNKS}.",
        )

    client = _get_client()
    texts = [chunk.page_content for chunk in chunks]

    vectors: list[list[float]] = []
    try:
        for start in range(0, len(texts), BATCH_SIZE):
            vectors.extend(client.embed_documents(texts[start : start + BATCH_SIZE]))
    except HTTPException:
        raise
    except Exception as error:
        logger.exception("Gemini embedding request failed")
        raise _to_http_error(error) from None

    dimensions = {len(vector) for vector in vectors}
    if (
        len(vectors) != len(chunks)
        or len(dimensions) != 1
        or 0 in dimensions
        or (EMBEDDING_DIMENSIONS and dimensions != {EMBEDDING_DIMENSIONS})
    ):
        logger.error(
            "Bad embedding result: %d vectors for %d chunks, dimensions %s",
            len(vectors),
            len(chunks),
            sorted(dimensions),
        )
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "The embedding service returned unexpected results.",
        )

    return [
        EmbeddedChunk(
            document_id=chunk.metadata["document_id"],
            chunk_index=chunk.metadata["chunk_index"],
            chunk_text=chunk.page_content,
            source_filename=chunk.metadata["source_filename"],
            embedding=vector,
        )
        for chunk, vector in zip(chunks, vectors)
    ]


def embed_query(text: str) -> list[float]:
    """Embed one search question with the same model as the documents."""
    client = _get_client()
    try:
        # The task type is passed explicitly: the shared client is configured for
        # RETRIEVAL_DOCUMENT, and embed_query() would otherwise reuse that setting.
        vector = client.embed_query(text, task_type=QUERY_TASK_TYPE)
    except Exception as error:
        logger.exception("Gemini query embedding failed")
        raise _to_http_error(error) from None

    if not vector or (EMBEDDING_DIMENSIONS and len(vector) != EMBEDDING_DIMENSIONS):
        logger.error("Bad query embedding: %d dimensions", len(vector or []))
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "The embedding service returned unexpected results.",
        )
    return vector