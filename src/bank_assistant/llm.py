"""Model adapters.

The agent talks to a small ChatSession interface so it can run against
Gemini, against a scripted fake in tests, or against the offline extractive
fallback when no API key is set.
"""

from __future__ import annotations

import importlib
import json
import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

import numpy as np

from .usage import record_embedding, record_generation

log = logging.getLogger(__name__)


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict  # JSON schema


@dataclass
class ToolCall:
    name: str
    args: dict
    id: str | None = None


@dataclass
class ModelTurn:
    text: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)


class ChatSession(Protocol):
    def send_user(self, text: str) -> ModelTurn: ...

    def send_tool_results(self, results: list[tuple[ToolCall, dict]]) -> ModelTurn: ...


class ChatModel(Protocol):
    name: str

    def start(self, system: str, tools: list[ToolSpec], history: list[tuple[str, str]]) -> ChatSession: ...


# ---------------------------------------------------------------------------
# Retry helper for the free tier (429 / 503)
# ---------------------------------------------------------------------------


HTTP_TIMEOUT_MS = 60_000
MAX_OUTPUT_TOKENS = 2048  # per model call; answers are a few sentences


# With a backup model available, a visitor should not wait for a busy one: one
# quick retry, then switch. Ten seconds is the shortest timeout Gemini accepts.
QUICK_TIMEOUT_MS = 12_000
QUICK_ATTEMPTS = 2


def _client(api_key: str, timeout_ms: int = HTTP_TIMEOUT_MS):
    from google import genai
    from google.genai import types

    return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=timeout_ms))


class ModelUnavailable(RuntimeError):
    """The model did not answer in time. The agent may try the next one."""


class DailyQuotaExceeded(ModelUnavailable):
    """The free tier's requests-per-day limit for this model is used up."""


def with_retry(fn: Callable[[], Any], attempts: int = 5, base: float = 2.0) -> Any:
    """Retry rate limits and transient server errors. A 504 (the model timed
    out) is retried only once, so a stuck model fails fast."""
    from google.genai import errors

    timeouts = 0
    for attempt in range(attempts):
        try:
            return fn()
        except errors.APIError as e:
            code = getattr(e, "code", None)
            if code == 429 and "PerDay" in str(e):
                # Retrying a daily limit only burns time; it resets at midnight Pacific.
                raise DailyQuotaExceeded(str(e)) from e
            timeouts += code == 504
            retryable = code in (429, 500, 502, 503) or (code == 504 and timeouts < 2)
            if not retryable or attempt == attempts - 1:
                raise
            wait = base * (2 ** attempt) + random.uniform(0, 1)
            log.warning("Gemini returned %s, retrying in %.1fs", e.code, wait)
            time.sleep(wait)


def _network_errors() -> tuple[type[Exception], ...]:
    """Timeouts and dropped connections. google-genai 3 talks through httpx2
    and older versions through httpx, so either one may be missing."""
    found = []
    for name in ("httpx", "httpx2"):
        try:
            found.append(importlib.import_module(name).HTTPError)
        except ImportError:
            pass
    return tuple(found)


def quick_retry(fn: Callable[[], Any], name: str, budget: float = QUICK_TIMEOUT_MS / 1000) -> Any:
    """For use when there is something to fall back to. Retries a fast failure
    once, never a slow one, and turns every API or network error into
    ModelUnavailable."""
    from google.genai import errors

    started = time.monotonic()
    for attempt in range(QUICK_ATTEMPTS):
        try:
            return fn()
        except (errors.APIError, *_network_errors()) as e:
            code = getattr(e, "code", None)
            if code == 429 and "PerDay" in str(e):
                raise DailyQuotaExceeded(str(e)) from e
            slow = time.monotonic() - started > budget / 2
            if code not in (429, 500, 502, 503) or slow or attempt == QUICK_ATTEMPTS - 1:
                raise ModelUnavailable(f"{name}: {code or type(e).__name__}") from e
            time.sleep(1 + random.uniform(0, 0.5))


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------


class GeminiModel:
    def __init__(self, api_key: str, model: str, temperature: float = 0.1, quick: bool = False):
        """quick=True gives up early with ModelUnavailable, for use with a backup."""
        self.client = _client(api_key, QUICK_TIMEOUT_MS if quick else HTTP_TIMEOUT_MS)
        self.retry = (lambda fn: quick_retry(fn, model)) if quick else with_retry
        self.name = model
        self.temperature = temperature

    def start(self, system: str, tools: list[ToolSpec], history: list[tuple[str, str]]) -> "GeminiSession":
        return GeminiSession(self, system, tools, history)

    def generate_json(self, prompt: str, schema: dict) -> dict:
        """Single-shot structured output, used by the evaluation judge."""
        from google.genai import types

        config = types.GenerateContentConfig(
            temperature=0, response_mime_type="application/json", response_json_schema=schema
        )
        resp = with_retry(lambda: self.client.models.generate_content(model=self.name, contents=prompt, config=config))
        return json.loads(resp.text)


