# Automated test report

Total: 90 | Passed: 89 | Failed: 0 | Blocked: 0 | Known issues: 1

Gemini is mocked in these tests. They prove the application logic, not the quality of real Gemini answers.

| ID | Area | Scenario | Expected | Status | Error |
|---|---|---|---|---|---|
| A1 | test_a_ingestion | Upload a valid PDF | 201 with id, name, size and type pdf | PASS |  |
| A2 | test_a_ingestion | Upload a valid TXT | 201 and the file exists on disk under its id | PASS |  |
| A3 | test_a_ingestion | Upload an empty file | 400, nothing saved | PASS |  |
| A4 | test_a_ingestion | Upload a .docx file | 415 | PASS |  |
| A4b | test_a_ingestion | A .pdf file that is really plain text | 415 | PASS |  |
| A4c | test_a_ingestion | A binary file renamed to .txt | 415 | PASS |  |
| A4d | test_a_ingestion | A real PDF renamed to .txt | 415 | PASS |  |
| A5 | test_a_ingestion | Upload 10 MB + 1 byte | 413, nothing saved | PASS |  |
| A5b | test_a_ingestion | Upload exactly 10 MB | accepted | PASS |  |
| A6 | test_a_ingestion | Same file twice | two separate records with different ids (no duplicate detection yet) | PASS |  |
| A7 | test_a_ingestion | Uploaded documents appear in the list and by id with correct metadata | fields match | PASS |  |
| A8 | test_a_ingestion | A filename with folders ../../x.txt | stored only as x.txt, nothing outside uploads | PASS |  |
| A9 | test_a_ingestion | Delete a document | record and file gone, second delete is 404 | PASS |  |
| A10 | test_a_ingestion | GET /api/documents/not-a-uuid | 422 | PASS |  |
| A11 | test_a_ingestion | Two uploads | the newest one is listed first | PASS |  |
| B1 | test_b_processing | Extract a TXT | text equals the file content | PASS |  |
| B2 | test_b_processing | Extract a 2-page PDF | both pages' text, page count 2 | PASS |  |
| B3 | test_b_processing | Successful extraction | status processed | PASS |  |
| B4 | test_b_processing | PDF without text | 422 and status failed | PASS |  |
| B5 | test_b_processing | PDF with valid header/footer but broken body | 422, not a crash | PASS |  |
| B6 | test_b_processing | A long text | several chunks, none longer than the chunk size, numbered from 0 | PASS |  |
| B7 | test_b_processing | Consecutive chunks | the start of each chunk repeats the end of the previous one | PASS |  |
| B8 | test_b_processing | A short text | exactly one chunk | PASS |  |
| B9 | test_b_processing | Embed a document | one vector per chunk, status processed | PASS |  |
| B10 | test_b_processing | Stored vectors | ids are <document_id>_<n> and metadata names the right document and file | PASS |  |
| B11 | test_b_processing | Embed the same document twice | same number of vectors | PASS |  |
| B12 | test_b_processing | Gemini embedding error 429 | API 429, status failed, no vectors stored | PASS |  |
| B13 | test_b_processing | Retry after a failed embedding | works and status becomes processed | PASS |  |
| B14 | test_b_processing | Embed an unknown document id | 404 | PASS |  |
| C1 | test_c_retrieval | Search for something in a document | the best chunk is from that document | PASS |  |
| C2 | test_c_retrieval | An unrelated query | still returns the nearest chunks but with a much lower score | PASS |  |
| C3 | test_c_retrieval | Different top_k | that many results, capped by what is stored | PASS |  |
| C4 | test_c_retrieval | top_k 0 and 21 | 422 | PASS |  |
| C5 | test_c_retrieval | Blank query | 422 | PASS |  |
| C6 | test_c_retrieval | Search with nothing indexed | 200, no results, helpful message | PASS |  |
| C7 | test_c_retrieval | document_id filter | every result is from that document | PASS |  |
| C8 | test_c_retrieval | document_ids filter | results only from the chosen documents | PASS |  |
| C9 | test_c_retrieval | Unknown id, bad id, both fields, empty list | 422, never silently ignored | PASS |  |
| C10 | test_c_retrieval | A document that was never embedded | 409 naming the file | PASS |  |
| C11 | test_c_retrieval | Delete a document | its vectors are gone and search never returns it | PASS |  |
| C12 | test_c_retrieval | Old-style request without filter fields | 200 and searched_document_ids is null | PASS |  |
| D1 | test_d_rag | Question answered by a document | chunk text and question are sent to the model, answer returned | PASS |  |
| D2 | test_d_rag | A long document | several chunks are placed in the prompt | PASS |  |
| D3 | test_d_rag | A question that matches two documents | sources list both | PASS |  |
| D4 | test_d_rag | Unrelated question | model says the documents do not contain it, no sources | PASS |  |
| D5 | test_d_rag | Model replies with the no-information sentence although chunks were found | sources empty | PASS |  |
| D6 | test_d_rag | Ask with nothing indexed | fixed no-results answer, Gemini not called | PASS |  |
| D7 | test_d_rag | Sources of /ask | exactly the chunks /search returns for the same question | PASS |  |
| D8 | test_d_rag | Gemini text generation fails | clean HTTP error, no stack trace in the response | PASS |  |
| D8 | test_d_rag | Gemini text generation fails | clean HTTP error, no stack trace in the response | PASS |  |
| D8 | test_d_rag | Gemini text generation fails | clean HTTP error, no stack trace in the response | PASS |  |
| D8 | test_d_rag | Gemini text generation fails | clean HTTP error, no stack trace in the response | PASS |  |
| D9 | test_d_rag | Embedding works but generation fails, and the reverse | each fails on its own | PASS |  |
| D10 | test_d_rag | No GOOGLE_API_KEY | search (embedding service) returns 503 | PASS |  |
| D11 | test_d_rag | No GOOGLE_API_KEY but embeddings available | /ask is 503, nothing leaks the key | PASS |  |
| D12 | test_d_rag | Document and question that try to close the <context> tag | only the real tags remain | PASS |  |
| D13 | test_d_rag | Blank question and a 2001 character question | 422 | PASS |  |
| D14 | test_d_rag | Ask with document_id | sources only from that document | PASS |  |
| E1 | test_e_chat | Create a session | 201, listed with title 'New chat' | PASS |  |
| E2 | test_e_chat | First question | answer with sources, question not rewritten, two messages saved | PASS |  |
| E3 | test_e_chat | Follow-up with 'its' | rewritten into a standalone search query using the history | PASS |  |
| E4 | test_e_chat | Unrelated question in the same chat | still works, history alternates user/assistant | PASS |  |
| E5 | test_e_chat | Restart the app (new start-up) | same sessions and messages | PASS |  |
| E6 | test_e_chat | Two sessions | messages and history never mix | PASS |  |
| E7 | test_e_chat | Delete a session | messages gone, 404 afterwards, documents and vectors untouched | PASS |  |
| E8 | test_e_chat | Gemini fails while answering | error returned, chat history unchanged | PASS |  |
| E9 | test_e_chat | Unknown session 404, malformed id 422, blank question 422 |  | PASS |  |
| E10 | test_e_chat | Many messages | the prompt contains at most CHAT_HISTORY_LIMIT history lines | PASS |  |
| E11 | test_e_chat | Titles are the first question cut to 60 characters, newest session first |  | PASS |  |
| E12 | test_e_chat | Filter active during a follow-up | both answers use only the chosen document | PASS |  |
| E13 | test_e_chat | Unknown document filter in chat | 422, nothing saved, Gemini not called | PASS |  |
| E14 | test_e_chat | SQLite fails when a chat request starts | 500 with a generic message, no SQL text leaked | PASS |  |
| G1 | test_g_consistency | Every document | its SQLite size and type match the stored file | PASS |  |
| G2 | test_g_consistency | All vectors | each belongs to a known document with the correct file name | PASS |  |
| G3 | test_g_consistency | Delete one document | its record, file and vectors are gone, the other is untouched | PASS |  |
| G4 | test_g_consistency | Restart the app | documents listed and search still finds them | PASS |  |
| G5 | test_g_consistency | A separate Python process opens the same folders | sees the document and its vectors | PASS |  |
| G6 | test_g_consistency | A file already in the uploads folder without a record | imported when the app starts | PASS |  |
| G7 | test_g_consistency | Status goes uploaded | processed after embedding | PASS |  |
| G8 | test_g_consistency | Delete a session | its rows are gone from SQLite (foreign key cascade or explicit delete) | PASS |  |
| G9 | test_g_consistency | Insert a message for a session that does not exist | refused (foreign keys are on) | PASS |  |
| G10 | test_g_consistency | Vector deletion fails | 500, record and file stay, the delete can be retried | PASS |  |
| G11 | test_g_consistency | Extract text without embedding | status must stay 'uploaded' (it becomes 'processed' today) | KNOWN ISSUE | ISSUE-2: POST /extract sets status 'processed' although no vectors exist, so the UI shows Ready |
| U1 | test_units | Relevant chunks at ranks 2 and 4 of 5, 2 of 3 passages found | P=0.4, R=2/3, RR=0.5 | PASS |  |
| U2 | test_units | No chunks, wrong file, whitespace and case differences |  | PASS |  |
| U3 | test_units | clean_text and build_context | structure tags and odd file names cannot break the prompt | PASS |  |
| U4 | test_units | 120 chunks | embedded in batches of 50, 50 and 20 | PASS |  |
| U5 | test_units | More chunks than EMBEDDING_MAX_CHUNKS | 413 and no vectors | PASS |  |
| U6 | test_units | Embedding model changes size after documents were stored | 409 on embed and on search | PASS |  |
| U7 | test_units | Whitespace-only text | 422 from the chunker | PASS |  |
