"""Entry point to launch the AI Customer Support Assistant web server."""

from __future__ import annotations

import argparse

from app.config import settings
from app.server import create_server


def main() -> None:
    parser = argparse.ArgumentParser(description="Run NovaTech AI Customer Support Assistant (RAG)")
    parser.add_argument("--host", default=settings.host, help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=settings.port, help="Bind port (default: 8000)")
    args = parser.parse_args()

    server, service = create_server(settings, host=args.host, port=args.port)
    print(f"NovaTech AI Customer Support Assistant running at http://{args.host}:{args.port}")
    print(f"Indexed {len(service.chunks)} knowledge base chunks | Active LLM mode: {settings.active_llm_provider}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
