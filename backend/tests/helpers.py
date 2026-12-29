"""Fake Gemini clients and small file builders used by the automated tests.

Nothing here calls the network. The fakes are deterministic, so a failing test
points at the application code and not at the model.
"""

import re
import zlib

from langchain_core.messages import AIMessage

from app.services import embedding_service, llm_service

# The real client factories, saved before any test replaces them with fakes.
REAL_GET_CLIENT = embedding_service._get_client
REAL_GET_LLM = llm_service._get_llm

STOPWORDS = {
    "the", "a", "an", "is", "are", "of", "to", "and", "in", "on", "for", "what", "which",
    "who", "how", "does", "do", "it", "its", "that", "this", "with", "about", "from", "by",
}


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS]


class FakeApiError(Exception):
    """Looks like a Gemini error: the services read the `code` attribute."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


class FakeEmbeddings:
    """Hashes words into 64 buckets. Texts that share words get similar vectors."""

    DIMENSIONS = 64

    def __init__(self):
        self.document_calls = 0
        self.query_calls = 0
        self.fail_with: Exception | None = None

    def _vector(self, text: str) -> list[float]:
        vector = [0.001] * self.DIMENSIONS
        for word in words(text):
            vector[zlib.crc32(word.encode()) % self.DIMENSIONS] += 1.0
        return vector

    def embed_documents(self, texts, **kwargs):
        self.document_calls += 1
        if self.fail_with:
            raise self.fail_with
        return [self._vector(t) for t in texts]

    def embed_query(self, text, task_type=None, **kwargs):
        self.query_calls += 1
        if self.fail_with:
            raise self.fail_with
        return self._vector(text)


class FakeLLM:
    """Answers from the supplied context only, so orchestration can be tested.

    It records every prompt, so tests can check what reached "Gemini".
    """

    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.fail_with: Exception | None = None
        # When set, every answer call returns this text (simulates the model's choice).
        self.reply_override: str | None = None

    @property
    def answer_calls(self):
        return [c for c in self.calls if "rewrite a follow-up" not in c[0]]

    @property
    def rewrite_calls(self):
        return [c for c in self.calls if "rewrite a follow-up" in c[0]]

    def invoke(self, messages):
        from app.services.rag_service import NO_INFO_ANSWER

        system, human = messages[0].content, messages[1].content
        self.calls.append((system, human))
        if self.fail_with:
            raise self.fail_with

        question = re.search(r"<question>\n(.*?)\n</question>", human, re.S).group(1)
        if self.reply_override is not None and "rewrite a follow-up" not in system:
            return AIMessage(content=self.reply_override)
        if "rewrite a follow-up" in system:
            # Replaces "it" and "its" with the subject of the previous user message.
            previous = re.findall(r"User: (.*)", human)
            subject = previous[-1] if previous else ""
            return AIMessage(content=f"{question} (about: {subject})" if re.search(r"\b(it|its|that|they)\b", question, re.I) else question)

        context = re.search(r"<context>\n(.*?)\n</context>", human, re.S).group(1)
        question_words = set(words(question))
        best, best_score = "", 0
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", context):
            if sentence.startswith("<document") or sentence.startswith("</document"):
                continue
            score = len(question_words & set(words(sentence)))
            if score > best_score:
                best, best_score = sentence.strip(), score
        if best_score == 0:
            return AIMessage(content=NO_INFO_ANSWER)
        return AIMessage(content=f"According to the documents: {best}")


def make_pdf(pages: list[str]) -> bytes:
    """Builds a small valid PDF with one line of text per page."""
    objects: list[bytes] = []
    page_ids = [3 + 2 * i for i in range(len(pages))]
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    font_id = 3 + 2 * len(pages)
    for i, text in enumerate(pages):
        content_id = page_ids[i] + 1
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Contents {content_id} 0 R /Resources << /Font << /F1 {font_id} 0 R >> >> >>"
            ).encode()
        )
        safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 50 700 Td ({safe}) Tj ET".encode()
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


CAT_TEXT = (
    "Cats are small carnivorous mammals. A tabby cat has a striped coat with an M shape on "
    "its forehead. Cats purr when they are content, and purring can also signal stress. "
    "A kitten sleeps most of the day and wakes up to play."
)
BANK_TEXT = (
    "A bank offers a loan at a fixed interest rate for a fixed term. "
    "Borrowers repay the loan in monthly instalments. "
    "A stock represents part ownership of a company and may pay dividends."
)
