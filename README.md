# AI Customer Support Assistant (RAG-Based)

A full-stack Retrieval-Augmented Generation (RAG) customer support chatbot that answers questions from **FAQs**, **product manuals**, and **support documentation**, evaluates **retrieval confidence**, handles **fallback responses & human escalation**, preserves **conversation history**, and collects **customer feedback**.

Works **100% out of the box** in local grounded extractive mode (zero API keys required), or optionally uses **Gemini**, **OpenAI**, or **Anthropic** when an API key is set in `.env`.

## Project Structure

```text
├── main.py                      # Server entry point
├── app/
│   ├── config.py                # Thresholds, paths, optional LLM provider config
│   ├── server.py                # ThreadingHTTPServer REST API + static UI host
│   ├── rag/
│   │   ├── chunker.py           # Heading-aware Markdown/TXT chunker
│   │   ├── retriever.py         # Hybrid TF-IDF + Okapi BM25 retriever & history contextualizer
│   │   ├── confidence.py        # Retrieval confidence scorer & escalation signal detector
│   │   └── responder.py         # Grounded responder, fallback templates, optional LLM calls
│   └── services/
│       ├── storage.py           # SQLite persistence (conversations, messages, escalations, feedback)
│       └── assistant.py         # End-to-end support assistant orchestrator
├── knowledge_base/
│   ├── faqs/                    # Billing, Account & Security, Shipping & Returns FAQs
│   ├── manuals/                 # NovaHub Pro NH-300 manual, NovaApp guide
│   └── support_docs/            # Troubleshooting, Warranty/RMA, Developer API & Webhooks
├── web/                         # Customer Chat, Confidence Inspector, Escalations, KB & Analytics UI
└── tests/                       # Unit + HTTP integration tests
```

## Quick Start

1. Run the server:
   ```bash
   python main.py
   ```
2. Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.
3. Run the automated test suite:
   ```bash
   python -m unittest discover -s tests -v
   ```

## Core Concepts Implemented

1. **Retrieval Confidence (`app/rag/confidence.py`)**:
   Combines top hybrid similarity (`0.45 * TF-IDF + 0.35 * BM25 + 0.20 * lexical_overlap`), mean top-K score, query-term coverage, and score margin into a calibrated `[0, 1]` score mapped to `high`, `medium`, or `low` bands.
2. **Fallback Responses & Human Escalation (`app/rag/responder.py`, `app/services/storage.py`)**:
   Low-confidence queries, sensitive billing/security disputes, repeated unresolved turns, or explicit requests for a human automatically trigger an honest fallback response and open an escalation ticket (`ESC-XXXXXX`) in SQLite. Human specialists can reply and resolve tickets in the **Human Escalations** tab, posting directly back into the customer's chat.
3. **Conversation History (`app/rag/retriever.py`, `app/services/storage.py`)**:
   All turns persist in SQLite (`data/support_assistant.db`). Ambiguous follow-up questions (e.g., *"How long does it take?"*) are contextualized using prior user turns before retrieval.
4. **Feedback & Continuous Improvement (`app/services/storage.py`)**:
   Each assistant message supports Thumbs Up / Thumbs Down feedback with structured reasons (`Incomplete answer`, `Inaccurate or outdated`, etc.). Downvoted answers surface in **Feedback & Analytics** so teams can add missing docs via **Knowledge Base & Learn** and re-index immediately.
