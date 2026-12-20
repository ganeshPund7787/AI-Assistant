from app.services.embedding_service import embed_query
from app.services.vector_store_service import search_vectors


def search_documents(query: str, top_k: int) -> list[dict]:
    """Embed the question, then find the closest stored chunks."""
    query_embedding = embed_query(query)
    return search_vectors(query_embedding, top_k)