"""End-to-end tests for RAG retrieval, confidence, fallback escalation, history, feedback, and HTTP API."""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.config import Settings
from app.server import create_server
from app.services.assistant import SupportAssistantService


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class SupportAssistantTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="rag_support_test_"))
        self.kb_copy = self.tmp_dir / "knowledge_base"
        shutil.copytree(PROJECT_ROOT / "knowledge_base", self.kb_copy)

        self.cfg = Settings(
            base_dir=PROJECT_ROOT,
            kb_dir=self.kb_copy,
            data_dir=self.tmp_dir / "data",
            db_path=self.tmp_dir / "data" / "test_support.db",
            web_dir=PROJECT_ROOT / "web",
            openai_api_key="",
            gemini_api_key="",
            anthropic_api_key="",
        )
        self.service = SupportAssistantService(self.cfg)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_knowledge_base_chunks_all_categories(self) -> None:
        summary = self.service.list_knowledge_base_summary()
        self.assertGreaterEqual(summary["total_documents"], 8)
        self.assertGreaterEqual(summary["total_chunks"], 20)
        categories = {d["category"] for d in summary["documents"]}
        self.assertEqual(categories, {"FAQ", "Product Manual", "Support Doc"})

    def test_high_confidence_rag_answer_and_citations(self) -> None:
        res = self.service.handle_chat_turn("What does a solid purple LED on my NovaHub Pro mean?")
        msg = res["assistant_message"]
        self.assertIsNone(res["escalation_ticket"])
        self.assertFalse(msg["used_fallback"])
        self.assertIn(msg["confidence_band"], ("high", "medium"))
        self.assertGreaterEqual(msg["confidence"], 0.35)
        self.assertIn("firmware", msg["content"].lower())
        self.assertTrue(len(msg["citations"]) >= 1)

    def test_low_confidence_triggers_fallback_and_human_escalation(self) -> None:
        res = self.service.handle_chat_turn(
            "Does NovaTech sell quantum submarine telemetry antennas for Antarctica?"
        )
        msg = res["assistant_message"]
        ticket = res["escalation_ticket"]
        self.assertTrue(msg["used_fallback"])
        self.assertEqual(msg["confidence_band"], "low")
        self.assertIsNotNone(ticket)
        self.assertTrue(ticket["id"].startswith("ESC-"))
        self.assertIn(ticket["id"], msg["content"])

    def test_explicit_human_and_sensitive_billing_escalation(self) -> None:
        res = self.service.handle_chat_turn(
            "I was double charged on my invoice and want to talk to a human agent."
        )
        ticket = res["escalation_ticket"]
        self.assertIsNotNone(ticket)
        self.assertEqual(ticket["priority"], "high")
        self.assertTrue(res["assistant_message"]["used_fallback"])

    def test_conversation_history_contextualizes_followup(self) -> None:
        t1 = self.service.handle_chat_turn("How do I enable Two-Factor Authentication?")
        conv_id = t1["conversation_id"]
        t2 = self.service.handle_chat_turn("What if I lose it?", conversation_id=conv_id)
        msg2 = t2["assistant_message"]
        self.assertIsNotNone(msg2["contextualized_query"])
        self.assertIn("two-factor", msg2["contextualized_query"].lower())
        self.assertFalse(msg2["used_fallback"])

    def test_feedback_and_escalation_resolution_flow(self) -> None:
        turn = self.service.handle_chat_turn("Does NovaTech support Mars rover telemetry protocols?")
        ticket = turn["escalation_ticket"]
        self.assertIsNotNone(ticket)

        # Submit negative feedback on the assistant turn
        fb = self.service.db.submit_feedback(
            message_id=turn["assistant_message"]["id"],
            rating="down",
            reason="Incomplete answer",
            comment="Need Mars documentation",
        )
        self.assertEqual(fb["rating"], "down")

        # Human resolves ticket -> reply appended to conversation
        resolved = self.service.db.resolve_escalation(
            ticket["id"],
            "Hello! We do not currently support Mars rover telemetry protocols.",
        )
        self.assertEqual(resolved["status"], "resolved")

        conv = self.service.db.get_conversation(turn["conversation_id"])
        self.assertEqual(conv["status"], "resolved")
        self.assertEqual(conv["messages"][-1]["role"], "human_agent")

        analytics = self.service.db.get_analytics()
        self.assertEqual(analytics["feedback_down"], 1)
        self.assertEqual(analytics["escalations_resolved"], 1)
        self.assertEqual(len(analytics["negative_feedback_items"]), 1)

    def test_add_document_and_reindex_live(self) -> None:
        before = self.service.handle_chat_turn("What is the NovaThermostat calibration offset range?")
        self.assertTrue(before["assistant_message"]["used_fallback"])

        self.service.add_document(
            "manuals",
            "novathermostat_manual.md",
            "# NovaThermostat Manual\n\n## Calibration Offset Range\nThe NovaThermostat calibration offset range is -5.0°C to +5.0°C in 0.5°C increments.\n",
        )
        after = self.service.handle_chat_turn("What is the NovaThermostat calibration offset range?")
        self.assertFalse(after["assistant_message"]["used_fallback"])
        self.assertIn("5.0", after["assistant_message"]["content"])

    def test_http_api_end_to_end(self) -> None:
        server, _ = create_server(self.cfg, host="127.0.0.1", port=0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            def call(method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
                data = json.dumps(payload).encode("utf-8") if payload is not None else None
                req = Request(
                    f"http://127.0.0.1:{port}{path}",
                    data=data,
                    method=method,
                    headers={"Content-Type": "application/json"},
                )
                with urlopen(req) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))

            status, health = call("GET", "/api/health")
            self.assertEqual(status, 200)
            self.assertEqual(health["status"], "ok")

            # Serve Web UI HTML
            with urlopen(f"http://127.0.0.1:{port}/") as html_resp:
                html = html_resp.read().decode("utf-8")
                self.assertIn("NovaTech Support Assistant", html)

            status, chat = call("POST", "/api/chat", {"message": "What is the return window for NovaHub Pro?"})
            self.assertEqual(status, 200)
            self.assertIn("30 days", chat["assistant_message"]["content"])

            msg_id = chat["assistant_message"]["id"]
            status, fb = call("POST", f"/api/messages/{msg_id}/feedback", {"rating": "up"})
            self.assertEqual(status, 200)
            self.assertEqual(fb["feedback"]["rating"], "up")

            # Verify 400 on empty chat message
            with self.assertRaises(HTTPError) as ctx:
                call("POST", "/api/chat", {"message": "   "})
            self.assertEqual(ctx.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
