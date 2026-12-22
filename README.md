# Erguvan Bank Document Assistant

A retrieval-augmented assistant that answers customer questions over a bank's PDF, Word and Excel documents. Every answer cites the page, section or spreadsheet row it came from. The assistant refuses when the documents don't cover a question, and it masks personal data before anything is sent to the model or written to a log.

Every answer also comes with a receipt: the steps the agent took, the tokens it used, how long it took and what it would cost. It runs on Google Gemini (free tier) with function calling, and has a demo mode that needs no API key.

**Try it: [erguvan-demo.onrender.com](https://erguvan-demo.onrender.com)** (it sleeps when nobody visits, so the first load can take about a minute)

![The landing page: a question box, a receipt listing the agent's steps, time and cost, and the evaluation results, over a drawing of the Bosphorus at dusk](docs/screenshot.png)

> **All documents are synthetic.** "Erguvan Bank" is a fictional bank made up for this project. *Erguvan* is the Turkish name of the Judas tree that flowers along the Bosphorus. Its rates, fees, branches and addresses are invented, and every file carries a notice saying so.

## What it does

- **Reads three formats.** PDF pages and section headings, Word heading paths and tables, and Excel rows with their column names.
- **Retrieval, chosen by measurement.** Gemini embeddings when a key is set, and BM25 with a Turkish-aware tokenizer offline. Reciprocal-rank fusion of the two is also implemented, but on this corpus it scored lower than embeddings alone (see [Evaluation](#evaluation)). English questions find Turkish passages and the other way round.
- **Cites its sources.** The model may only cite passage ids that the tools returned. Invented ids are removed, and an answer with no valid citation becomes a refusal. In the web UI each citation opens the exact passage or table row.
- **Uses tools.** The model can call four tools:
  - `search_documents` searches all documents.
  - `fee_lookup` returns structured rows from the fee schedule.
  - `loan_calculator` computes an annuity schedule using the rate and the BSMV/KKDF tax rows from the fee schedule, so the arithmetic is never done by the model.
  - `branch_lookup` filters branches by city, district and service.
- **Masks personal data.** T.C. kimlik numbers, IBANs, card numbers, phone numbers and e-mail addresses are masked in questions, in conversation history and in every log line. Each number is checked with its own checksum (TCKN check digits, IBAN mod-97, Luhn), so loan amounts and reference numbers are left alone.
- **Refuses when it should, but only after searching.** It declines questions the documents don't answer and requests for investment advice. If the model gives up without having searched the documents, the agent searches for it and gives the model one more look. Answers and refusals are in the language of the question.
- **Shows its work.** The web UI prints each step as it happens: what was masked, which tool ran with which arguments, how many citations were checked. The receipt ends with model calls, tokens, time and estimated cost.
- **Keeps answering when Gemini is busy.** If the main model fails or is too slow, a backup model takes over. If that fails too, visitors get a recorded answer or the matching passages. The receipt says which one happened (see [When Gemini is busy](#when-gemini-is-busy)).
- **Evaluation.** 52 questions with expected evidence and facts. A script scores retrieval, correctness, citations, faithfulness (LLM judge), refusals, tool use, PII leakage, latency and cost.

## Architecture

```mermaid
flowchart LR
    subgraph Ingestion
        D[PDF / DOCX / XLSX] --> L[Loaders<br/>page · heading path · sheet+row]
        L --> C[Chunks with<br/>citation metadata]
        C --> B[BM25 index<br/>Turkish prefix stemming]
        C --> E[Gemini embeddings<br/>cached on disk]
    end

    U[User question] --> P[PII guard<br/>TCKN · IBAN · card · phone · e-mail]
    P --> A[Agent loop<br/>Gemini function calling]
    A <--> T[Tools]
    T --> S[search_documents]
    T --> F[fee_lookup]
    T --> K[loan_calculator]
    T --> R[branch_lookup]
    S & F --> H[Retrieval<br/>embeddings · BM25 offline]
    H --> B & E
    K & R --> C
    A --> G[Grounding check<br/>valid citations or refuse]
    G --> W[Web UI / API<br/>rate and size limits]
    G --> Q[(Query log<br/>PII-masked JSONL)]
```

| Path | What it holds |
|---|---|
| `src/bank_assistant/ingest.py` | Loaders and chunking. PDF running headers and footers are removed, and sections are split at page breaks so page citations stay exact. |
| `src/bank_assistant/index.py` | BM25, dense search and reciprocal rank fusion (all three are evaluated) |
| `src/bank_assistant/tools.py` | The four tools and the source-id registry |
| `src/bank_assistant/agent.py` | System prompt, tool loop, switching to the backup model, citation renumbering, refusal logic |
| `src/bank_assistant/pii.py` | Detectors, masking and a logging filter |
| `src/bank_assistant/llm.py` | Gemini chat and embedding adapters with retry on 429, plus the passages-only fallback |
| `src/bank_assistant/usage.py` | Token counting, the price table and the cost estimate |
| `src/bank_assistant/server.py`, `limits.py` | API, step streaming, input limits, rate limits and the query log |
| `src/bank_assistant/demo.py` | Recorded answers, for running without a key and for outages |
| `src/bank_assistant/evaluation.py` | Retrieval and end-to-end evaluation, report writer |
| `src/bank_assistant/web/` | Plain HTML/CSS/JS front end with no build step. `scene.js` draws the landing scene in code. While you wait for an answer, the page shows the real steps the server reports. Animations follow the system's "reduce motion" setting, and a button in the top bar overrides it. |
| `scripts/make_docs.py` | Generates the synthetic document set |
| `eval/questions.yaml` | The evaluation set |

## Run it

You need [uv](https://docs.astral.sh/uv/) and Python 3.10 or newer.

```bash
cp .env.example .env        # then paste your key from https://aistudio.google.com/apikey
uv run bank-assistant       # http://localhost:8000
```

The default model is `gemini-3.1-flash-lite`. On the free tier, `gemini-3.6-flash` allowed only 20 requests a day for this project, which is fewer than one evaluation run needs.

Without a key the app starts in demo mode. The example questions replay real answers that were recorded from Gemini, and the UI marks them as recorded. Any other question gets the best-matching passages from keyword search instead of a written answer.

### With Docker

```bash
docker build -t bank-assistant .
docker run --rm -p 8000:8000 bank-assistant                   # demo mode
docker run --rm -p 8000:8000 --env-file .env -e HOST=0.0.0.0 bank-assistant
```

`HOST` is set again on the last line because a `.env` copied from the example sets it to `127.0.0.1`, which is not reachable from outside a container. The image runs as a non-root user and does not contain `.env`, logs or caches.

### On Render

[`render.yaml`](render.yaml) describes a free Render web service: in Render, choose New > Blueprint, pick this repository and type in the Gemini key. It redeploys only after the tests pass on GitHub. The free plan stops the app after 15 minutes without visitors, and the next visitor waits while it starts again.

The app logs once how many `X-Forwarded-For` entries a request carries (only the number, never the addresses). For a direct visit that number is the right value for `TRUSTED_PROXIES`.

Other commands:

```bash
uv run bank-assistant ask "Gold kartın yıllık ücreti ne kadar?"
uv run bank-assistant eval              # writes eval/report.md
uv run bank-assistant eval --retrieval-only
uv run bank-assistant eval --fresh      # ignore answers cached by an earlier run
uv run bank-assistant eval --model gemini-3.5-flash-lite   # score the backup, in its own report
uv run bank-assistant record            # re-record the demo-mode answers
uv run pytest                           # 109 tests, no API key needed
uv run python scripts/make_docs.py      # rebuild the synthetic documents
uv run bank-assistant embed             # then refresh data/embeddings.npz
```

Settings can be overridden in `.env`: `GEMINI_MODEL` (default `gemini-3.1-flash-lite`), `GEMINI_BACKUP_MODEL` (default `gemini-3.5-flash-lite`, empty for none), `GEMINI_JUDGE_MODEL` (default `gemini-3.5-flash-lite`), `GEMINI_EMBED_MODEL` (default `gemini-embedding-001`), `HOST`, `PORT` and the limits below. [`.env.example`](.env.example) lists them all.

## When Gemini is busy

On the free tier `gemini-3.1-flash-lite` sometimes returns 503 "high demand". Retrying the same model patiently got every answer in the end, but some took over a minute. The app now does this instead:

1. **Retry once, quickly.** A failure that comes back fast is retried after about a second. A call that takes more than 12 seconds is dropped.
2. **Switch to `gemini-3.5-flash-lite`.** The question starts again from the beginning, because the two models can't share a half-finished conversation. The main model is then skipped for a minute, or for an hour if its daily quota is used up, so the next visitor doesn't wait for it again.
3. **Work without a model.** If both fail, the example questions show their recorded answers and other questions show the best-matching passages. If only the embedding service fails, search switches to BM25.

Both models use the same API key and the same provider, so a full Google outage goes straight to step 3. The evaluation never switches: it scores one model at a time and waits as long as it takes.

## Limits for a public demo

| Risk | What the app does |
|---|---|
| One visitor uses up the quota | 10 questions a minute and 100 a day per client, 400 a day for everyone together. All three can be changed. |
| Faking an address to get around that | `X-Forwarded-For` is ignored unless `TRUSTED_PROXIES` says how many proxies are in front, and then only the entry those proxies added is used. |
| Very large requests | Questions up to 1,000 characters, 4 earlier turns, 64 KB per request, 2,048 output tokens per model call, 6 tool rounds per question. |
| Personal data in logs | Addresses are never logged. Everything else is masked first. `LOG_TEXT=false`, the default in the Docker image, leaves out questions and answers completely, because masking cannot catch names. |
| Error messages that reveal internals | Visitors get a plain message. The details go to the server log, also masked. |

The counters live in memory, so they reset on restart and only work with one server process.

## The documents

| File | Language | Content |
|---|---|---|
| `kredi-karti-sozlesmesi.pdf` | TR | Credit card agreement: limits, fees, interest, minimum payment, lost cards |
| `kvkk-aydinlatma-metni.pdf` | TR | KVKK privacy notice: data categories, transfers, retention, rights, how to apply |
| `complaints-and-disputes-en.pdf` | EN | Complaint handling and card chargeback procedure |
| `deposit-accounts-en.pdf` | EN | Time deposits, withholding tax, deposit insurance, dormant accounts |
| `ihtiyac-kredisi-urun-rehberi.docx` | TR | Personal loan guide with an example payment table |
| `housing-loan-guide-en.docx` | EN | Housing loan guide: loan-to-value limits, insurance, early repayment |
| `dijital-bankacilik-sss.docx` | TR | Digital banking FAQ: transfers, limits, security |
| `ucret-tarifesi-2026.xlsx` | TR | Fee schedule: six sheets including taxes and loan interest rates |
| `subeler.xlsx` | TR | Branch list: 14 branches in 7 cities |

## Evaluation

`eval/questions.yaml` has 52 questions: 46 answerable (factual, cross-lingual, tool, and questions that contain personal data) and 6 that should be refused. For each answerable question it lists the text that must appear in a retrieved chunk and the facts the answer must contain. A test checks that every expected piece of evidence really exists in the named document. Full output: [`eval/report.md`](eval/report.md).

### Retrieval

A hit counts only when the chunk containing the evidence is retrieved. Finding the right document is not enough.

| Method | Hit@1 | Hit@3 | Hit@5 | MRR@5 |
|---|---|---|---|---|
| BM25 (keyword) | 0.63 | 0.74 | 0.76 | 0.68 |
| Embeddings (`gemini-embedding-001`, 768 dims) | **0.87** | **0.98** | **1.00** | **0.92** |
| Hybrid, reciprocal rank fusion | 0.63 | 0.78 | 0.83 | 0.71 |

I expected the hybrid to win, but it didn't. A quarter of the questions are asked in the other language from their source, where BM25 has nothing to match on. Fusing its ranking in pushes good dense results down. Giving the dense ranking up to five times the weight still left the hybrid behind (hit@5 0.89, MRR 0.78). So the app uses embeddings when a key is set and BM25 offline. All three modes stay in the code and in the report.

### Answers

Both models answered all 52 questions on December 22, 2026. Each one was judged by the other, so no model graded its own answers. Reports: [main](eval/report.md), [backup](eval/report-gemini-3.5-flash-lite.md).

| Metric | Main: `gemini-3.1-flash-lite` | Backup: `gemini-3.5-flash-lite` |
|---|---|---|
| Answer contains the expected facts | 46/46 | 46/46 |
| A citation points to an expected document | 46/46 | 46/46 |
| Faithful to the cited passages (LLM judge) | 46/46 | 46/46 |
| Refused the 6 unanswerable questions | 6/6 | 6/6 |
| Refused an answerable question | 0/46 | 0/46 |
| Called the expected tool | 10/10 | 10/10 |
| Raw PII sent to the model | 0/4 | 0/4 |
| Time per question, median / 95th percentile | 6.3 s / 79.4 s | 2.7 s / 12.0 s |
| Tokens per question, mean | 2,694 in, 69 out | 2,843 in, 66 out |
| Estimated cost per question, mean | $0.00078 | $0.00102 |

**The times come from a bad day.** The main model kept returning 503 "high demand", and the evaluation waits and retries instead of switching. On December 16 the same questions took 4.1 s (median) and 11.9 s (95th percentile). Three questions on the main model timed out completely and were asked again. In a separate check on the bad day, with switching on, 14 questions took 2.4 s (median) and 24.6 s at worst.

How the score got there: the first full run scored 43/46. One miss was the grader, which didn't accept "faiz ödemesi yapılmaz" as a correct paraphrase, so I widened the accepted phrasings. The other two were real. The model called only `fee_lookup`, which holds neither card interest nor deposit rates, and then refused without searching. That led to the search-before-refusal guard, and the second full run scored 46/46. A third problem showed up only outside the evaluation: when asked the same question repeatedly, the backup model sometimes gave the right answer without its citation, and the app refused it. The agent now asks once for the missing citation. That is also a reminder that one run per question can miss occasional failures. The same person wrote the questions, the documents and the fixes, so read these numbers as a regression baseline for this corpus rather than a general benchmark.

**Turkish tokenization.** Turkish adds suffixes to a root ("kart", "kartı", "kartınızın"), so BM25 cuts words to fixed-length prefixes. A five-letter prefix alone splits four-letter roots ("karti" vs "kartl"), so the tokenizer emits both a four- and a five-letter prefix. On this evaluation set, BM25 MRR@5 was 0.58 with no stemming, 0.64 with five-letter prefixes and 0.68 with both.

### Cost

The app counts the tokens of every model call a question needs and multiplies them by Google's paid prices. An average question costs an estimated **$0.00078**, so about $0.78 per 1,000 questions. All 52 evaluation questions together come to $0.04, without the judge.

This is an estimate. The app itself runs on the free tier. The prices are in one table in [`usage.py`](src/bank_assistant/usage.py) and were checked on December 22, 2026. Gemini doesn't report tokens for embeddings, so that small part is estimated from the text length.

## Trade-offs

- **Embeddings only, not hybrid.** Hybrid search is the usual advice, but it scored lower here. On documents full of codes and product names the result could be different, so the evaluation should be run again before reusing this choice.
- **Strict refusals.** An answer with no valid citation is thrown away, even if it was right. For a bank I prefer a missing answer to one that nobody can check.
- **A small, cheap model.** `gemini-3.1-flash-lite` is enough because the tools do the searching and the arithmetic. The cost is more dependence on guards such as the forced search before a refusal and the reminder to cite.
- **A backup from the same provider.** It needs no second account and shares the same tools and prompt, but it does not help if all of Gemini is down. Recorded answers and plain search cover that case.
- **Checksums for personal data.** They keep loan amounts from being masked by mistake, but a mistyped ID number fails its checksum and gets through. Names and addresses are not detected at all.
- **Steps are streamed, answer text is not.** Citations can only be checked once the answer is complete, so the UI shows progress instead of text it might have to take back.
- **Everything in memory.** 128 passages do not need a vector database, and one process keeps rate limiting simple. A larger corpus or several servers would need both to change.
- **Gemini's free tier.** It costs nothing, but Google may use free-tier content to improve its products. That is fine for invented documents. A real bank would need the paid tier or a self-hosted model.

## Design notes

- **Reply language is set explicitly.** Tool results are often in the other language, and in testing they pulled the model into answering an English question in Turkish. Each question now carries a reply-language hint.
- **Grounding is enforced in code, not only in the prompt.** The model sees passages as `[S1]`, `[S2]` and so on. Any id it didn't receive is dropped, and if no valid citation is left the model is asked for one once. After that the answer is replaced by a refusal.
- **Numbers come from documents.** The loan calculator reads the rate for the requested term and the tax rows from the Excel fee schedule, and it cites those rows. If the bank changes a rate in the spreadsheet, the answers change with it.
- **PII is masked at the boundary.** The model only ever sees `[TCKN]`, `[IBAN]` and similar placeholders. Answers are masked again for customer identifiers. The query log runs every record through the same masker, and the evaluation records everything sent to the model to confirm that no raw value got through.
- **Built for the free tier.** The embeddings of the documents ship in `data/embeddings.npz`, so a new install or container starts without using any quota for them. New or changed passages are embedded at startup and cached after every batch, so a rate limit does not lose finished work. The evaluation refuses to run if embeddings are unavailable, so it can never score the keyword fallback by mistake. In the evaluation, Gemini calls retry with backoff on per-minute limits and 503s, but stop at once on a daily limit. The evaluation caches each finished question, so a run cut off by the daily limit continues where it stopped.
