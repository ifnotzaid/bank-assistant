import pytest

from bank_assistant.tools import SourceRegistry, annuity


def test_annuity_matches_textbook_formula():
    # 100,000 at 1% a month over 12 months -> 8,884.88
    assert annuity(100_000, 0.01, 12) == pytest.approx(8884.88, abs=0.01)
    assert annuity(1200, 0, 12) == 100


def test_personal_loan_uses_rate_and_taxes_from_fee_schedule(toolbox):
    src = SourceRegistry()
    r = toolbox.loan_calculator(src, product="ihtiyac", amount=100_000, months=12)
    assert r["monthly_interest_rate_percent"] == 3.49
    assert r["bsmv_rate"] == 0.15 and r["kkdf_rate"] == 0.15
    # 3.49% * 1.30 effective monthly rate
    assert r["monthly_payment"] == pytest.approx(annuity(100_000, 0.0349 * 1.3, 12), abs=0.01)
    assert r["allocation_fee"] == 500.0
    # the cited rows are the rate row, the two tax rows and the fee row
    labels = [s["source"] for s in r["sources"]]
    assert any("Faiz Oranları" in l for l in labels) and any("Vergiler" in l for l in labels)


def test_schedule_pays_off_the_loan(toolbox):
    r = toolbox.loan_calculator(SourceRegistry(), product="ihtiyac", amount=50_000, months=6)
    last = r["schedule_excerpt"][-1]
    assert last["month"] == 6 and last["remaining"] == pytest.approx(0, abs=0.05)
    paid_principal = r["total_payment"] - r["total_interest"] - r["total_bsmv"] - r["total_kkdf"]
    assert paid_principal == pytest.approx(50_000, abs=0.1)


def test_housing_loan_is_tax_free(toolbox):
    r = toolbox.loan_calculator(SourceRegistry(), product="konut", amount=2_000_000, months=120)
    assert r["bsmv_rate"] == 0 and r["kkdf_rate"] == 0
    assert r["monthly_payment"] == pytest.approx(59757.08, abs=0.01)


def test_term_outside_table_is_an_error(toolbox):
    r = toolbox.loan_calculator(SourceRegistry(), product="ihtiyac", amount=10_000, months=60)
    assert "error" in r and "3-36" in r["error"]


def test_fee_lookup_returns_structured_rows(toolbox):
    r = toolbox.fee_lookup(SourceRegistry(), query="Gold kart yıllık ücret")
    gold = [x for x in r["results"] if x.get("Kod") == "K-02"]
    assert gold and gold[0]["Ücret"] == "1.450,00 TL"
    assert all(x["id"].startswith("S") for x in r["results"])
    assert all("Şube" not in x["source"] for x in r["results"])


def test_branch_lookup_filters(toolbox):
    r = toolbox.branch_lookup(SourceRegistry(), city="izmir", service="saturday")
    assert [x["Şube Adı"] for x in r["results"]] == ["Bornova"]
    r = toolbox.branch_lookup(SourceRegistry(), city="Ankara", service="safe_deposit")
    assert [x["Şube Adı"] for x in r["results"]] == ["Kızılay"]
    r = toolbox.branch_lookup(SourceRegistry(), district="kadikoy")
    assert r["results"][0]["Telefon"] == "0216 000 10 01"


def test_source_ids_are_stable_within_a_turn(toolbox, index):
    src = SourceRegistry()
    a = toolbox.search_documents(src, query="FAST limit")
    b = toolbox.search_documents(src, query="FAST limit")
    assert [x["id"] for x in a["results"]] == [x["id"] for x in b["results"]]


def test_unknown_tool_and_bad_args(toolbox):
    assert "error" in toolbox.call("transfer_money", {}, SourceRegistry())
    assert "error" in toolbox.call("loan_calculator", {"amount": 1}, SourceRegistry())


def test_loan_calculator_rejects_absurd_input_quickly(toolbox):
    call = lambda **a: toolbox.call("loan_calculator", {"product": "ihtiyac", **a}, SourceRegistry())  # noqa: E731
    assert "error" in call(amount=1000, months=10**12, monthly_rate_percent=1)
    assert "error" in call(amount=10**30, months=12)
    assert "error" in call(amount=1000, months=12, monthly_rate_percent=-5)
    assert "error" in call(amount="lots", months=12)
