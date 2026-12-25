import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers.ask import router as ask_router
from app.routers.chat import router as chat_router
from app.routers.documents import router as documents_router
from app.routers.search import router as search_router
from app.services.document_repository import add_document, init_db
from app.services.document_storage import scan_uploads

load_dotenv()

# Browser origins allowed to call the API. Set CORS_ORIGINS in .env (comma separated)
# to change them, for example when the frontend runs on another port.
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    init_db()
    # Imports uploads made before SQLite; existing records are left unchanged.
    for record in scan_uploads():
        add_document(**record)
    yield


app = FastAPI(title="AI Knowledge Assistant API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(documents_router)
app.include_router(search_router)
app.include_router(ask_router)
app.include_router(chat_router)


@app.get("/")
def read_root() -> dict[str, str]:
    return {"message": "AI Knowledge Assistant API is running"}


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "healthy"}