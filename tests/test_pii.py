import logging

from bank_assistant.pii import PIIRedactingFilter, iban_valid, luhn_valid, mask, tckn_valid


def test_tckn_checksum():
    assert tckn_valid("10000000146")
    assert not tckn_valid("10000000147")  # wrong last digit
    assert not tckn_valid("01234567890")  # cannot start with 0
    assert not tckn_valid("1234567890")  # too short


def test_luhn():
    assert luhn_valid("4111 1111 1111 1111")
    assert luhn_valid("5500-0000-0000-0004")
    assert not luhn_valid("4111 1111 1111 1112")


def test_iban_mod97():
    assert iban_valid("TR33 0006 1005 1978 6457 8413 26")
    assert iban_valid("DE89370400440532013000")
    assert not iban_valid("TR33 0006 1005 1978 6457 8413 27")


def test_masks_each_kind():
    r = mask(
        "TC 10000000146, IBAN TR33 0006 1005 1978 6457 8413 26, kart 4111 1111 1111 1111, "
        "tel 0532 123 45 67, e-posta ali.veli@example.com"
    )
    assert r.text == (
        "TC [TCKN], IBAN [IBAN], kart [KART ****1111], tel [TELEFON], e-posta [E-POSTA]"
    )
    assert r.counts == {"tckn": 1, "iban": 1, "card": 1, "phone": 1, "email": 1}


def test_lowercase_iban_and_compact_phone():
    r = mask("iban tr330006100519786457841326 ve +905321234567")
    assert "[IBAN]" in r.text and "[TELEFON]" in r.text


def test_iban_followed_by_word_is_still_masked():
    assert mask("DE89 3704 0044 0532 0130 00 TEST").text == "[IBAN] TEST"


def test_leaves_amounts_and_invalid_numbers_alone():
    text = "100.000 TL kredi, 36 ay, %3,49 faiz, referans 12345678901, kart 4111 1111 1111 1112"
    r = mask(text)
    assert r.text == text
    assert not r.found


def test_selected_kinds_only():
    r = mask("Kadıköy şubesi 0216 000 10 01, TC 10000000146", kinds=("tckn",))
    assert "0216 000 10 01" in r.text and "[TCKN]" in r.text


def test_logging_filter_masks_records(caplog):
    logger = logging.getLogger("pii-test")
    logger.addFilter(PIIRedactingFilter())
    with caplog.at_level(logging.INFO, logger="pii-test"):
        logger.info("user %s asked", "10000000146")
    assert "10000000146" not in caplog.text
    assert "[TCKN]" in caplog.text


def test_logged_tracebacks_are_masked():
    import io
    import logging

    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.addFilter(PIIRedactingFilter())
    logger = logging.Logger("t")
    logger.addHandler(handler)
    try:
        raise ValueError("bad id 10000000146")
    except ValueError:
        logger.exception("failed")
    assert "ValueError" in out.getvalue() and "10000000146" not in out.getvalue()
