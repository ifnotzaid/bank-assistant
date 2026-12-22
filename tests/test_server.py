import json
import re

import pytest
from fastapi.testclient import TestClient

from bank_assistant.agent import Agent
from bank_assistant.config import Assistant, Settings
from bank_assistant.demo import EXAMPLES
from bank_assistant.server import QueryLog, create_app

from .conftest import DOCS, search_then_answer


@pytest.fixture
def make_client(make_agent, index, toolbox, tmp_path):
    def _make(script=None, chain=None, **settings):
        agent, model = make_agent(script or search_then_answer(lambda res: f"Answer [{res['results'][0]['id']}]."))
        if chain:
            agent = Agent(chain[0], toolbox, chain[1:])
        base = dict(api_key="test", model="fake", judge_model="fake", embed_model="none", docs_dir=DOCS,
                    index_dir=tmp_path / "index", log_dir=tmp_path / "logs", port=0)
        app = create_app(Assistant(Settings(**{**base, **settings}), index, toolbox, agent))
        return TestClient(app), tmp_path, model

    return _make


@pytest.fixture
def client(make_client):
    return make_client()


def test_health_and_documents(client):
    c, _, _ = client
    h = c.get("/api/health").json()
    assert h["status"] == "ok" and h["retrieval"] == "BM25 only"
    docs = c.get("/api/documents").json()
    assert {d["type"] for d in docs} == {"pdf", "docx", "xlsx"}


def test_chat_returns_citations_and_chunk_is_viewable(client):
    c, _, _ = client
    r = c.post("/api/chat", json={"message": "Gold kart ücreti"}).json()
    assert r["answer"] == "Answer [1]."
    chunk_id = r["citations"][0]["chunk_id"]
    chunk = c.get(f"/api/chunks/{chunk_id}").json()
    assert chunk["id"] == chunk_id and chunk["label"]


def test_query_log_never_contains_raw_pii(client):
    c, tmp, _ = client
    c.post("/api/chat", json={"message": "TC 10000000146, kart 4111 1111 1111 1111, ücret nedir?"})
    log = (tmp / "logs" / "queries.jsonl").read_text(encoding="utf-8")
    record = json.loads(log.splitlines()[-1])
    assert "10000000146" not in log and "4111 1111 1111 1111" not in log
    assert record["pii_masked"] == {"card": 1, "tckn": 1}


def test_files_endpoint_blocks_path_traversal(client):
    c, _, _ = client
    assert c.get("/files/subeler.xlsx").status_code == 200
    assert c.get("/files/..%2Fpyproject.toml").status_code == 404


def test_web_ui_is_served(client):
    c, _, _ = client
    assert "Erguvan Bank" in c.get("/").text
    assert all(c.get(f"/static/{f}").status_code == 200 for f in ("app.js", "scene.js", "app.css"))


def test_empty_message_is_rejected(client):
    c, _, _ = client
    assert c.post("/api/chat", json={"message": ""}).status_code == 422


def test_chat_reports_usage(client):
    c, tmp, _ = client
    r = c.post("/api/chat", json={"message": "Gold kart ücreti"}).json()
    assert set(r["usage"]) >= {"input_tokens", "output_tokens", "cost_usd", "model_calls"}
    assert "usage" in json.loads((tmp / "logs" / "queries.jsonl").read_text(encoding="utf-8"))


def test_stream_sends_steps_then_the_result(client):
    c, _, _ = client
    r = c.post("/api/chat/stream", json={"message": "TC 10000000146, ücret nedir?"})
    events = [json.loads(line) for line in r.text.splitlines()]
    assert [e["type"] for e in events] == ["masked", "tool", "result"]
    assert events[0]["pii_masked"] == {"tckn": 1}
    assert events[1]["name"] == "search_documents"
    assert events[2]["result"]["answer"] == "Answer [1]."
    assert "10000000146" not in r.text


def test_stream_reports_a_model_failure_without_details(make_client):
    def broken(step, data):
        raise RuntimeError("secret internal detail")

    c, _, _ = make_client(broken)
    last = json.loads(c.post("/api/chat/stream", json={"message": "x"}).text.splitlines()[-1])
    assert last["type"] == "error" and "secret" not in last["detail"]
    assert c.post("/api/chat", json={"message": "x"}).status_code == 502


