"""Detect and mask personal data before it reaches the model or the logs.

Each detector checks the number's own checksum, so ordinary amounts and
reference numbers are left alone:

* T.C. kimlik no: 11 digits with the two official check digits
* IBAN: ISO 13616 mod-97 check (TR and other countries)
* Card number: 13-19 digits that pass the Luhn check
* Phone: Turkish mobile and landline formats
* E-mail address
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass, field

ALL_KINDS = ("iban", "card", "tckn", "email", "phone")

_IBAN = re.compile(r"\b(?:[Tt][Rr]\d{2}(?:[ ]?\d){22}(?!\d)|[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,3})?\b)")
_CARD = re.compile(r"(?<![\d])(?:\d[ -]?){12,18}\d(?![\d])")
_TCKN = re.compile(r"(?<![\d])[1-9]\d{10}(?![\d])")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_PHONE = re.compile(
    r"(?<![\w+])(?:\+90|0090|0)?[ ]?\(?[2-5]\d{2}\)?[ .-]?\d{3}[ .-]?\d{2}[ .-]?\d{2}(?![\d])"
)


def tckn_valid(num: str) -> bool:
    if len(num) != 11 or not num.isdigit() or num[0] == "0":
        return False
    d = [int(c) for c in num]
    d10 = ((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10
    d11 = sum(d[:10]) % 10
    return d[9] == d10 and d[10] == d11


def luhn_valid(num: str) -> bool:
    digits = [int(c) for c in num if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, n in enumerate(reversed(digits)):
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


IBAN_LENGTHS = {"TR": 26, "DE": 22, "GB": 22, "FR": 27, "NL": 18, "IT": 27, "ES": 24, "AT": 20, "CH": 21, "BE": 16}


def iban_valid(raw: str) -> bool:
    iban = raw.replace(" ", "").upper()
    if len(iban) < 15 or len(iban) > 34:
        return False
    expected = IBAN_LENGTHS.get(iban[:2])
    if expected and len(iban) != expected:
        return False
    rearranged = iban[4:] + iban[:4]
    numeric = "".join(str(int(c, 36)) for c in rearranged)
    return int(numeric) % 97 == 1


@dataclass
class MaskResult:
    text: str
    counts: Counter = field(default_factory=Counter)

    @property
    def found(self) -> bool:
        return bool(self.counts)


def _mask_iban(m: re.Match) -> str | None:
    # The pattern may run on into a following code word; try shorter prefixes.
    raw = m.group()
    for end in range(len(raw), 14, -1):
        if raw[end - 1] != " " and iban_valid(raw[:end]):
            return "[IBAN]" + raw[end:]
    return None


def _mask_card(m: re.Match) -> str | None:
    if not luhn_valid(m.group()):
        return None
    last4 = re.sub(r"\D", "", m.group())[-4:]
    return f"[KART ****{last4}]"


def mask(text: str, kinds: tuple[str, ...] = ALL_KINDS) -> MaskResult:
    counts: Counter = Counter()

    def sub(pattern: re.Pattern, kind: str, repl):
        nonlocal text

        def _r(m: re.Match) -> str:
            out = repl(m)
            if out is None:
                return m.group()
            counts[kind] += 1
            return out

        text = pattern.sub(_r, text)

    if "iban" in kinds:
        sub(_IBAN, "iban", _mask_iban)
    if "card" in kinds:
        sub(_CARD, "card", _mask_card)
    if "tckn" in kinds:
        sub(_TCKN, "tckn", lambda m: "[TCKN]" if tckn_valid(m.group()) else None)
    if "email" in kinds:
        sub(_EMAIL, "email", lambda m: "[E-POSTA]")
    if "phone" in kinds:
        sub(_PHONE, "phone", lambda m: "[TELEFON]")
    return MaskResult(text, counts)


def mask_text(text: str, kinds: tuple[str, ...] = ALL_KINDS) -> str:
    return mask(text, kinds).text


class PIIRedactingFilter(logging.Filter):
    """Logging filter that masks personal data in every record it sees."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = mask_text(record.getMessage())
        record.args = None
        if record.exc_info:
            # Formatters reuse exc_text, so masking it here covers tracebacks too.
            record.exc_text = mask_text(logging.Formatter().formatException(record.exc_info))
        return True
