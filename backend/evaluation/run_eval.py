"""Standalone RAG evaluation. Run from the backend folder:

    python -m evaluation.run_eval
    python -m evaluation.run_eval --top-k 3 --judge --delay 4

It reuses the app's own retrieval and answer code and never touches the
production endpoints. It only reads your ChromaDB and SQLite data.
"""

import argparse
import hashlib
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException

from app.routers.search import DEFAULT_TOP_K
from app.services import rag_service
from app.services.document_repository import init_db, list_documents
from app.services.embedding_service import EMBEDDING_MODEL
from app.services.llm_service import LLM_MODEL
from evaluation.judge import judge_answer
from evaluation.metrics import mean, retrieval_scores

HERE = Path(__file__).resolve().parent
DEFAULT_DATASET = HERE / "eval_dataset.json"
RESULTS_DIR = HERE / "results"
PASS_SCORE = 4  # A judge score of 4 or 5 counts as good.
PLACEHOLDER = "REPLACE_ME"


def fail(message: str) -> None:
    print(f"ERROR: {message}")
    sys.exit(1)


def load_cases(path: Path) -> tuple[list[dict], int, str]:
    """Read and validate the dataset. Returns (cases, skipped_placeholders, hash)."""
    try:
        raw = path.read_bytes()
        data = json.loads(raw.decode("utf-8"))
    except FileNotFoundError:
        fail(f"Dataset not found: {path}")
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        fail(f"Dataset is not valid UTF-8 JSON: {error}")

    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(cases, list) or not cases:
        fail('The dataset must be a JSON object with a non-empty "cases" list.')

    usable, skipped, seen_ids = [], 0, set()
    for position, case in enumerate(cases, start=1):
        label = f"case {position}"
        if not isinstance(case, dict):
            fail(f"{label} must be an object.")
        case_id = str(case.get("id") or f"case-{position}")
        label = f"case '{case_id}'"
        if case_id in seen_ids:
            fail(f"{label}: duplicate id.")
        seen_ids.add(case_id)

        question = case.get("question")
        if not isinstance(question, str) or not question.strip():
            fail(f'{label}: "question" must be a non-empty string.')
        answerable = case.get("answerable", True)
        if not isinstance(answerable, bool):
            fail(f'{label}: "answerable" must be true or false.')
        passages = case.get("relevant_passages", [])
        if answerable:
            if not isinstance(case.get("expected_answer"), str) or not case["expected_answer"].strip():
                fail(f'{label}: answerable cases need an "expected_answer".')
            if (
                not isinstance(passages, list)
                or not passages
                or not all(isinstance(p, str) and p.strip() for p in passages)
            ):
                fail(f'{label}: answerable cases need a non-empty "relevant_passages" list of strings.')
        keywords = case.get("expected_keywords", [])
        if not isinstance(keywords, list) or not all(isinstance(k, str) for k in keywords):
            fail(f'{label}: "expected_keywords" must be a list of strings.')

        if PLACEHOLDER in json.dumps(case):
            skipped += 1
            continue
        usable.append(
            {
                **case,
                "id": case_id,
                "answerable": answerable,
                "relevant_passages": passages if answerable else [],
                "expected_keywords": keywords,
            }
        )
    return usable, skipped, hashlib.sha256(raw).hexdigest()[:12]


def is_abstention(answer: str) -> bool:
    return answer.startswith(rag_service.NO_INFO_ANSWER) or answer == rag_service.NO_RESULTS_ANSWER


def evaluate_case(case: dict, top_k: int, answers: bool, judge: bool) -> dict:
    result: dict = {"id": case["id"], "question": case["question"], "answerable": case["answerable"]}
    try:
        # The same retrieval step the app uses (dedupe and optional minimum similarity).
        chunks = rag_service.retrieve_chunks(case["question"], top_k)
        result["retrieved"] = [
            {
                "source_filename": c["source_filename"],
                "chunk_index": c["chunk_index"],
                "similarity_score": c["similarity_score"],
            }
            for c in chunks
        ]
        if case["answerable"]:
            result["retrieval"] = retrieval_scores(chunks, case)

        if not answers:
            return result

        # The same answer step the app uses, on the chunks already retrieved.
        answer = rag_service.generate_grounded_answer(case["question"], chunks)["answer"]
        result["answer"] = answer
        result["abstained"] = is_abstention(answer)

        if case["answerable"]:
            lowered = answer.lower()
            missing = [k for k in case["expected_keywords"] if k.lower() not in lowered]
            result["missing_keywords"] = missing
            result["keywords_expected"] = bool(case["expected_keywords"])

        if judge and case["answerable"] and not result["abstained"]:
            try:
                result["judge"] = judge_answer(case, chunks, answer)
            except Exception as error:  # A judge failure must not stop the run.
                result["judge_error"] = f"{type(error).__name__}: {error}"[:300]
    except HTTPException as error:
        result["error"] = f"HTTP {error.status_code}: {error.detail}"
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"[:300]
    return result


