import numpy as np

from bank_assistant.evaluation import load_questions, retrieval_scores
from bank_assistant.index import Index
from bank_assistant.text import fold, norm_for_match, tokenize


def test_turkish_folding_and_stemming():
    assert fold("İSTANBUL Işık ÜCRET") == "istanbul isik ucret"
    # "kartınızın" and "kartlar" share the four-letter prefix
    assert tokenize("kartınızın") == ["kart", "karti"]
    assert set(tokenize("kartınızın")) & set(tokenize("kartlar")) == {"kart"}
    assert tokenize("ve bir kart 100") == ["kart", "100"]


def test_norm_for_match_handles_number_formats():
    assert "1450" in norm_for_match("1.450,00 TL")
    assert "%20" in norm_for_match("20%")
    assert "%4.55" in norm_for_match("%4,55")
    assert "950000" in norm_for_match("950,000 TL")


def test_bm25_finds_the_right_section(index):
    top = index.search("asgari ödeme oranı", k=1)[0].chunk
    assert top.section.startswith("6. Hesap Kesim")
    top = index.search("loan to value second home", k=1)[0].chunk
    assert top.doc_id == "housing-loan-guide-en.docx"


def test_search_can_be_limited_to_documents(index):
    hits = index.search("Kadıköy kart ücreti", k=5, doc_ids={"subeler.xlsx"})
    assert hits and all(h.chunk.doc_id == "subeler.xlsx" for h in hits)


class ToyEmbedder:
    """Deterministic fake: maps a few words to fixed directions."""

    name = "toy"
    words = ["kart", "kredi", "card", "loan", "fee", "ucret"]

    def _vec(self, text):
        t = fold(text)
        v = np.array([t.count(w) for w in self.words], dtype=np.float32) + 0.01
        return v

    def embed_documents(self, texts):
        return np.stack([self._vec(t) for t in texts])

    def embed_query(self, text):
        return self._vec(text)


def test_hybrid_fuses_both_rankings(chunks, tmp_path):
    ix = Index(chunks, ToyEmbedder(), cache_path=tmp_path / "emb.json")
    assert ix.has_dense
    hits = ix.search("kredi kartı ücreti", k=5, mode="hybrid")
    assert len(hits) == 5
    assert any(h.bm25_rank and h.dense_rank for h in hits)
    # the cache is written and reused
    assert (tmp_path / "emb.json").exists()
    ix2 = Index(chunks, ToyEmbedder(), cache_path=tmp_path / "emb.json")
    assert np.allclose(ix.vectors, ix2.vectors, atol=1e-5)


def test_bm25_baseline_on_eval_set(index):
    """Regression guard: keyword retrieval alone should keep finding most evidence."""
    scores = retrieval_scores(index, load_questions(), "bm25")
    assert scores["hit@5"] >= 0.72
    assert scores["mrr@5"] >= 0.65


def test_embeddings_are_kept_when_a_later_batch_fails(chunks, tmp_path):
    import numpy as np
    import pytest

    class Flaky:
        name = "flaky"
        calls, embedded = 0, 0
        fail_on = 2

        def embed_documents(self, texts):
            self.calls += 1
            if self.calls == self.fail_on:
                raise RuntimeError("rate limit")
            self.embedded += len(texts)
            return np.ones((len(texts), 4))

        def embed_query(self, text):
            return np.ones(4)

    e, cache = Flaky(), tmp_path / "embeddings.json"
    with pytest.raises(RuntimeError):
        Index(chunks, e, cache)
    assert Index(chunks, e, cache).has_dense
    assert e.embedded == len(chunks)  # the first batch was not embedded twice


def test_shipped_embeddings_cover_every_passage(chunks):
    """Fails when the documents change: run `bank-assistant embed` again."""
    from bank_assistant.index import EmbeddingCache

    from .conftest import DOCS

    shipped = EmbeddingCache(None, DOCS.parent / "embeddings.npz").data
    keys = [EmbeddingCache.key("gemini-embedding-001@768", c.search_text) for c in chunks]
    assert all(k in shipped for k in keys) and len(shipped) == len(keys)


def test_shipped_embeddings_are_used_instead_of_calling_the_api(chunks, tmp_path):
    class Once:
        name = "once"

        def embed_documents(self, texts):
            return np.random.default_rng(1).random((len(texts), 4))

    class Never:
        name = "once"

        def embed_documents(self, texts):
            raise AssertionError("should not be called")

    first = Index(chunks, Once())
    first.save_embeddings(tmp_path / "embeddings.npz")
    second = Index(chunks, Never(), tmp_path / "cache.json", shipped=tmp_path / "embeddings.npz")
    assert np.allclose(first.vectors, second.vectors, atol=1e-6)
