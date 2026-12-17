from uuid import UUID

from fastapi import APIRouter, File, UploadFile, status
from pydantic import BaseModel

from app.services.document_extraction import extract_document
from app.services.document_storage import find_document, save_document

router = APIRouter(prefix="/api/documents", tags=["documents"])


class UploadResponse(BaseModel):
    success: bool
    document_id: str
    filename: str
    file_size: int
    file_type: str
    message: str


class ExtractResponse(BaseModel):
    success: bool
    document_id: str
    filename: str
    file_type: str
    total_pages: int | None
    extracted_text: str
    character_count: int
    message: str


# A plain "def" route runs in a thread pool, so disk I/O does not block the server.
@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
def upload_document(file: UploadFile = File(...)):
    document = save_document(file)
    return UploadResponse(success=True, message="File uploaded successfully.", **document)


# The UUID type rejects anything else with a 422, which also blocks path traversal.
@router.post("/{document_id}/extract", response_model=ExtractResponse)
def extract_text(document_id: UUID):
    path, filename = find_document(document_id)
    text, total_pages = extract_document(path)
    return ExtractResponse(
        success=True,
        document_id=str(document_id),
        filename=filename,
        file_type=path.suffix[1:].lower(),
        total_pages=total_pages,
        extracted_text=text,
        character_count=len(text),
        message="Text extracted successfully.",
    )