import logging
from uuid import UUID

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from pydantic import BaseModel

from app.services import document_repository as repository
from app.services.document_chunking import CHUNK_OVERLAP, CHUNK_SIZE, split_document
from app.services.document_extraction import extract_document
from app.services.document_storage import get_file_path, remove_files, save_document
from app.services.embedding_service import EMBEDDING_MODEL, embed_chunks
from app.services.vector_store_service import (
    COLLECTION_NAME,
    delete_document_vectors,
    store_embeddings,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/documents", tags=["documents"])


class UploadResponse(BaseModel):
    success: bool
    document_id: str
    filename: str
    file_size: int
    file_type: str
    message: str


class ExtractResponse(BaseModel):
    success: bool
    document_id: str
    filename: str
    file_type: str
    total_pages: int | None
    extracted_text: str
    character_count: int
    message: str


class ChunkItem(BaseModel):
    chunk_index: int
    chunk_text: str
    character_count: int


class ChunkResponse(BaseModel):
    success: bool
    document_id: str
    filename: str
    total_chunks: int
    chunk_size: int
    chunk_overlap: int
    chunks: list[ChunkItem]


class EmbeddingResponse(BaseModel):
    success: bool
    document_id: str
    filename: str
    total_chunks: int
    total_embeddings: int
    stored_vectors: int
    collection_name: str
    embedding_model: str
    embedding_dimensions: int
    message: str


class DocumentMetadata(BaseModel):
    document_id: str
    original_filename: str
    stored_filename: str
    file_type: str
    file_size: int
    uploaded_at: str
    processing_status: str


class DocumentListResponse(BaseModel):
    success: bool
    total: int
    documents: list[DocumentMetadata]


class DocumentResponse(BaseModel):
    success: bool
    document: DocumentMetadata


class DeleteResponse(BaseModel):
    success: bool
    document_id: str
    message: str


def _get_or_404(document_id: UUID) -> dict:
    document = repository.get_document(str(document_id))
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return document


# Plain "def" routes run in a thread pool, so disk and database I/O do not block.
@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
def upload_document(file: UploadFile = File(...)):
    document = save_document(file)
    stored_filename = f"{document['document_id']}.{document['file_type']}"
    try:
        repository.add_document(
            document_id=document["document_id"],
            original_filename=document["filename"],
            stored_filename=stored_filename,
            file_type=document["file_type"],
            file_size=document["file_size"],
        )
    except Exception:
        logger.exception("Could not save metadata for %s", stored_filename)
        # Do not leave a file behind without a database record.
        remove_files(stored_filename)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Could not save the document.",
        ) from None

    return UploadResponse(success=True, message="File uploaded successfully.", **document)


@router.get("", response_model=DocumentListResponse)
def list_documents():
    documents = repository.list_documents()
    return DocumentListResponse(success=True, total=len(documents), documents=documents)


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(document_id: UUID):
    return DocumentResponse(success=True, document=_get_or_404(document_id))


@router.delete("/{document_id}", response_model=DeleteResponse)
def delete_document(document_id: UUID):
    document = _get_or_404(document_id)
    # Vectors first, then the file, then the record. If a step fails, the record
    # stays, so the delete can be retried safely.
    delete_document_vectors(str(document_id))
    try:
        remove_files(document["stored_filename"])
    except OSError:
        logger.exception("Could not delete %s", document["stored_filename"])
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Could not delete the document.",
        ) from None

    repository.delete_document(str(document_id))
    return DeleteResponse(
        success=True,
        document_id=str(document_id),
        message="Document deleted successfully.",
    )


@router.post("/{document_id}/extract", response_model=ExtractResponse)
def extract_text(document_id: UUID):
    document = _get_or_404(document_id)
    path = get_file_path(document["stored_filename"])
    if not path.is_file():
        repository.set_status(str(document_id), "failed")
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document file not found.")

    try:
        text, total_pages = extract_document(path)
    except Exception:
        repository.set_status(str(document_id), "failed")
        raise

    repository.set_status(str(document_id), "processed")
    return ExtractResponse(
        success=True,
        document_id=str(document_id),
        filename=document["original_filename"],
        file_type=document["file_type"],
        total_pages=total_pages,
        extracted_text=text,
        character_count=len(text),
        message="Text extracted successfully.",
    )


def _load_chunks(document_id: UUID) -> tuple[dict, list]:
    """Find the document, extract its text and split it into chunks."""
    document = _get_or_404(document_id)
    path = get_file_path(document["stored_filename"])
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document file not found.")

    # Status is not changed here.
    text, _ = extract_document(path)
    chunks = split_document(text, str(document_id), document["original_filename"])
    return document, chunks


@router.post("/{document_id}/chunks", response_model=ChunkResponse)
def chunk_document(document_id: UUID):
    document, chunks = _load_chunks(document_id)
    return ChunkResponse(
        success=True,
        document_id=str(document_id),
        filename=document["original_filename"],
        total_chunks=len(chunks),
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        chunks=[
            ChunkItem(
                chunk_index=chunk.metadata["chunk_index"],
                chunk_text=chunk.page_content,
                character_count=chunk.metadata["character_count"],
            )
            for chunk in chunks
        ],
    )


@router.post("/{document_id}/embeddings", response_model=EmbeddingResponse)
def embed_document(document_id: UUID):
    try:
        document, chunks = _load_chunks(document_id)
        embedded = embed_chunks(chunks)
        stored = store_embeddings(str(document_id), embedded)
    except Exception:
        # Does nothing if the document does not exist.
        repository.set_status(str(document_id), "failed")
        raise

    repository.set_status(str(document_id), "processed")
    return EmbeddingResponse(
        success=True,
        document_id=str(document_id),
        filename=document["original_filename"],
        total_chunks=len(chunks),
        total_embeddings=len(embedded),
        stored_vectors=stored,
        collection_name=COLLECTION_NAME,
        embedding_model=EMBEDDING_MODEL,
        embedding_dimensions=len(embedded[0].embedding),
        message="Embeddings generated and stored successfully.",
    )