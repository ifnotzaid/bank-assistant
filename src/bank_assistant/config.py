"""Settings and the function that wires index, tools, model and agent together."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _find_root() -> Path:
    """The folder holding data/ and eval/. In a source checkout that is the
    repository; for an installed package it is BANK_ASSISTANT_HOME or the
    current directory."""
    home = os.getenv("BANK_ASSISTANT_HOME")
    if home:
        return Path(home).resolve()
    repo = Path(__file__).resolve().parents[2]
    return repo if (repo / "data" / "docs").is_dir() else Path.cwd()


ROOT = _find_root()
log = logging.getLogger(__name__)


@dataclass
class Settings:
    api_key: str | None
    model: str
    judge_model: str
    embed_model: str
    docs_dir: Path
    index_dir: Path
    log_dir: Path
    port: int
    host: str = "127.0.0.1"
    # Limits on /api/chat. 0 turns a limit off.
    rate_per_minute: int = 10
    rate_per_day: int = 100
    rate_total_per_day: int = 400
    trusted_proxies: int = 0
    backup_model: str | None = None  # answers when `model` is busy or slow
    log_text: bool = True  # False: log only metadata, not questions and answers

    @classmethod
    def load(cls) -> "Settings":
        load_dotenv(ROOT / ".env")
        key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip() or None
        return cls(
            api_key=key,
            model=os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite"),
            backup_model=os.getenv("GEMINI_BACKUP_MODEL", "gemini-3.5-flash-lite").strip() or None,
            judge_model=os.getenv("GEMINI_JUDGE_MODEL", "gemini-3.5-flash-lite"),
            embed_model=os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001"),
            docs_dir=Path(os.getenv("DOCS_DIR", ROOT / "data" / "docs")),
            index_dir=Path(os.getenv("INDEX_DIR", ROOT / "data" / "index")),
            log_dir=Path(os.getenv("LOG_DIR", ROOT / "logs")),
            port=int(os.getenv("PORT", "8000")),
            host=os.getenv("HOST", "127.0.0.1"),
            rate_per_minute=int(os.getenv("RATE_LIMIT_PER_MINUTE", "10")),
            rate_per_day=int(os.getenv("RATE_LIMIT_PER_DAY", "100")),
            rate_total_per_day=int(os.getenv("RATE_LIMIT_TOTAL_PER_DAY", "400")),
            trusted_proxies=int(os.getenv("TRUSTED_PROXIES", "0")),
            log_text=os.getenv("LOG_TEXT", "true").strip().lower() not in ("0", "false", "no"),
        )


@dataclass
class Assistant:
    settings: Settings
    index: "Index"
    toolbox: "Toolbox"
    agent: "Agent"


def build(settings: Settings | None = None, use_dense: bool = True, fallback: bool = True) -> Assistant:
    """With fallback, a busy or failing service is replaced: the main model by
    the backup model, that one by matching passages, and embeddings by keyword
    search. The evaluation turns this off, so its scores describe one model."""
    from .agent import Agent
    from .index import Index
    from .ingest import load_folder
    from .llm import ExtractiveModel, GeminiEmbedder, GeminiModel
    from .tools import Toolbox

    s = settings or Settings.load()
    chunks = load_folder(s.docs_dir)
    embedder = None
    if s.api_key and use_dense:
        embedder = GeminiEmbedder(s.api_key, s.embed_model, quick=fallback)
    if not chunks:
        raise SystemExit(f"No documents found in {s.docs_dir}. Set BANK_ASSISTANT_HOME or DOCS_DIR.")
    try:
        index = Index(chunks, embedder, cache_path=s.index_dir / "embeddings.json", keyword_backup=fallback,
                      shipped=s.docs_dir.parent / "embeddings.npz")
    except Exception as e:  # network or quota trouble: keep working with BM25 only
        log.warning("Embedding the corpus failed (%s). Falling back to keyword search.", type(e).__name__)
        index = Index(chunks)
    if not s.api_key:
        models = [ExtractiveModel()]
    elif not fallback:
        models = [GeminiModel(s.api_key, s.model)]
    else:
        names = dict.fromkeys(n for n in (s.model, s.backup_model) if n)
        models = [*(GeminiModel(s.api_key, n, quick=True) for n in names), ExtractiveModel()]
    toolbox = Toolbox(index)
    return Assistant(s, index, toolbox, Agent(models[0], toolbox, backups=models[1:]))
