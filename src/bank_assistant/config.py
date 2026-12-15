"""Settings and the function that wires index, tools, model and agent together."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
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

    @classmethod
    def load(cls) -> "Settings":
        load_dotenv(ROOT / ".env")
        key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip() or None
        return cls(
            api_key=key,
            model=os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite"),
            judge_model=os.getenv("GEMINI_JUDGE_MODEL", "gemini-3.5-flash-lite"),
            embed_model=os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001"),
            docs_dir=Path(os.getenv("DOCS_DIR", ROOT / "data" / "docs")),
            index_dir=ROOT / "data" / "index",
            log_dir=ROOT / "logs",
            port=int(os.getenv("PORT", "8000")),
        )


@dataclass
class Assistant:
    settings: Settings
    index: "Index"
    toolbox: "Toolbox"
    agent: "Agent"


def build(settings: Settings | None = None, use_dense: bool = True) -> Assistant:
    from .agent import Agent
    from .index import Index
    from .ingest import load_folder
    from .llm import ExtractiveModel, GeminiEmbedder, GeminiModel
    from .tools import Toolbox

    s = settings or Settings.load()
    chunks = load_folder(s.docs_dir)
    embedder = None
    if s.api_key and use_dense:
        embedder = GeminiEmbedder(s.api_key, s.embed_model)
    try:
        index = Index(chunks, embedder, cache_path=s.index_dir / "embeddings.json")
    except Exception as e:  # network or quota trouble: keep working with BM25 only
        log.warning("Embedding the corpus failed (%s). Falling back to keyword search.", type(e).__name__)
        index = Index(chunks)
    model = GeminiModel(s.api_key, s.model) if s.api_key else ExtractiveModel()
    toolbox = Toolbox(index)
    return Assistant(s, index, toolbox, Agent(model, toolbox))
