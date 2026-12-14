"""Split the policy Markdown into one chunk per passage and language."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

KB_DIR = Path(__file__).resolve().parents[2] / "data" / "knowledge_base"

_HEADING = re.compile(r"^## +(TC-[A-Z]+-\d{2}) +— +(.+)$", re.M)
_BODY = {
    "en": re.compile(r"^\*\*English:\*\*\s*(.+)$", re.M),
    "ar": re.compile(r"^\*\*العربية:\*\*\s*(.+)$", re.M),
}


@dataclass(frozen=True)
class Chunk:
    id: str          # e.g. TC-WAR-01:ar
    source_id: str   # e.g. TC-WAR-01
    lang: str        # "en" or "ar"
    title: str
    text: str
    file: str


def load_chunks(kb_dir: Path = KB_DIR) -> list[Chunk]:
    """Fail loudly on a broken passage, so no policy is silently missing from the index."""
    chunks: list[Chunk] = []
    for path in sorted(Path(kb_dir).glob("*.md")):
        content = path.read_text(encoding="utf-8")
        headings = list(_HEADING.finditer(content))
        for i, heading in enumerate(headings):
            end = headings[i + 1].start() if i + 1 < len(headings) else len(content)
            block = content[heading.end():end]
            source_id, title = heading.group(1), heading.group(2).strip()
            for lang, pattern in _BODY.items():
                body = pattern.search(block)
                if not body:
                    raise ValueError(f"{path.name}: {source_id} has no '{lang}' text")
                chunks.append(Chunk(f"{source_id}:{lang}", source_id, lang, title,
                                    body.group(1).strip(), path.name))
    if not chunks:
        raise ValueError(f"no policy passages found in {kb_dir}")
    ids = [chunk.id for chunk in chunks]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate source_id in the knowledge base")
    return chunks
