"""Testes unitários do reranker ONNX e sua integração com o RagService."""

import copy
from collections.abc import Iterable, Iterator, Sequence

import pytest

from tulioai.adapters.reranker import FastEmbedReranker
from tulioai.config import Settings
from tulioai.core.entities import Documento
from tulioai.services.rag_service import RagService


class _FakeBackend:
    """Backend cross-encoder em memória para testes sem baixar modelo."""

    def __init__(self, scores: list[float]) -> None:
        self._scores = scores
        self.chamadas: list[tuple[str, list[str], int]] = []

    def rerank(
        self,
        query: str,
        documents: Iterable[str],
        batch_size: int = 32,
    ) -> Iterable[float]:
        lista = list(documents)
        self.chamadas.append((query, lista, batch_size))
        return iter(self._scores)


class _FakeEmbedder:
    def embed_query(self, texto: str) -> list[float]:
        return [0.5, 0.5]

    def embed_documents(self, textos: Sequence[str]) -> list[list[float]]:
        return [[0.5, 0.5] for _ in textos]


class _FakeStore:
    def __init__(self, denso: list[Documento], lexical: list[Documento]) -> None:
        self._denso = denso
        self._lexical = lexical

    def search_dense(self, query_vector: Sequence[float], k: int) -> list[Documento]:
        return list(self._denso[:k])

    def search_lexical(self, query: str, k: int) -> list[Documento]:
        return list(self._lexical[:k])


class _FakeLLM:
    def gerar(self, sistema: str, usuario: str, *, think: bool = False) -> str:
        return "ok [1]"

    def gerar_stream(self, sistema: str, usuario: str, *, think: bool = False) -> Iterator[str]:
        return iter(["ok [1]"])


def _doc(chunk_id: int, conteudo: str, score: float, caminho: str = "a.md") -> Documento:
    return Documento(
        conteudo=conteudo,
        caminho=caminho,
        secao="S",
        score=score,
        metadados={"chunk_id": chunk_id, "score_denso": score},
    )


def test_reranker_rejeita_modelo_proibido_e_batch_invalido() -> None:
    """CA-3: bloqueia modelos CC BY-NC e exige batch_size positivo."""
    with pytest.raises(ValueError, match="CC BY-NC"):
        FastEmbedReranker("jinaai/jina-reranker-v3.5")
    with pytest.raises(ValueError, match="CC BY-NC"):
        FastEmbedReranker("jinaai/jina-reranker-v2-base-multilingual")
    with pytest.raises(ValueError, match="batch_size"):
        FastEmbedReranker(batch_size=0)


def test_reranker_lazy_load_nao_carrega_sem_documentos() -> None:
    """CA-3: __init__ e rerank vazio ou top_k <= 0 não acionam import/download."""
    reranker = FastEmbedReranker()
    assert reranker._backend is None
    assert reranker.rerank("consulta", [], top_k=2) == []
    assert reranker.rerank("consulta", [_doc(1, "x", 0.5)], top_k=0) == []
    assert reranker._backend is None


def test_reranker_reordena_sem_mutar_entrada_e_preserva_score_denso() -> None:
    """CA-3: ordena por score_reranker decrescente sem alterar entradas e corta em top_k."""
    docs = [
        _doc(1, "menos relevante", 0.90, "a.md"),
        _doc(2, "mais relevante", 0.60, "b.md"),
        _doc(3, "intermediario", 0.70, "c.md"),
    ]
    copia = copy.deepcopy(docs)
    backend = _FakeBackend([-1.2, 3.4, 0.5])
    reranker = FastEmbedReranker(backend=backend, batch_size=16)

    resultado = reranker.rerank("consulta", docs, top_k=2)

    assert [d.metadados["chunk_id"] for d in resultado] == [2, 3]
    assert resultado[0].score == pytest.approx(3.4)
    assert resultado[0].metadados["score_reranker"] == pytest.approx(3.4)
    assert resultado[0].metadados["score_denso"] == pytest.approx(0.60)
    assert backend.chamadas[0][2] == 16
    assert docs == copia
    assert "score_reranker" not in docs[0].metadados
    assert reranker.rerank("consulta", [], top_k=2) == []
    assert reranker.rerank("consulta", docs, top_k=0) == []


