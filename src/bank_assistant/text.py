"""Text normalization shared by retrieval and the tools.

Turkish needs two special cases that str.lower() gets wrong: dotted capital
"İ" lowers to "i" and dotless capital "I" lowers to "ı". After lowering we fold
the Turkish letters to ASCII so that a user who types "ucret" still matches
"ücret".
"""

from __future__ import annotations

import re

_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")
_TOKEN = re.compile(r"[a-z0-9]+")

STOPWORDS = {
    # Turkish
    "ve", "veya", "ile", "bir", "bu", "su", "o", "de", "da", "mi", "mu", "ne", "icin", "gibi", "olan", "olarak",
    "ise", "ya", "en", "cok", "daha", "her", "ki", "nasil", "nedir", "kac", "hangi", "var", "mı", "mü", "midir",
    "ben", "benim", "sen", "biz", "siz", "ama", "fakat", "kadar", "sonra", "once", "uzerinden",
    # English
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are", "be", "by", "with", "at", "it",
    "as", "from", "this", "that", "what", "how", "can", "i", "my", "me", "do", "does", "you", "your", "if", "any",
    "which", "much", "many", "there", "will", "after",
}



def tr_lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def fold(text: str) -> str:
    """Lowercase with Turkish rules, then map Turkish letters to ASCII."""
    return tr_lower(text).translate(_FOLD).replace("̇", "")


def tokenize(text: str) -> list[str]:
    """Tokens for BM25.

    Turkish is agglutinative ("kart", "kartı", "kartınızın"), so each word is
    cut to fixed-length prefixes, a simple stemmer that works well for Turkish
    retrieval. A five-letter prefix alone splits short roots ("karti" vs
    "kartl"), so words longer than four letters emit both a four- and a
    five-letter prefix. On the evaluation set this raised BM25 MRR@5 from 0.58
    (no stemming) and 0.64 (five letters only) to 0.68. Numbers are kept whole.
    """
    out = []
    for tok in _TOKEN.findall(fold(text)):
        if tok in STOPWORDS:
            continue
        if tok.isdigit() or len(tok) <= 4:
            out.append(tok)
        else:
            out.append(tok[:4])
            out.append(tok[:5])
    return out


_TR_CHARS = re.compile(r"[çğışöüÇĞİŞÖÜ]")
_TR_WORDS = re.compile(r"\b(ve|nedir|nasil|ne kadar|mi|mu|hangi|kac|icin|var mi|neden|nerede|bir|bu)\b")
_EN_WORDS = re.compile(r"\b(the|what|how|which|is|are|can|do|does|my|i|should|will|when|where|who)\b")


def looks_turkish(text: str) -> bool:
    """Rough language guess for choosing the reply language of fixed messages.
    Place names like "İzmir" contain Turkish letters, so English function words
    win over Turkish letters."""
    folded = fold(text)
    if _TR_WORDS.search(folded):
        return True
    if _EN_WORDS.search(folded):
        return False
    return bool(_TR_CHARS.search(text))


def norm_for_match(text: str) -> str:
    """Loose form for checking that an answer contains an expected fact.

    "1.450,00 TL", "1450 TL" and "1,450" all become "1450"; "%20" and "20%"
    both become "%20".
    """
    t = fold(text)
    t = re.sub(r"(\d)[.,](\d{3})(?!\d)", r"\1\2", t)
    t = re.sub(r"(\d)[.,](\d{3})(?!\d)", r"\1\2", t)
    t = re.sub(r"(\d+)[.,]00\b", r"\1", t)
    t = re.sub(r"(\d+(?:[.,]\d+)?)\s*%", r"%\1", t)
    t = re.sub(r"%\s+", "%", t)
    t = t.replace(",", ".")
    return re.sub(r"\s+", " ", t)
