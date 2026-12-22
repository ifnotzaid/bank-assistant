"""Demo mode: real answers to the example questions, recorded from Gemini.

Without an API key the app cannot write answers. The example questions still
work, because `bank-assistant record` saved what the live app returned for
them. The API marks these with "recorded" and the UI labels them.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

WEB = Path(__file__).parent / "web"
EXAMPLES = WEB / "examples.json"
RECORDED = WEB / "recorded.json"


def _key(question: str) -> str:
    return " ".join(question.split()).casefold()


def load_recorded(path: Path = RECORDED) -> dict[str, dict]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {_key(r["question"]): {**r["result"], "recorded": data["recorded"]} for r in data["answers"]}


def find_recorded(recorded: dict[str, dict], question: str) -> dict | None:
    return recorded.get(_key(question))


def record() -> None:
    from .config import build

    assistant = build(fallback=False)
    if not assistant.settings.api_key:
        raise SystemExit("Recording needs GEMINI_API_KEY.")
    if not assistant.index.has_dense:
        raise SystemExit("Embeddings are not available right now. Try again in a few minutes.")
    answers = []
    for ex in json.loads(EXAMPLES.read_text(encoding="utf-8")):
        result = assistant.agent.ask(ex["question"])
        answers.append({"question": ex["question"], "result": result.to_dict()})
        print(f"{'refused ' if result.refused else 'answered'}  {ex['question']}\n          {result.answer}")
    RECORDED.write_text(json.dumps({"recorded": date.today().isoformat(), "answers": answers},
                                   ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
