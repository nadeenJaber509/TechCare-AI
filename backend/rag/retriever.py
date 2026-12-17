"""Policy retrieval: multilingual embeddings + ChromaDB, one result per source_id."""
from __future__ import annotations

import re
from typing import Protocol

import chromadb
from pydantic import BaseModel

from backend.rag.chunks import Chunk, load_chunks

MODEL_NAME = "intfloat/multilingual-e5-small"
COLLECTION = "techcare_policies"
DIACRITICS = re.compile(r"[\u064B-\u0652]")   # shadda and short vowels change the ranking


class Embedder(Protocol):
    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class E5Embedder:
    """E5 models need the 'query: ' and 'passage: ' prefixes."""

    def __init__(self, model_name: str = MODEL_NAME):
        from sentence_transformers import SentenceTransformer  # slow import, so done here

        self.model = SentenceTransformer(model_name)

    def _encode(self, texts: list[str]) -> list[list[float]]:
        return self.model.encode(texts, normalize_embeddings=True).tolist()

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return self._encode([f"passage: {text}" for text in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._encode([f"query: {text}"])[0]


class Passage(BaseModel):
    source_id: str
    lang: str
    title: str
    text: str
    similarity: float


class PolicyResult(BaseModel):
    found: bool
    passages: list[Passage]


class PolicyRetriever:
    """Builds the index in memory at start-up. 30 chunks take very little time and never go stale."""

    def __init__(self, embedder: Embedder, chunks: list[Chunk] | None = None,
                 min_similarity: float = 0.0, client=None):
        chunks = chunks if chunks is not None else load_chunks()
        self.embedder = embedder
        self.min_similarity = min_similarity
        self.size = len(chunks)
        client = client or chromadb.EphemeralClient()
        if COLLECTION in [c.name for c in client.list_collections()]:
            client.delete_collection(COLLECTION)
        self.collection = client.create_collection(
            COLLECTION, configuration={"hnsw": {"space": "cosine"}}, embedding_function=None
        )
        self.collection.add(
            ids=[c.id for c in chunks],
            embeddings=embedder.embed_passages([f"{c.title}\n{c.text}" for c in chunks]),
            documents=[c.text for c in chunks],
            metadatas=[{"source_id": c.source_id, "lang": c.lang, "title": c.title} for c in chunks],
        )

    def retrieve_policy(self, query: str, k: int = 3) -> PolicyResult:
        query = DIACRITICS.sub("", query).strip()
        if not query or k < 1:
            return PolicyResult(found=False, passages=[])
        # Ask for all chunks: the two languages of one passage must not fill two of the k places.
        answer = self.collection.query(
            query_embeddings=[self.embedder.embed_query(query)],
            n_results=self.size,
            include=["documents", "metadatas", "distances"],
        )
        best: dict[str, Passage] = {}
        for text, meta, distance in zip(answer["documents"][0], answer["metadatas"][0],
                                        answer["distances"][0]):
            similarity = 1 - distance
            if similarity < self.min_similarity or meta["source_id"] in best:
                continue
            best[meta["source_id"]] = Passage(text=text, similarity=similarity, **meta)
        passages = sorted(best.values(), key=lambda p: p.similarity, reverse=True)[:k]
        return PolicyResult(found=bool(passages), passages=passages)
