"""Testes unitários do avaliador offline e do comando tulioai eval."""

import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tulioai import cli
from tulioai.config import Settings
from tulioai.core.entities import Documento
from tulioai.services.eval_service import (
    EvalItem,
    avaliar_conjunto,
    carregar_golden,
    formatar_relatorio_eval,
)

RAIZ = Path(__file__).resolve().parents[2]


class _StorePorPergunta:
    """Store falso que associa busca densa ao texto da última consulta vetorizada."""

    def __init__(self, denso: dict[str, list[Documento]], lexical: dict[str, list[Documento]]):
        self._denso = denso
        self._lexical = lexical
        self.ultima = ""

    def search_dense(self, query_vector: Sequence[float], k: int) -> list[Documento]:
        return list(self._denso.get(self.ultima, [])[:k])

    def search_lexical(self, query: str, k: int) -> list[Documento]:
        return list(self._lexical.get(query, [])[:k])


class _EmbedderRastreador:
    def __init__(self, store: _StorePorPergunta) -> None:
        self._store = store
        self.chamadas = 0

    def embed_query(self, texto: str) -> list[float]:
        self._store.ultima = texto
        self.chamadas += 1
        return [1.0, 0.0]

    def embed_documents(self, textos: Sequence[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in textos]


class _FakeLLM:
    def gerar(self, sistema: str, usuario: str, *, think: bool = False) -> str:
        return "Python foi criado por Guido van Rossum em 1991, com funcao def."

    def gerar_stream(self, sistema: str, usuario: str, *, think: bool = False) -> Iterator[str]:
        return iter([self.gerar(sistema, usuario, think=think)])


def _doc(chunk_id: int, caminho: str, score: float) -> Documento:
    return Documento(
        conteudo=f"trecho {caminho}",
        caminho=caminho,
        secao="Intro",
        score=score,
        metadados={"chunk_id": chunk_id},
    )


def test_carregar_golden_publico_e_validar_schema(tmp_path: Path) -> None:
    """CA-5: carrega tests/eval/golden_public.jsonl e rejeita JSONL malformado."""
    itens = carregar_golden(RAIZ / "tests" / "eval" / "golden_public.jsonl")
    assert len(itens) == 12
    assert sum(1 for item in itens if not item.answerable) == 3

    invalido = tmp_path / "ruim.jsonl"
    invalido.write_text('{"id": "1", "category": "desconhecida"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="categoria inválida"):
        carregar_golden(invalido)

    incompat = tmp_path / "incompat.jsonl"
    incompat.write_text(
        json.dumps(
            {
                "id": "x1",
                "category": "sem_resposta",
                "question": "Pergunta?",
                "answerable": True,
                "expected_sources": [],
                "expected_headings": [],
                "expected_facts": [],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="incompatível"):
        carregar_golden(incompat)

    vazio = tmp_path / "vazio.jsonl"
    vazio.write_text(
        json.dumps(
            {
                "id": "x2",
                "category": "exata",
                "question": "Pergunta?",
                "answerable": True,
                "expected_sources": ["a.md"],
                "expected_headings": [],
                "expected_facts": [""],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="string vazia"):
        carregar_golden(vazio)


def test_avaliar_conjunto_metricas_recuperacao_e_cobertura() -> None:
    """CA-5: mede Recall@5, MRR@10, abstenção correta e cobertura factual sem acentos."""
    itens = [
        EvalItem(
            id="q1",
            category="exata",
            question="Quem criou Python?",
            answerable=True,
            expected_sources=("python_basico.md",),
            expected_headings=("O que é Python?",),
            expected_facts=("Guido van Rossum", "função def"),
        ),
        EvalItem(
            id="q2",
            category="multi_hop",
            question="Como A liga B?",
            answerable=True,
            expected_sources=("a.md", "b.md"),
            expected_headings=(),
            expected_facts=(),
        ),
        EvalItem(
            id="q3",
            category="sem_resposta",
            question="Qual a capital de Marte?",
            answerable=False,
            expected_sources=(),
            expected_headings=(),
            expected_facts=(),
        ),
    ]
    denso = {
        "Quem criou Python?": [
            _doc(1, "outro.md", 0.9),
            _doc(2, "notas/python_basico.md", 0.8),
        ],
        "Como A liga B?": [
            _doc(3, "a.md", 0.85),
            _doc(4, "c.md", 0.70),
        ],
        "Qual a capital de Marte?": [_doc(5, "x.md", 0.10)],
    }
    store = _StorePorPergunta(denso, {})
    embedder = _EmbedderRastreador(store)
    cfg = Settings(min_relevance_score=0.35)

    res_rec = avaliar_conjunto(itens, store, embedder, cfg)
    assert res_rec.recall_at_5 == pytest.approx(0.75)  # (1.0 + 0.5) / 2
    assert res_rec.mrr_at_10 == pytest.approx(0.75)  # (0.5 + 1.0) / 2
    assert res_rec.abstencao_correta == pytest.approx(1.0)
    assert res_rec.cobertura_factual is None

    res_llm = avaliar_conjunto(itens, store, embedder, cfg, llm=_FakeLLM())
    assert res_llm.cobertura_factual == pytest.approx(1.0)
    # Com llm, cada item é recuperado exatamente uma vez (sem duplicar busca/embedding).
    assert embedder.chamadas == len(itens) * 2
    texto = formatar_relatorio_eval(res_llm)
    assert "Recall@5: 0.750" in texto
    assert "Cobertura factual: 1.000" in texto


def test_avaliar_conjunto_deduplica_apos_multi_chunk_e_fontes_repetidas() -> None:
    """CA-5: 10+ chunks da mesma nota não escondem o 2º arquivo; caminho vazio é ignorado."""
    item = EvalItem(
        id="m1",
        category="multi_hop",
        question="Como funciona?",
        answerable=True,
        expected_sources=("alvo.md", "alvo.md", "outra.md"),
        expected_headings=(),
        expected_facts=(),
    )
    chunks_repetidos = [_doc(i, "ruido.md", 0.9 - i * 0.01) for i in range(1, 12)]
    denso = [
        _doc(99, "", 0.95),
        *chunks_repetidos,
        _doc(100, "alvo.md", 0.50),
    ]
    store = _StorePorPergunta({"Como funciona?": denso}, {})
    res = avaliar_conjunto([item], store, _EmbedderRastreador(store), Settings(top_k_retrieval=20))
    assert res.itens[0].fontes_recuperadas == ("ruido.md", "alvo.md")
    assert res.recall_at_5 == pytest.approx(0.5)
    assert res.mrr_at_10 == pytest.approx(0.5)


def test_cli_eval_com_dubles_e_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """CA-6: tulioai eval aceita --dataset, --sem-reranker e --json sem rede."""
    banco = tmp_path / "idx.db"
    banco.touch()
    dataset = tmp_path / "mini.jsonl"
    dataset.write_text(
        json.dumps(
            {
                "id": "t1",
                "category": "exata",
                "question": "Quem criou Python?",
                "answerable": True,
                "expected_sources": ["python_basico.md"],
                "expected_headings": [],
                "expected_facts": [],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("DB_PATH", str(banco))
    store = _StorePorPergunta(
        {"Quem criou Python?": [_doc(1, "python_basico.md", 0.9)]},
        {},
    )
    embedder = _EmbedderRastreador(store)

    @contextmanager
    def _eval_falso(
        _settings: Settings,
        *,
        usar_reranker: bool,
        usar_llm: bool,
    ) -> Iterator[tuple[_StorePorPergunta, _EmbedderRastreador, None, None]]:
        assert usar_reranker is False
        assert usar_llm is False
        yield store, embedder, None, None

    monkeypatch.setattr(cli, "criar_avaliacao", _eval_falso)
    runner = CliRunner()
    res = runner.invoke(
        cli.app,
        ["eval", "--dataset", str(dataset), "--sem-reranker", "--json"],
    )
    assert res.exit_code == 0
    dados = json.loads(res.output)
    assert dados["total"] == 1
    assert dados["recall_at_5"] == pytest.approx(1.0)
    assert dados["mrr_at_10"] == pytest.approx(1.0)
