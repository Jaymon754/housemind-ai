from types import SimpleNamespace

from backend.app.rag.engine import get_rag_service


QUESTION = "北京历史成交样本的来源是什么"


def test_vector_query_uses_valid_include_and_does_not_mask_errors(monkeypatch):
    rag = get_rag_service()
    calls = []

    def query(**kwargs):
        calls.append(kwargs["include"])
        if len(calls) == 1:
            raise RuntimeError("private exception with a path")
        if len(calls) == 2:
            return {"ids": [["absent"]], "distances": [[]]}
        return {"ids": [[rag.chunks[0].id]], "distances": [[0.05]]}

    monkeypatch.setattr(rag, "collection", SimpleNamespace(query=query))
    before = rag.stats()["vector_queries"]
    first = rag.answer(QUESTION)
    assert first["results"] and first["retrieval"]["backend"] == "numpy-fallback"
    assert first["retrieval"]["fallback_reason"] == "query:RuntimeError"
    assert rag.answer(QUESTION)["retrieval"]["fallback_reason"] == "query:ValueError"
    success = rag.answer(QUESTION)
    assert success["retrieval"]["backend"] == "chromadb"
    assert "fallback_reason" not in success["retrieval"]
    assert calls == [["distances"]] * 3
    after = rag.stats()["vector_queries"]
    assert after["chromadb"] - before.get("chromadb", 0) == 1
    assert after["numpy-fallback"] - before.get("numpy-fallback", 0) == 2


def test_missing_index_and_bypassed_vector_search_are_distinct(monkeypatch):
    rag = get_rag_service()
    monkeypatch.setattr(rag, "collection", None)
    monkeypatch.setattr(rag, "backend_error", "ImportError", raising=False)
    trace = {}
    assert rag.search(QUESTION, trace=trace)
    assert trace == {"backend": "numpy-fallback", "fallback_reason": "index:ImportError"}
    assert rag.search(QUESTION, category="beijing", trace=trace)
    assert trace == {"backend": "lexical-local"}
    assert not rag.search("最近上映哪部电影最热门？", trace=trace)
    assert trace == {"backend": "not-run"}


def test_real_index_can_query_when_installed():
    rag = get_rag_service()
    trace = {}
    assert rag.search(QUESTION, trace=trace)
    if rag.collection is not None:
        assert trace == {"backend": "chromadb"}
    else:
        assert trace["backend"] == "numpy-fallback"
        assert trace["fallback_reason"].startswith("index:")
