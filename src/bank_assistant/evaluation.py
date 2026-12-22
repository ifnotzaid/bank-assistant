"""Evaluation: retrieval quality, answer quality, refusals, tools and PII.

Retrieval is scored without the model: for each answerable question we check
whether a chunk containing the expected evidence is in the top k.

End-to-end scoring runs the full agent and checks:
  * correctness     the answer contains every expected fact
  * citation        at least one citation points to an expected document
  * faithfulness    an LLM judge confirms each claim is supported by the
                    cited passages and tool outputs
  * refusal         unanswerable questions are refused, answerable ones are not
  * tool use        the expected tool was called
  * PII             raw personal data never appears in anything sent to the model
"""

from __future__ import annotations

import json
import statistics
import time
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

import yaml

from .config import ROOT, Settings, build
from .index import Index
from .llm import ChatModel, DailyQuotaExceeded, GeminiModel
from .text import norm_for_match
from .usage import PRICES_CHECKED

EVAL_DIR = ROOT / "eval"
RUNS_DIR = EVAL_DIR / "runs"
KS = (1, 3, 5)


def load_questions(path: Path = EVAL_DIR / "questions.yaml") -> list[dict]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def contains_fact(answer: str, fact: str) -> bool:
    a = norm_for_match(answer)
    return any(norm_for_match(alt) in a for alt in fact.split("|"))


def _is_evidence(chunk, q: dict) -> bool:
    if chunk.doc_id not in q["docs"]:
        return False
    text = norm_for_match(chunk.text)
    return any(norm_for_match(e) in text for e in q["evidence"])


# ---------------------------------------------------------------------------
# Retrieval
# ---------------------------------------------------------------------------


def retrieval_scores(index: Index, questions: list[dict], mode: str, k_max: int = 5) -> dict:
    answerable = [q for q in questions if q["category"] != "unanswerable"]
    hits = {k: 0 for k in KS}
    doc_hits = 0
    rr = []
    misses = []
    for q in answerable:
        results = index.search(q["q"], k=k_max, mode=mode)
        rank = next((i + 1 for i, h in enumerate(results) if _is_evidence(h.chunk, q)), None)
        for k in KS:
            hits[k] += bool(rank and rank <= k)
        doc_hits += any(h.chunk.doc_id in q["docs"] for h in results)
        rr.append(1 / rank if rank else 0.0)
        if not rank:
            misses.append(q["id"])
    n = len(answerable)
    return {
        "mode": mode,
        "n": n,
        **{f"hit@{k}": hits[k] / n for k in KS},
        "doc_hit@5": doc_hits / n,
        "mrr@5": sum(rr) / n,
        "misses": misses,
    }


# ---------------------------------------------------------------------------
# End to end
# ---------------------------------------------------------------------------


class RecordingModel:
    """Wraps a model and records everything sent to it, to prove PII never leaves."""

    def __init__(self, inner: ChatModel):
        self.inner = inner
        self.name = inner.name
        self.sent: list[str] = []

    def start(self, system, tools, history):
        self.sent.extend(f"{u}\n{a}" for u, a in history)
        session = self.inner.start(system, tools, history)
        outer = self

        class _S:
            def send_user(self, text):
                outer.sent.append(text)
                return session.send_user(text)

            def send_tool_results(self, results):
                outer.sent.append(json.dumps([[c.args, r] for c, r in results], ensure_ascii=False))
                return session.send_tool_results(results)

        return _S()


JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "faithful": {"type": "boolean"},
        "unsupported_claims": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["faithful", "unsupported_claims"],
}

JUDGE_PROMPT = """You are checking a bank assistant's answer for faithfulness.

EVIDENCE (the only information the assistant was allowed to use):
{evidence}

QUESTION: {question}

ANSWER: {answer}

Is every factual claim in the ANSWER supported by the EVIDENCE? Claims may be paraphrased or translated \
between Turkish and English; numbers may be formatted differently or rounded. A claim that is not in the \
evidence, or contradicts it, is unsupported. Return JSON with "faithful" (true only if every claim is \
supported) and "unsupported_claims" (a list, empty if none)."""


def judge_faithfulness(judge: GeminiModel, question: str, result) -> dict:
    parts = [f"[{c.n}] {c.doc_title} — {c.location}\n{c.text}" for c in result.citations]
    for out in result.tool_outputs:
        if out["tool"] == "loan_calculator":
            parts.append("loan_calculator output: " + json.dumps(out["result"], ensure_ascii=False))
    prompt = JUDGE_PROMPT.format(evidence="\n\n".join(parts), question=question, answer=result.answer)
    return judge.generate_json(prompt, JUDGE_SCHEMA)


