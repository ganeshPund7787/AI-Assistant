import json
import uuid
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
    metadata_path = UPLOAD_DIR / f"{document_id}.json"
    created: list[Path] = []
    try:
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        # "x" modes fail if the file exists, so nothing is ever overwritten.
        with destination.open("xb") as output:
            created.append(destination)
            output.write(data)
        with metadata_path.open("x", encoding="utf-8") as output:
            created.append(metadata_path)
            json.dump({"filename": original_name}, output)
    except OSError:
        for path in created:
            path.unlink(missing_ok=True)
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


def find_document(document_id: uuid.UUID) -> tuple[Path, str]:
    """Return the stored file path and the original filename."""
    matches = [
        path
        for path in UPLOAD_DIR.glob(f"{document_id}.*")
        if path.suffix != ".json" and path.is_file()
    ]
    if not matches:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")

    path = matches[0]
    try:
        metadata = json.loads(
            (UPLOAD_DIR / f"{document_id}.json").read_text(encoding="utf-8")
        )
        filename = metadata["filename"]
    except (OSError, ValueError, KeyError):
        # Files uploaded before metadata was saved fall back to the stored name.
        filename = path.name

    return path, filename