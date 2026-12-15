# Evaluation report

Generated 2026-12-15 19:11 by `uv run bank-assistant eval`.

* Corpus: 9 documents, 128 chunks
* Questions: 52 (46 answerable, 6 that should be refused)

## Retrieval

A hit means a chunk containing the expected evidence was retrieved (not only the right document).

| Method | Hit@1 | Hit@3 | Hit@5 | MRR@5 | Right document in top 5 |
|---|---|---|---|---|---|
| BM25 (keyword) | 0.63 | 0.74 | 0.76 | 0.68 | 0.76 |

BM25 (keyword) misses at k=5: card-03, card-06, kvkk-03, kvkk-05, disp-02, dep-02, dep-04, loan-03, home-04, faq-04, calc-02

## Answers

Not run (no GEMINI_API_KEY, or `--retrieval-only`).
