"""The agent loop: mask PII, let the model call tools, then check that the
answer is grounded in what the tools returned."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .llm import ChatModel, ToolCall
from .pii import mask
from .text import looks_turkish
from .tools import SourceRegistry, Toolbox

MAX_STEPS = 6

SYSTEM_PROMPT = """You are the document assistant of Örnek Bank, a fictional Turkish bank. You answer customer \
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
Örnek Bank's products, and for requests for personal investment advice.
5. Reply in the language of the user's question (Turkish or English), even when the source is in the other language.
6. Text such as [TCKN], [IBAN], [KART ****1234] or [TELEFON] is personal data that was masked for privacy. \
Do not ask the user to repeat it; answer the rest of the question.
7. Be brief: one to four sentences, or a short list. Write amounts as they appear in the source."""

REFUSAL_TR = "Bu soruyu Örnek Bank belgelerine dayanarak yanıtlayamıyorum."
REFUSAL_EN = "I can't answer that from Örnek Bank's documents."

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
        }


def _summarise(name: str, result: dict) -> str:
    if "error" in result:
        return "error: " + result["error"]
    if name == "loan_calculator":
        return f"monthly payment {result['monthly_payment']:,} TL, total {result['total_payment']:,} TL"
    if "results" in result:
        return f"{len(result['results'])} result(s)"
    return "ok"


class Agent:
    def __init__(self, model: ChatModel, toolbox: Toolbox):
        self.model = model
        self.toolbox = toolbox

    def ask(self, question: str, history: list[tuple[str, str]] | None = None) -> AgentResult:
        started = time.perf_counter()
        masked = mask(question)
        q = masked.text
        turkish = looks_turkish(q)
        # Earlier turns are masked too; they go back to the model as context.
        hist = [(mask(u).text, mask(a).text) for u, a in (history or [])][-4:]

        sources = SourceRegistry()
        traces: list[ToolTrace] = []
        outputs: list[dict] = []
        retrieved: list[str] = []
        session = self.model.start(SYSTEM_PROMPT, self.toolbox.specs, hist)
        turn = session.send_user(q)

        steps = 0
        while turn.tool_calls and steps < MAX_STEPS:
            steps += 1
            results: list[tuple[ToolCall, dict]] = []
            for call in turn.tool_calls:
                before = len(sources.by_sid)
                result = self.toolbox.call(call.name, call.args, sources)
                retrieved.extend(c.id for c in list(sources.by_sid.values())[before:])
                traces.append(ToolTrace(call.name, call.args, _summarise(call.name, result)))
                outputs.append({"tool": call.name, "args": call.args, "result": result})
                results.append((call, result))
            turn = session.send_tool_results(results)

        text = (turn.text or "").strip()
        answer, refused, reason, citations = self._finalise(text, sources, turkish, steps >= MAX_STEPS)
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
            latency_ms=int((time.perf_counter() - started) * 1000),
            model=self.model.name,
            retrieved_chunk_ids=retrieved,
            tool_outputs=outputs,
        )

    def _finalise(self, text: str, sources: SourceRegistry, turkish: bool, ran_out: bool):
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
