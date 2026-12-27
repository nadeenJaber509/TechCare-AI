"""Run the hold-out RAG questions ONCE and print the numbers.

Run from the repository root (PowerShell):
    python -m scripts.eval_rag_holdout

The questions in data/evaluation/rag_questions_holdout.csv were written after the retriever
was tuned. Commit the CSV BEFORE the first run. Do not change a question after you see a result.
"""
from __future__ import annotations

from pathlib import Path

from backend.rag.retriever import E5Embedder, PolicyRetriever
from scripts.eval_rag import load_questions

HOLDOUT = Path(__file__).resolve().parents[1] / "data/evaluation/rag_questions_holdout.csv"
CHAT_THRESHOLD = 0.80   # the value chat_app.py uses (MIN_SIMILARITY)


def main() -> None:
    retriever = PolicyRetriever(E5Embedder())
    rows = []
    for q in load_questions(HOLDOUT):
        found = retriever.retrieve_policy(q["question"], k=5).passages
        ids = [p.source_id for p in found]
        rows.append({**q, "ids": ids, "top": found[0].similarity if found else 0.0})
    answerable = [r for r in rows if r["expected_source_id"]]
    unanswerable = [r for r in rows if not r["expected_source_id"]]

    print(f"Answerable: {len(answerable)}. Not answerable from the documents: {len(unanswerable)}\n")
    for k in (1, 3, 5):
        hits = sum(r["expected_source_id"] in r["ids"][:k] for r in answerable)
        print(f"Recall@{k}: {hits}/{len(answerable)} = {hits / len(answerable):.0%}")
    print("\nMisses at k=3:")
    for r in answerable:
        if r["expected_source_id"] not in r["ids"][:3]:
            print(f"  {r['id']} expected {r['expected_source_id']} got {r['ids'][:3]}  | {r['question']}")
    print("\nTop similarity per question (answerable vs not answerable):")
    for label, part in (("answerable", answerable), ("not answerable", unanswerable)):
        scores = sorted(r["top"] for r in part)
        print(f"  {label}: min {scores[0]:.3f}, median {scores[len(scores) // 2]:.3f}, max {scores[-1]:.3f}")
    kept = sum(r["top"] >= CHAT_THRESHOLD for r in answerable)
    rejected = sum(r["top"] < CHAT_THRESHOLD for r in unanswerable)
    print(f"\nWith the chat threshold {CHAT_THRESHOLD}: answerable kept {kept}/{len(answerable)}, "
          f"not answerable rejected {rejected}/{len(unanswerable)}")
    print("\nAll rows:")
    for r in rows:
        mark = "-" if not r["expected_source_id"] else ("ok" if r["expected_source_id"] in r["ids"][:3] else "MISS")
        print(f"  {r['id']} {mark:<4} top={r['top']:.3f} expected={r['expected_source_id'] or '(none)':<10} got={r['ids'][:3]}")


if __name__ == "__main__":
    main()