class GeminiSession:
    def __init__(self, model: GeminiModel, system: str, tools: list[ToolSpec], history: list[tuple[str, str]]):
        from google.genai import types

        self.types = types
        self.model = model
        decls = [
            types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.parameters)
            for t in tools
        ]
        self.config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=decls)] if decls else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=model.temperature,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
        self.contents: list = []
        for user, answer in history:
            self.contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user)]))
            self.contents.append(types.Content(role="model", parts=[types.Part.from_text(text=answer)]))

    def _generate(self) -> ModelTurn:
        resp = self.model.retry(
            lambda: self.model.client.models.generate_content(
                model=self.model.name, contents=self.contents, config=self.config
            )
        )
        record_generation(self.model.name, resp.usage_metadata)
        if not resp.candidates or resp.candidates[0].content is None:
            return ModelTurn(text="")
        content = resp.candidates[0].content
        # Keep the model's own content object (it may carry thought signatures
        # that Gemini needs to see again on the next turn).
        self.contents.append(content)
        calls, texts = [], []
        for part in content.parts or []:
            if part.function_call:
                fc = part.function_call
                calls.append(ToolCall(fc.name, dict(fc.args or {}), getattr(fc, "id", None)))
            elif part.text and not getattr(part, "thought", False):
                texts.append(part.text)
        return ModelTurn(text="".join(texts).strip() if not calls else None, tool_calls=calls)

    def send_user(self, text: str) -> ModelTurn:
        self.contents.append(self.types.Content(role="user", parts=[self.types.Part.from_text(text=text)]))
        return self._generate()

    def send_tool_results(self, results: list[tuple[ToolCall, dict]]) -> ModelTurn:
        parts = []
        for call, result in results:
            part = self.types.Part.from_function_response(name=call.name, response={"result": result})
            if call.id:
                part.function_response.id = call.id
            parts.append(part)
        self.contents.append(self.types.Content(role="user", parts=parts))
        return self._generate()


class GeminiEmbedder:
    def __init__(self, api_key: str, model: str, dims: int = 768, quick: bool = False):
        """quick=True applies to questions only. The corpus is always embedded patiently."""
        self.client = _client(api_key)
        self.query_client = _client(api_key, QUICK_TIMEOUT_MS) if quick else self.client
        self.quick = quick
        self.model = model
        self.dims = dims
        self.name = f"{model}@{dims}"
        self._query_cache: dict[str, np.ndarray] = {}

    def _embed(self, texts: list[str], task: str, attempts: int = 5) -> np.ndarray:
        from google.genai import types

        out = []
        for start in range(0, len(texts), 50):
            batch = texts[start:start + 50]
            query = task == "RETRIEVAL_QUERY"
            call = lambda: (self.query_client if query else self.client).models.embed_content(  # noqa: E731
                model=self.model,
                contents=batch,
                config=types.EmbedContentConfig(task_type=task, output_dimensionality=self.dims),
            )
            resp = quick_retry(call, self.model) if query and self.quick else with_retry(call, attempts=attempts)
            record_embedding(self.model, batch)
            out.extend(e.values for e in resp.embeddings)
        return np.array(out, dtype=np.float32)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        # One more attempt than usual: together the waits outlast a per-minute limit.
        return self._embed(texts, "RETRIEVAL_DOCUMENT", attempts=6)

    def embed_query(self, text: str) -> np.ndarray:
        if text not in self._query_cache:
            self._query_cache[text] = self._embed([text], "RETRIEVAL_QUERY")[0]
        return self._query_cache[text]


# ---------------------------------------------------------------------------
# No model available: show the best passages instead of a written answer
# ---------------------------------------------------------------------------


def _shorten(text: str, limit: int = 400) -> str:
    """At most `limit` characters, ending at a sentence if one ends late enough, else at a word."""
    text = text.strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind(".\n"))
    return cut[:end + 1] if end > limit / 2 else cut.rsplit(None, 1)[0] + " …"


class ExtractiveModel:
    """Used when GEMINI_API_KEY is missing, and when no Gemini model responds.
    It searches, then returns the top passages with their citations instead of
    a written answer."""

    name = "offline-extractive"

    def start(self, system, tools, history):
        return _ExtractiveSession()


class _ExtractiveSession:
    def __init__(self):
        self.question = ""
        self.turkish = False

    def send_user(self, text: str) -> ModelTurn:
        from .text import looks_turkish

        text = text.split("\n\n(Reply language:")[0]  # the agent's hint is not part of the query
        self.question = text
        self.turkish = looks_turkish(text)
        return ModelTurn(tool_calls=[ToolCall("search_documents", {"query": text, "top_k": 3})])

    def send_tool_results(self, results):
        _, result = results[0]
        items = result.get("results", [])[:2]
        if not items:
            return ModelTurn(text="NO_ANSWER")
        head = ("Sorunuza en yakın bölümler:" if self.turkish else "These passages match your question best:")
        lines = [head] + [f"- {_shorten(it['text'])} [{it['id']}]" for it in items]
        return ModelTurn(text="\n".join(lines))
