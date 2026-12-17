# AI Knowledge Assistant

A Retrieval-Augmented Generation (RAG) app: upload PDF/TXT documents, ask
questions and get answers with source references. RAG features are not built yet.

## Initial technology stack

- Backend: Python, FastAPI, Uvicorn
- Frontend: React (not initialized yet)
- Planned: Google Gemini, Gemini Embeddings, LangChain, ChromaDB

## Backend setup

Requires Python 3.10 or newer.

```bash
cd backend
python -m venv .venv
source .venv/bin/activate      # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Start the development server

From the `backend` directory, with the virtual environment active:

```bash
uvicorn app.main:app --reload
```

- API: http://127.0.0.1:8000
- Health check: http://127.0.0.1:8000/health
- Interactive docs: http://127.0.0.1:8000/docs
