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


def _distance_space(collection) -> str | None:
    try:
        return collection.configuration_json["hnsw"]["space"]
    except Exception:
        return None


def _where(document_ids: list[str] | None) -> dict | None:
    """Chroma metadata filter on the "document_id" stored with every chunk."""
    if not document_ids:
        return None
    if len(document_ids) == 1:
        return {"document_id": document_ids[0]}
    return {"document_id": {"$in": document_ids}}


def documents_without_vectors(document_ids: list[str]) -> list[str]:
    """The IDs from the list that have no stored vectors at all."""
    try:
        collection = _collection()
        return [
            document_id
            for document_id in document_ids
            if not collection.get(
                where={"document_id": document_id}, limit=1, include=[]
            )["ids"]
        ]
    except Exception:
        logger.exception("Could not check the stored vectors")
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Could not check the document vectors.",
        ) from None


def search_vectors(
    query_embedding: list[float], top_k: int, document_ids: list[str] | None = None
) -> list[dict]:
    """Return the closest chunks, best match first. Empty if nothing is stored.

    With document_ids, only chunks of those documents are searched.
    """
    where = _where(document_ids)
    try:
        collection = _collection()
        if where is None:
            matching = collection.count()
        else:
            matching = len(collection.get(where=where, include=[])["ids"])
        if matching == 0:
            return []
        result = collection.query(
            query_embeddings=[query_embedding],
            n_results=min(top_k, matching),
            where=where,
            include=["documents", "metadatas", "distances"],
        )
        space = _distance_space(collection)
    except InvalidArgumentError as error:
        logger.exception("Chroma rejected the search")
        if "dimension" in str(error).lower():
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Query embedding dimensions do not match the stored vectors. "
                "Re-embed all documents after changing the embedding settings.",
            ) from None
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Could not search the document vectors.",
        ) from None
    except Exception:
        logger.exception("Vector search failed")
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Could not search the document vectors.",
        ) from None

    rows = []
    for text, metadata, distance in zip(
        result["documents"][0], result["metadatas"][0], result["distances"][0]
    ):
        rows.append(
            {
                "chunk_text": text,
                "document_id": metadata.get("document_id", ""),
                "source_filename": metadata.get("source_filename", ""),
                "chunk_index": metadata.get("chunk_index", 0),
                "distance": distance,
                # Cosine distance = 1 - cosine similarity, so the conversion is exact.
                # For any other distance metric no reliable score is derived.
                "similarity_score": round(1 - distance, 4) if space == "cosine" else None,
            }
        )
    return rows