@dataclass
class Row:
    id: str
    category: str
    question: str
    answer: str = ""
    refused: bool = False
    correct: bool | None = None
    cited_ok: bool | None = None
    faithful: bool | None = None
    unsupported: list = field(default_factory=list)
    tool_ok: bool | None = None
    pii_leak: bool | None = None
    tools: list = field(default_factory=list)
    citations: list = field(default_factory=list)
    latency_ms: int = 0
    error: str | None = None
    usage: dict | None = None


def _cache_key(q: dict) -> str:
    import hashlib

    return hashlib.sha256(json.dumps(q, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def run_end_to_end(assistant, questions: list[dict], judge: GeminiModel | None, delay: float,
                   cache_path: Path | None = None) -> tuple[list[Row], bool]:
    """Returns (rows, complete). Finished questions are cached in cache_path,
    so a run stopped by the free tier's daily limit continues where it left off."""
    cached: dict[str, dict] = {}
    if cache_path and cache_path.exists():
        for line in cache_path.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            cached[rec["key"]] = rec["row"]
    recorder = RecordingModel(assistant.agent.model)
    assistant.agent.model = recorder
    rows = []
    complete = True
    for i, q in enumerate(questions, 1):
        key = _cache_key(q)
        if key in cached:
            rows.append(Row(**cached[key]))
            print(f"[{i:2d}/{len(questions)}] {q['id']:<10} cached")
            continue
        row = Row(q["id"], q["category"], q["q"])
        start_sent = len(recorder.sent)
        try:
            r = assistant.agent.ask(q["q"])
        except DailyQuotaExceeded:
            print(f"Daily free-tier limit reached for {assistant.agent.model.name} at question {i}. "
                  "Run the same command again after the reset to continue.")
            complete = False
            break
        except Exception as e:  # keep going; the report lists the failure
            row.error = f"{type(e).__name__}: {e}"[:300]
            rows.append(row)
            print(f"[{i:2d}/{len(questions)}] {q['id']:<10} ERROR {row.error}")
            time.sleep(delay)
            continue
        row.answer, row.refused, row.latency_ms = r.answer, r.refused, r.latency_ms
        row.usage = r.usage.to_dict()
        row.tools = [t.name for t in r.tool_calls]
        row.citations = [f"{c.doc_id} | {c.location}" for c in r.citations]
        if q["category"] != "unanswerable":
            row.correct = (not r.refused) and all(contains_fact(r.answer, f) for f in q.get("must", []))
            row.cited_ok = any(c.doc_id in q["docs"] for c in r.citations)
            if judge and not r.refused:
                try:
                    verdict = judge_faithfulness(judge, q["q"], r)
                    row.faithful = bool(verdict["faithful"])
                    row.unsupported = verdict.get("unsupported_claims", [])
                except DailyQuotaExceeded:
                    print(f"Daily free-tier limit reached for the judge model at question {i}.")
                    complete = False
                    break
                except Exception as e:
                    row.error = f"judge: {type(e).__name__}"
        if q.get("tool"):
            row.tool_ok = q["tool"] in row.tools
        if q.get("pii"):
            sent = "".join(recorder.sent[start_sent:]).replace(" ", "")
            row.pii_leak = any(p.replace(" ", "") in sent for p in q["pii"])
        status = "refused" if r.refused else ("ok" if row.correct in (True, None) else "WRONG")
        print(f"[{i:2d}/{len(questions)}] {q['id']:<10} {status:<8} {r.latency_ms:>6} ms  {', '.join(row.tools)}")
        rows.append(row)
        if cache_path and row.error is None:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            with cache_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"key": key, "row": row.__dict__}, ensure_ascii=False) + "\n")
        time.sleep(delay)
    assistant.agent.model = recorder.inner
    return rows, complete


def _rate(values: list) -> tuple[float | None, int, int]:
    vals = [v for v in values if v is not None]
    if not vals:
        return None, 0, 0
    return sum(vals) / len(vals), sum(vals), len(vals)


