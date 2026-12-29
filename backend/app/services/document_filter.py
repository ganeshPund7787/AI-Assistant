from uuid import UUID

from fastapi import HTTPException, status
from pydantic import BaseModel, Field

from app.services import document_repository as repository
from app.services.vector_store_service import documents_without_vectors

MAX_FILTER_DOCUMENTS = 50


class DocumentFilter(BaseModel):
    """Optional fields added to the search, ask and chat requests.

    Send document_id for one document or document_ids for several, never both.
    Leave both out to search every document.
    """

    document_id: str | None = Field(default=None, max_length=64)
    document_ids: list[str] | None = Field(default=None, max_length=MAX_FILTER_DOCUMENTS)


def _invalid(message: str) -> HTTPException:
    return HTTPException(422, message)


def resolve_document_filter(
    document_id: str | None, document_ids: list[str] | None
) -> list[str] | None:
    """Check the filter and return the document IDs to search, or None for all.

    Nothing is ignored silently: every problem is an error that says what is wrong.
    """
    if document_id is not None and document_ids is not None:
        raise _invalid("Send either document_id or document_ids, not both.")
    if document_id is None and document_ids is None:
        return None

    raw = [document_id] if document_id is not None else document_ids
    if not raw:
        raise _invalid(
            "document_ids must contain at least one document ID. "
            "Leave it out to search all documents."
        )

    ids: list[str] = []
    for value in raw:
        try:
            normalized = str(UUID(value.strip()))
        except (ValueError, AttributeError):
            raise _invalid(f"Invalid document ID: {str(value)[:60]!r}.") from None
        if normalized not in ids:
            ids.append(normalized)

    documents = {id_: repository.get_document(id_) for id_ in ids}
    unknown = [id_ for id_, document in documents.items() if document is None]
    if unknown:
        raise _invalid(
            "Unknown document ID(s). They may have been deleted: " + ", ".join(unknown)
        )

    # A document that exists but has no vectors cannot return results.
    not_indexed = documents_without_vectors(ids)
    if not_indexed:
        names = ", ".join(documents[id_]["original_filename"] for id_ in not_indexed)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"These documents are not indexed yet: {names}. "
            "Index them first or remove them from the selection.",
        )
    return ids