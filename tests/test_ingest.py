from collections import Counter

from bank_assistant.ingest import MAX_CHARS, split_long


def test_all_three_formats_are_loaded(chunks):
    types = Counter(c.doc_type for c in chunks)
    assert types["pdf"] > 0 and types["docx"] > 0 and types["xlsx"] > 0
    assert len({c.doc_id for c in chunks}) == 9


def test_pdf_chunks_know_page_and_section(chunks):
    c = next(c for c in chunks if "gecikme faiz oranı %4,55" in c.text)
    assert c.doc_id == "kredi-karti-sozlesmesi.pdf"
    assert c.page == 1
    assert c.section == "4. Faiz Oranları"
    assert c.location == "p. 1 · 4. Faiz Oranları"


def test_pdf_running_footer_is_removed(chunks):
    pdf = [c for c in chunks if c.doc_type == "pdf"]
    assert not any("Sayfa 2" in c.text or "Page 2" in c.text for c in pdf)


def test_section_that_crosses_a_page_is_split_at_the_page(chunks):
    parts = [c for c in chunks if c.section == "9. Cayma Hakkı ve Sözleşmenin Sona Ermesi"]
    assert sorted({c.page for c in parts}) == [2, 3]


def test_docx_keeps_heading_path_and_tables(chunks):
    c = next(c for c in chunks if c.doc_id == "ihtiyac-kredisi-urun-rehberi.docx" and "Aylık Taksit" in c.text)
    assert c.section == "4. Faiz, Vergi ve Masraflar > 4.1 Örnek Ödeme Tablosu"
    assert "Kredi Tutarı: 100.000,00 TL; Vade: 12 ay" in c.text


def test_xlsx_rows_become_chunks_with_fields(chunks):
    c = next(c for c in chunks if c.fields.get("Kod") == "K-02")
    assert c.sheet == "Kart Ücretleri"
    assert c.row == 4  # row 1 is the synthetic-data note, row 2 the header
    assert c.fields["Ücret"] == "1.450,00 TL"
    assert c.label == "Erguvan Bank Ücret Tarifesi 2026 — Kart Ücretleri, row 4"


def test_chunks_have_unique_ids_and_bounded_size(chunks):
    assert len({c.id for c in chunks}) == len(chunks)
    assert max(len(c.text) for c in chunks) <= MAX_CHARS * 1.2


def test_split_long_breaks_on_sentences():
    text = " ".join(f"Cümle numarası {i} burada bitiyor." for i in range(100))
    pieces = split_long(text, 200)
    assert all(len(p) <= 220 for p in pieces)
    assert all(p.endswith(".") for p in pieces)
