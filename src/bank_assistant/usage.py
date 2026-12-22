"""Token usage and cost.

`track()` opens a meter for one question. The Gemini adapters add to whichever
meter is open, so every model and embedding call made for that question is
counted, however many steps the agent takes.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

# USD per 1M tokens, paid tier, standard (not batch) rates for text.
# To update: change the numbers and PRICES_CHECKED together.
PRICES_CHECKED = "2026-12-22"
PRICES_SOURCE = "https://ai.google.dev/gemini-api/docs/pricing"
PRICES: dict[str, dict[str, float]] = {
    "gemini-3.1-flash-lite": {"input": 0.25, "cached": 0.025, "output": 1.50},
    "gemini-3.5-flash-lite": {"input": 0.30, "cached": 0.03, "output": 2.50},
    "gemini-embedding-001": {"input": 0.15},
}


@dataclass
class Usage:
    # Per model, because a question can start on one model and finish on another.
    by_model: dict[str, "Usage"] = field(default_factory=dict)
    embed_model: str | None = None
    model_calls: int = 0
    input_tokens: int = 0   # includes cached_tokens
    cached_tokens: int = 0
    output_tokens: int = 0  # includes thinking tokens, which are billed as output
    embed_tokens: int = 0   # estimated: the Gemini API does not report these

    def add_generation(self, model: str, input_tokens: int, output_tokens: int, cached_tokens: int = 0) -> None:
        for u in (self, self.by_model.setdefault(model, Usage())):
            u.model_calls += 1
            u.input_tokens += input_tokens
            u.output_tokens += output_tokens
            u.cached_tokens += cached_tokens

    def add_embedding(self, model: str, tokens: int) -> None:
        self.embed_model = model
        self.embed_tokens += tokens

    @property
    def cost_usd(self) -> float | None:
        """Estimated cost at paid rates, or None if a model has no known price."""
        if not self.model_calls and not self.embed_tokens:
            return 0.0
        total = 0.0
        for model, u in self.by_model.items():
            p = PRICES.get(model)
            if p is None:
                return None
            total += (u.input_tokens - u.cached_tokens) * p["input"]
            total += u.cached_tokens * p["cached"] + u.output_tokens * p["output"]
        if self.embed_tokens:
            p = PRICES.get(self.embed_model or "")
            if p is None:
                return None
            total += self.embed_tokens * p["input"]
        return total / 1_000_000

    def to_dict(self) -> dict:
        cost = self.cost_usd
        return {
            "model_calls": self.model_calls,
            "input_tokens": self.input_tokens,
            "cached_tokens": self.cached_tokens,
            "output_tokens": self.output_tokens,
            "embed_tokens": self.embed_tokens,
            "cost_usd": None if cost is None else round(cost, 8),
        }


_current: ContextVar[Usage | None] = ContextVar("usage", default=None)


@contextmanager
def track():
    usage = Usage()
    token = _current.set(usage)
    try:
        yield usage
    finally:
        _current.reset(token)


def record_generation(model: str, meta) -> None:
    """Add one response's usage_metadata to the open meter, if there is one."""
    usage = _current.get()
    if usage is None or meta is None:
        return
    n = lambda name: int(getattr(meta, name, None) or 0)  # noqa: E731
    usage.add_generation(model, n("prompt_token_count"), n("candidates_token_count") + n("thoughts_token_count"),
                         n("cached_content_token_count"))


def record_embedding(model: str, texts: list[str]) -> None:
    usage = _current.get()
    if usage is not None:
        # About 3 characters per token for mixed Turkish and English.
        usage.add_embedding(model, sum(len(t) // 3 + 1 for t in texts))
