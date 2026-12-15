import json

import pytest
from fastapi.testclient import TestClient

from bank_assistant.config import Assistant, Settings
from bank_assistant.server import create_app

from .conftest import DOCS, search_then_answer


@pytest.fixture
def client(make_agent, index, toolbox, tmp_path):
    agent, model = make_agent(search_then_answer(lambda res: f"Answer [{res['results'][0]['id']}]."))
    settings = Settings(api_key=None, model="fake", judge_model="fake", embed_model="none", docs_dir=DOCS,
                        index_dir=tmp_path / "index", log_dir=tmp_path / "logs", port=0)
    app = create_app(Assistant(settings, index, toolbox, agent))
    return TestClient(app), tmp_path, model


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
    assert "Document Assistant" in c.get("/").text
    assert c.get("/static/app.js").status_code == 200


def test_empty_message_is_rejected(client):
    c, _, _ = client
    assert c.post("/api/chat", json={"message": ""}).status_code == 422
