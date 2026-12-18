"""HTTP server exposing the Support Assistant REST API and static Web UI."""

from __future__ import annotations

import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.config import Settings
from app.services.assistant import SupportAssistantService


def make_handler(service: SupportAssistantService, web_dir: Path) -> type[BaseHTTPRequestHandler]:
    """Bind a SupportAssistantService instance to a BaseHTTPRequestHandler subclass."""

    class SupportRequestHandler(BaseHTTPRequestHandler):
        server_version = "NovaSupportRAG/1.0"

        def log_message(self, format: str, *args: Any) -> None:
            # Keep console logs clean during tests and normal serving
            return

        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, file_path: Path) -> None:
            resolved = file_path.resolve()
            if not resolved.is_relative_to(web_dir.resolve()) or not resolved.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "File not found"})
                return
            content_type, _ = mimetypes.guess_type(str(resolved))
            data = resolved.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{content_type or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON body must be an object")
            return data

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/" or path == "/index.html":
                self._send_file(web_dir / "index.html")
                return
            if path.startswith("/static/"):
                rel = path[len("/static/"):]
                self._send_file(web_dir / rel)
                return

            try:
                if path == "/api/health":
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "status": "ok",
                            "provider": service.cfg.active_llm_provider,
                            "chunks_indexed": len(service.chunks),
                        },
                    )
                elif path == "/api/conversations":
                    self._send_json(HTTPStatus.OK, {"conversations": service.db.list_conversations()})
                elif path.startswith("/api/conversations/"):
                    conv_id = path[len("/api/conversations/"):].strip("/")
                    conv = service.db.get_conversation(conv_id)
                    if not conv:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Conversation not found"})
                        return
                    self._send_json(HTTPStatus.OK, conv)
                elif path == "/api/escalations":
                    self._send_json(HTTPStatus.OK, {"escalations": service.db.list_escalations()})
                elif path == "/api/kb":
                    self._send_json(HTTPStatus.OK, service.list_knowledge_base_summary())
                elif path == "/api/analytics":
                    self._send_json(HTTPStatus.OK, service.db.get_analytics())
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            try:
                body = self._read_json_body()
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON body: {exc}"})
                return

            try:
                if path == "/api/conversations":
                    title = str(body.get("title") or "New Support Chat")
                    conv = service.db.create_conversation(title=title)
                    self._send_json(HTTPStatus.CREATED, conv)

                elif path == "/api/chat":
                    message = str(body.get("message") or "")
                    conv_id = body.get("conversation_id")
                    result = service.handle_chat_turn(message=message, conversation_id=conv_id)
                    self._send_json(HTTPStatus.OK, result)

                elif path.startswith("/api/conversations/") and path.endswith("/escalate"):
                    parts = [p for p in path.split("/") if p]
                    # api / conversations / <id> / escalate
                    if len(parts) != 4:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Invalid path"})
                        return
                    conv_id = parts[2]
                    reason = str(body.get("reason") or "")
                    result = service.manual_escalate(conv_id, reason=reason)
                    self._send_json(HTTPStatus.OK, result)

                elif path.startswith("/api/messages/") and path.endswith("/feedback"):
                    parts = [p for p in path.split("/") if p]
                    # api / messages / <id> / feedback
                    if len(parts) != 4:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Invalid path"})
                        return
                    msg_id = parts[2]
                    rating = str(body.get("rating") or "")
                    reason = body.get("reason")
                    comment = body.get("comment")
                    fb = service.db.submit_feedback(
                        message_id=msg_id,
                        rating=rating,
                        reason=str(reason) if reason else None,
                        comment=str(comment) if comment else None,
                    )
                    if not fb:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Message not found"})
                        return
                    self._send_json(HTTPStatus.OK, {"feedback": fb})

                elif path.startswith("/api/escalations/") and path.endswith("/resolve"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) != 4:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Invalid path"})
                        return
                    ticket_id = parts[2]
                    agent_reply = str(body.get("agent_reply") or "").strip()
                    if not agent_reply:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "agent_reply is required"})
                        return
                    ticket = service.db.resolve_escalation(ticket_id, agent_reply)
                    if not ticket:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Escalation ticket not found"})
                        return
                    self._send_json(HTTPStatus.OK, {"ticket": ticket})

                elif path == "/api/kb/documents":
                    category = str(body.get("category") or "support_docs")
                    filename = str(body.get("filename") or "")
                    content = str(body.get("content") or "")
                    if not content.strip():
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Document content cannot be empty"})
                        return
                    info = service.add_document(category, filename, content)
                    self._send_json(HTTPStatus.CREATED, info)

                elif path == "/api/kb/inspect":
                    query = str(body.get("query") or "")
                    history = body.get("history") or []
                    data = service.inspect_retrieval(query=query, history=history)
                    self._send_json(HTTPStatus.OK, data)

                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})

            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            if path.startswith("/api/conversations/"):
                conv_id = path[len("/api/conversations/"):].strip("/")
                deleted = service.db.delete_conversation(conv_id)
                if not deleted:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Conversation not found"})
                    return
                self._send_json(HTTPStatus.OK, {"deleted": True})
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})

    return SupportRequestHandler


def create_server(cfg: Settings, host: str | None = None, port: int | None = None) -> tuple[ThreadingHTTPServer, SupportAssistantService]:
    """Instantiate the SupportAssistantService and HTTP server."""
    service = SupportAssistantService(cfg)
    handler_cls = make_handler(service, cfg.web_dir)
    server = ThreadingHTTPServer((host or cfg.host, port if port is not None else cfg.port), handler_cls)
    return server, service
