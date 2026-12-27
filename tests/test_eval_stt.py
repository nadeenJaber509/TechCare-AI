from scripts.eval_stt import edit_distance, error_rates, normalize, summarize


def test_edit_distance():
    assert edit_distance(list("kitten"), list("sitting")) == 3
    assert edit_distance([], ["a"]) == 1


def test_normalize_ignores_punctuation_and_diacritics():
    assert normalize("بَدّي احجز، موعد!", False) == "بدي احجز موعد"


def test_lenient_merges_spelling_variants():
    assert normalize("أحجز مدرسة", True) == normalize("احجز مدرسه", True)
    assert normalize("أحجز", False) != normalize("احجز", False)


def test_error_rates_counts_words_and_chars():
    we, wn, ce, cn = error_rates("i want a repair", "i want repair")
    assert (we, wn) == (1, 4)
    assert cn == 12 and ce == 1


def test_summary_skips_empty_transcripts_and_groups_by_language():
    rows = [{"id": "1", "lang": "en", "reference": "a b c d", "transcript": "a b c x"},
            {"id": "2", "lang": "ar", "reference": "بدي موعد", "transcript": "بدي موعد"},
            {"id": "3", "lang": "ar", "reference": "x y", "transcript": ""}]
    s = summarize(rows, False)
    assert s["en"]["wer"] == 0.25 and s["ar"]["wer"] == 0 and s["all"]["n"] == 2
