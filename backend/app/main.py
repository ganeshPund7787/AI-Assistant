from fastapi import FastAPI

from app.routers.documents import router as documents_router

app = FastAPI(title="AI Knowledge Assistant API")

app.include_router(documents_router)


@app.get("/")
def read_root() -> dict[str, str]:
    return {"message": "AI Knowledge Assistant API is running"}


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "healthy"}