def test_rate_limit_covers_both_chat_routes(make_client):
    c, _, model = make_client(rate_per_minute=2)
    assert c.post("/api/chat", json={"message": "kart"}).status_code == 200
    assert c.post("/api/chat/stream", json={"message": "kredi"}).status_code == 200
    seen = len(model.seen)
    for route in ("/api/chat", "/api/chat/stream"):
        # a forged header does not help when no proxy is configured
        r = c.post(route, json={"message": "c"}, headers={"X-Forwarded-For": "9.9.9.9"})
        assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    assert len(model.seen) == seen
    assert c.get("/api/health").status_code == 200


def test_input_and_history_limits(client):
    c, _, model = client
    turn = {"user": "a", "assistant": "b"}
    assert c.post("/api/chat", json={"message": "x" * 1001}).status_code == 422
    assert c.post("/api/chat", json={"message": "x", "history": [turn] * 5}).status_code == 422
    assert c.post("/api/chat", json={"message": "x", "history": [{**turn, "assistant": "b" * 8001}]}).status_code == 422
    assert c.post("/api/chat", json={"message": "x", "pad": "y" * 70_000}).status_code == 413
    assert c.post("/api/chat", content=iter([b'{"message": "x"}'])).status_code == 411
    assert model.seen == []


def test_log_text_off_keeps_only_metadata(make_client):
    c, tmp, _ = make_client(log_text=False)
    c.post("/api/chat", json={"message": "My name is Ada and I want a loan"})
    record = json.loads((tmp / "logs" / "queries.jsonl").read_text(encoding="utf-8"))
    assert "question" not in record and "answer" not in record and record["tools"] == ["search_documents"]


def test_query_log_masks_after_a_line_break_and_rotates(tmp_path):
    q = QueryLog(tmp_path / "q.jsonl", max_bytes=100)
    q.write({"answer": "call\n0532 123 45 67", "pad": "x" * 100})
    q.write({"answer": "second"})
    old = (tmp_path / "q.jsonl.1").read_text(encoding="utf-8")
    assert "123 45 67" not in old and "[TELEFON]" in old
    assert "second" in (tmp_path / "q.jsonl").read_text(encoding="utf-8")


def test_demo_mode_replays_recorded_answers_and_searches_for_the_rest(make_client):
    c, _, model = make_client(api_key=None)
    for ex in json.loads(EXAMPLES.read_text(encoding="utf-8")):
        r = c.post("/api/chat", json={"message": ex["question"]}).json()
        assert r["recorded"] and r["model"].startswith("gemini"), ex["question"]
    assert model.seen == []
    assert "recorded" not in c.post("/api/chat", json={"message": "Something else"}).json()


def test_live_mode_never_replays_a_recording(client):
    c, _, model = client
    first = json.loads(EXAMPLES.read_text(encoding="utf-8"))[0]["question"]
    assert "recorded" not in c.post("/api/chat", json={"message": first}).json()
    assert model.seen


def test_evaluation_endpoint_reads_the_saved_results(client):
    c, _, _ = client
    data = c.get("/api/evaluation").json()
    assert data["summary"]["answer_correctness"][2] > 0 and "rows" not in data


def test_only_the_number_of_forwarded_addresses_is_logged(make_client, caplog):
    c, _, _ = make_client()
    for _ in range(2):
        c.post("/api/chat", json={"message": "kart"}, headers={"X-Forwarded-For": "203.0.113.7, 198.51.100.2"})
    lines = [r.getMessage() for r in caplog.records if "X-Forwarded-For" in r.getMessage()]
    assert lines == ["X-Forwarded-For has 2 entries; TRUSTED_PROXIES is 0."]
    assert "203.0.113.7" not in caplog.text


def test_every_script_and_style_on_the_page_is_served(make_client):
    c, _, _ = make_client()
    paths = re.findall(r'(?:src|href)="(/static/[^"]+)"', c.get("/").text)
    assert "/static/motion.js" in paths
    assert all(c.get(p).status_code == 200 for p in paths)