def summarize(results: list[dict], answers: bool, judge: bool) -> dict:
    ok = [r for r in results if "error" not in r]
    answerable = [r for r in ok if r["answerable"]]
    unanswerable = [r for r in ok if not r["answerable"]]
    retrieval = [r["retrieval"] for r in answerable]

    summary = {
        "cases_total": len(results),
        "cases_answerable": sum(1 for r in results if r["answerable"]),
        "cases_unanswerable": sum(1 for r in results if not r["answerable"]),
        "cases_errored": len(results) - len(ok),
        "precision_at_k": mean([x["precision"] for x in retrieval]),
        "recall_at_k": mean([x["recall"] for x in retrieval]),
        "mrr": mean([x["reciprocal_rank"] for x in retrieval]),
    }
    if answers:
        summary["correctly_declined"] = sum(1 for r in unanswerable if r["abstained"])
        summary["unanswerable_scored"] = len(unanswerable)
        summary["wrongly_declined"] = sum(1 for r in answerable if r["abstained"])
        keyword_rows = [r for r in answerable if r.get("keywords_expected")]
        summary["keyword_cases"] = len(keyword_rows)
        summary["keyword_cases_all_present"] = sum(1 for r in keyword_rows if not r["missing_keywords"])
    if judge:
        judged = [r["judge"] for r in answerable if "judge" in r]
        summary["judged"] = len(judged)
        summary["judge_errors"] = sum(1 for r in results if "judge_error" in r)
        for key in ("relevance", "correctness", "faithfulness"):
            summary[f"judge_{key}_avg"] = mean([j[key] for j in judged])
        summary["judge_faithfulness_flagged"] = sum(1 for j in judged if j["faithfulness"] < PASS_SCORE)
        summary["judge_unsupported_claim_answers"] = sum(1 for j in judged if j["unsupported_claims"])
    return summary


