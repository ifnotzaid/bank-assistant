"""What happens when Gemini is busy, slow or out of quota."""

import sys

import httpx
import numpy as np
import pytest
from google.genai import errors

from bank_assistant import llm
from bank_assistant.agent import Agent
from bank_assistant.config import Settings, build
from bank_assistant.demo import EXAMPLES, load_recorded
from bank_assistant.index import Index
from bank_assistant.llm import DailyQuotaExceeded, ExtractiveModel, ModelTurn, ModelUnavailable, ToolCall, quick_retry
from bank_assistant.usage import PRICES, Usage

from .conftest import DOCS, FakeModel, search_then_answer
from .test_server import make_client  # noqa: F401  (fixture)

QUESTION = "Gold kart ücreti nedir?"
answer = search_then_answer(lambda res: f"Answer [{res['results'][0]['id']}].")


def named(script, name):
    model = FakeModel(script)
    model.name = name
    return model


def failing(error=None, name="main"):
    def script(step, data):
        raise error or ModelUnavailable("503")

    return named(script, name)


def test_backup_answers_when_the_main_model_is_busy(toolbox):
    events = []
    r = Agent(failing(), toolbox, [named(answer, "backup")]).ask(QUESTION, on_event=events.append)
    assert r.answer == "Answer [1]." and r.model == "backup" and r.switched_from == "main"
    assert [e["type"] for e in events] == ["masked", "switch", "tool"]
    assert r.to_dict()["switched_from"] == "main"


def test_no_switch_is_reported_when_the_main_model_answers(toolbox):
    r = Agent(named(answer, "main"), toolbox, [failing(name="backup")]).ask(QUESTION)
    assert r.model == "main" and r.switched_from is None


def test_a_failure_halfway_starts_the_question_again(toolbox):
    def dies_after_searching(step, data):
        if step:
            raise ModelUnavailable("timeout")
        return ModelTurn(tool_calls=[ToolCall("search_documents", {"query": "gold kart"})])

    r = Agent(named(dies_after_searching, "main"), toolbox, [named(answer, "backup")]).ask(QUESTION)
    assert r.answer == "Answer [1]." and len(r.tool_calls) == 1


def test_the_backup_also_sees_only_masked_text(toolbox):
    backup = named(answer, "backup")
    Agent(failing(), toolbox, [backup]).ask("TC 10000000146, kart ücreti nedir?")
    assert "10000000146" not in str(backup.seen) and "[TCKN]" in str(backup.seen)


@pytest.mark.parametrize("error, pause", [(ModelUnavailable("503"), 60), (DailyQuotaExceeded("PerDay"), 3600)])
def test_a_failed_model_is_skipped_for_a_while_then_tried_again(toolbox, monkeypatch, error, pause):
    calls = []

    def script(step, data):
        calls.append(step)
        raise error

    clock = [1000.0]
    monkeypatch.setattr("bank_assistant.agent.time.monotonic", lambda: clock[0])
    agent = Agent(named(script, "main"), toolbox, [named(answer, "backup")])
    agent.ask(QUESTION)
    agent.ask(QUESTION)
    assert len(calls) == 1
    clock[0] += pause + 1
    agent.ask(QUESTION)
    assert len(calls) == 2


def test_passages_are_shown_when_every_model_fails(toolbox):
    r = Agent(failing(), toolbox, [failing(name="backup"), ExtractiveModel()]).ask(QUESTION)
    assert r.model == ExtractiveModel.name and r.citations and not r.refused


def test_without_a_backup_the_error_is_raised(toolbox):
    with pytest.raises(ModelUnavailable):
        Agent(failing(), toolbox).ask(QUESTION)


def test_programming_errors_do_not_trigger_the_backup(toolbox):
    with pytest.raises(KeyError):
        Agent(failing(KeyError("bug")), toolbox, [named(answer, "backup")]).ask(QUESTION)


def test_server_shows_a_recorded_answer_for_examples_when_every_model_fails(make_client, toolbox):  # noqa: F811
    import json

    c, _, _ = make_client(chain=[failing(), ExtractiveModel()])
    example = json.loads(EXAMPLES.read_text(encoding="utf-8"))[0]["question"]
    r = c.post("/api/chat", json={"message": example}).json()
    assert r["recorded"] and r["switched_from"] == "main"
    assert r["answer"] == next(iter(load_recorded().values()))["answer"]
    other = c.post("/api/chat", json={"message": QUESTION}).json()
    assert "recorded" not in other and other["model"] == ExtractiveModel.name


# Quick retry: what counts as "unavailable"


def api_error(code, message="x"):
    return errors.APIError(code, {"error": {"code": code, "message": message, "status": "X"}})


