"""Measure speech-to-text quality: WER (word error rate) and CER (character error rate).

Usage (PowerShell, from the project folder):
    python -m scripts.eval_stt data/eval/stt_sentences.csv

The CSV has columns: id, lang, reference, transcript.
`reference` is what the speaker read. `transcript` is what the app showed, copied BEFORE any edit.
Rows with an empty transcript are listed as missing and are not counted.
"""
from __future__ import annotations

import csv
import re
import sys
import unicodedata
from pathlib import Path

DIACRITICS = re.compile("[\u064b-\u065f\u0670\u0640]")   # harakat, dagger alef, tatweel
PUNCTUATION = re.compile(r"[^\w\s]", re.UNICODE)


def normalize(text: str, arabic_spelling: bool) -> str:
    """Lowercase, no punctuation, no diacritics. Optionally merge common Arabic spelling variants."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = DIACRITICS.sub("", text)
    if arabic_spelling:
        text = re.sub("[إأآٱ]", "ا", text)
        text = text.replace("ى", "ي").replace("ة", "ه")
    text = PUNCTUATION.sub(" ", text)
    return " ".join(text.split())


def edit_distance(a: list, b: list) -> int:
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1]


def error_rates(reference: str, hypothesis: str) -> tuple[int, int, int, int]:
    """(word errors, word count, char errors, char count)"""
    ref_words, hyp_words = reference.split(), hypothesis.split()
    ref_chars, hyp_chars = list(reference.replace(" ", "")), list(hypothesis.replace(" ", ""))
    return (edit_distance(ref_words, hyp_words), len(ref_words),
            edit_distance(ref_chars, hyp_chars), len(ref_chars))


def summarize(rows: list[dict], arabic_spelling: bool) -> dict[str, dict]:
    totals: dict[str, list[int]] = {}
    for row in rows:
        if not row["transcript"].strip():
            continue
        ref = normalize(row["reference"], arabic_spelling)
        hyp = normalize(row["transcript"], arabic_spelling)
        we, wn, ce, cn = error_rates(ref, hyp)
        for key in (row["lang"], "all"):
            t = totals.setdefault(key, [0, 0, 0, 0, 0])
            t[0] += we; t[1] += wn; t[2] += ce; t[3] += cn; t[4] += 1
    return {k: {"n": t[4], "wer": t[0] / t[1] if t[1] else 0.0, "cer": t[2] / t[3] if t[3] else 0.0}
            for k, t in totals.items()}


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    with Path(argv[0]).open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    missing = [r["id"] for r in rows if not r["transcript"].strip()]
    print(f"Sentences: {len(rows)}. Filled: {len(rows) - len(missing)}. Missing: {len(missing)}")
    if missing:
        print("Missing ids:", ", ".join(missing))
    for label, merge in (("Strict (punctuation and diacritics ignored)", False),
                         ("Lenient (also merges Arabic spelling variants)", True)):
        print(f"\n{label}")
        for lang, r in sorted(summarize(rows, merge).items()):
            print(f"  {lang:>3}: n={r['n']:<3} WER={r['wer']:.1%}  CER={r['cer']:.1%}")
    print("\nWorst sentences (strict WER):")
    scored = []
    for r in rows:
        if r["transcript"].strip():
            we, wn, _, _ = error_rates(normalize(r["reference"], False), normalize(r["transcript"], False))
            scored.append((we / wn if wn else 0, r))
    for rate, r in sorted(scored, key=lambda x: -x[0])[:5]:
        print(f"  {r['id']} {rate:.0%}\n    said: {r['reference']}\n    got : {r['transcript']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
