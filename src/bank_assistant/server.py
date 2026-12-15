"""FastAPI app: chat API, document browser and the static web UI."""

from __future__ import annotations

import json
import logging
import time
from collections import Counter
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import Assistant
from .llm import DailyQuotaExceeded
from .pii import mask_text

WEB = Path(__file__).parent / "web"
log = logging.getLogger("bank_assistant.api")


class Turn(BaseModel):
    user: str
    assistant: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[Turn] = []


class QueryLog:
    """Append-only JSONL log. Everything written passes through the PII mask."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, record: dict) -> None:
        line = mask_text(json.dumps(record, ensure_ascii=False))
        with self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


def create_app(assistant: Assistant) -> FastAPI:
    app = FastAPI(title="Örnek Bank Document Assistant")
    qlog = QueryLog(assistant.settings.log_dir / "queries.jsonl")
    index = assistant.index

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "model": assistant.agent.model.name,
            "llm": assistant.settings.api_key is not None,
            "retrieval": "embeddings" if index.has_dense else "BM25 only",
            "chunks": len(index.chunks),
        }

    @app.get("/api/documents")
    def documents():
        counts = Counter(c.doc_id for c in index.chunks)
        seen = {}
        for c in index.chunks:
            seen.setdefault(c.doc_id, {"id": c.doc_id, "title": c.doc_title, "type": c.doc_type, "lang": c.lang,
                                       "chunks": counts[c.doc_id]})
        return list(seen.values())

    @app.get("/api/chunks/{chunk_id:path}")
    def chunk(chunk_id: str):
        c = index.by_id.get(chunk_id)
        if c is None:
            raise HTTPException(404, "chunk not found")
        return c.to_dict()

    @app.get("/files/{name}")
    def file(name: str):
        path = (assistant.settings.docs_dir / name).resolve()
        if path.parent != assistant.settings.docs_dir.resolve() or not path.is_file():
            raise HTTPException(404, "file not found")
        return FileResponse(path, filename=name)

    @app.post("/api/chat")
    def chat(req: ChatRequest):
        started = time.time()
        try:
            result = assistant.agent.ask(req.message, [(t.user, t.assistant) for t in req.history])
        except Exception as e:
            log.exception("chat failed")
            msg = str(e)
            if isinstance(e, DailyQuotaExceeded):
                raise HTTPException(429, "The Gemini free-tier daily limit for this model is used up. "
                                         "It resets at midnight Pacific time, or set GEMINI_MODEL to another model.")
            if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                raise HTTPException(429, "The Gemini free-tier rate limit was reached. Wait a minute and try again.")
            raise HTTPException(502, f"The model call failed: {type(e).__name__}")
        qlog.write({
            "ts": round(started, 3),
            "question": result.masked_question,
            "answer": result.answer,
            "refused": result.refused,
            "reason": result.reason,
            "tools": [t.name for t in result.tool_calls],
            "citations": [c.chunk_id for c in result.citations],
            "pii_masked": result.pii_masked,
            "latency_ms": result.latency_ms,
            "model": result.model,
        })
        return result.to_dict()

    app.mount("/static", StaticFiles(directory=WEB), name="static")

    @app.get("/")
    def home():
        return FileResponse(WEB / "index.html")

    return app
