from app.services.embedding_service import embed_query
from app.services.vector_store_service import search_vectors


def search_documents(
    query: str, top_k: int, document_ids: list[str] | None = None
) -> list[dict]:
    """Embed the question, then find the closest stored chunks.

    document_ids limits the search to those documents. None searches all of them.
    """
    query_embedding = embed_query(query)
    return search_vectors(query_embedding, top_k, document_ids)