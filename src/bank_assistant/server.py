"""FastAPI app: chat API, document browser and the static web UI."""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from collections import Counter
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import ROOT, Assistant
from .demo import find_recorded, load_recorded
from .limits import RateLimiter, client_address
from .llm import DailyQuotaExceeded, ExtractiveModel
from .pii import mask_text
from .usage import PRICES_CHECKED

WEB = Path(__file__).parent / "web"
RESULTS = ROOT / "eval" / "results.json"
MAX_QUESTION_CHARS = 1000
MAX_HISTORY_TURNS = 4
MAX_BODY_BYTES = 64_000
MAX_LOG_BYTES = 5_000_000
CSP = ("default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'")
log = logging.getLogger("bank_assistant.api")


class Turn(BaseModel):
    user: str = Field(max_length=MAX_QUESTION_CHARS)
    assistant: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    history: list[Turn] = Field(default=[], max_length=MAX_HISTORY_TURNS)


def _mask_strings(value):
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, dict):
        return {k: _mask_strings(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask_strings(v) for v in value]
    return value


class QueryLog:
    """JSONL log of answered questions. Every string passes through the PII
    mask. Client addresses are never recorded. When the file reaches
    max_bytes it replaces the previous .1 file, so it cannot fill the disk."""

    def __init__(self, path: Path, max_bytes: int = MAX_LOG_BYTES):
        self.path = path
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, record: dict) -> None:
        line = json.dumps(_mask_strings(record), ensure_ascii=False)
        with self._lock:
            if self.path.exists() and self.path.stat().st_size >= self.max_bytes:
                self.path.replace(self.path.with_suffix(self.path.suffix + ".1"))
            with self.path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")


def _error(e: Exception) -> tuple[int, str]:
    """A status code and a message that is safe to show to a visitor."""
    if isinstance(e, DailyQuotaExceeded):
        return 429, "Today's free Gemini quota is used up. It resets at midnight Pacific time."
    if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
        return 429, "Gemini's free tier is busy. Wait a minute and ask again."
    return 502, "The language model did not respond. Try again in a moment."


def _wait_text(seconds: int) -> str:
    if seconds < 90:
        return f"{seconds} seconds"
    if seconds < 5400:
        return f"{round(seconds / 60)} minutes"
    return f"{round(seconds / 3600)} hours"


def create_app(assistant: Assistant) -> FastAPI:
    app = FastAPI(title="Erguvan Bank Document Assistant")
    s = assistant.settings
    live = s.api_key is not None
    recorded = load_recorded()
    qlog = QueryLog(s.log_dir / "queries.jsonl")
    limiter = RateLimiter(s.rate_per_minute, s.rate_per_day, s.rate_total_per_day)
    index = assistant.index
    hops_logged = threading.Event()

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isdigit():
                return JSONResponse({"detail": "Content-Length is required."}, 411)
            if int(length) > MAX_BODY_BYTES:
                return JSONResponse({"detail": "The request is too large."}, 413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def limit(request: Request) -> None:
        peer = request.client.host if request.client else None
        # Repeated headers count as one list, as if joined by commas.
        forwarded = ",".join(request.headers.getlist("x-forwarded-for"))
        if forwarded and not hops_logged.is_set():
            # Only the count, never the addresses. A direct visitor's count is the value for TRUSTED_PROXIES.
            hops_logged.set()
            log.warning("X-Forwarded-For has %d entries; TRUSTED_PROXIES is %d.",
                        len(forwarded.split(",")), s.trusted_proxies)
        hit = limiter.check(client_address(peer, forwarded, s.trusted_proxies))
        if hit is None:
            return
        which, wait = hit
        msg = {
            "minute": "You are asking faster than this demo allows.",
            "day": "You have reached this demo's daily question limit.",
            "total": "This demo has reached its daily question limit for all visitors.",
        }[which]
        raise HTTPException(429, f"{msg} Try again in {_wait_text(wait)}.", headers={"Retry-After": str(wait)})

    def log_result(started: float, r) -> None:
        record = {
            "ts": round(started, 3),
            "question": r.masked_question,
            "answer": r.answer,
            "refused": r.refused,
            "reason": r.reason,
            "tools": [t.name for t in r.tool_calls],
            "citations": [c.chunk_id for c in r.citations],
            "pii_masked": r.pii_masked,
            "latency_ms": r.latency_ms,
            "model": r.model,
            "switched_from": r.switched_from,
            "usage": r.usage.to_dict(),
        }
        if not s.log_text:
            del record["question"], record["answer"]
        qlog.write(record)

    def answer(req: ChatRequest, on_event=None) -> dict:
        if not live and (hit := find_recorded(recorded, req.message)):
            return hit
        started = time.time()
        result = assistant.agent.ask(req.message, [(t.user, t.assistant) for t in req.history], on_event)
        log_result(started, result)
        if live and result.model == ExtractiveModel.name and (hit := find_recorded(recorded, req.message)):
            # No model responded. For an example question, a recorded answer beats bare passages.
            return {**hit, "switched_from": result.switched_from}
        return result.to_dict()

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "model": assistant.agent.model.name,
            "backups": [m.name for m in assistant.agent.backups],
            "llm": live,
            "retrieval": "embeddings" if index.has_dense else "BM25 only",
            "chunks": len(index.chunks),
            "prices_checked": PRICES_CHECKED,
        }

    @app.get("/api/evaluation")
    def evaluation():
        """The saved evaluation results, without the per-question rows."""
        if not RESULTS.exists():
            raise HTTPException(404, "no evaluation results")
        data = json.loads(RESULTS.read_text(encoding="utf-8"))
        data.pop("rows", None)
        return data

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
        path = (s.docs_dir / name).resolve()
        if path.parent != s.docs_dir.resolve() or not path.is_file():
            raise HTTPException(404, "file not found")
        return FileResponse(path, filename=name)

    @app.post("/api/chat")
    def chat(req: ChatRequest, request: Request):
        limit(request)
        try:
            return answer(req)
        except Exception as e:
            log.exception("chat failed")
            raise HTTPException(*_error(e))

    @app.post("/api/chat/stream")
    def chat_stream(req: ChatRequest, request: Request):
        """The same answer as /api/chat, preceded by one JSON line per step."""
        limit(request)
        events: queue.Queue[dict] = queue.Queue()

        def work():
            try:
                events.put({"type": "result", "result": answer(req, events.put)})
            except Exception as e:
                log.exception("chat failed")
                events.put({"type": "error", "detail": _error(e)[1]})

        def lines():
            threading.Thread(target=work, daemon=True).start()
            while True:
                event = events.get()
                yield json.dumps(event, ensure_ascii=False) + "\n"
                if event["type"] in ("result", "error"):
                    return

        return StreamingResponse(lines(), media_type="application/x-ndjson",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    app.mount("/static", StaticFiles(directory=WEB), name="static")

    @app.get("/")
    def home():
        return FileResponse(WEB / "index.html", headers={"Content-Security-Policy": CSP})

    return app
