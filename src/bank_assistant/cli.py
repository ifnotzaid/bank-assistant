"""Command line entry point.

    bank-assistant                 start the web app (default)
    bank-assistant ask "question"  answer one question in the terminal
    bank-assistant eval            run the evaluation and write eval/report.md
    bank-assistant ingest          parse the documents and print a summary
    bank-assistant embed           save the document embeddings that ship with the repository
    bank-assistant record          save real answers to the example questions for demo mode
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
    for noisy in ("httpx", "httpx2", "google_genai", "google_genai.models"):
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
    ev.add_argument("--model", help="evaluate this model instead, for example the backup")
    ev.add_argument("--note", help="a remark about this run, saved and shown with the results")
    sub.add_parser("ingest", help="parse documents and print a summary")
    sub.add_parser("embed", help="save the document embeddings that ship with the repository")
    sub.add_parser("record", help="record real answers to the example questions for demo mode")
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

        run(retrieval_only=args.retrieval_only, limit=args.limit, delay=args.delay, fresh=args.fresh,
            model=args.model, note=args.note)
        return

    if args.cmd == "embed":
        assistant = build(fallback=False)
        if not assistant.index.has_dense:
            raise SystemExit("Embeddings are not available. Check GEMINI_API_KEY or try again in a few minutes.")
        path = assistant.settings.docs_dir.parent / "embeddings.npz"
        assistant.index.save_embeddings(path)
        print(f"{len(assistant.index.chunks)} embeddings written to {path}")
        return

    if args.cmd == "record":
        from .demo import record

        record()
        return

    assistant = build()
    if not assistant.settings.api_key:
        logging.warning("GEMINI_API_KEY is not set: running in demo mode (recorded answers and keyword search).")

    if args.cmd == "ask":
        r = assistant.agent.ask(args.question)
        print(r.answer)
        for c in r.citations:
            print(f"  [{c.n}] {c.doc_title} — {c.location}")
        if r.tool_calls:
            print("  tools:", ", ".join(t.name for t in r.tool_calls))
        u = r.usage
        if r.switched_from:
            print(f"  {r.switched_from} did not respond; answered by {r.model}")
        if u.model_calls:
            cost = "unknown" if u.cost_usd is None else f"${u.cost_usd:.5f} at paid rates"
            print(f"  usage: {u.model_calls} model calls, {u.input_tokens:,} tokens in, {u.output_tokens:,} out, "
                  f"estimated cost {cost}")
        return

    import uvicorn

    from .server import create_app

    host, port = assistant.settings.host, assistant.settings.port
    print(f"\n  Erguvan Bank assistant running at http://localhost:{port}\n")
    uvicorn.run(create_app(assistant), host=host, port=port, log_level="warning",
                proxy_headers=False)  # client_address() decides which forwarded address to trust


if __name__ == "__main__":
    main()