def find_problems(results: list[dict], judge: bool) -> list[str]:
    problems = []
    for r in results:
        tag = f"[{r['id']}]"
        if "error" in r:
            problems.append(f"{tag} ERROR: {r['error']}")
            continue
        if r["answerable"] and r["retrieval"]["recall"] == 0:
            problems.append(f"{tag} retrieval miss: no labelled passage was in the retrieved chunks")
        if "answer" not in r:
            continue
        if r["answerable"] and r["abstained"]:
            problems.append(f"{tag} wrongly declined: the system said the documents lack the answer")
        if not r["answerable"] and not r["abstained"]:
            problems.append(f"{tag} answered an unanswerable question (possible hallucination): {r['answer'][:120]!r}")
        if r["answerable"] and r.get("missing_keywords"):
            problems.append(f"{tag} answer is missing expected keywords: {r['missing_keywords']}")
        if "judge_error" in r:
            problems.append(f"{tag} judge failed: {r['judge_error']}")
        if judge and "judge" in r:
            j = r["judge"]
            low = [k for k in ("relevance", "correctness", "faithfulness") if j[k] < PASS_SCORE]
            if low:
                scores = ", ".join(f"{k}={j[k]}" for k in low)
                problems.append(f"{tag} judge estimate is low ({scores}): {j['reasoning']}")
            for claim in j["unsupported_claims"]:
                problems.append(f"{tag} judge flagged unsupported claim: {claim}")
    return problems


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def print_report(config: dict, summary: dict, results: list[dict], problems: list[str], answers: bool, judge: bool) -> None:
    line = "=" * 64
    print(f"\n{line}\nRAG EVALUATION REPORT\n{line}")
    print(f"Time          : {config['timestamp']}")
    print(f"Dataset       : {config['dataset']} (hash {config['dataset_hash']})")
    print(f"Top K         : {config['top_k']}")
    print(f"Embedding     : {config['embedding_model']}")
    print(f"Answer model  : {config['llm_model']}")
    print(f"Indexed docs  : {', '.join(config['documents']) or 'NONE'}")
    print(f"\nTest cases    : {summary['cases_total']} "
          f"({summary['cases_answerable']} answerable, {summary['cases_unanswerable']} unanswerable"
          f", {summary['cases_errored']} errored)")

    print(f"\nRETRIEVAL (answerable cases, labelled passages = ground truth)")
    print(f"  Precision@{config['top_k']} : {pct(summary['precision_at_k'])}")
    print(f"  Recall@{config['top_k']}    : {pct(summary['recall_at_k'])}")
    print(f"  MRR          : {pct(summary['mrr'])}")

    if answers:
        print("\nANSWERS (objective checks)")
        print(f"  Unanswerable questions correctly declined : "
              f"{summary['correctly_declined']}/{summary['unanswerable_scored']}")
        print(f"  Answerable questions wrongly declined     : {summary['wrongly_declined']}")
        if summary["keyword_cases"]:
            print(f"  Answers containing all expected keywords  : "
                  f"{summary['keyword_cases_all_present']}/{summary['keyword_cases']}")
    if judge:
        print("\nANSWERS (LLM judge, an ESTIMATE, not ground truth)")
        print(f"  Answers judged : {summary['judged']} (judge errors: {summary['judge_errors']})")
        print(f"  Relevance      : {pct(summary['judge_relevance_avg'])} / 5")
        print(f"  Correctness    : {pct(summary['judge_correctness_avg'])} / 5")
        print(f"  Faithfulness   : {pct(summary['judge_faithfulness_avg'])} / 5")
        print(f"  Faithfulness below {PASS_SCORE}        : {summary['judge_faithfulness_flagged']}")
        print(f"  Answers with unsupported claims   : {summary['judge_unsupported_claim_answers']}")

    print("\nPER CASE")
    for r in results:
        if "error" in r:
            print(f"  {r['id']:<14} ERROR")
            continue
        parts = []
        if r["answerable"]:
            x = r["retrieval"]
            parts.append(f"P={x['precision']:.2f} R={x['recall']:.2f} RR={x['reciprocal_rank']:.2f}")
        else:
            parts.append("unanswerable")
        if "answer" in r:
            parts.append("declined" if r["abstained"] else "answered")
        if "judge" in r:
            j = r["judge"]
            parts.append(f"judge rel={j['relevance']} cor={j['correctness']} faith={j['faithfulness']}")
        print(f"  {r['id']:<14} " + "  ".join(parts))

    print(f"\nFAILED OR UNSUPPORTED ({len(problems)})")
    if problems:
        for problem in problems:
            print(f"  - {problem}")
    else:
        print("  none")

    print(
        "\nLIMITS: retrieval metrics are only as good as your labelled passages. Judge scores "
        "come from an LLM and can be wrong or change on a rerun. A small dataset gives "
        "noisy averages."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate retrieval and answers of the RAG pipeline.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET, help="path to the JSON dataset")
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K, help="chunks to retrieve")
    parser.add_argument("--retrieval-only", action="store_true", help="skip answer generation (cheapest)")
    parser.add_argument("--judge", action="store_true", help="also grade answers with Gemini (extra API calls)")
    parser.add_argument("--delay", type=float, default=0.0, help="seconds to wait between cases (rate limits)")
    args = parser.parse_args()

    # A Windows console can not print every character; show "?" instead of crashing.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    # Errors are shown in the report, so hide the services' stack traces.
    logging.getLogger("app").setLevel(logging.CRITICAL)

    if args.top_k < 1 or args.top_k > 20:
        fail("--top-k must be between 1 and 20.")
    if args.retrieval_only and args.judge:
        fail("--judge needs answers, so it cannot be used with --retrieval-only.")
    answers = not args.retrieval_only

    cases, skipped, dataset_hash = load_cases(args.dataset)
    if skipped:
        print(f"Skipped {skipped} sample case(s) that still contain {PLACEHOLDER}.")
    if not cases:
        fail(f"No runnable cases. Replace the {PLACEHOLDER} text in {args.dataset.name} with your own questions.")

    init_db()
    documents = list_documents()
    indexed = sorted(d["original_filename"] for d in documents if d["processing_status"] == "processed")
    for name in sorted({n for n in indexed if indexed.count(n) > 1}):
        print(f"WARNING: {name!r} is indexed {indexed.count(name)} times. Duplicates fill the top results "
              "with the same text and lower the scores. Delete the extra copies in the Documents page.")
    for case in cases:
        wanted = case.get("source_filename")
        if wanted and wanted not in indexed:
            print(f"WARNING: [{case['id']}] source_filename {wanted!r} is not an indexed document.")

    print(f"Running {len(cases)} case(s), top_k={args.top_k}"
          f"{', with judge' if args.judge else ''}{', retrieval only' if args.retrieval_only else ''}...")
    results = []
    for number, case in enumerate(cases, start=1):
        print(f"  [{number}/{len(cases)}] {case['id']}", flush=True)
        results.append(evaluate_case(case, args.top_k, answers, args.judge))
        if args.delay and number < len(cases):
            time.sleep(args.delay)

    config = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "dataset": args.dataset.name,
        "dataset_hash": dataset_hash,
        "top_k": args.top_k,
        "embedding_model": EMBEDDING_MODEL,
        "llm_model": LLM_MODEL,
        "judge_enabled": args.judge,
        "documents": indexed,
    }
    summary = summarize(results, answers, args.judge)
    problems = find_problems(results, args.judge)
    print_report(config, summary, results, problems, answers, args.judge)

    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"eval-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(
        json.dumps({"config": config, "summary": summary, "problems": problems, "results": results},
                   indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nFull results saved to: {out.relative_to(HERE.parent)}")


if __name__ == "__main__":
    main()