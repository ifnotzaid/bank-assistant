from bank_assistant.evaluation import _is_evidence, contains_fact, load_questions, summarise, Row
from bank_assistant.text import looks_turkish

QUESTIONS = load_questions()


def test_eval_set_is_well_formed(chunks):
    ids = [q["id"] for q in QUESTIONS]
    assert len(ids) == len(set(ids))
    doc_ids = {c.doc_id for c in chunks}
    for q in QUESTIONS:
        assert q["category"] in {"factual", "cross_lingual", "tool", "pii", "unanswerable"}, q["id"]
        if q["category"] == "unanswerable":
            continue
        assert set(q["docs"]) <= doc_ids, q["id"]
        # every expected piece of evidence really exists in one of the named documents
        assert any(_is_evidence(c, q) for c in chunks), f"{q['id']}: evidence not found in documents"


def test_contains_fact_is_format_tolerant():
    assert contains_fact("Yıllık ücret 1.450,00 TL'dir.", "1450")
    assert contains_fact("The minimum is 10,000 TL.", "10000")
    assert contains_fact("Oran 20% ve %40'tır", "%20")
    assert contains_fact("İki yıl saklanır", "2 yil|iki yil")
    assert not contains_fact("Ücret 1.500 TL", "1450")


def test_language_guess():
    assert looks_turkish("Gold kartın yıllık ücreti ne kadar?")
    assert looks_turkish("Kadikoy subesi nerede")
    assert not looks_turkish("Which İzmir branches are open on Saturday?")
    assert not looks_turkish("What is the fee?")


def test_summary_counts_refusals_and_leaks():
    rows = [
        Row("a", "factual", "q", correct=True, cited_ok=True, faithful=True, latency_ms=100),
        Row("b", "factual", "q", refused=True, correct=False, latency_ms=200),
        Row("c", "unanswerable", "q", refused=True, latency_ms=300),
        Row("d", "pii", "q", correct=True, cited_ok=True, pii_leak=False, latency_ms=400),
    ]
    s = summarise(rows)
    assert s["answer_correctness"][1:] == (2, 3)
    assert s["refusal_on_unanswerable"][0] == 1.0
    assert s["false_refusal"][1:] == (1, 3)
    assert s["pii_leaks"][1:] == (0, 1)
    assert s["latency_p50_ms"] == 250
