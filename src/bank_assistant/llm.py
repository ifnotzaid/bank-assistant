"""Model adapters.

The agent talks to a small ChatSession interface so it can run against
Gemini, against a scripted fake in tests, or against the offline extractive
fallback when no API key is set.
"""

from __future__ import annotations

import json
import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

import numpy as np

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


def _client(api_key: str):
    from google import genai
    from google.genai import types

    return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=HTTP_TIMEOUT_MS))


class DailyQuotaExceeded(RuntimeError):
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


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------


class GeminiModel:
    def __init__(self, api_key: str, model: str, temperature: float = 0.1):
        self.client = _client(api_key)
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
        )
        self.contents: list = []
        for user, answer in history:
            self.contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user)]))
            self.contents.append(types.Content(role="model", parts=[types.Part.from_text(text=answer)]))

    def _generate(self) -> ModelTurn:
        resp = with_retry(
            lambda: self.model.client.models.generate_content(
                model=self.model.name, contents=self.contents, config=self.config
            )
        )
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
    def __init__(self, api_key: str, model: str, dims: int = 768):
        self.client = _client(api_key)
        self.model = model
        self.dims = dims
        self.name = f"{model}@{dims}"
        self._query_cache: dict[str, np.ndarray] = {}

    def _embed(self, texts: list[str], task: str) -> np.ndarray:
        from google.genai import types

        out = []
        for start in range(0, len(texts), 50):
            batch = texts[start:start + 50]
            resp = with_retry(
                lambda: self.client.models.embed_content(
                    model=self.model,
                    contents=batch,
                    config=types.EmbedContentConfig(task_type=task, output_dimensionality=self.dims),
                )
            )
            out.extend(e.values for e in resp.embeddings)
        return np.array(out, dtype=np.float32)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return self._embed(texts, "RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> np.ndarray:
        if text not in self._query_cache:
            self._query_cache[text] = self._embed([text], "RETRIEVAL_QUERY")[0]
        return self._query_cache[text]


# ---------------------------------------------------------------------------
# Offline fallback: no API key, so show the best passages instead of an answer
# ---------------------------------------------------------------------------


class ExtractiveModel:
    """Used when GEMINI_API_KEY is missing. It searches, then returns the top
    passages with their citations, so the app still works for a demo."""

    name = "offline-extractive"

    def start(self, system, tools, history):
        return _ExtractiveSession()


class _ExtractiveSession:
    def __init__(self):
        self.question = ""
        self.turkish = False

    def send_user(self, text: str) -> ModelTurn:
        from .text import looks_turkish

        self.question = text
        self.turkish = looks_turkish(text)
        return ModelTurn(tool_calls=[ToolCall("search_documents", {"query": text, "top_k": 3})])

    def send_tool_results(self, results):
        _, result = results[0]
        items = result.get("results", [])[:2]
        if not items:
            return ModelTurn(text="NO_ANSWER")
        head = ("Gemini API anahtarı ayarlı olmadığı için en ilgili bölümleri gösteriyorum:"
                if self.turkish else "No Gemini API key is set, so here are the most relevant passages:")
        lines = [head] + [f"- {it['text'][:400].strip()} [{it['id']}]" for it in items]
        return ModelTurn(text="\n".join(lines))
