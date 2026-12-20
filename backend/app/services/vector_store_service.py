import logging
from functools import lru_cache
from pathlib import Path

from chromadb.config import Settings
from chromadb.errors import InvalidArgumentError
from fastapi import HTTPException, status
from langchain_chroma import Chroma

from app.services.embedding_service import EmbeddedChunk

logger = logging.getLogger(__name__)

# Always backend/chroma_db, whatever folder the server is started from.
CHROMA_DIR = Path(__file__).resolve().parents[2] / "chroma_db"
COLLECTION_NAME = "knowledge_base"


@lru_cache(maxsize=1)
def _get_store() -> Chroma:
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    return Chroma(
        collection_name=COLLECTION_NAME,
        persist_directory=str(CHROMA_DIR),
        # Distance metric is fixed when the collection is created. Cosine is the
        # usual choice for text embeddings. Delete chroma_db/ to change it.
        collection_configuration={"hnsw": {"space": "cosine"}},
        client_settings=Settings(
            is_persistent=True,
            persist_directory=str(CHROMA_DIR),
            anonymized_telemetry=False,
        ),
    )


def _collection():
    # No embedding function is configured on purpose: vectors come from the Gemini
    # embedding service. Chroma's built-in default model must never be used.
    return _get_store()._collection


def _vector_id(document_id: str, chunk_index: int) -> str:
    return f"{document_id}_{chunk_index}"


def store_embeddings(document_id: str, items: list[EmbeddedChunk]) -> int:
    """Save vectors for one document. Re-running replaces the earlier vectors."""
    if not items:
        raise HTTPException(422, "There are no embeddings to store.")

    ids = [_vector_id(document_id, item.chunk_index) for item in items]
    try:
        collection = _collection()
        # Upsert first: if it fails, the document's previous vectors stay intact.
        collection.upsert(
            ids=ids,
            embeddings=[item.embedding for item in items],
            documents=[item.chunk_text for item in items],
            metadatas=[
                {
                    "document_id": item.document_id,
                    "chunk_index": item.chunk_index,
                    "source_filename": item.source_filename,
                    "character_count": len(item.chunk_text),
                }
                for item in items
            ],
        )
        # Remove leftovers if the document now has fewer chunks than before.
        existing = collection.get(where={"document_id": document_id}, include=[])
        stale = sorted(set(existing["ids"]) - set(ids))
        if stale:
            collection.delete(ids=stale)
    except InvalidArgumentError as error:
        if "dimension" not in str(error).lower():
            logger.exception("Chroma rejected the vectors for %s", document_id)
            raise HTTPException(
                status.HTTP_500_INTERNAL_SERVER_ERROR,
                "Could not store the document vectors.",
            ) from None
        logger.exception("Embedding dimensions do not match the collection")
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Embedding dimensions do not match the stored vectors. "
            "Re-embed all documents after changing the embedding settings.",
        ) from None
    except Exception:
        logger.exception("Could not store vectors for %s", document_id)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Could not store the document vectors.",
        ) from None

    return len(ids)


def delete_document_vectors(document_id: str) -> None:
    """Remove every vector of one document. Other documents are not touched."""
    try:
        _collection().delete(where={"document_id": document_id})
    except Exception:
        logger.exception("Could not delete vectors for %s", document_id)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Could not delete the document vectors.",
        ) from None