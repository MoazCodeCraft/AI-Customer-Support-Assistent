"""Hybrid RAG retriever combining TF-IDF cosine similarity and BM25 lexical ranking."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Sequence

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.rag.chunker import DocumentChunk


STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "could",
        "did", "do", "does", "for", "from", "get", "had", "has", "have", "how",
        "i", "if", "in", "into", "is", "it", "its", "me", "my", "no", "not",
        "of", "on", "or", "our", "out", "please", "so", "that", "the", "their",
        "them", "then", "there", "these", "they", "this", "to", "up", "was",
        "we", "were", "what", "when", "where", "which", "who", "why", "will",
        "with", "would", "you", "your",
    }
)


def tokenize(text: str, drop_stopwords: bool = False) -> list[str]:
    """Tokenize alphanumeric terms (preserving codes like 2fa, nh-300, rma, 429)."""
    tokens = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower())
    expanded: list[str] = []
    for tok in tokens:
        expanded.append(tok)
        if "-" in tok:
            expanded.extend(part for part in tok.split("-") if part)
    if drop_stopwords:
        return [t for t in expanded if t not in STOPWORDS and len(t) > 1]
    return expanded


@dataclass(frozen=True)
class RetrievedChunk:
    """A chunk paired with per-signal similarity scores."""

    chunk: DocumentChunk
    tfidf_score: float
    bm25_score: float
    lexical_overlap: float
    combined_score: float


class HybridRetriever:
    """In-memory hybrid retriever over DocumentChunks with live re-indexing."""

    def __init__(self, chunks: Sequence[DocumentChunk] | None = None) -> None:
        self.chunks: list[DocumentChunk] = list(chunks or [])
        self._vectorizer: TfidfVectorizer | None = None
        self._tfidf_matrix = None
        self._doc_tokens: list[list[str]] = []
        self._doc_freqs: Counter[str] = Counter()
        self._avg_dl: float = 0.0
        if self.chunks:
            self.index(self.chunks)

    def index(self, chunks: Sequence[DocumentChunk]) -> None:
        """Build TF-IDF and BM25 indexes from the provided chunks."""
        self.chunks = list(chunks)
        if not self.chunks:
            self._vectorizer = None
            self._tfidf_matrix = None
            self._doc_tokens = []
            self._doc_freqs = Counter()
            self._avg_dl = 0.0
            return

        corpus = [c.text for c in self.chunks]
        self._vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            sublinear_tf=True,
            stop_words="english",
            token_pattern=r"(?u)\b[a-zA-Z0-9][a-zA-Z0-9\-_]*\b",
        )
        self._tfidf_matrix = self._vectorizer.fit_transform(corpus)

        self._doc_tokens = [tokenize(c.text, drop_stopwords=True) for c in self.chunks]
        self._doc_freqs = Counter()
        for doc_toks in self._doc_tokens:
            for term in set(doc_toks):
                self._doc_freqs[term] += 1
        total_len = sum(len(t) for t in self._doc_tokens)
        self._avg_dl = total_len / len(self._doc_tokens) if self._doc_tokens else 1.0

    def _bm25_scores(self, query_tokens: list[str], k1: float = 1.5, b: float = 0.75) -> np.ndarray:
        """Compute Okapi BM25 scores and squash into [0, 1] for calibration."""
        n_docs = len(self.chunks)
        if n_docs == 0 or not query_tokens:
            return np.zeros(n_docs, dtype=float)

        raw_scores = np.zeros(n_docs, dtype=float)
        unique_q = list(dict.fromkeys(query_tokens))
        for idx, doc_toks in enumerate(self._doc_tokens):
            dl = len(doc_toks) or 1
            tf_counts = Counter(doc_toks)
            score = 0.0
            for term in unique_q:
                df = self._doc_freqs.get(term, 0)
                if df == 0:
                    continue
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                tf = tf_counts.get(term, 0)
                if tf > 0:
                    denom = tf + k1 * (1.0 - b + b * (dl / max(self._avg_dl, 1.0)))
                    score += idf * ((tf * (k1 + 1.0)) / denom)
            raw_scores[idx] = score

        # Calibrated saturation curve so exact strong matches map cleanly toward ~0.7-0.95
        # without falsely inflating single weak matches to 1.0 like min-max normalization would.
        return raw_scores / (raw_scores + 4.0)

    def retrieve(self, query: str, top_k: int = 4) -> list[RetrievedChunk]:
        """Retrieve top_k chunks ranked by weighted TF-IDF + BM25 + lexical coverage."""
        if not self.chunks or self._vectorizer is None or self._tfidf_matrix is None:
            return []

        cleaned = query.strip()
        if not cleaned:
            return []

        q_vec = self._vectorizer.transform([cleaned])
        tfidf_scores = cosine_similarity(q_vec, self._tfidf_matrix).ravel()

        q_tokens = tokenize(cleaned, drop_stopwords=True)
        if not q_tokens:
            q_tokens = tokenize(cleaned, drop_stopwords=False)
        bm25_scores = self._bm25_scores(q_tokens)

        q_term_set = set(q_tokens)
        results: list[RetrievedChunk] = []

        for idx, chunk in enumerate(self.chunks):
            doc_set = set(self._doc_tokens[idx])
            if q_term_set:
                overlap = len(q_term_set & doc_set) / len(q_term_set)
            else:
                overlap = 0.0

            tfidf = float(max(0.0, min(1.0, tfidf_scores[idx])))
            bm25 = float(max(0.0, min(1.0, bm25_scores[idx])))
            combined = 0.45 * tfidf + 0.35 * bm25 + 0.20 * overlap

            results.append(
                RetrievedChunk(
                    chunk=chunk,
                    tfidf_score=round(tfidf, 4),
                    bm25_score=round(bm25, 4),
                    lexical_overlap=round(overlap, 4),
                    combined_score=round(combined, 4),
                )
            )

        results.sort(key=lambda item: item.combined_score, reverse=True)
        return results[:top_k]


def contextualize_query(
    current_query: str,
    history: Sequence[dict[str, str]],
    max_prior_user_turns: int = 2,
) -> tuple[str, bool]:
    """Enrich ambiguous follow-up queries with recent user context from conversation history.

    Returns (contextualized_query, was_contextualized).
    """
    q = current_query.strip()
    if not history:
        return q, False

    q_tokens = tokenize(q, drop_stopwords=True)
    pronoun_or_followup = bool(
        re.search(
            r"\b(it|its|that|this|they|them|those|these|same|again|still|also|what about|how long|how do i do that)\b",
            q.lower(),
        )
    )
    is_short_followup = len(q_tokens) <= 3 or pronoun_or_followup
    if not is_short_followup:
        return q, False

    prior_user_msgs = [
        m["content"].strip()
        for m in history
        if m.get("role") == "user" and m.get("content", "").strip()
    ]
    if not prior_user_msgs:
        return q, False

    context_tail = " ".join(prior_user_msgs[-max_prior_user_turns:])
    context_terms = tokenize(context_tail, drop_stopwords=True)
    # Append up to 8 distinct topic terms so follow-up retrieval resolves pronouns without drowning the current question
    seen = set(q_tokens)
    extra_terms = []
    for term in context_terms:
        if term not in seen:
            seen.add(term)
            extra_terms.append(term)
        if len(extra_terms) >= 8:
            break

    if not extra_terms:
        return q, False

    return f"{q} {' '.join(extra_terms)}", True