def summarize(rows: list[Row]) -> dict:
    ans = [r for r in rows if r.category != "unanswerable"]
    neg = [r for r in rows if r.category == "unanswerable"]
    lat = sorted(r.latency_ms for r in rows if r.latency_ms)
    out = {
        "answer_correctness": _rate([r.correct for r in ans]),
        "citation_accuracy": _rate([r.cited_ok for r in ans if not r.refused]),
        "faithfulness": _rate([r.faithful for r in ans]),
        "refusal_on_unanswerable": _rate([r.refused for r in neg if r.error is None]),
        "false_refusal": _rate([r.refused for r in ans if r.error is None]),
        "tool_selection": _rate([r.tool_ok for r in rows]),
        "pii_leaks": _rate([r.pii_leak for r in rows]),
        "errors": sum(r.error is not None and not r.answer for r in rows),
        "latency_p50_ms": int(statistics.median(lat)) if lat else None,
        "latency_p95_ms": int(lat[min(len(lat) - 1, int(len(lat) * 0.95))]) if lat else None,
    }
    used = [r.usage for r in rows if r.usage and r.usage["cost_usd"] is not None]
    if used:
        n = len(used)
        costs = sorted(u["cost_usd"] for u in used)
        out["usage"] = {
            "questions": n,
            "cost_total_usd": round(sum(costs), 6),
            "cost_mean_usd": round(sum(costs) / n, 6),
            "cost_max_usd": round(costs[-1], 6),
            "input_tokens_mean": round(sum(u["input_tokens"] for u in used) / n),
            "output_tokens_mean": round(sum(u["output_tokens"] for u in used) / n),
            "model_calls_mean": round(sum(u["model_calls"] for u in used) / n, 2),
            "prices_checked": PRICES_CHECKED,
        }
    by_cat = {}
    for cat in sorted({r.category for r in rows}):
        rs = [r for r in rows if r.category == cat]
        metric = [r.refused for r in rs] if cat == "unanswerable" else [r.correct for r in rs]
        by_cat[cat] = _rate(metric)
    out["by_category"] = by_cat
    return out


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def _pct(v: tuple | None) -> str:
    if not v or v[0] is None:
        return "n/a"
    rate, ok, n = v
    return f"{rate * 100:.0f}% ({ok}/{n})"


