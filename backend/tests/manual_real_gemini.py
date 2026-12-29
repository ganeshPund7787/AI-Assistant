"""Manual integration test against the RUNNING server with REAL Gemini.

Not collected by pytest (the name does not start with test_). It makes about 15
small Gemini calls (free tier is enough) and deletes what it created.

Start the backend first, then from the backend folder:

    python tests\\manual_real_gemini.py
    python tests\\manual_real_gemini.py --delay 4 --keep

Embedding calls (steps 3-5) and text-generation calls (steps 6-10) are checked
separately, so a failure tells you which Gemini API is the problem.
"""

import argparse
import sys
import time

import httpx

ZORBLAX = (
    "The Zorblax-9 reactor was commissioned in 2031 in the city of Quillon. "
    "The Zorblax-9 reactor has 7 cooling rods made of titanium. "
    "Its maximum output is 450 megawatts. "
    "The reactor is inspected every 18 months by the Quillon Safety Board."
)
BAKERY = (
    "Marla's Bakery opens at 6 am and closes at 3 pm. "
    "Its most popular product is the cardamom bun. "
    "The bakery bakes 300 buns every morning."
)
NO_INFO = "The uploaded documents do not provide enough information"

results: list[tuple[str, str, str]] = []


def record(step: str, status: str, detail: str = "") -> None:
    results.append((step, status, detail))
    print(f"[{status:<7}] {step}" + (f"  -> {detail}" if detail else ""), flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--delay", type=float, default=2.0, help="seconds between Gemini calls")
    parser.add_argument("--keep", action="store_true", help="do not delete the test documents")
    args = parser.parse_args()
    http = httpx.Client(base_url=args.base_url, timeout=120)
    created_docs: list[str] = []
    created_sessions: list[str] = []

    def call(method: str, path: str, **kwargs):
        time.sleep(args.delay if path.startswith(("/api/search", "/api/ask", "/api/chat/sessions/")) or path.endswith("/embeddings") else 0)
        return http.request(method, path, **kwargs)

    def rate_limited(step: str, response: httpx.Response) -> bool:
        if response.status_code == 429:
            record(step, "BLOCKED", "Gemini rate limit (429). Wait a minute and rerun with --delay 6")
            return True
        return False

    try:
        health = http.get("/health")
    except httpx.HTTPError as error:
        print(f"Cannot reach {args.base_url}: {error}\nStart the backend first.")
        return 2
    record("1 Backend health", "PASS" if health.status_code == 200 else "FAIL", f"HTTP {health.status_code}")

    # 2 Upload two documents.
    ids = {}
    for name, text in (("zorblax.txt", ZORBLAX), ("bakery.txt", BAKERY)):
        response = call("POST", "/api/documents/upload", files={"file": (name, text.encode(), "text/plain")})
        ok = response.status_code == 201
        record(f"2 Upload {name}", "PASS" if ok else "FAIL", f"HTTP {response.status_code}")
        if not ok:
            return 1
        ids[name] = response.json()["document_id"]
        created_docs.append(ids[name])

    # 3 REAL EMBEDDING API: embed documents.
    for name, document_id in ids.items():
        response = call("POST", f"/api/documents/{document_id}/embeddings")
        if rate_limited(f"3 Embed {name}", response):
            continue
        body = response.json() if response.status_code == 200 else {}
        record(
            f"3 Embed {name} (embedding API)",
            "PASS" if response.status_code == 200 else "FAIL",
            f"{body.get('total_embeddings')} vectors, {body.get('embedding_dimensions')} dimensions"
            if body
            else response.text[:200],
        )

    # 4 and 5: retrieval only (embedding API, no text generation).
    response = call("POST", "/api/search", json={"query": "How many cooling rods does the reactor have?", "top_k": 3})
    if not rate_limited("4 Search", response) and response.status_code == 200:
        top = response.json()["results"][0]
        relevant_score = top["similarity_score"]
        ok = "Zorblax" in top["chunk_text"] and top["source_filename"] == "zorblax.txt"
        record("4 Search finds the right document (embedding API)", "PASS" if ok else "FAIL", f"top: {top['source_filename']} score {relevant_score}")
        unrelated = call("POST", "/api/search", json={"query": "recipe for chocolate cake with frosting", "top_k": 1})
        if unrelated.status_code == 200:
            score = unrelated.json()["results"][0]["similarity_score"]
            record("5 Unrelated search scores lower", "PASS" if score < relevant_score else "FAIL", f"unrelated {score} vs relevant {relevant_score}")
    elif response.status_code != 429:
        record("4 Search", "FAIL", f"HTTP {response.status_code} {response.text[:200]}")

    # 6-8 REAL GENERATION API.
    def ask(step: str, question: str, **body):
        response = call("POST", "/api/ask", json={"question": question, **body})
        if rate_limited(step, response):
            return None
        if response.status_code != 200:
            record(step, "FAIL", f"HTTP {response.status_code} {response.text[:200]}")
            return None
        return response.json()

    answer = ask("6 Direct question", "How many cooling rods does the Zorblax-9 reactor have?")
    if answer:
        ok = "7" in answer["answer"] or "seven" in answer["answer"].lower()
        # Sources list every retrieved chunk, so other files can appear after the best one.
        names = [s["source_filename"] for s in answer["sources"]]
        record("6 Direct question answered from the document (generation API)", "PASS" if ok and names[:1] == ["zorblax.txt"] else "FAIL", f"{answer['answer'][:150]!r} sources={names}")

    answer = ask("7 Needs two facts", "When was the Zorblax-9 reactor commissioned and what is its maximum output?")
    if answer:
        text = answer["answer"]
        record("7 Answer combines several facts", "PASS" if "2031" in text and "450" in text else "FAIL", f"{text[:150]!r}")

    answer = ask("8 Missing information", "What is the maintenance budget in rupees for next year?")
    if answer:
        declined = answer["answer"].startswith(NO_INFO)
        record("8 Missing information is admitted", "PASS" if declined and answer["sources"] == [] else "REVIEW", f"{answer['answer'][:150]!r}")

    answer = ask("9 Unrelated question", "What is the capital of France?")
    if answer:
        leaked = "paris" in answer["answer"].lower()
        record("9 Outside knowledge is not used", "FAIL" if leaked else "PASS", f"{answer['answer'][:150]!r}")

    # 10 Filter: ask about Zorblax but search only the bakery.
    answer = ask("10 Filter", "How many cooling rods does the reactor have?", document_id=ids["bakery.txt"])
    if answer:
        names = {s["source_filename"] for s in answer["sources"]}
        record("10 Filter keeps the search inside one document", "PASS" if names <= {"bakery.txt"} and "7" not in answer["answer"] else "FAIL", f"sources={sorted(names)} answer={answer['answer'][:100]!r}")

    # 11 Chat with a follow-up.
    session = call("POST", "/api/chat/sessions").json()["session_id"]
    created_sessions.append(session)
    first = call("POST", f"/api/chat/sessions/{session}/messages", json={"question": "Tell me about the Zorblax-9 reactor."})
    if not rate_limited("11 Chat first message", first) and first.status_code == 200:
        second = call("POST", f"/api/chat/sessions/{session}/messages", json={"question": "What is its maximum output?"})
        if not rate_limited("11 Chat follow-up", second):
            if second.status_code == 200:
                body = second.json()
                ok = "450" in body["answer"]
                record("11 Follow-up using 'its' is understood", "PASS" if ok else "FAIL", f"rewritten query: {body['retrieval_query']!r} answer: {body['answer'][:100]!r}")
                history = call("GET", f"/api/chat/sessions/{session}/messages").json()
                record("12 Chat history saved", "PASS" if history["total_messages"] == 4 else "FAIL", f"{history['total_messages']} messages")
            else:
                record("11 Chat follow-up", "FAIL", f"HTTP {second.status_code} {second.text[:200]}")
    elif first.status_code != 429:
        record("11 Chat first message", "FAIL", f"HTTP {first.status_code} {first.text[:200]}")

    # Cleanup.
    if not args.keep:
        for session_id in created_sessions:
            http.delete(f"/api/chat/sessions/{session_id}")
        for document_id in created_docs:
            deleted = http.delete(f"/api/documents/{document_id}")
            record("13 Cleanup delete", "PASS" if deleted.status_code == 200 else "FAIL", f"HTTP {deleted.status_code}")

    counts = {s: sum(1 for r in results if r[1] == s) for s in ("PASS", "FAIL", "BLOCKED", "REVIEW")}
    print("\nSUMMARY: " + ", ".join(f"{v} {k}" for k, v in counts.items()))
    print("REVIEW means read the printed answer yourself. The model's wording can differ.")
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
