from bank_assistant.agent import REFUSAL_EN, REFUSAL_TR
from bank_assistant.llm import ModelTurn, ToolCall

from .conftest import search_then_answer


def test_answer_with_citations_is_renumbered(make_agent):
    agent, _ = make_agent(search_then_answer(
        lambda res: f"Asgari ödeme %20 veya %40'tır [{res['results'][0]['id']}]."
    ))
    r = agent.ask("Asgari ödeme oranı nedir?")
    assert not r.refused
    assert r.answer == "Asgari ödeme %20 veya %40'tır [1]."
    assert r.citations[0].doc_id == "kredi-karti-sozlesmesi.pdf"
    assert r.citations[0].location.startswith("p. 2")
    assert [t.name for t in r.tool_calls] == ["search_documents"]


def test_grouped_and_repeated_citations(make_agent):
    def answer(res):
        a, b = res["results"][0]["id"], res["results"][1]["id"]
        return f"One [{a}, {b}]. Two [{b}]. Three [{a}]."

    agent, _ = make_agent(search_then_answer(answer))
    r = agent.ask("credit card fee")
    assert r.answer == "One [1][2]. Two [2]. Three [1]."
    assert len(r.citations) == 2


def test_invented_source_ids_are_dropped(make_agent):
    agent, _ = make_agent(search_then_answer(lambda res: f"Fact [S99]. Real [{res['results'][0]['id']}]."))
    r = agent.ask("credit card fee")
    assert r.answer == "Fact. Real [1]."


def test_uncited_answer_is_replaced_by_refusal(make_agent):
    agent, _ = make_agent(search_then_answer(lambda res: "The fee is 999 TL."))
    r = agent.ask("What is the fee?")
    assert r.refused and r.reason == "no_citation"
    assert r.answer == REFUSAL_EN


def test_no_answer_token_gives_refusal_in_users_language(make_agent):
    agent, _ = make_agent(search_then_answer(lambda res: "NO_ANSWER"))
    r = agent.ask("Genel müdür kimdir?")
    assert r.refused and r.answer == REFUSAL_TR and r.citations == []

    agent, _ = make_agent(search_then_answer(lambda res: "NO_ANSWER\nThe documents do not cover crypto."))
    r = agent.ask("Can I buy crypto?")
    assert r.answer == "The documents do not cover crypto."


def test_pii_is_masked_before_the_model_sees_it(make_agent):
    agent, model = make_agent(search_then_answer(lambda res: f"30 gün [{res['results'][0]['id']}]."))
    r = agent.ask("TC kimlik numaram 10000000146, KVKK başvurusu kaç gün sürer?")
    first_prompt = model.seen[0]
    assert "10000000146" not in first_prompt and "[TCKN]" in first_prompt
    assert r.pii_masked == {"tckn": 1}
    assert "10000000146" not in str(model.seen)


def test_pii_in_history_is_masked_too(make_agent):
    seen_history = []

    def script(step, data):
        return ModelTurn(text="NO_ANSWER")

    agent, model = make_agent(script)
    original_start = model.start

    def spy(system, tools, history):
        seen_history.extend(history)
        return original_start(system, tools, history)

    model.start = spy
    agent.ask("devam", history=[("kartım 4111 1111 1111 1111", "tamam")])
    assert "4111" not in seen_history[0][0].replace("****1111", "")


def test_loan_question_runs_the_calculator(make_agent):
    def script(step, data):
        if step == 0:
            return ModelTurn(tool_calls=[ToolCall("loan_calculator", {"product": "ihtiyac", "amount": 100000, "months": 12})])
        _, result = data[0]
        sid = result["sources"][0]["id"]
        return ModelTurn(text=f"Aylık taksit {result['monthly_payment']} TL [{sid}].")

    agent, _ = make_agent(script)
    r = agent.ask("100.000 TL 12 ay ihtiyaç kredisi taksiti?")
    assert "10989.84" in r.answer
    assert r.citations[0].doc_id == "ucret-tarifesi-2026.xlsx"
    assert r.tool_outputs[0]["tool"] == "loan_calculator"


def test_endless_tool_calls_stop_at_step_limit(make_agent):
    agent, _ = make_agent(lambda step, data: ModelTurn(tool_calls=[ToolCall("search_documents", {"query": "x"})]))
    r = agent.ask("loop forever")
    assert r.refused and r.reason == "step_limit"


def test_customer_numbers_in_answers_are_masked(make_agent):
    agent, _ = make_agent(search_then_answer(lambda res: f"IBAN TR33 0006 1005 1978 6457 8413 26 [{res['results'][0]['id']}]"))
    r = agent.ask("iban?")
    assert "[IBAN]" in r.answer


def test_reply_language_hint_follows_the_question(make_agent):
    agent, model = make_agent(search_then_answer(lambda res: "NO_ANSWER"))
    agent.ask("Which İzmir branches are open on Saturday?")
    agent.ask("İzmir'de cumartesi açık şube hangisi?")
    prompts = [s for s in model.seen if isinstance(s, str)]
    assert prompts[0].endswith("(Reply language: English)")
    assert prompts[1].endswith("(Reply language: Türkçe)")


def test_refusal_without_search_triggers_one_automatic_search(make_agent):
    def script(step, data):
        if step == 0 and "Before concluding" not in str(data):
            return ModelTurn(tool_calls=[ToolCall("fee_lookup", {"query": "gecikme faizi"})])
        if step == 1:
            return ModelTurn(text="NO_ANSWER")
        # second chance: the agent sent search results as a user message
        assert "Before concluding" in data
        sid = data.split('"id": "')[1].split('"')[0]
        return ModelTurn(text=f"Gecikme faizi aylık %4,55 [{sid}].")

    agent, _ = make_agent(script)
    r = agent.ask("Kredi kartı gecikme faizi aylık yüzde kaç?")
    assert not r.refused
    assert [t.name for t in r.tool_calls] == ["fee_lookup", "search_documents"]
    assert r.tool_calls[1].summary.endswith("(automatic)")


def test_refusal_after_search_is_accepted(make_agent):
    agent, model = make_agent(search_then_answer(lambda res: "NO_ANSWER"))
    r = agent.ask("Who is the CEO?")
    assert r.refused and [t.name for t in r.tool_calls] == ["search_documents"]


def test_a_forgotten_citation_is_asked_for_once(make_agent):
    turns = []

    def script(step, data):
        turns.append(data)
        if len(turns) == 1:
            return ModelTurn(tool_calls=[ToolCall("search_documents", {"query": "gold kart"})])
        return ModelTurn(text="The fee is 1,450 TL." if len(turns) == 2 else "The fee is 1,450 TL [S1].")

    agent, _ = make_agent(script)
    r = agent.ask("What is the Gold card fee?")
    assert r.answer == "The fee is 1,450 TL [1]." and not r.refused
    assert len(turns) == 3 and "cites no passage" in turns[2]


def test_an_answer_that_stays_uncited_is_refused_after_one_reminder(make_agent):
    turns = []

    def script(step, data):
        turns.append(data)
        if len(turns) == 1:
            return ModelTurn(tool_calls=[ToolCall("search_documents", {"query": "gold kart"})])
        return ModelTurn(text="It is free.")

    agent, _ = make_agent(script)
    r = agent.ask("What is the Gold card fee?")
    assert r.refused and r.reason == "no_citation" and len(turns) == 3