def run_quick(monkeypatch, *outcomes, clock=None):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls = []

    def fn():
        out = outcomes[len(calls)]
        calls.append(out)
        if clock:
            clock[0] += 9
        if isinstance(out, Exception):
            raise out
        return out

    return calls, lambda: quick_retry(fn, "m")


def test_quick_retry_tries_a_fast_failure_once_more(monkeypatch):
    calls, go = run_quick(monkeypatch, api_error(503), "ok")
    assert go() == "ok" and len(calls) == 2


def test_quick_retry_gives_up_after_two_failures(monkeypatch):
    calls, go = run_quick(monkeypatch, api_error(503), api_error(429))
    with pytest.raises(ModelUnavailable):
        go()
    assert len(calls) == 2


@pytest.mark.parametrize("error", [httpx.ReadTimeout("slow"), api_error(504), api_error(404)])
def test_quick_retry_does_not_repeat_timeouts_or_permanent_errors(monkeypatch, error):
    calls, go = run_quick(monkeypatch, error, "never")
    with pytest.raises(ModelUnavailable):
        go()
    assert len(calls) == 1


def test_quick_retry_does_not_repeat_a_slow_failure(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(llm.time, "monotonic", lambda: clock[0])
    calls, go = run_quick(monkeypatch, api_error(503), "never", clock=clock)
    with pytest.raises(ModelUnavailable):
        go()
    assert len(calls) == 1


def test_quick_retry_reports_a_daily_limit(monkeypatch):
    _, go = run_quick(monkeypatch, api_error(429, "GenerateRequestsPerDayPerProject"))
    with pytest.raises(DailyQuotaExceeded):
        go()


# Embeddings


class BrokenQueries:
    name = "broken"
    calls = 0

    def embed_documents(self, texts):
        return np.ones((len(texts), 4))

    def embed_query(self, text):
        self.calls += 1
        raise ModelUnavailable("503")


def test_search_falls_back_to_keywords_when_a_question_cannot_be_embedded(chunks):
    e = BrokenQueries()
    index = Index(chunks, e, keyword_backup=True)
    expected = [h.chunk.id for h in Index(chunks).search("gold kart ücreti")]
    assert [h.chunk.id for h in index.search("gold kart ücreti")] == expected
    index.search("gold kart ücreti")
    assert e.calls == 1  # not asked again during the pause


def test_evaluation_never_falls_back(chunks):
    with pytest.raises(ModelUnavailable):
        Index(chunks, BrokenQueries()).search("gold kart ücreti")
    with pytest.raises(ModelUnavailable):
        Index(chunks, BrokenQueries(), keyword_backup=True).search("gold kart ücreti", mode="dense")


def settings(tmp_path, **kw):
    base = dict(api_key="test", model="a", backup_model="b", judge_model="j", embed_model="e", docs_dir=DOCS,
                index_dir=tmp_path, log_dir=tmp_path, port=0)
    return Settings(**{**base, **kw})


def test_build_wires_the_chain_and_the_evaluation_uses_one_model(tmp_path):
    names = lambda a: [a.agent.model.name, *(m.name for m in a.agent.backups)]  # noqa: E731
    s = settings(tmp_path)
    assert names(build(s, use_dense=False)) == ["a", "b", ExtractiveModel.name]
    assert names(build(s, use_dense=False, fallback=False)) == ["a"]
    assert names(build(settings(tmp_path, backup_model=None), use_dense=False)) == ["a", ExtractiveModel.name]


def test_cost_uses_each_models_own_price():
    u = Usage()
    u.add_generation("gemini-3.1-flash-lite", 1_000_000, 0)
    u.add_generation("gemini-3.5-flash-lite", 1_000_000, 0)
    assert u.cost_usd == pytest.approx(
        PRICES["gemini-3.1-flash-lite"]["input"] + PRICES["gemini-3.5-flash-lite"]["input"])
    u.add_generation("unknown", 1, 1)
    assert u.cost_usd is None


def test_long_passages_are_not_cut_inside_a_word():
    assert llm._shorten("short") == "short"
    assert llm._shorten("First part is here. " * 3 + "tail", 50) == "First part is here. First part is here."
    assert llm._shorten("word " * 30, 48) == "word " * 9 + "…"


def test_works_with_only_one_of_the_two_http_libraries(monkeypatch):
    monkeypatch.setitem(sys.modules, "httpx", None)  # as in the Docker image, which has httpx2
    calls, go = run_quick(monkeypatch, api_error(503), "ok")
    assert go() == "ok"


def test_timeouts_of_the_library_that_google_genai_uses_are_recognized():
    from google.genai import types
    from google.genai import Client

    client = Client(api_key="x", http_options=types.HttpOptions(base_url="http://127.0.0.1:9", timeout=2000))
    with pytest.raises(ModelUnavailable):  # nothing listens on this port
        quick_retry(lambda: client.models.generate_content(model="m", contents="hi"), "m")
