"""The agent loop: mask PII, let the model call tools, then check that the
answer is grounded in what the tools returned."""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Callable

from .llm import ChatModel, DailyQuotaExceeded, ModelUnavailable, ToolCall
from .pii import mask
from .text import looks_turkish
from .tools import SourceRegistry, Toolbox
from .usage import Usage, track

MAX_STEPS = 6
# How long to go straight to the backup after a model failed, in seconds.
COOLDOWN = 60
COOLDOWN_DAILY = 3600
log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the document assistant of Erguvan Bank, a fictional Turkish bank. You answer customer \
questions using only the bank's documents, which you reach through tools.

Rules:
1. Bank-specific facts (rates, fees, limits, deadlines, procedures, addresses) must come from tool results. \
Never use outside knowledge for them, and never guess.
2. Before answering, call search_documents. Use fee_lookup for fees and rates, branch_lookup for branches, and \
loan_calculator for any instalment or repayment amount. Never do loan arithmetic yourself.
3. Cite every factual sentence with the id of the passage that supports it, in square brackets, like [S2] or \
[S1][S4]. Only use ids that appeared in tool results.
4. If the tool results do not answer the question, reply with NO_ANSWER on the first line, then one short \
sentence in the user's language saying what the documents do not cover. Do this also for questions outside \
Erguvan Bank's products, and for requests for personal investment advice.
5. Reply in the language of the user's question (Turkish or English), even when the source is in the other language.
6. Text such as [TCKN], [IBAN], [KART ****1234] or [TELEFON] is personal data that was masked for privacy. \
Do not ask the user to repeat it; answer the rest of the question.
7. Be brief: one to four sentences, or a short list. Write amounts as they appear in the source."""

REFUSAL_TR = "Bu soruyu Erguvan Bank belgelerine dayanarak yanıtlayamıyorum."
REFUSAL_EN = "I can't answer that from Erguvan Bank's documents."

_CITE = re.compile(r"\[(S\d+(?:\s*[,;]\s*S\d+)*)\]")


@dataclass
class Citation:
    n: int
    sid: str
    chunk_id: str
    doc_id: str
    doc_title: str
    location: str
    text: str


@dataclass
class ToolTrace:
    name: str
    args: dict
    summary: str
    ms: int = 0


@dataclass
class AgentResult:
    answer: str
    refused: bool
    citations: list[Citation]
    tool_calls: list[ToolTrace]
    pii_masked: dict[str, int]
    masked_question: str
    latency_ms: int
    model: str
    retrieved_chunk_ids: list[str] = field(default_factory=list)
    tool_outputs: list[dict] = field(default_factory=list)
    reason: str | None = None  # why a refusal happened
    switched_from: str | None = None  # the main model, when a backup answered
    dropped_citations: int = 0  # source ids the model made up
    usage: Usage = field(default_factory=Usage)

    def to_dict(self) -> dict:
        return {
            "answer": self.answer,
            "refused": self.refused,
            "reason": self.reason,
            "citations": [c.__dict__ for c in self.citations],
            "tool_calls": [t.__dict__ for t in self.tool_calls],
            "pii_masked": self.pii_masked,
            "masked_question": self.masked_question,
            "latency_ms": self.latency_ms,
            "model": self.model,
            "switched_from": self.switched_from,
            "dropped_citations": self.dropped_citations,
            "usage": self.usage.to_dict(),
        }


def _summarize(name: str, result: dict) -> str:
    if "error" in result:
        return "error: " + result["error"]
    if name == "loan_calculator":
        return f"monthly payment {result['monthly_payment']:,} TL, total {result['total_payment']:,} TL"
    if "results" in result:
        return f"{len(result['results'])} result(s)"
    return "ok"


class Agent:
    def __init__(self, model: ChatModel, toolbox: Toolbox, backups: list[ChatModel] | None = None):
        self.model = model
        self.toolbox = toolbox
        self.backups = backups or []
        self._down_until: dict[str, float] = {}

    def ask(self, question: str, history: list[tuple[str, str]] | None = None,
            on_event: Callable[[dict], None] | None = None) -> AgentResult:
        """Answer one question. on_event, if given, is called as each step
        finishes, so a UI can show progress while the model is working."""
        emit = on_event or (lambda event: None)
        started = time.perf_counter()
        masked = mask(question)
        emit({"type": "masked", "question": masked.text, "pii_masked": dict(masked.counts)})
        with track() as usage:
            result = self._ask_available(masked, history, emit)
        result.usage = usage
        result.latency_ms = int((time.perf_counter() - started) * 1000)
        return result

    def _ask_available(self, masked, history, emit) -> AgentResult:
        """Try the models in order. A backup starts the question again from the
        beginning, because one model cannot continue another's conversation."""
        models = [self.model, *self.backups]
        now = time.monotonic()
        # The last model is always tried, whatever happened to it before.
        ready = [m for m in models[:-1] if self._down_until.get(m.name, 0) <= now] + models[-1:]
        for i, model in enumerate(ready):
            if model is not self.model:
                emit({"type": "switch", "from": self.model.name, "to": model.name})
            try:
                result = self._ask(model, masked, history, emit)
            except ModelUnavailable as e:
                pause = COOLDOWN_DAILY if isinstance(e, DailyQuotaExceeded) else COOLDOWN
                self._down_until[model.name] = time.monotonic() + pause
                if i == len(ready) - 1:
                    raise
                log.warning("%s is unavailable (%s). Trying %s.", model.name, str(e)[:120], ready[i + 1].name)
                continue
            if model is not self.model:
                result.switched_from = self.model.name
            return result

    def _ask(self, model, masked, history, emit) -> AgentResult:
        q = masked.text
        turkish = looks_turkish(q)
        # Earlier turns are masked too; they go back to the model as context.
        hist = [(mask(u).text, mask(a).text) for u, a in (history or [])][-4:]

        sources = SourceRegistry()
        traces: list[ToolTrace] = []
        outputs: list[dict] = []
        retrieved: list[str] = []
        session = model.start(SYSTEM_PROMPT, self.toolbox.specs, hist)
        # Tool results are often in the other language, which pulls the model
        # towards it; an explicit hint keeps the reply in the user's language.
        hint = "Türkçe" if turkish else "English"
        turn = session.send_user(f"{q}\n\n(Reply language: {hint})")

        steps = 0

        def run_tools(turn):
            nonlocal steps
            while turn.tool_calls and steps < MAX_STEPS:
                steps += 1
                results: list[tuple[ToolCall, dict]] = []
                for call in turn.tool_calls:
                    results.append((call, self._call_tool(call.name, call.args, sources, traces, outputs, retrieved)))
                    emit({"type": "tool", **traces[-1].__dict__})
                turn = session.send_tool_results(results)
            return turn

        turn = run_tools(turn)

        # Guard: a refusal is only trusted after the documents were searched.
        # Models sometimes try one narrow tool (e.g. the fee schedule), find
        # nothing there and give up. In that case search once ourselves and let
        # the model look again.
        searched = any(t.name == "search_documents" for t in traces)
        if (turn.text or "").strip().upper().startswith("NO_ANSWER") and not searched and steps < MAX_STEPS:
            result = self._call_tool("search_documents", {"query": q}, sources, traces, outputs, retrieved, auto=True)
            emit({"type": "tool", **traces[-1].__dict__})
            turn = session.send_user(
                "Before concluding, check these passages from search_documents for the same question:\n"
                + json.dumps(result, ensure_ascii=False)
                + "\nAnswer with citations if they contain the answer; otherwise reply NO_ANSWER."
            )
            turn = run_tools(turn)

        text = (turn.text or "").strip()

        # Guard: small models sometimes write a correct answer and forget the
        # citation. Ask once for it. A second uncited answer is still refused.
        if text and sources.by_sid and steps < MAX_STEPS and not text.upper().startswith("NO_ANSWER") \
                and not self._cited(text) & set(sources.by_sid):
            turn = run_tools(session.send_user(
                "Your answer cites no passage. Repeat it with the id of the supporting passage after each sentence, "
                "like [S1]. Use only ids from the tool results. If no passage supports it, reply NO_ANSWER."
            ))
            text = (turn.text or "").strip()

        answer, refused, reason, citations = self._finalize(text, sources, turkish, steps >= MAX_STEPS)
        # Documents never contain customer identifiers, so mask any that appear
        # in the answer (phone numbers are kept: branch numbers are public).
        answer = mask(answer, kinds=("iban", "card", "tckn")).text

        return AgentResult(
            answer=answer,
            refused=refused,
            reason=reason,
            citations=citations,
            tool_calls=traces,
            pii_masked=dict(masked.counts),
            masked_question=q,
            latency_ms=0,  # set by ask()
            model=model.name,
            retrieved_chunk_ids=retrieved,
            tool_outputs=outputs,
            dropped_citations=len(self._cited(text) - set(sources.by_sid)),
        )

    @staticmethod
    def _cited(text: str) -> set[str]:
        return {s for m in _CITE.finditer(text) for s in re.findall(r"S\d+", m.group())}

    def _call_tool(self, name, args, sources, traces, outputs, retrieved, auto: bool = False) -> dict:
        before = len(sources.by_sid)
        started = time.perf_counter()
        result = self.toolbox.call(name, args, sources)
        retrieved.extend(c.id for c in list(sources.by_sid.values())[before:])
        traces.append(ToolTrace(name, args, _summarize(name, result) + (" (automatic)" if auto else ""),
                                int((time.perf_counter() - started) * 1000)))
        outputs.append({"tool": name, "args": args, "result": result})
        return result

    def _finalize(self, text: str, sources: SourceRegistry, turkish: bool, ran_out: bool):
        default = REFUSAL_TR if turkish else REFUSAL_EN
        if ran_out and not text:
            return default, True, "step_limit", []
        if text.upper().startswith("NO_ANSWER"):
            rest = text[len("NO_ANSWER"):].strip(" :-\n")
            rest = _CITE.sub("", rest).strip()
            return rest or default, True, "not_in_documents", []

        # Renumber [S7] style ids to [1], [2] in order of first use, and drop
        # any id the model made up.
        order: list[str] = []

        def renumber(m: re.Match) -> str:
            out = []
            for sid in re.split(r"\s*[,;]\s*", m.group(1)):
                if sid not in sources.by_sid:
                    continue
                if sid not in order:
                    order.append(sid)
                out.append(f"[{order.index(sid) + 1}]")
            return "".join(out)

        answer = _CITE.sub(renumber, text)
        answer = re.sub(r"[ \t]+([.,;:])", r"\1", answer).strip()
        if not order:
            # An answer with no valid citation is not grounded in the documents.
            return default, True, "no_citation", []

        citations = []
        for i, sid in enumerate(order, start=1):
            c = sources.by_sid[sid]
            citations.append(Citation(i, sid, c.id, c.doc_id, c.doc_title, c.location, c.text))
        return answer, False, None, citations