def test_reranker_rejeita_contagem_errada_e_score_nao_finito() -> None:
    """CA-3: falha explicitamente se backend retornar contagem incorreta, bool ou NaN/Inf."""
    docs = [_doc(1, "x", 0.8), _doc(2, "y", 0.7)]
    with pytest.raises(RuntimeError, match="Quantidade de scores"):
        FastEmbedReranker(backend=_FakeBackend([0.5])).rerank("q", docs, top_k=2)
    with pytest.raises(RuntimeError, match="não finito"):
        FastEmbedReranker(backend=_FakeBackend([float("nan"), 0.1])).rerank("q", docs, top_k=2)
    with pytest.raises(RuntimeError, match="não finito"):
        FastEmbedReranker(backend=_FakeBackend([float("inf"), 0.1])).rerank("q", docs, top_k=2)
    with pytest.raises(RuntimeError, match="booleano"):
        FastEmbedReranker(backend=_FakeBackend([True, 0.1])).rerank("q", docs, top_k=2)


def test_reranker_desempata_com_chunk_id_misto_e_score_denso_invalido() -> None:
    """CA-3: empate de scores com tipos mistos de chunk_id e bool/NaN não lança TypeError."""
    docs = [
        Documento(conteudo="a", caminho="a.md", score=0.5, metadados={"chunk_id": "abc"}),
        Documento(conteudo="b", caminho="b.md", score=0.5, metadados={"score_denso": True}),
        Documento(conteudo="c", caminho="c.md", score=0.5, metadados={"chunk_id": 2}),
        Documento(
            conteudo="d", caminho="d.md", score=0.5, metadados={"chunk_id": 1, "score_denso": 0.8}
        ),
    ]
    res = FastEmbedReranker(backend=_FakeBackend([1.0, 1.0, 1.0, 1.0])).rerank("q", docs, top_k=4)
    # b.md tem score_denso=True (inválido -> None), então fica por último.
    assert [d.caminho for d in res] == ["d.md", "c.md", "a.md", "b.md"]
    assert res[3].metadados["score_denso"] is None


def test_rag_service_usa_reranker_e_respeita_flag() -> None:
    """CA-4: envia candidatos até top_k_retrieval e respeita reranker_enabled=False."""
    denso = [_doc(idx, f"texto {idx}", 0.9 - idx * 0.05, f"n{idx}.md") for idx in range(1, 5)]
    store = _FakeStore(denso, [])

    class _SpyReranker:
        def __init__(self) -> None:
            self.recebidos = 0

        def rerank(
            self,
            pergunta: str,
            documentos: Sequence[Documento],
            top_k: int,
        ) -> list[Documento]:
            self.recebidos = len(documentos)
            return list(reversed(documentos))[:top_k]

    spy = _SpyReranker()
    cfg = Settings(top_k_retrieval=4, top_k_rerank=2, reranker_enabled=True)
    resp = RagService(store, _FakeEmbedder(), _FakeLLM(), cfg, reranker=spy).responder("Pergunta?")
    assert spy.recebidos == 4
    assert [f.caminho for f in resp.fontes] == ["n4.md", "n3.md"]
    assert resp.fontes[0].relevancia_score == pytest.approx(0.70)

    spy_off = _SpyReranker()
    cfg_off = Settings(top_k_retrieval=4, top_k_rerank=2, reranker_enabled=False)
    RagService(store, _FakeEmbedder(), _FakeLLM(), cfg_off, reranker=spy_off).responder("Pergunta?")
    assert spy_off.recebidos == 0

    # NaN no score denso não pode burlar a abstenção nem acionar o reranker.
    spy_nan = _SpyReranker()
    store_nan = _FakeStore([_doc(1, "ruim", float("nan"), "x.md")], [])
    resp_nan = RagService(store_nan, _FakeEmbedder(), _FakeLLM(), cfg, reranker=spy_nan).responder(
        "Pergunta?"
    )
    assert resp_nan.absteve is True
    assert spy_nan.recebidos == 0
