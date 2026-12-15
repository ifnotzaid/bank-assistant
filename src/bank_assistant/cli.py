"""Command line entry point.

    bank-assistant                 start the web app (default)
    bank-assistant ask "question"  answer one question in the terminal
    bank-assistant eval            run the evaluation and write eval/report.md
    bank-assistant ingest          parse the documents and print a summary
"""

from __future__ import annotations

import argparse
import logging
import sys

from .pii import PIIRedactingFilter


def setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.addFilter(PIIRedactingFilter())
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    for noisy in ("httpx", "google_genai", "google_genai.models"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="bank-assistant")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="start the web app")
    ask = sub.add_parser("ask", help="answer one question")
    ask.add_argument("question")
    ev = sub.add_parser("eval", help="run the evaluation")
    ev.add_argument("--retrieval-only", action="store_true", help="skip the answer and judge steps")
    ev.add_argument("--limit", type=int, default=None, help="only the first N questions")
    ev.add_argument("--delay", type=float, default=4.0, help="seconds between questions (free-tier rate limits)")
    ev.add_argument("--fresh", action="store_true", help="ignore answers cached by an earlier run")
    sub.add_parser("ingest", help="parse documents and print a summary")
    args = parser.parse_args(argv)
    setup_logging()

    from .config import Settings, build

    if args.cmd == "ingest":
        from collections import Counter

        from .ingest import load_folder

        chunks = load_folder(Settings.load().docs_dir)
        for doc, n in Counter(c.doc_id for c in chunks).items():
            print(f"{n:4d}  {doc}")
        print(f"{len(chunks):4d}  chunks in total")
        return

    if args.cmd == "eval":
        from .evaluation import run

        run(retrieval_only=args.retrieval_only, limit=args.limit, delay=args.delay, fresh=args.fresh)
        return

    assistant = build()
    if not assistant.settings.api_key:
        logging.warning("GEMINI_API_KEY is not set: running in offline mode (keyword search, passages only).")

    if args.cmd == "ask":
        r = assistant.agent.ask(args.question)
        print(r.answer)
        for c in r.citations:
            print(f"  [{c.n}] {c.doc_title} — {c.location}")
        if r.tool_calls:
            print("  tools:", ", ".join(t.name for t in r.tool_calls))
        return

    import uvicorn

    from .server import create_app

    port = assistant.settings.port
    print(f"\n  Örnek Bank assistant running at http://localhost:{port}\n")
    uvicorn.run(create_app(assistant), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
