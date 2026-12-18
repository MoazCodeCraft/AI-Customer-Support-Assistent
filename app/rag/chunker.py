"""Structure-aware document chunker for FAQs, product manuals, and support documentation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


CATEGORY_LABELS = {
    "faqs": "FAQ",
    "manuals": "Product Manual",
    "support_docs": "Support Doc",
}


@dataclass(frozen=True)
class DocumentChunk:
    """A single indexed passage with source metadata for citations and confidence inspection."""

    chunk_id: str
    source_path: str
    doc_title: str
    section: str
    category: str
    text: str
    char_count: int


def infer_category(path: Path, kb_root: Path) -> str:
    """Infer document category from its top-level folder inside knowledge_base."""
    try:
        rel = path.relative_to(kb_root)
        if len(rel.parts) > 1:
            return CATEGORY_LABELS.get(rel.parts[0].lower(), rel.parts[0])
    except ValueError:
        pass
    return "Support Doc"


def _split_large_block(text: str, max_chars: int, overlap: int) -> list[str]:
    """Split oversized sections along paragraph or sentence boundaries with overlap."""
    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else []

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        if len(current) + len(para) + 2 <= max_chars:
            current = f"{current}\n\n{para}".strip()
        else:
            if current:
                chunks.append(current)
                tail = current[-overlap:].strip() if overlap > 0 else ""
                current = f"{tail}\n\n{para}".strip() if tail and len(tail) + len(para) + 2 <= max_chars else para
            else:
                # Single long paragraph: split by sentence boundaries
                sentences = re.split(r"(?<=[.!?])\s+", para)
                buf = ""
                for sent in sentences:
                    if len(buf) + len(sent) + 1 <= max_chars:
                        buf = f"{buf} {sent}".strip()
                    else:
                        if buf:
                            chunks.append(buf)
                        buf = sent
                if buf:
                    current = buf
    if current:
        chunks.append(current)
    return chunks


def chunk_markdown_file(
    path: Path,
    kb_root: Path,
    max_chars: int = 900,
    overlap: int = 140,
) -> list[DocumentChunk]:
    """Parse a markdown or plain-text document into heading-aware chunks."""
    raw = path.read_text(encoding="utf-8")
    rel_path = path.relative_to(kb_root).as_posix() if path.is_relative_to(kb_root) else path.name
    category = infer_category(path, kb_root)

    lines = raw.splitlines()
    doc_title = path.stem.replace("_", " ").title()
    h2_section = "Overview"
    h3_section = ""
    buffer: list[str] = []
    sections: list[tuple[str, str]] = []

    def flush() -> None:
        body = "\n".join(buffer).strip()
        if not body:
            return
        label = f"{h2_section} > {h3_section}" if h3_section else h2_section
        sections.append((label, body))

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("# ") and not stripped.startswith("## "):
            doc_title = stripped[2:].strip()
        elif stripped.startswith("## "):
            flush()
            buffer.clear()
            h2_section = stripped[3:].strip()
            h3_section = ""
        elif stripped.startswith("### "):
            flush()
            buffer.clear()
            h3_section = stripped[4:].strip()
        else:
            buffer.append(line)

    flush()

    if not sections and raw.strip():
        sections = [("Full Document", raw.strip())]

    result: list[DocumentChunk] = []
    chunk_idx = 0
    for section_label, body in sections:
        parts = _split_large_block(body, max_chars=max_chars, overlap=overlap)
        for part in parts:
            chunk_idx += 1
            enriched_text = f"[{category}] {doc_title} — {section_label}\n{part}"
            result.append(
                DocumentChunk(
                    chunk_id=f"{rel_path}::c{chunk_idx}",
                    source_path=rel_path,
                    doc_title=doc_title,
                    section=section_label,
                    category=category,
                    text=enriched_text,
                    char_count=len(part),
                )
            )
    return result


def load_knowledge_base(
    kb_root: Path,
    max_chars: int = 900,
    overlap: int = 140,
    extensions: Iterable[str] = (".md", ".txt"),
) -> list[DocumentChunk]:
    """Load and chunk all supported files under the knowledge_base directory."""
    if not kb_root.exists():
        return []

    ext_set = {e.lower() for e in extensions}
    chunks: list[DocumentChunk] = []
    for file_path in sorted(kb_root.rglob("*")):
        if file_path.is_file() and file_path.suffix.lower() in ext_set:
            chunks.extend(
                chunk_markdown_file(
                    file_path,
                    kb_root=kb_root,
                    max_chars=max_chars,
                    overlap=overlap,
                )
            )
    return chunks
