"""Retrieval metrics. Pure functions: no Gemini, no database, easy to check by hand."""

import re


def normalize(text: str) -> str:
    """Lowercase and collapse all whitespace, so line breaks in a PDF do not matter."""
    return re.sub(r"\s+", " ", text).strip().lower()


def passages_in_chunk(chunk: dict, case: dict) -> set[int]:
    """Indexes of the labelled passages that appear inside this chunk."""
    wanted_file = case.get("source_filename")
    if wanted_file and chunk["source_filename"] != wanted_file:
        return set()
    text = normalize(chunk["chunk_text"])
    return {
        index
        for index, passage in enumerate(case["relevant_passages"])
        if normalize(passage) in text
    }


def retrieval_scores(chunks: list[dict], case: dict) -> dict:
    """Score one question. `chunks` are the retrieved chunks, best match first.

    A chunk is relevant if it contains at least one labelled passage.
    """
    total_passages = len(case["relevant_passages"])
    covered: set[int] = set()
    relevant_flags: list[bool] = []
    for chunk in chunks:
        found = passages_in_chunk(chunk, case)
        relevant_flags.append(bool(found))
        covered |= found

    retrieved = len(chunks)
    # Precision@K: relevant chunks / chunks returned.
    precision = sum(relevant_flags) / retrieved if retrieved else 0.0
    # Recall@K: labelled passages found / labelled passages in total.
    recall = len(covered) / total_passages if total_passages else 0.0
    # Reciprocal rank: 1 / position of the first relevant chunk, 0 if there is none.
    reciprocal_rank = next(
        (1 / rank for rank, flag in enumerate(relevant_flags, start=1) if flag), 0.0
    )
    return {
        "retrieved": retrieved,
        "relevant_flags": relevant_flags,
        "passages_found": len(covered),
        "passages_total": total_passages,
        "precision": precision,
        "recall": recall,
        "reciprocal_rank": reciprocal_rank,
    }


def mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None