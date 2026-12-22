# Evaluation report

Generated 2026-12-22 17:30 by `uv run bank-assistant eval`.

* Corpus: 9 documents, 128 chunks
* Questions: 52 (46 answerable, 6 that should be refused)
* Answer model: `gemini-3.1-flash-lite`; judge model: `gemini-3.5-flash-lite`; embeddings: `gemini-embedding-001`

## Retrieval

A hit means a chunk containing the expected evidence was retrieved (not only the right document). The app uses embeddings when a key is set and BM25 otherwise.

| Method | Hit@1 | Hit@3 | Hit@5 | MRR@5 | Right document in top 5 |
|---|---|---|---|---|---|
| BM25 (keyword) | 0.63 | 0.74 | 0.76 | 0.68 | 0.76 |
| Embeddings only | 0.87 | 0.98 | 1.00 | 0.92 | 1.00 |
| Hybrid (RRF) | 0.63 | 0.78 | 0.83 | 0.71 | 0.83 |

BM25 (keyword) misses at k=5: card-03, card-06, kvkk-03, kvkk-05, disp-02, dep-02, dep-04, loan-03, home-04, faq-04, calc-02

Hybrid (RRF) misses at k=5: card-06, kvkk-03, kvkk-05, disp-02, dep-02, dep-04, loan-03, home-04

## Answers

| Metric | Result |
|---|---|
| Answer correctness (expected facts present) | 100% (46/46) |
| Citation points to an expected document | 100% (46/46) |
| Faithfulness (LLM judge) | 100% (46/46) |
| Refused when the documents have no answer | 100% (6/6) |
| Refused although the documents had the answer | 0% (0/46) |
| Expected tool called | 100% (10/10) |
| Raw PII sent to the model | 0% (0/4) |
| Latency p50 / p95 | 6265 ms / 79389 ms |
| Tokens per question, mean | 2,694 in / 69 out, over 2.06 model calls |
| Estimated cost per question, mean / max | $0.00078 / $0.00144 |
| Estimated cost of all 52 questions | $0.0405 |

Cost is an estimate at Google's paid rates, checked 2026-12-22. The run itself used the free tier. The judge model is not included.

Note: Gemini's free tier was overloaded during this run, and the evaluation waits and retries the same model. Three questions timed out and were asked again. On December 16 the median was 4.1 s and the 95th percentile 11.9 s. The app itself switches to a backup model instead of waiting.

### By category

| Category | Correct (refused, for unanswerable) |
|---|---|
| cross_lingual | 100% (11/11) |
| factual | 100% (21/21) |
| pii | 100% (4/4) |
| tool | 100% (10/10) |
| unanswerable | 100% (6/6) |

### Failures

None.
