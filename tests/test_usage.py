from types import SimpleNamespace

import pytest

from bank_assistant.evaluation import Row, summarize
from bank_assistant.llm import ModelTurn, ToolCall
from bank_assistant.usage import PRICES, Usage, record_embedding, record_generation, track

LITE = "gemini-3.1-flash-lite"


def meta(**kw):
    base = dict(prompt_token_count=0, candidates_token_count=0, thoughts_token_count=None, cached_content_token_count=None)
    return SimpleNamespace(**{**base, **kw})


def test_cost_uses_input_cached_output_and_embedding_rates():
    u = Usage()
    u.add_generation(LITE, input_tokens=1_000_000, output_tokens=1_000_000, cached_tokens=400_000)
    u.add_embedding("gemini-embedding-001", 1_000_000)
    p = PRICES[LITE]
    assert u.cost_usd == pytest.approx(0.6 * p["input"] + 0.4 * p["cached"] + p["output"] + 0.15)


def test_thinking_tokens_are_billed_as_output():
    with track() as u:
        record_generation(LITE, meta(prompt_token_count=100, candidates_token_count=20, thoughts_token_count=30))
    assert (u.input_tokens, u.output_tokens) == (100, 50)


def test_unknown_model_has_no_cost_instead_of_a_wrong_one():
    u = Usage()
    u.add_generation("some-new-model", 100, 10)
    assert u.cost_usd is None and u.to_dict()["cost_usd"] is None


def test_calls_outside_a_question_are_ignored():
    record_generation(LITE, meta(prompt_token_count=5))
    record_embedding("gemini-embedding-001", ["text"])
    with track() as u:
        pass
    assert u.model_calls == 0 and u.cost_usd == 0


def test_agent_sums_every_model_call_of_one_question(make_agent):
    def script(step, data):
        record_generation(LITE, meta(prompt_token_count=1000, candidates_token_count=10))
        if step == 0:
            return ModelTurn(tool_calls=[ToolCall("search_documents", {"query": "gold kart"})])
        return ModelTurn(text=f"Yes [{data[0][1]['results'][0]['id']}].")

    agent, _ = make_agent(script)
    for _ in range(2):  # the second question starts from zero again
        u = agent.ask("Gold card?").to_dict()["usage"]
        assert (u["model_calls"], u["input_tokens"], u["output_tokens"]) == (2, 2000, 20)
        assert u["cost_usd"] == pytest.approx((2000 * 0.25 + 20 * 1.5) / 1e6)


def test_evaluation_summary_averages_only_rows_with_token_data():
    def usage(cost):
        return {"model_calls": 2, "input_tokens": 100, "output_tokens": 10, "cost_usd": cost}

    rows = [Row("a", "factual", "q", correct=True, usage=usage(0.001)),
            Row("b", "factual", "q", correct=True, usage=usage(0.003)),
            Row("old", "factual", "q", correct=True)]
    s = summarize(rows)["usage"]
    assert s["questions"] == 2 and s["cost_mean_usd"] == 0.002 and s["cost_max_usd"] == 0.003
    assert "usage" not in summarize(rows[2:])
