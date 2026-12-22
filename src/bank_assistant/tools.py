"""Tools the agent can call. Each tool reads from the ingested documents, so
the numbers it returns can be cited like any other passage."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .index import Index
from .ingest import Chunk
from .llm import ToolSpec
from .text import fold


@dataclass
class SourceRegistry:
    """Gives every chunk shown to the model a short id (S1, S2, ...) for citing."""

    by_sid: dict[str, Chunk] = field(default_factory=dict)
    by_chunk: dict[str, str] = field(default_factory=dict)

    def add(self, chunk: Chunk) -> str:
        if chunk.id not in self.by_chunk:
            sid = f"S{len(self.by_sid) + 1}"
            self.by_sid[sid] = chunk
            self.by_chunk[chunk.id] = sid
        return self.by_chunk[chunk.id]


SEARCH = ToolSpec(
    "search_documents",
    "Search Erguvan Bank's documents (card agreement, KVKK notice, loan guides, deposit terms, complaints "
    "procedure, digital banking FAQ, fee schedule, branch list). Returns passages with source ids to cite. "
    "Documents are in Turkish and English; searching in either language works.",
    {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "What to look for, in Turkish or English."},
            "top_k": {"type": "integer", "description": "Number of passages, 1-8. Default 5."},
        },
        "required": ["query"],
    },
)

FEES = ToolSpec(
    "fee_lookup",
    "Look up rows in the official fee schedule (Ücret Tarifesi): account, card, transfer and loan fees, "
    "tax rates and loan interest rates. Use for any question about a fee, charge, commission or rate.",
    {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "Fee to find, e.g. 'Gold kart yıllık ücret' or 'EFT fee mobile'."}},
        "required": ["query"],
    },
)

LOAN = ToolSpec(
    "loan_calculator",
    "Calculate the equal monthly instalment of a loan with the bank's current rate for the term, including "
    "BSMV and KKDF taxes where they apply. Always use this instead of doing loan arithmetic yourself.",
    {
        "type": "object",
        "properties": {
            "product": {"type": "string", "enum": ["ihtiyac", "tasit", "konut"],
                        "description": "ihtiyac = personal loan, tasit = vehicle loan, konut = housing loan"},
            "amount": {"type": "number", "description": "Loan amount in TL."},
            "months": {"type": "integer", "description": "Term in months."},
            "monthly_rate_percent": {"type": "number",
                                     "description": "Optional. Only if the user gives their own monthly rate."},
        },
        "required": ["product", "amount", "months"],
    },
)

BRANCHES = ToolSpec(
    "branch_lookup",
    "Find Erguvan Bank branches by city or district and optionally by service. Returns address, phone and "
    "opening hours.",
    {
        "type": "object",
        "properties": {
            "city": {"type": "string", "description": "City, e.g. İstanbul, Ankara, İzmir."},
            "district": {"type": "string", "description": "District or branch name, e.g. Kadıköy."},
            "service": {"type": "string", "enum": ["safe_deposit", "fx_desk", "accessible", "saturday"],
                        "description": "Only branches with a safe deposit box, foreign exchange desk, "
                                       "step-free access, or Saturday opening."},
        },
    },
)

# Upper bounds keep a silly request ("a billion months") from tying up the server.
MAX_LOAN_AMOUNT = 1_000_000_000
MAX_LOAN_MONTHS = 600

PRODUCT_NAMES = {"ihtiyac": "ihtiyac kredisi", "tasit": "tasit kredisi", "konut": "konut kredisi"}
SERVICE_COLUMNS = {"safe_deposit": "Kiralık Kasa", "fx_desk": "Döviz Gişesi", "accessible": "Engelli Erişimi"}


def _percent(value: str) -> float | None:
    m = re.search(r"%\s*([\d.,]+)", value) or re.search(r"([\d.,]+)\s*%", value)
    if not m:
        return None
    return float(m.group(1).replace(",", ".")) / 100


def annuity(principal: float, monthly_rate: float, months: int) -> float:
    if monthly_rate == 0:
        return principal / months
    return principal * monthly_rate / (1 - (1 + monthly_rate) ** -months)


class Toolbox:
    def __init__(self, index: Index):
        self.index = index
        xlsx = [c for c in index.chunks if c.doc_type == "xlsx"]
        self.rate_rows = [c for c in xlsx if c.sheet == "Faiz Oranları"]
        self.tax_rows = [c for c in xlsx if c.sheet == "Vergiler"]
        self.loan_fee_rows = [c for c in xlsx if c.sheet == "Kredi Ücretleri"]
        self.branch_rows = [c for c in xlsx if c.sheet == "Şubeler"]
        self.fee_doc_ids = {c.doc_id for c in xlsx if c.sheet != "Şubeler"}
        self.specs = [SEARCH, FEES, LOAN, BRANCHES]

    def call(self, name: str, args: dict, sources: SourceRegistry) -> dict:
        fn = {
            "search_documents": self.search_documents,
            "fee_lookup": self.fee_lookup,
            "loan_calculator": self.loan_calculator,
            "branch_lookup": self.branch_lookup,
        }.get(name)
        if fn is None:
            return {"error": f"Unknown tool {name}"}
        try:
            return fn(sources=sources, **args)
        except (TypeError, ValueError) as e:
            return {"error": f"Bad arguments for {name}: {e}"}

    # -- tools ---------------------------------------------------------------

    def search_documents(self, sources: SourceRegistry, query: str, top_k: int = 5) -> dict:
        top_k = max(1, min(int(top_k or 5), 8))
        hits = self.index.search(query, k=top_k)
        return {"results": [
            {"id": sources.add(h.chunk), "source": h.chunk.label, "text": h.chunk.text} for h in hits
        ]}

    def fee_lookup(self, sources: SourceRegistry, query: str) -> dict:
        hits = self.index.search(query, k=6, doc_ids=self.fee_doc_ids)
        return {"results": [
            {"id": sources.add(h.chunk), "source": h.chunk.label, "sheet": h.chunk.sheet, **h.chunk.fields}
            for h in hits
        ]}

    def branch_lookup(self, sources: SourceRegistry, city: str | None = None, district: str | None = None,
                      service: str | None = None) -> dict:
        rows = self.branch_rows
        if city:
            rows = [c for c in rows if fold(city) in fold(c.fields.get("İl", ""))]
        if district:
            d = fold(district)
            rows = [c for c in rows if d in fold(c.fields.get("İlçe", "")) or d in fold(c.fields.get("Şube Adı", ""))]
        if service == "saturday":
            rows = [c for c in rows if "cumartesi" in fold(c.fields.get("Çalışma Saatleri", ""))]
        elif service in SERVICE_COLUMNS:
            rows = [c for c in rows if fold(c.fields.get(SERVICE_COLUMNS[service], "")) == "var"]
        return {"count": len(rows), "results": [
            {"id": sources.add(c), "source": c.label, **c.fields} for c in rows[:10]
        ]}

    def loan_calculator(self, sources: SourceRegistry, product: str, amount: float, months: int,
                        monthly_rate_percent: float | None = None) -> dict:
        product = fold(product)
        if product not in PRODUCT_NAMES:
            return {"error": "product must be one of ihtiyac, tasit, konut"}
        amount, months = float(amount), int(months)
        if amount <= 0 or months <= 0:
            return {"error": "amount and months must be positive"}
        if amount > MAX_LOAN_AMOUNT or months > MAX_LOAN_MONTHS:
            return {"error": f"amount must be at most {MAX_LOAN_AMOUNT:,} TL and months at most {MAX_LOAN_MONTHS}"}
        if monthly_rate_percent is not None and not 0 <= float(monthly_rate_percent) <= 100:
            return {"error": "monthly_rate_percent must be between 0 and 100"}
        name = PRODUCT_NAMES[product]
        used: list[str] = []

        rows = [c for c in self.rate_rows if fold(c.fields.get("Ürün", "")) == name]
        terms = [(int(c.fields["Vade Alt (ay)"]), int(c.fields["Vade Üst (ay)"]), c) for c in rows]
        if monthly_rate_percent is None:
            match = next((c for lo, hi, c in terms if lo <= months <= hi), None)
            if match is None:
                lo = min(t[0] for t in terms)
                hi = max(t[1] for t in terms)
                return {"error": f"No rate for {months} months. Available terms for this product: {lo}-{hi} months.",
                        "sources": [{"id": sources.add(c), "source": c.label} for _, _, c in terms]}
            rate = float(match.fields["Aylık Faiz (%)"]) / 100
            used.append(sources.add(match))
        else:
            rate = float(monthly_rate_percent) / 100

        bsmv = kkdf = 0.0
        for c in self.tax_rows:
            if fold(c.fields.get("Ürün", "")) == name:
                pct = _percent(c.fields.get("Oran", "")) or 0.0
                if c.fields.get("Vergi") == "BSMV":
                    bsmv = pct
                elif c.fields.get("Vergi") == "KKDF":
                    kkdf = pct
                used.append(sources.add(c))

        effective = rate * (1 + bsmv + kkdf)
        payment = annuity(amount, effective, months)

        balance, schedule = amount, []
        totals = {"interest": 0.0, "bsmv": 0.0, "kkdf": 0.0}
        for m in range(1, months + 1):
            interest = balance * rate
            tax_b, tax_k = interest * bsmv, interest * kkdf
            principal = payment - interest - tax_b - tax_k
            balance -= principal
            totals["interest"] += interest
            totals["bsmv"] += tax_b
            totals["kkdf"] += tax_k
            if m <= 3 or m == months:
                schedule.append({"month": m, "payment": round(payment, 2), "principal": round(principal, 2),
                                 "interest": round(interest, 2), "bsmv": round(tax_b, 2), "kkdf": round(tax_k, 2),
                                 "remaining": round(max(balance, 0), 2)})

        fee = None
        for c in self.loan_fee_rows:
            if c.fields.get("Kod") == "L-01":
                pct = _percent(c.fields.get("Ücret", ""))
                if pct:
                    fee = round(amount * pct, 2)
                    used.append(sources.add(c))

        return {
            "product": name,
            "amount": round(amount, 2),
            "months": months,
            "monthly_interest_rate_percent": round(rate * 100, 4),
            "bsmv_rate": bsmv,
            "kkdf_rate": kkdf,
            "monthly_payment": round(payment, 2),
            "total_payment": round(payment * months, 2),
            "total_interest": round(totals["interest"], 2),
            "total_bsmv": round(totals["bsmv"], 2),
            "total_kkdf": round(totals["kkdf"], 2),
            "allocation_fee": fee,
            "schedule_excerpt": schedule,
            "rate_source": "user" if monthly_rate_percent is not None else "fee schedule",
            "sources": [{"id": sid, "source": sources.by_sid[sid].label} for sid in used],
        }
