"""Grounded response generator, fallback messaging, and optional LLM integration."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

from app.config import Settings
from app.rag.confidence import ConfidenceAssessment
from app.rag.retriever import RetrievedChunk, tokenize


@dataclass(frozen=True)
class Citation:
    """Source attribution returned with every RAG answer."""

    chunk_id: str
    doc_title: str
    section: str
    category: str
    source_path: str
    score: float
    excerpt: str


@dataclass(frozen=True)
class GeneratedResponse:
    """Complete assistant turn output."""

    answer: str
    citations: list[Citation]
    provider: str
    used_fallback: bool


def _strip_chunk_header(chunk_text: str) -> str:
    """Remove the synthetic '[Category] Title — Section' prefix line before presenting text."""
    lines = chunk_text.splitlines()
    if lines and lines[0].startswith("["):
        return "\n".join(lines[1:]).strip()
    return chunk_text.strip()


def _extractive_grounded_answer(
    query: str,
    retrieved: Sequence[RetrievedChunk],
    assessment: ConfidenceAssessment,
) -> str:
    """Build a crisp, strictly grounded answer directly from retrieved passages."""
    q_terms = set(tokenize(query, drop_stopwords=True))
    top_chunks = [r for r in retrieved[:3] if r.combined_score >= 0.16]
    if not top_chunks:
        top_chunks = list(retrieved[:1])

    selected_blocks: list[str] = []
    for idx, item in enumerate(top_chunks):
        # Include secondary chunks only if reasonably close to the top score
        if idx > 0 and item.combined_score < top_chunks[0].combined_score * 0.58:
            continue
        body = _strip_chunk_header(item.chunk.text)
        lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
        if not lines:
            continue

        # Prefer keeping full structured lists/steps intact when concise, else rank relevant lines
        if len(body) <= 520:
            snippet = body
        else:
            scored_lines: list[tuple[int, int, str]] = []
            for pos, line in enumerate(lines):
                line_terms = set(tokenize(line, drop_stopwords=True))
                overlap = len(q_terms & line_terms)
                scored_lines.append((overlap, -pos, line))
            scored_lines.sort(reverse=True)
            chosen_indices = sorted(
                lines.index(line) for _, _, line in scored_lines[:5]
            )
            snippet = "\n".join(lines[i] for i in chosen_indices)

        cite = f"[{item.chunk.doc_title} > {item.chunk.section}]"
        selected_blocks.append(f"{snippet}\n*(Source: {cite})*")

    joined = "\n\n".join(selected_blocks)
    if assessment.band == "medium":
        return (
            "Here is the closest information I found in our documentation, though it may not cover every detail of your question:\n\n"
            f"{joined}\n\n"
            "Could you share a bit more detail (such as your product model, error message, or account plan)? "
            "If this doesn't resolve your issue, you can click **Escalate to Human** anytime."
        )
    return joined


def _build_llm_prompt(
    query: str,
    retrieved: Sequence[RetrievedChunk],
    history: Sequence[dict[str, str]],
    band: str,
) -> tuple[str, str]:
    """Construct strict grounded system and user prompts for external LLM providers."""
    context_parts = []
    for i, item in enumerate(retrieved, start=1):
        body = _strip_chunk_header(item.chunk.text)
        context_parts.append(
            f"[Source {i}: {item.chunk.doc_title} > {item.chunk.section} ({item.chunk.category}, score={item.combined_score:.2f})]\n{body}"
        )
    context_block = "\n\n---\n\n".join(context_parts)

    history_lines = []
    for msg in history[-6:]:
        role = "Customer" if msg.get("role") == "user" else "Assistant"
        history_lines.append(f"{role}: {msg.get('content', '').strip()}")
    history_block = "\n".join(history_lines) if history_lines else "(None)"

    system_prompt = (
        "You are NovaTech's AI Customer Support Assistant.\n"
        "Answer ONLY using the provided support documentation sources.\n"
        "Rules:\n"
        "1. Never invent policies, prices, timelines, or technical steps not explicitly in the sources.\n"
        "2. Cite supporting sources inline as [Doc Title > Section].\n"
        "3. If confidence band is 'medium', state any gaps clearly and ask a brief clarifying question.\n"
        "4. Keep responses concise, helpful, and formatted in clean Markdown."
    )
    user_prompt = (
        f"Confidence Band: {band}\n\n"
        f"Recent Conversation:\n{history_block}\n\n"
        f"Retrieved Documentation:\n{context_block}\n\n"
        f"Customer Question: {query}"
    )
    return system_prompt, user_prompt


def _call_optional_llm(
    cfg: Settings,
    system_prompt: str,
    user_prompt: str,
) -> tuple[str | None, str]:
    """Try configured LLM provider; return (text_or_None, provider_label)."""
    provider = cfg.active_llm_provider
    if provider == "local-extractive":
        return None, provider

    try:
        if provider == "gemini":
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=cfg.gemini_api_key)
            model_name = cfg.llm_model or "gemini-2.5-flash"
            resp = client.models.generate_content(
                model=model_name,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.2,
                ),
            )
            if resp.text:
                return resp.text.strip(), f"gemini:{model_name}"

        elif provider == "openai":
            from openai import OpenAI

            client = OpenAI(api_key=cfg.openai_api_key)
            model_name = cfg.llm_model or "gpt-4o-mini"
            resp = client.chat.completions.create(
                model=model_name,
                temperature=0.2,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            text = resp.choices[0].message.content
            if text:
                return text.strip(), f"openai:{model_name}"

        elif provider == "anthropic":
            from anthropic import Anthropic

            client = Anthropic(api_key=cfg.anthropic_api_key)
            model_name = cfg.llm_model or "claude-3-5-haiku-latest"
            resp = client.messages.create(
                model=model_name,
                max_tokens=700,
                temperature=0.2,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )
            blocks = [b.text for b in resp.content if getattr(b, "type", "") == "text"]
            if blocks:
                return "\n".join(blocks).strip(), f"anthropic:{model_name}"
    except Exception:
        # Gracefully fall back to local extractive grounded mode if API call fails
        return None, "local-extractive-fallback"

    return None, "local-extractive"


def build_fallback_response(
    query: str,
    assessment: ConfidenceAssessment,
    ticket_id: str,
) -> str:
    """Create an honest, helpful fallback message when escalating to a human agent."""
    reason = assessment.escalation_reason or "This question falls outside our verified support documentation."
    return (
        f"I want to make sure you get an accurate answer, so I'm escalating this to a human support specialist.\n\n"
        f"- **Reason**: {reason}\n"
        f"- **Ticket ID**: `{ticket_id}`\n"
        f"- **Retrieval Confidence**: {assessment.confidence:.0%} (`{assessment.band}`)\n\n"
        "A support agent now has your full conversation history and can reply directly in this ticket queue. "
        "You can also check or simulate the human agent reply under the **Human Escalations** tab."
    )


def generate_support_response(
    query: str,
    retrieved: Sequence[RetrievedChunk],
    assessment: ConfidenceAssessment,
    history: Sequence[dict[str, str]],
    cfg: Settings,
    ticket_id: str | None = None,
) -> GeneratedResponse:
    """Generate either a grounded RAG answer or a safe fallback escalation response."""
    citations = [
        Citation(
            chunk_id=r.chunk.chunk_id,
            doc_title=r.chunk.doc_title,
            section=r.chunk.section,
            category=r.chunk.category,
            source_path=r.chunk.source_path,
            score=r.combined_score,
            excerpt=_strip_chunk_header(r.chunk.text)[:260],
        )
        for r in retrieved
        if r.combined_score >= 0.12
    ]

    if assessment.should_escalate:
        resolved_ticket = ticket_id or "ESC-PENDING"
        return GeneratedResponse(
            answer=build_fallback_response(query, assessment, resolved_ticket),
            citations=citations,
            provider="fallback-escalation",
            used_fallback=True,
        )

    system_prompt, user_prompt = _build_llm_prompt(query, retrieved, history, assessment.band)
    llm_text, provider = _call_optional_llm(cfg, system_prompt, user_prompt)
    if llm_text:
        return GeneratedResponse(
            answer=llm_text,
            citations=citations,
            provider=provider,
            used_fallback=False,
        )

    extractive_text = _extractive_grounded_answer(query, retrieved, assessment)
    return GeneratedResponse(
        answer=extractive_text,
        citations=citations,
        provider=provider,
        used_fallback=False,
    )
