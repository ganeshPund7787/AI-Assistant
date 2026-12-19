import logging

from fastapi import HTTPException, status
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

logger = logging.getLogger(__name__)

# Easy to change later. Both values are measured in characters.
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200

# Tried in order: page break, paragraph, line, sentence, word, character.
SEPARATORS = ["\f", "\n\n", "\n", ". ", "? ", "! ", " ", ""]


def _build_splitter() -> RecursiveCharacterTextSplitter:
    return RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        length_function=len,
        separators=SEPARATORS,
    )


def split_document(text: str, document_id: str, source_filename: str) -> list[Document]:
    """Split text into overlapping chunks. Each chunk carries its source metadata."""
    try:
        pieces = _build_splitter().split_text(text)
    except Exception:
        logger.exception("Chunking failed for %s", document_id)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Could not split the document into chunks.",
        ) from None

    # Page-break characters are only separators, so they are removed from the text.
    cleaned = (piece.replace("\f", "\n").strip() for piece in pieces)
    chunks = [
        Document(
            page_content=piece,
            metadata={
                "chunk_index": index,
                "character_count": len(piece),
                "document_id": document_id,
                "source_filename": source_filename,
            },
        )
        for index, piece in enumerate(p for p in cleaned if p)
    ]

    if not chunks:
        raise HTTPException(422, "The document contains no text to split.")
    return chunks