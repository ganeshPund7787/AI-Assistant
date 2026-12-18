import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
ALLOWED_EXTENSIONS = {".pdf", ".txt"}


def _is_valid_pdf(data: bytes) -> bool:
    # Header at the start, end-of-file marker near the end.
    return data.startswith(b"%PDF-") and b"%%EOF" in data[-1024:]


def _is_valid_txt(data: bytes) -> bool:
    if data.startswith(b"%PDF-"):
        return False
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    # Binary files usually contain control characters; plain text does not.
    return not any(ord(char) < 32 and char not in "\t\n\r\f" for char in text)


def save_document(file: UploadFile) -> dict:
    # Keep only the last path segment. Used as metadata, never as a disk path.
    original_name = (file.filename or "").replace("\\", "/").split("/")[-1]
    extension = Path(original_name).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "Only PDF and TXT files are allowed.",
        )

    # Read one byte past the limit so oversized files are detected.
    data = file.file.read(MAX_FILE_SIZE + 1)

    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file is empty.")
    if len(data) > MAX_FILE_SIZE:
        raise HTTPException(413, "The file exceeds the 10 MB limit.")

    is_valid = _is_valid_pdf if extension == ".pdf" else _is_valid_txt
    if not is_valid(data):
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"File content is not a valid {extension[1:].upper()} file.",
        )

    document_id = str(uuid.uuid4())
    destination = UPLOAD_DIR / f"{document_id}{extension}"
    created = False
    try:
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        # "xb" fails if the file exists, so nothing is ever overwritten.
        with destination.open("xb") as output:
            created = True
            output.write(data)
    except OSError:
        if created:
            destination.unlink(missing_ok=True)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Could not save the file.",
        ) from None

    return {
        "document_id": document_id,
        "filename": original_name,
        "file_size": len(data),
        "file_type": extension[1:],
    }


def get_file_path(stored_filename: str) -> Path:
    return UPLOAD_DIR / stored_filename


def remove_files(stored_filename: str) -> None:
    """Delete the document and any JSON metadata file from the earlier version."""
    path = get_file_path(stored_filename)
    path.unlink(missing_ok=True)
    path.with_suffix(".json").unlink(missing_ok=True)


def scan_uploads() -> list[dict]:
    """Describe files on disk, to import uploads made before SQLite."""
    records = []
    for path in UPLOAD_DIR.glob("*"):
        if path.suffix not in ALLOWED_EXTENSIONS or not path.is_file():
            continue
        try:
            document_id = str(uuid.UUID(path.stem))
        except ValueError:
            continue

        info = path.stat()
        if info.st_size == 0:
            continue

        try:
            metadata = json.loads(
                path.with_suffix(".json").read_text(encoding="utf-8")
            )
            original_name = str(metadata["filename"])
        except (OSError, ValueError, KeyError, TypeError):
            original_name = path.name

        records.append(
            {
                "document_id": document_id,
                "original_filename": original_name,
                "stored_filename": path.name,
                "file_type": path.suffix[1:],
                "file_size": info.st_size,
                "uploaded_at": datetime.fromtimestamp(
                    info.st_mtime, timezone.utc
                ).isoformat(),
            }
        )
    return records