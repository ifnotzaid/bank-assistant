from __future__ import annotations

from pathlib import Path

import pytest

from bank_assistant.agent import Agent
from bank_assistant.index import Index
from bank_assistant.ingest import load_folder
from bank_assistant.llm import ModelTurn, ToolCall
from bank_assistant.tools import Toolbox

DOCS = Path(__file__).resolve().parents[1] / "data" / "docs"


@pytest.fixture(scope="session")
def chunks():
    return load_folder(DOCS)


@pytest.fixture(scope="session")
def index(chunks):
    return Index(chunks)


@pytest.fixture(scope="session")
def toolbox(index):
    return Toolbox(index)


class FakeModel:
    """Scripted model. `script` is a function (step, last_input) -> ModelTurn.

    It records everything the agent sends, so tests can check what the model saw.
    """

    name = "fake"

    def __init__(self, script):
        self.script = script
        self.seen: list = []

    def start(self, system, tools, history):
        model = self

        class Session:
            step = 0

            def send_user(self, text):
                model.seen.append(text)
                return model.script(0, text)

            def send_tool_results(self, results):
                self.step += 1
                model.seen.append(results)
                return model.script(self.step, results)

        return Session()


def search_then_answer(answer_fn, query=None):
    """Script: call search_documents with the question, then answer using the results."""

    def script(step, data):
        if step == 0:
            question = data.split("\n\n(Reply language:")[0]
            return ModelTurn(tool_calls=[ToolCall("search_documents", {"query": query or question})])
        _, result = data[0]
        return ModelTurn(text=answer_fn(result))

    return script


@pytest.fixture
def make_agent(toolbox):
    def _make(script):
        model = FakeModel(script)
        return Agent(model, toolbox), model

    return _make
