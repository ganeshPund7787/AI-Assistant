import logging
from pathlib import Path

from fastapi import HTTPException, status
from pypdf import PdfReader

logger = logging.getLogger(__name__)

# Form feed: the standard page-break character.
PAGE_SEPARATOR = "\f"


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(422, detail)


def _extract_pdf(path: Path) -> tuple[str, int]:
    try:
        reader = PdfReader(path)
        # Some PDFs are encrypted with an empty password and can still be read.
        if reader.is_encrypted and not reader.decrypt(""):
            raise _unprocessable("The PDF is password protected.")
        pages = [
            (page.extract_text() or "").replace(PAGE_SEPARATOR, "\n").strip()
            for page in reader.pages
        ]
    except (HTTPException, OSError):
        raise
    except Exception:
        # pypdf can raise many different errors for damaged files.
        logger.exception("PDF extraction failed for %s", path.name)
        raise _unprocessable(
            "Could not read the PDF. It may be corrupted or encrypted."
        ) from None

    if not pages:
        raise _unprocessable("The PDF has no pages.")
    if not any(pages):
        raise _unprocessable(
            "The PDF has no extractable text. Scanned PDFs are not supported."
        )

    # Blank pages are kept so that page numbers stay correct.
    return PAGE_SEPARATOR.join(pages), len(pages)


def _extract_txt(path: Path) -> str:
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Fallback for Windows "ANSI" files.
        text = data.decode("cp1252", errors="replace")

    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise _unprocessable("The document contains no readable text.")
    return text


def extract_document(path: Path) -> tuple[str, int | None]:
    """Return the extracted text and the page count (None for TXT)."""
    extension = path.suffix.lower()
    try:
        if extension == ".pdf":
            return _extract_pdf(path)
        if extension == ".txt":
            return _extract_txt(path), None
    except OSError:
        logger.exception("Could not read %s", path.name)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Could not read the document.",
        ) from None

    raise HTTPException(
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Unsupported document type."
    )