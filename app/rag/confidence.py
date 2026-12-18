"""Retrieval confidence scoring and human-escalation signal detection."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Sequence

from app.rag.retriever import RetrievedChunk


HUMAN_REQUEST_PATTERNS = (
    r"\b(human|agent|representative|person|support team|real person|live chat|speak to someone|talk to someone|escalate)\b",
    r"\b(manager|supervisor|tier 2|specialist)\b",
)

SENSITIVE_ESCALATION_PATTERNS = (
    r"\b(unauthorized charge|fraud|hacked|compromised|stolen|legal|lawsuit|subpoena|chargeback)\b",
    r"\b(double charged|charged twice|billing dispute)\b",
)


@dataclass(frozen=True)
class ConfidenceAssessment:
    """Transparent breakdown of why a query received its confidence score and escalation status."""

    confidence: float
    band: str  # "high" | "medium" | "low"
    top_score: float
    mean_top_k: float
    score_margin: float
    lexical_coverage: float
    should_escalate: bool
    escalation_reason: str | None
    signals: list[str] = field(default_factory=list)


def assess_confidence(
    query: str,
    retrieved: Sequence[RetrievedChunk],
    history: Sequence[dict[str, str]] = (),
    high_threshold: float = 0.52,
    medium_threshold: float = 0.28,
) -> ConfidenceAssessment:
    """Evaluate retrieval quality and determine whether to answer, clarify, or escalate."""
    q_lower = query.lower().strip()
    signals: list[str] = []

    explicit_human = any(re.search(pat, q_lower) for pat in HUMAN_REQUEST_PATTERNS)
    sensitive_issue = any(re.search(pat, q_lower) for pat in SENSITIVE_ESCALATION_PATTERNS)

    # Check if recent assistant turns were also low-confidence / unresolved
    recent_low_turns = sum(
        1
        for msg in history[-4:]
        if msg.get("role") == "assistant" and msg.get("confidence_band") == "low"
    )

    if not retrieved:
        signals.append("No matching chunks found in knowledge base")
        return ConfidenceAssessment(
            confidence=0.0,
            band="low",
            top_score=0.0,
            mean_top_k=0.0,
            score_margin=0.0,
            lexical_coverage=0.0,
            should_escalate=True,
            escalation_reason="No relevant documentation found in knowledge base.",
            signals=signals,
        )

    top = retrieved[0]
    top_score = top.combined_score
    top_k_scores = [r.combined_score for r in retrieved]
    mean_top_k = sum(top_k_scores) / len(top_k_scores)
    tail_score = retrieved[-1].combined_score if len(retrieved) > 1 else 0.0
    score_margin = max(0.0, top_score - tail_score)
    lexical_coverage = top.lexical_overlap

    # Weighted confidence calibration in [0, 1]
    raw_conf = (
        0.58 * top_score
        + 0.17 * mean_top_k
        + 0.15 * lexical_coverage
        + 0.10 * min(1.0, score_margin * 2.5)
    )
    confidence = round(max(0.0, min(1.0, raw_conf)), 4)

    if confidence >= high_threshold and top_score >= 0.38:
        band = "high"
        signals.append(f"Strong match in {top.chunk.doc_title} ({top.chunk.section})")
    elif confidence >= medium_threshold and top_score >= 0.22:
        band = "medium"
        signals.append("Partial documentation match; may need clarification")
    else:
        band = "low"
        signals.append("Weak retrieval scores across all knowledge base sources")

    if lexical_coverage >= 0.6:
        signals.append("High query-term coverage")
    elif lexical_coverage < 0.25:
        signals.append("Low query-term overlap with retrieved passages")

    if score_margin >= 0.12:
        signals.append("Clear separation between top result and runner-up")

    should_escalate = False
    escalation_reason: str | None = None

    if explicit_human:
        should_escalate = True
        escalation_reason = "Customer explicitly requested a human support agent."
        signals.append("Explicit human handoff requested")
    elif sensitive_issue:
        should_escalate = True
        escalation_reason = "Sensitive billing/security issue requires human verification."
        signals.append("Sensitive billing or security keyword detected")
    elif band == "low":
        should_escalate = True
        escalation_reason = (
            f"Retrieval confidence ({confidence:.0%}) is below the safe answer threshold ({medium_threshold:.0%})."
        )
    elif recent_low_turns >= 2 and band != "high":
        should_escalate = True
        escalation_reason = "Repeated low-confidence turns indicate unresolved customer issue."
        signals.append("Consecutive unresolved turns detected")

    return ConfidenceAssessment(
        confidence=confidence,
        band=band,
        top_score=round(top_score, 4),
        mean_top_k=round(mean_top_k, 4),
        score_margin=round(score_margin, 4),
        lexical_coverage=round(lexical_coverage, 4),
        should_escalate=should_escalate,
        escalation_reason=escalation_reason,
        signals=signals,
    )
