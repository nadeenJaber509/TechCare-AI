"""Measure Recall@3 and help choose the similarity threshold.

Run from the repository root:  python -m scripts.eval_rag
"""
from __future__ import annotations

import csv
from pathlib import Path

from backend.rag.retriever import E5Embedder, PolicyRetriever

QUESTIONS = Path(__file__).resolve().parents[1] / "data/evaluation/rag_questions.csv"


def load_questions(path: Path = QUESTIONS) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def evaluate(retriever: PolicyRetriever, questions: list[dict], k: int = 3) -> list[dict]:
    rows = []
    for q in questions:
        passages = retriever.retrieve_policy(q["question"], k=k).passages
        found = [p.source_id for p in passages]
        rows.append({**q, "found": found,
                     "top": passages[0].similarity if passages else 0.0,
                     "hit": q["expected_source_id"] in found if q["expected_source_id"] else None})
    return rows


def main() -> None:
    rows = evaluate(PolicyRetriever(E5Embedder()), load_questions())
    answerable = [r for r in rows if r["hit"] is not None]
    unanswerable = [r for r in rows if r["hit"] is None]
    for lang in ("en", "ar"):
        part = [r for r in answerable if r["lang"] == lang]
        print(f"Recall@3 {lang}: {sum(r['hit'] for r in part)}/{len(part)}")
    for r in answerable:
        if not r["hit"]:
            print(f"  MISS {r['id']} expected {r['expected_source_id']} got {r['found']}")
    print("\nthreshold  answerable_kept  unanswerable_rejected")
    for step in range(70, 93, 2):
        t = step / 100
        kept = sum(r["top"] >= t for r in answerable)
        rejected = sum(r["top"] < t for r in unanswerable)
        print(f"{t:.2f}       {kept}/{len(answerable)}            {rejected}/{len(unanswerable)}")


if __name__ == "__main__":
    main()
