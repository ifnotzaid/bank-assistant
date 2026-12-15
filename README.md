# Örnek Bank Document Assistant

A retrieval-augmented assistant that answers customer questions over a bank's PDF, Word and Excel documents. Every answer cites the page, section or spreadsheet row it came from. The assistant refuses when the documents don't cover a question, and it masks personal data before anything is sent to the model or written to a log.

It runs on Google Gemini (free tier) with function calling, and it also works offline without an API key.

![The assistant answering a loan question with a masked ID number, a branch question and a card dispute question, with the cited passage open](docs/screenshot.png)

> **All documents are synthetic.** "Örnek Bank" is a fictional bank made up for this project. Its rates, fees, branches and addresses are invented, and every file carries a notice saying so.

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
- **Evaluation.** 52 questions with expected evidence and facts. A script scores retrieval, correctness, citations, faithfulness (LLM judge), refusals, tool use and PII leakage.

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
    G --> W[Web UI / API]
    G --> Q[(Query log<br/>PII-masked JSONL)]
```

| Path | What it holds |
|---|---|
| `src/bank_assistant/ingest.py` | Loaders and chunking. PDF running headers and footers are removed, and sections are split at page breaks so page citations stay exact. |
| `src/bank_assistant/index.py` | BM25, dense search and reciprocal rank fusion (all three are evaluated) |
| `src/bank_assistant/tools.py` | The four tools and the source-id registry |
| `src/bank_assistant/agent.py` | System prompt, tool loop, citation renumbering, refusal logic |
| `src/bank_assistant/pii.py` | Detectors, masking and a logging filter |
| `src/bank_assistant/llm.py` | Gemini chat and embedding adapters with retry on 429, plus the offline fallback |
| `src/bank_assistant/evaluation.py` | Retrieval and end-to-end evaluation, report writer |
| `src/bank_assistant/web/` | Plain HTML/CSS/JS front end |
| `scripts/make_docs.py` | Generates the synthetic document set |
| `eval/questions.yaml` | The evaluation set |

## Run it

You need [uv](https://docs.astral.sh/uv/) and Python 3.10 or newer.

```bash
cp .env.example .env        # then paste your key from https://aistudio.google.com/apikey
uv run bank-assistant       # http://localhost:8000
```

The default model is `gemini-3.1-flash-lite`. On the free tier, `gemini-3.6-flash` allowed only 20 requests a day for this project, which is fewer than one evaluation run needs.

Without a key the app still starts in offline mode. It uses keyword search and shows the best passages with citations instead of a generated answer.

Other commands:

```bash
uv run bank-assistant ask "Gold kartın yıllık ücreti ne kadar?"
uv run bank-assistant eval              # writes eval/report.md
uv run bank-assistant eval --retrieval-only
uv run bank-assistant eval --fresh      # ignore answers cached by an earlier run
uv run pytest                           # 55 tests, no API key needed
uv run python scripts/make_docs.py      # rebuild the synthetic documents
```

Settings can be overridden in `.env`: `GEMINI_MODEL` (default `gemini-3.1-flash-lite`), `GEMINI_JUDGE_MODEL` (default `gemini-3.5-flash-lite`), `GEMINI_EMBED_MODEL` (default `gemini-embedding-001`) and `PORT`.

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
| Embeddings (`gemini-embedding-001`, 768 dims) | **0.87** | **0.98** | **0.98** | **0.92** |
| Hybrid, reciprocal rank fusion | 0.63 | 0.78 | 0.83 | 0.71 |

I expected the hybrid to win, but it didn't. A quarter of the questions are asked in the other language from their source, where BM25 has nothing to match on. Fusing its ranking in pushes good dense results down. Giving the dense ranking up to five times the weight still left the hybrid behind (hit@5 0.89, MRR 0.78). So the app uses embeddings when a key is set and BM25 offline. All three modes stay in the code and in the report.

### Answers

Answer model `gemini-3.1-flash-lite`, judge model `gemini-3.5-flash-lite`:

| Metric | Result |
|---|---|
| Answer contains the expected facts | 46/46 |
| A citation points to an expected document | 46/46 |
| Faithful to the cited passages (LLM judge) | 46/46 |
| Refused the 6 unanswerable questions | 6/6 |
| Refused an answerable question | 0/46 |
| Called the expected tool | 10/10 |
| Raw PII sent to the model | 0/4 |
| Latency p50 / p95 | 3.8 s / 11.6 s |

How the score got there: the first full run scored 43/46. One miss was the grader, which didn't accept "faiz ödemesi yapılmaz" as a correct paraphrase, so I widened the accepted phrasings. The other two were real. The model called only `fee_lookup`, which holds neither card interest nor deposit rates, and then refused without searching. That led to the search-before-refusal guard, and the second full run scored 46/46. The same person wrote the questions, the documents and the fixes, so read these numbers as a regression baseline for this corpus rather than a general benchmark.

**Turkish tokenization.** Turkish adds suffixes to a root ("kart", "kartı", "kartınızın"), so BM25 cuts words to fixed-length prefixes. A five-letter prefix alone splits four-letter roots ("karti" vs "kartl"), so the tokenizer emits both a four- and a five-letter prefix. On this evaluation set, BM25 MRR@5 was 0.58 with no stemming, 0.64 with five-letter prefixes and 0.68 with both.

## Design notes

- **Reply language is set explicitly.** Tool results are often in the other language, and in testing they pulled the model into answering an English question in Turkish. Each question now carries a reply-language hint.
- **Grounding is enforced in code, not only in the prompt.** The model sees passages as `[S1]`, `[S2]` and so on. Any id it didn't receive is dropped, and if no valid citation is left the answer is replaced by a refusal.
- **Numbers come from documents.** The loan calculator reads the rate for the requested term and the tax rows from the Excel fee schedule, and it cites those rows. If the bank changes a rate in the spreadsheet, the answers change with it.
- **PII is masked at the boundary.** The model only ever sees `[TCKN]`, `[IBAN]` and similar placeholders. Answers are masked again for customer identifiers. The query log runs every record through the same masker, and the evaluation records everything sent to the model to confirm that no raw value got through.
- **Built for the free tier.** Corpus embeddings are cached on disk, so the corpus is only embedded once. Gemini calls retry with backoff on per-minute limits and 503s, but stop at once on a daily limit. The evaluation caches each finished question, so a run cut off by the daily limit continues where it stopped.
