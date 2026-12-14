"""Offline RAG tests: a fake embedder, a real in-memory ChromaDB, no model download."""
import pytest

from backend.rag.chunks import load_chunks
from backend.rag.retriever import PolicyRetriever
from scripts.eval_rag import load_questions


class FakeEmbedder:
    """Counts three words. Enough to control which passage is closest."""

    WORDS = ("warranty", "battery", "hours")

    def _vector(self, text):
        return [float(text.lower().count(word)) for word in self.WORDS] + [0.1]

    def embed_passages(self, texts):
        return [self._vector(t) for t in texts]

    def embed_query(self, text):
        return self._vector(text)


@pytest.fixture(scope="module")
def chunks():
    return load_chunks()


def test_every_passage_has_both_languages(chunks):
    assert len(chunks) == 30
    assert len({c.source_id for c in chunks}) == 15
    assert sorted(c.lang for c in chunks) == ["ar"] * 15 + ["en"] * 15


def test_broken_passage_is_an_error(tmp_path):
    (tmp_path / "bad.md").write_text("## TC-BAD-01 — Title\n**English:** only", encoding="utf-8")
    with pytest.raises(ValueError, match="no 'ar' text"):
        load_chunks(tmp_path)


def test_one_result_per_source(chunks):
    result = PolicyRetriever(FakeEmbedder(), chunks).retrieve_policy("battery", k=3)
    ids = [p.source_id for p in result.passages]
    assert len(ids) == len(set(ids)) == 3
    assert result.passages[0].source_id.startswith(("TC-SAFE", "TC-REP"))


def test_threshold_and_empty_query_return_nothing(chunks):
    retriever = PolicyRetriever(FakeEmbedder(), chunks, min_similarity=1.01)
    assert retriever.retrieve_policy("warranty").found is False
    assert retriever.retrieve_policy("   ").passages == []


def test_questions_point_to_real_passages(chunks):
    questions = load_questions()
    known = {c.source_id for c in chunks}
    assert len(questions) == 30
    assert sum(not q["expected_source_id"] for q in questions) == 8
    assert all(q["expected_source_id"] in known for q in questions if q["expected_source_id"])
