"""The policy vector store: incremental indexing, search in force on a date, and the keyword fallback. The embedding
model is a fake (word hashing), so no model is called. On Postgres the same code ranks with pgvector."""
import hashlib
import math
from datetime import date

import pytest

from app.db import migrate, session
from app.models import PolicyChunk
from app.policies import vectors
from app.rules import packs

DIMS = 64


def fake_vec(text: str) -> list[float]:
    v = [0.0] * DIMS
    for w in vectors._words(text):
        v[int(hashlib.md5(w[:6].encode()).hexdigest(), 16) % DIMS] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class FakeGW:
    calls = 0

    def embed_config(self):
        return {"provider": "fake", "model": "fake-embed", "dims": DIMS}

    def embed(self, texts, *, kind="document", batch=16):
        FakeGW.calls += len(texts)
        return [fake_vec(t) for t in texts], "fake-embed", 0.0


@pytest.fixture
def store(monkeypatch):
    migrate()
    vectors._ready.clear()
    FakeGW.calls = 0
    monkeypatch.setattr(vectors, "_gateway", lambda profile=None: FakeGW())
    with session() as s:
        s.query(PolicyChunk).delete()
    yield
    vectors._ready.clear()


def test_index_is_incremental_and_search_is_by_meaning(store):
    r = vectors.index_plan("smart")
    assert r["chunks"] > 10 and r["embedded"] == r["chunks"]
    again = vectors.index_plan("smart")
    assert again["embedded"] == 0 and FakeGW.calls == r["chunks"]          # unchanged text is not embedded twice
    hits = vectors.search("smart", "what is the limit on the hospital room per day", 3)
    assert hits[0]["mode"] == "vector" and hits[0]["clause"] == "4.1"
    st = vectors.status()
    assert st["available"] and st["plans"][0]["chunks"] == r["chunks"]


def test_search_returns_the_text_in_force_on_the_admission_date(store, monkeypatch):
    real = packs.load_policy("smart")
    new = {"clauses": {**real["clauses"], "4.1": "Room rent limit. From the 2027 policy year room rent is payable up to 2% of the sum insured per day."}}
    monkeypatch.setattr(vectors.packs, "load_all", lambda: ())
    monkeypatch.setattr(vectors, "_doc_text", lambda d: "")

    def sources(plan):     # the shipped wording (undated) plus a 2027 version of clause 4.1
        out = []
        for src, eff, cl in (("wording:smart", None, real["clauses"]), ("smart@2.0.0", date(2027, 1, 1), {"4.1": new["clauses"]["4.1"]})):
            out += [{"plan": plan, "source": src, "source_kind": "pack" if eff else "wording", "effective_from": eff,
                     "clause": k, "part": 0, "text": t} for k, t in cl.items()]
        return out
    monkeypatch.setattr(vectors, "sources", sources)
    vectors.index_plan("smart")
    q = "room rent limit per day"
    before = vectors.search("smart", q, 1, as_of=date(2026, 12, 31))[0]
    after = vectors.search("smart", q, 1, as_of=date(2027, 1, 1))[0]
    assert before["clause"] == after["clause"] == "4.1"
    assert "2027" not in before["text"] and "2027" in after["text"] and after["effective_from"] == "2027-01-01"


def test_without_an_index_search_falls_back_to_keywords(store, monkeypatch):
    monkeypatch.setattr(vectors, "_gateway", lambda profile=None: None)     # no embedding model configured
    hits = vectors.search("smart", "cataract sub-limit per eye", 2)
    assert hits and hits[0]["mode"] == "keyword" and hits[0]["clause"] == "4.3"
