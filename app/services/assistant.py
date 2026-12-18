"""High-level Support Assistant orchestrator tying together RAG, history, escalation, and feedback."""

from __future__ import annotations

import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from app.config import Settings
from app.rag.chunker import DocumentChunk, load_knowledge_base
from app.rag.confidence import assess_confidence
from app.rag.responder import generate_support_response
from app.rag.retriever import HybridRetriever, contextualize_query
from app.services.storage import SupportDatabase


class SupportAssistantService:
    """Coordinates retrieval, confidence checks, conversation history, escalations, and KB updates."""

    def __init__(self, cfg: Settings) -> None:
        self.cfg = cfg
        self.db = SupportDatabase(cfg.db_path)
        self.chunks: list[DocumentChunk] = []
        self.retriever = HybridRetriever()
        self.reload_knowledge_base()

    def reload_knowledge_base(self) -> int:
        """Re-read and index all documents in knowledge_base/."""
        self.chunks = load_knowledge_base(
            self.cfg.kb_dir,
            max_chars=self.cfg.max_chunk_chars,
            overlap=self.cfg.chunk_overlap_chars,
        )
        self.retriever.index(self.chunks)
        return len(self.chunks)

    def add_document(self, category_folder: str, filename: str, content: str) -> dict[str, Any]:
        """Save a new markdown/text document into knowledge_base and re-index."""
        allowed_folders = {"faqs", "manuals", "support_docs"}
        folder = category_folder if category_folder in allowed_folders else "support_docs"
        safe_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", Path(filename).name).strip("._")
        if not safe_name:
            safe_name = "custom_doc.md"
        if not safe_name.lower().endswith((".md", ".txt")):
            safe_name += ".md"

        target_dir = self.cfg.kb_dir / folder
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / safe_name
        target_path.write_text(content, encoding="utf-8")
        chunk_count = self.reload_knowledge_base()
        return {
            "source_path": f"{folder}/{safe_name}",
            "total_chunks": chunk_count,
        }

    def inspect_retrieval(
        self,
        query: str,
        history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        """Run retrieval + confidence scoring without modifying conversation state."""
        hist = history or []
        effective_query, was_contextualized = contextualize_query(query, hist)
        retrieved = self.retriever.retrieve(effective_query, top_k=self.cfg.top_k)
        assessment = assess_confidence(
            query=query,
            retrieved=retrieved,
            history=hist,
            high_threshold=self.cfg.high_confidence_threshold,
            medium_threshold=self.cfg.medium_confidence_threshold,
        )
        return {
            "original_query": query,
            "effective_query": effective_query,
            "was_contextualized": was_contextualized,
            "assessment": asdict(assessment),
            "retrieved": [
                {
                    "chunk_id": r.chunk.chunk_id,
                    "doc_title": r.chunk.doc_title,
                    "section": r.chunk.section,
                    "category": r.chunk.category,
                    "source_path": r.chunk.source_path,
                    "tfidf_score": r.tfidf_score,
                    "bm25_score": r.bm25_score,
                    "lexical_overlap": r.lexical_overlap,
                    "combined_score": r.combined_score,
                    "text": r.chunk.text,
                }
                for r in retrieved
            ],
        }

    def handle_chat_turn(
        self,
        message: str,
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        """Process a customer message end-to-end and persist conversation + optional escalation."""
        clean_message = message.strip()
        if not clean_message:
            raise ValueError("Message cannot be empty.")

        if conversation_id:
            conv = self.db.get_conversation(conversation_id)
            if not conv:
                conv = self.db.create_conversation(title=clean_message[:48])
        else:
            title = clean_message[:48] + ("..." if len(clean_message) > 48 else "")
            conv = self.db.create_conversation(title=title)

        conv_id = conv["id"]
        # Update default title on first user turn
        if not conv.get("messages") and conv.get("title") == "New Support Chat":
            new_title = clean_message[:48] + ("..." if len(clean_message) > 48 else "")
            self.db.update_conversation(conv_id, title=new_title)

        recent_history = self.db.get_recent_messages(
            conv_id, limit=self.cfg.history_window_turns * 2
        )

        # Save user message first
        user_msg = self.db.add_message(conv_id, role="user", content=clean_message)

        # History-aware query contextualization + retrieval + confidence scoring
        effective_query, was_contextualized = contextualize_query(clean_message, recent_history)
        retrieved = self.retriever.retrieve(effective_query, top_k=self.cfg.top_k)
        assessment = assess_confidence(
            query=clean_message,
            retrieved=retrieved,
            history=recent_history,
            high_threshold=self.cfg.high_confidence_threshold,
            medium_threshold=self.cfg.medium_confidence_threshold,
        )

        ticket: dict[str, Any] | None = None
        if assessment.should_escalate:
            priority = "high" if any("Sensitive" in s or "Explicit" in s for s in assessment.signals) else "normal"
            ticket = self.db.create_escalation(
                conversation_id=conv_id,
                customer_question=clean_message,
                reason=assessment.escalation_reason or "Low retrieval confidence",
                confidence=assessment.confidence,
                confidence_band=assessment.band,
                trigger_message_id=user_msg["id"],
                priority=priority,
            )

        generated = generate_support_response(
            query=clean_message,
            retrieved=retrieved,
            assessment=assessment,
            history=recent_history,
            cfg=self.cfg,
            ticket_id=ticket["id"] if ticket else None,
        )

        confidence_details = {
            **asdict(assessment),
            "was_contextualized": was_contextualized,
            "effective_query": effective_query,
            "retrieved_chunks": [
                {
                    "chunk_id": r.chunk.chunk_id,
                    "doc_title": r.chunk.doc_title,
                    "section": r.chunk.section,
                    "category": r.chunk.category,
                    "tfidf_score": r.tfidf_score,
                    "bm25_score": r.bm25_score,
                    "lexical_overlap": r.lexical_overlap,
                    "combined_score": r.combined_score,
                }
                for r in retrieved
            ],
        }

        assistant_msg = self.db.add_message(
            conv_id,
            role="assistant",
            content=generated.answer,
            contextualized_query=effective_query if was_contextualized else None,
            confidence=assessment.confidence,
            confidence_band=assessment.band,
            confidence_details=confidence_details,
            citations=[asdict(c) for c in generated.citations],
            provider=generated.provider,
            used_fallback=generated.used_fallback,
            ticket_id=ticket["id"] if ticket else None,
        )

        return {
            "conversation_id": conv_id,
            "user_message": user_msg,
            "assistant_message": assistant_msg,
            "escalation_ticket": ticket,
        }

    def manual_escalate(self, conversation_id: str, reason: str = "") -> dict[str, Any]:
        """Allow customer to manually escalate an active conversation to a human agent."""
        conv = self.db.get_conversation(conversation_id)
        if not conv:
            raise KeyError(f"Conversation {conversation_id} not found")

        user_msgs = [m for m in conv["messages"] if m["role"] == "user"]
        last_question = user_msgs[-1]["content"] if user_msgs else "Customer requested human support"
        assistant_msgs = [m for m in conv["messages"] if m["role"] == "assistant"]
        last_conf = assistant_msgs[-1]["confidence"] if assistant_msgs and assistant_msgs[-1]["confidence"] is not None else 0.0
        last_band = assistant_msgs[-1]["confidence_band"] if assistant_msgs and assistant_msgs[-1]["confidence_band"] else "medium"

        clean_reason = reason.strip() or "Customer clicked Escalate to Human after reviewing bot response."
        ticket = self.db.create_escalation(
            conversation_id=conversation_id,
            customer_question=last_question,
            reason=clean_reason,
            confidence=float(last_conf),
            confidence_band=last_band,
            priority="high",
        )
        notice = self.db.add_message(
            conversation_id,
            role="assistant",
            content=(
                f"I've escalated this conversation to a human support specialist.\n\n"
                f"- **Ticket ID**: `{ticket['id']}`\n"
                f"- **Reason**: {clean_reason}\n\n"
                "Your full conversation history has been attached for the agent."
            ),
            provider="manual-escalation",
            used_fallback=True,
            ticket_id=ticket["id"],
        )
        return {"ticket": ticket, "message": notice}

    def list_knowledge_base_summary(self) -> dict[str, Any]:
        """Return grouped knowledge base documents and chunk statistics."""
        docs: dict[str, dict[str, Any]] = {}
        for chunk in self.chunks:
            if chunk.source_path not in docs:
                docs[chunk.source_path] = {
                    "source_path": chunk.source_path,
                    "doc_title": chunk.doc_title,
                    "category": chunk.category,
                    "chunk_count": 0,
                    "sections": [],
                }
            entry = docs[chunk.source_path]
            entry["chunk_count"] += 1
            if chunk.section not in entry["sections"]:
                entry["sections"].append(chunk.section)

        return {
            "total_documents": len(docs),
            "total_chunks": len(self.chunks),
            "llm_provider": self.cfg.active_llm_provider,
            "thresholds": {
                "high": self.cfg.high_confidence_threshold,
                "medium": self.cfg.medium_confidence_threshold,
            },
            "documents": list(docs.values()),
        }