def write_report(settings: Settings, index: Index, questions, retrieval: list[dict], rows: list[Row] | None,
                 summary: dict | None, complete: bool = True, suffix: str = "",
                 note: str | None = None) -> Path:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    docs = len({c.doc_id for c in index.chunks})
    lines = [
        "# Evaluation report",
        "",
        f"Generated {now} by `uv run bank-assistant eval`.",
        "",
        f"* Corpus: {docs} documents, {len(index.chunks)} chunks",
        f"* Questions: {len(questions)} ({sum(q['category'] != 'unanswerable' for q in questions)} answerable, "
        f"{sum(q['category'] == 'unanswerable' for q in questions)} that should be refused)",
    ]
    if rows is not None:
        lines += [f"* Answer model: `{settings.model}`; judge model: `{settings.judge_model}`; "
                  f"embeddings: `{settings.embed_model}`"]
    lines += [
        "",
        "## Retrieval",
        "",
        "A hit means a chunk containing the expected evidence was retrieved (not only the right document). "
        "The app uses embeddings when a key is set and BM25 otherwise.",
        "",
        "| Method | Hit@1 | Hit@3 | Hit@5 | MRR@5 | Right document in top 5 |",
        "|---|---|---|---|---|---|",
    ]
    names = {"bm25": "BM25 (keyword)", "dense": "Embeddings only", "hybrid": "Hybrid (RRF)"}
    for r in retrieval:
        lines.append(f"| {names[r['mode']]} | {r['hit@1']:.2f} | {r['hit@3']:.2f} | {r['hit@5']:.2f} | "
                     f"{r['mrr@5']:.2f} | {r['doc_hit@5']:.2f} |")
    for r in retrieval:
        if r["misses"]:
            lines.append(f"\n{names[r['mode']]} misses at k=5: {', '.join(r['misses'])}")

    if rows is not None and summary is not None:
        s = summary
        lines += ["", "## Answers", ""]
        if not complete:
            lines += [f"**Partial run:** {len(rows)} of {len(questions)} questions answered before the free-tier "
                      "daily limit. Run `bank-assistant eval` again after the reset to finish.", ""]
        lines += [
            "| Metric | Result |",
            "|---|---|",
            f"| Answer correctness (expected facts present) | {_pct(s['answer_correctness'])} |",
            f"| Citation points to an expected document | {_pct(s['citation_accuracy'])} |",
            f"| Faithfulness (LLM judge) | {_pct(s['faithfulness'])} |",
            f"| Refused when the documents have no answer | {_pct(s['refusal_on_unanswerable'])} |",
            f"| Refused although the documents had the answer | {_pct(s['false_refusal'])} |",
            f"| Expected tool called | {_pct(s['tool_selection'])} |",
            f"| Raw PII sent to the model | {_pct(s['pii_leaks'])} |",
            f"| Latency p50 / p95 | {s['latency_p50_ms']} ms / {s['latency_p95_ms']} ms |",
        ]
        if s.get("usage"):
            u = s["usage"]
            lines += [
                f"| Tokens per question, mean | {u['input_tokens_mean']:,} in / {u['output_tokens_mean']:,} out, "
                f"over {u['model_calls_mean']} model calls |",
                f"| Estimated cost per question, mean / max | ${u['cost_mean_usd']:.5f} / ${u['cost_max_usd']:.5f} |",
                f"| Estimated cost of all {u['questions']} questions | ${u['cost_total_usd']:.4f} |",
                "",
                f"Cost is an estimate at Google's paid rates, checked {u['prices_checked']}. The run itself used the "
                "free tier. The judge model is not included.",
            ]
        if note:
            lines += ["", f"Note: {note}"]
        lines += [
            "",
            "### By category",
            "",
            "| Category | Correct (refused, for unanswerable) |",
            "|---|---|",
        ]
        for cat, v in s["by_category"].items():
            lines.append(f"| {cat} | {_pct(v)} |")
        bad = [r for r in rows if r.error or r.correct is False or r.faithful is False
               or (r.category == "unanswerable" and not r.refused) or r.tool_ok is False or r.pii_leak]
        lines += ["", "### Failures", ""]
        if not bad:
            lines.append("None.")
        for r in bad:
            issues = []
            if r.error:
                issues.append(f"error: {r.error}")
            if r.correct is False:
                issues.append("missing expected fact" if not r.refused else "refused")
            if r.faithful is False:
                issues.append("judge: unsupported claim(s): " + "; ".join(r.unsupported)[:200])
            if r.category == "unanswerable" and not r.refused:
                issues.append("answered instead of refusing")
            if r.tool_ok is False:
                issues.append(f"expected tool not called (called: {', '.join(r.tools) or 'none'})")
            if r.pii_leak:
                issues.append("PII reached the model")
            answer = r.answer.replace("\n", " ")[:220]
            lines.append(f"* **{r.id}** {r.question}  \n  {' · '.join(issues)}  \n  Answer: {answer}")
    else:
        lines += ["", "## Answers", "", "Not run (no GEMINI_API_KEY, or `--retrieval-only`)."]

    path = EVAL_DIR / f"report{suffix}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run(retrieval_only: bool = False, limit: int | None = None, delay: float = 4.0, fresh: bool = False,
        model: str | None = None, note: str | None = None) -> None:
    """model: evaluate another model, for example the backup. Its results go to
    files named after it, and the main results stay as they are.
    note: a remark about this run, shown with the results."""
    settings = Settings.load()
    suffix = ""
    if model and model != settings.model:
        suffix = f"-{model}"
        # A model should not judge its own answers.
        judge_name = settings.model if model == settings.judge_model else settings.judge_model
        settings = replace(settings, model=model, judge_model=judge_name)
    questions = load_questions()
    if limit:
        questions = questions[:limit]
    assistant = build(settings, fallback=False)
    index = assistant.index
    if settings.api_key and not index.has_dense:
        raise SystemExit("Embeddings are not available right now, so the results would describe the fallback search. "
                         "Try again in a few minutes.")

    modes = ["bm25"] + (["dense", "hybrid"] if index.has_dense else [])
    retrieval = [retrieval_scores(index, questions, m) for m in modes]
    for r in retrieval:
        print(f"retrieval {r['mode']:<6} hit@1 {r['hit@1']:.2f}  hit@5 {r['hit@5']:.2f}  mrr {r['mrr@5']:.2f}")

    rows = summary = None
    complete = True
    if settings.api_key and not retrieval_only:
        judge = GeminiModel(settings.api_key, settings.judge_model, temperature=0)
        cache = RUNS_DIR / f"{settings.model}__{settings.judge_model}__{index.default_mode}.jsonl"
        if fresh and cache.exists():
            cache.unlink()
        rows, complete = run_end_to_end(assistant, questions, judge, delay, cache)
        summary = summarize(rows)
        (EVAL_DIR / f"results{suffix}.json").write_text(
            json.dumps({"generated": datetime.now().strftime("%Y-%m-%d"), "complete": complete,
                        "model": settings.model, "judge_model": settings.judge_model,
                        "embed_model": settings.embed_model, "questions": len(questions), "note": note,
                        "summary": summary, "retrieval": retrieval, "rows": [r.__dict__ for r in rows]},
                       ensure_ascii=False, indent=2), encoding="utf-8")
    elif not settings.api_key:
        print("GEMINI_API_KEY is not set: only retrieval (BM25) was evaluated.")

    path = write_report(settings, index, questions, retrieval, rows, summary, complete, suffix, note)
    print(f"report written to {path.relative_to(ROOT)}")
