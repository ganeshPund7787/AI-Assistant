# Testing guide

Two kinds of tests:

| Kind | Uses real Gemini? | Command | Purpose |
|---|---|---|---|
| Automated (pytest) | No. Gemini is replaced by fakes and real Gemini is blocked | `python -m pytest` | Proves the application logic: upload, chunking, ChromaDB, filters, chat, errors, data consistency |
| Manual integration | Yes | `python tests\manual_real_gemini.py` | Proves your API key, models, real embeddings, real answers |

Automated tests never touch your own `data/`, `uploads/` or `chroma_db/` folders. They use temporary folders.

## Environment variables (`backend\.env`)

| Variable | Needed for | Default |
|---|---|---|
| `GOOGLE_API_KEY` | Real Gemini only (manual test, running the app) | none, required |
| `LLM_MODEL` | Answer model | `gemini-3.5-flash-lite` |
| `EMBEDDING_MODEL` | Embedding model | `gemini-embedding-001` |
| `EMBEDDING_DIMENSIONS`, `EMBEDDING_MAX_CHUNKS` | Optional embedding limits | unset, 500 |
| `RAG_MIN_SIMILARITY` | Optional score threshold for sources | off |
| `CHAT_HISTORY_LIMIT` | Messages sent as chat history | 10 |
| `CORS_ORIGINS` | Allowed browser origins | `http://localhost:5173,http://127.0.0.1:5173` |

Frontend: `frontend\.env` may set `VITE_API_BASE_URL` (default `http://127.0.0.1:8000`).

## Start the application

```powershell
# terminal 1
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload

# terminal 2
cd frontend
npm run dev
```
Open http://localhost:5173. API docs: http://127.0.0.1:8000/docs

## Run the automated tests

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m pytest            # all tests
python -m pytest -k "C7"    # one test by ID
python -m pytest tests\test_e_chat.py -v
```
After each run `backend\tests\report.md` is rewritten with one row per test (ID, scenario, expected, PASS/FAIL, error).
A test marked KNOWN ISSUE is expected to fail until the issue is fixed.

Test IDs: A ingestion, B processing, C retrieval, D answers, E chat, G consistency, U unit tests.

## Manual integration test with real Gemini

Start the backend, then in a second terminal:
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python tests\manual_real_gemini.py --delay 3
```
It uploads two small documents, runs about 15 Gemini calls and deletes its data afterwards (`--keep` keeps it).
Steps 3 to 5 use only the embedding API. Steps 6 to 12 use the text generation API.
PASS, FAIL, BLOCKED (rate limit, rerun with a larger `--delay`) and REVIEW (read the printed answer yourself) are reported.
Wording of real answers can differ, so a single FAIL on steps 7 or 8 needs a human look before it counts as a bug.

## Manual frontend checklist (Test F)

With both servers running and at least two indexed documents:

1. Documents page: upload a PDF and a TXT file. Each shows Uploading, then Indexing, then Ready.
2. Upload a `.csv` file. A clear error appears and can be dismissed.
3. Delete a document. It disappears from the list.
4. Click + New chat. Ask a question that a document answers. Check: your message appears at once, a Thinking indicator shows, the answer appears with Sources.
5. Ask a follow-up with "it" or "its". A "Searched for:" line shows the full question.
6. Open Searching: and select one document. Ask again. Sources show only that file. Select two, then All documents.
7. Reload the page. Open the old chat from the sidebar. All messages are there.
8. Create a second chat. It is empty. Delete a chat. The documents are still listed.
9. Stop the backend and ask a question. An error bubble says the server cannot be reached.
10. Shrink the browser to phone width. The menu button opens the sidebar and nothing overflows.

## Bug report format

```
ID:            BUG-001
Test:          (test ID or manual step)
Severity:      critical / non-critical
Steps:         1. ...  2. ...
Expected:
Actual:
Error text:    (browser console or backend terminal, copy exactly)
Files:         (if known)
```

## Known limitations

- Gemini is mocked in pytest, so answer quality, rate limits and model names are only checked by the manual test.
- The same file uploaded twice creates two documents. Duplicates fill the top results with the same text.
- `POST /api/documents/{id}/extract` marks a document as processed although it has no vectors.
- Sources list every retrieved chunk, including weak matches. `RAG_MIN_SIMILARITY` can cut them once you know real scores.
- Sources are not stored, so reopened chats show answers without sources.
- Scanned PDFs without a text layer cannot be read.
- No authentication: everyone using the server shares all documents and chats.