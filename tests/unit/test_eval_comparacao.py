"""Testes da comparação pareada entre rodadas e do relatório."""

import math
from copy import deepcopy
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import numpy as np
import pytest
from typer.testing import CliRunner

from tulioai.cli import app
from tulioai.services.eval_comparacao import (
    CONFIANCA,
    RodadasIncompativeisError,
    comparar_rodadas,
    comparar_valores,
    curva_risco_cobertura,
    decidir_veredito,
    intervalo_wilson,
)
from tulioai.services.eval_relatorio import (
    desenhar_desfechos,
    desenhar_risco_cobertura,
    formatar_comparacao,
    montar_relatorio,
)
from tulioai.services.eval_rodada import VERSAO_AVALIADOR, Rodada, serializar_rodada


def _item(numero: int, *, certo: bool, answerable: bool = True) -> dict[str, Any]:
    if answerable:
        desfecho = "evidencia_completa" if certo else "evidencia_incompleta"
        metricas = {"evidencia_completa": float(certo), "abstencao_indevida": 0.0}
        absteve = False
    else:
        desfecho = "abstencao_correta" if certo else "resposta_indevida"
        metricas = {"resposta_indevida": float(not certo)}
        absteve = certo
    return {
        "id": f"q{numero}",
        "category": "exata" if answerable else "sem_resposta",
        "answerable": answerable,
        "absteve": absteve,
        "melhor_score": 0.2 if absteve else 0.6 + numero / 1000,
        "desfecho": desfecho,
        "metricas": metricas,
    }


def _rodada(acertos: list[bool], negativas: list[bool] | None = None, **config: Any) -> Rodada:
    itens = [_item(i, certo=c) for i, c in enumerate(acertos)]
    itens += [
        _item(len(acertos) + i, certo=c, answerable=False) for i, c in enumerate(negativas or [])
    ]
    return Rodada(
        manifesto={
            "versao_avaliador": VERSAO_AVALIADOR,
            "data": "2026-12-25T00:00:00+00:00",
            "versao": "0.2.0",
            "commit": "a" * 40,
            "codigo_alterado": False,
            "dataset": {"nome": "g.jsonl", "sha256": "b" * 64, "parte": None},
            "corpus": {"notas": 2, "sha256": "c" * 64},
            "configuracao": {"min_relevance_score": 0.4, "com_llm": False, **config},
            "modelos": {},
            "hardware": {"so": "Linux"},
        },
        resumo={
            "metricas": {"evidencia_completa": sum(acertos) / len(acertos)},
            "tempos": {"total": {"n": len(itens), "p50": 0.1, "p95": 0.2}},
            "itens": itens,
        },
    )


def _vereditos(a: Rodada, b: Rodada) -> dict[str, str | None]:
    return {m.nome: m.veredito for m in comparar_rodadas(a, b).metricas if m.principal}


def test_vereditos_em_casos_conhecidos() -> None:
    base = _rodada([True] * 60 + [False] * 60)
    melhor = _rodada([True] * 90 + [False] * 30)

    assert _vereditos(base, base) == {"evidencia_completa": "equivalente"}
    assert _vereditos(base, melhor) == {"evidencia_completa": "melhorou"}
    assert _vereditos(melhor, base) == {"evidencia_completa": "piorou"}


def test_amostra_pequena_nunca_vira_equivalente() -> None:
    pequena = _rodada([True] * 10)
    comparacao = comparar_rodadas(pequena, pequena)

    metrica = comparacao.metricas[0]
    assert metrica.diferenca == 0.0
    assert metrica.veredito == "inconclusivo"
    assert metrica.perguntas_necessarias is not None
    assert metrica.perguntas_necessarias > 10


@pytest.mark.parametrize(
    ("inferior", "superior", "esperado"),
    [
        (-0.05, 0.05, "equivalente"),
        (0.01, 0.04, "equivalente"),
        (0.01, 0.20, "melhorou"),
        (-0.20, -0.01, "piorou"),
        (-0.01, 0.20, "inconclusivo"),
        (0.0, 0.20, "inconclusivo"),
    ],
)
def test_ordem_das_regras_de_veredito(inferior: float, superior: float, esperado: str) -> None:
    assert decidir_veredito(inferior, superior) == esperado


def test_aleatorizacao_coincide_com_mcnemar_exato() -> None:
    # 9 perguntas melhoram e 2 pioram: 2 * P(X <= 2), com X ~ Binomial(11, 1/2).
    pares = [(0.0, 1.0)] * 9 + [(1.0, 0.0)] * 2 + [(1.0, 1.0)] * 30
    esperado = 2 * sum(math.comb(11, k) for k in range(3)) / 2**11

    assert comparar_valores("evidencia_completa", [pares]).p_valor == pytest.approx(esperado)


def test_falso_alarme_e_cobertura_em_simulacao() -> None:
    rng = np.random.default_rng(7)
    simulacoes = 300
    alarmes = 0
    cobertos = 0
    for _ in range(simulacoes):
        # 20% das perguntas mudam, metade para cada lado: diferença real zero.
        sorte = rng.random(120)
        pares = [(0.0, 1.0) if s < 0.1 else (1.0, 0.0) if s < 0.2 else (1.0, 1.0) for s in sorte]
        m = comparar_valores("evidencia_completa", [pares])
        alarmes += m.veredito in ("melhorou", "piorou")
        cobertos += m.inferior <= 0 <= m.superior
    # Nominal 1,7% por métrica; a folga cobre o erro de 300 simulações.
    assert alarmes / simulacoes <= 0.04
    assert cobertos / simulacoes >= CONFIANCA - 0.025


def test_decisao_certa_pesa_igual_respondiveis_e_sem_resposta() -> None:
    a = _rodada([True] * 90, [True] * 10)
    b = _rodada([True] * 90, [False] * 10)
    metrica = next(m for m in comparar_rodadas(a, b).metricas if m.nome == "decisao_certa")

    assert (metrica.valor_a, metrica.valor_b) == (1.0, 0.5)


@pytest.mark.parametrize(
    ("caminho", "motivo"),
    [
        (("versao_avaliador",), "versão outro do avaliador"),
        (("dataset", "sha256"), "conjunto de perguntas"),
        (("dataset", "parte"), "parte do conjunto"),
        (("corpus", "sha256"), "corpus indexado"),
    ],
)
def test_recusa_rodadas_que_mediram_coisas_diferentes(
    caminho: tuple[str, ...], motivo: str
) -> None:
    a = _rodada([True] * 5)
    b = deepcopy(a)
    alvo = b.manifesto
    for chave in caminho[:-1]:
        alvo = alvo[chave]
    alvo[caminho[-1]] = "outro"

    with pytest.raises(RodadasIncompativeisError, match=motivo):
        comparar_rodadas(a, b)


def test_avisa_quando_mais_de_uma_causa_mudou() -> None:
    a = _rodada([True] * 5, chunk_size=1000, usa_reranker=False)
    uma = _rodada([True] * 5, chunk_size=1000, usa_reranker=True)
    duas = _rodada([True] * 5, chunk_size=500, usa_reranker=True)

    assert comparar_rodadas(a, uma).avisos == ()
    assert "chunk_size, usa_reranker" in comparar_rodadas(a, duas).avisos[0]


def test_rodada_antiga_sem_os_campos_da_fusao_nao_vira_mudanca() -> None:
    antiga = _rodada([True] * 5)
    nova = _rodada([True] * 5, rrf_k=60, peso_lexical=1.0)
    outra = _rodada([True] * 5, rrf_k=10, peso_lexical=1.0)
    assert comparar_rodadas(antiga, nova).mudancas_configuracao == {}
    assert comparar_rodadas(antiga, outra).mudancas_configuracao == {"rrf_k": (60, 10)}


def test_wilson_e_risco_cobertura_por_calculo_manual() -> None:
    inferior, superior = intervalo_wilson(8, 10)
    assert (inferior, superior) == (pytest.approx(0.490, abs=1e-3), pytest.approx(0.943, abs=1e-3))

    itens = [
        {"melhor_score": 0.9, "answerable": True, "metricas": {"evidencia_completa": 1.0}},
        {"melhor_score": 0.8, "answerable": False, "metricas": {}},
        {"melhor_score": 0.7, "answerable": True, "metricas": {"evidencia_completa": 0.0}},
        {"melhor_score": 0.6, "answerable": True, "metricas": {"evidencia_completa": 1.0}},
        {"melhor_score": 0.6, "answerable": True, "metricas": {}},
    ]
    assert curva_risco_cobertura(itens) == [
        (0.9, 0.25, 0.0),
        (0.8, 0.5, 0.5),
        (0.7, 0.75, pytest.approx(2 / 3)),
        (0.6, 1.0, 0.5),
    ]


def test_relatorio_lista_o_que_piorou_e_gera_svg_valido() -> None:
    a = _rodada([True] * 30, [True] * 10)
    b = _rodada([True] * 27 + [False] * 3, [True] * 9 + [False])
    texto, graficos = montar_relatorio(comparar_rodadas(a, b), "r")

    assert "`q29`" in texto
    assert "`q39`" in texto
    assert len(graficos) == 4
    for nome, svg in graficos.items():
        assert f"]({nome})" in texto
        ET.fromstring(svg)  # noqa: S314 (SVG gerado pelo próprio código)


def test_cli_comparar_grava_relatorio_e_recusa_incompativeis(tmp_path: Path) -> None:
    a, b = _rodada([True] * 60), _rodada([True] * 60)
    c = _rodada([True] * 60)
    c.manifesto["corpus"]["sha256"] = "outro"
    for nome, rodada in (("a", a), ("b", b), ("c", c)):
        (tmp_path / f"{nome}.json").write_text(serializar_rodada(rodada), encoding="utf-8")
    runner = CliRunner()
    destino = tmp_path / "saida" / "relatorio.md"

    ok = runner.invoke(
        app,
        [
            "eval",
            "comparar",
            str(tmp_path / "a.json"),
            str(tmp_path / "b.json"),
            "--relatorio",
            str(destino),
        ],
    )
    recusa = runner.invoke(
        app, ["eval", "comparar", str(tmp_path / "a.json"), str(tmp_path / "c.json")]
    )

    assert ok.exit_code == 0, ok.output
    assert "equivalente" in ok.output
    assert destino.is_file()
    assert recusa.exit_code != 0
    assert "corpus indexado" in recusa.output


def test_risco_cobertura_marca_os_dois_limiares_na_mesma_curva() -> None:
    a, b = _rodada([True, False, True]), _rodada([True, False, True], min_relevance_score=0.602)
    svg = desenhar_risco_cobertura(a, b)

    assert svg is not None
    assert svg.count("<polyline") == 1
    assert svg.count("<circle") == 2
    assert "33,3% em A e 0,0% em B" in svg

    b.manifesto["configuracao"]["min_relevance_score"] = 0.9
    assert "nenhuma resposta em B" in (desenhar_risco_cobertura(a, b) or "")


def test_risco_cobertura_sem_evidencia_ou_sem_score() -> None:
    negativa = {"melhor_score": 0.5, "answerable": False, "metricas": {}}
    certa = {"melhor_score": 0.9, "answerable": True, "metricas": {"evidencia_completa": 1.0}}

    assert curva_risco_cobertura([negativa, certa | {"metricas": {}}]) == []
    assert curva_risco_cobertura([certa, negativa | {"melhor_score": None}]) == [(0.9, 0.5, 0.0)]


@pytest.mark.parametrize("manifesto", [{}, {"versao_avaliador": 2}])
def test_cli_recusa_rodada_antiga_sem_traceback(tmp_path: Path, manifesto: dict[str, Any]) -> None:
    arquivo = tmp_path / "velha.json"
    arquivo.write_text(
        serializar_rodada(Rodada(manifesto=manifesto, resumo={"itens": [{"id": "x"}]})),
        encoding="utf-8",
    )
    saida = CliRunner().invoke(app, ["eval", "comparar", str(arquivo), str(arquivo)])

    assert isinstance(saida.exception, SystemExit)
    assert "Rode tulioai eval de novo" in " ".join(saida.output.split())


def test_nao_sugere_mais_perguntas_quando_a_amostra_basta() -> None:
    pares = [(0.0, 1.0)] * 100 + [(1.0, 0.0)] * 78 + [(1.0, 1.0)] * 822
    metrica = comparar_valores("evidencia_completa", [pares])

    assert metrica.veredito == "inconclusivo"
    assert metrica.perguntas_necessarias is None


def test_desfechos_ignoram_abstencao_sem_gabarito_e_mostram_cada_total() -> None:
    a, b = _rodada([True] * 10, com_llm=True), _rodada([True] * 10, com_llm=True)
    for i, item in enumerate(a.resumo["itens"]):
        item["metricas"] = {}
        item["desfecho"] = "abstencao_indevida" if i < 2 else "sem_gabarito"
    for item in b.resumo["itens"]:
        item["metricas"] = {"resposta_correta": 1.0}
        item["desfecho"] = "correta"
    comparacao = comparar_rodadas(a, b)

    assert "0 de 0 em A e 10 de 10 em B" in desenhar_desfechos(a, b)
    assert "| `exata` | sem gabarito | 10/10" in montar_relatorio(comparacao, "r")[0]


def test_relatorio_mostra_nome_longo_de_modelo_inteiro() -> None:
    nomes = [f"sentence-transformers/ms-marco-MiniLM-L-{n}-v2" for n in (6, 12)]
    a, b = (_rodada([True] * 5, reranker_model=nome) for nome in nomes)
    texto, _ = montar_relatorio(comparar_rodadas(a, b), "r")

    assert all(nome in texto for nome in nomes)
    assert "a" * 40 not in texto


def test_relatorio_nao_compara_desfechos_de_etapas_diferentes() -> None:
    mesma = comparar_rodadas(_rodada([True] * 10), _rodada([True] * 10))
    etapas = comparar_rodadas(
        _rodada([True] * 10, com_llm=False), _rodada([True] * 10, com_llm=True)
    )

    assert "## Por categoria" in montar_relatorio(mesma, "r")[0]
    texto = montar_relatorio(etapas, "r")[0]
    assert "## Por categoria" not in texto
    assert "Passaram a errar" not in texto
    assert "só uma das rodadas gerou respostas" in texto
    assert "passaram a errar" not in formatar_comparacao(etapas)


def test_um_grupo_por_pergunta_da_o_mesmo_resultado_de_nao_agrupar() -> None:
    pares = [(0.0, 1.0)] * 9 + [(1.0, 0.0)] * 2 + [(1.0, 1.0)] * 30
    grupos = [f"q{i}" for i in range(len(pares))]

    assert comparar_valores("evidencia_completa", [pares], [grupos]) == comparar_valores(
        "evidencia_completa", [pares]
    )


def test_perguntas_da_mesma_nota_contam_como_um_bloco() -> None:
    # As 12 mudanças estão em 3 notas: a evidência vale 3 sorteios, não 12.
    pares = [(0.0, 1.0)] * 12 + [(1.0, 1.0)] * 48
    grupos = [f"nota{i // 4}" for i in range(60)]
    solto = comparar_valores("evidencia_completa", [pares])
    agrupado = comparar_valores("evidencia_completa", [pares], [grupos])

    assert solto.veredito == "melhorou"
    assert agrupado.diferenca == solto.diferenca
    assert agrupado.superior - agrupado.inferior > solto.superior - solto.inferior
    assert agrupado.p_valor == pytest.approx(2 / 2**3)


def test_poucas_notas_nunca_viram_equivalente() -> None:
    pares = [(1.0, 1.0)] * 240
    poucas = comparar_valores("evidencia_completa", [pares], [[f"n{i // 24}" for i in range(240)]])
    muitas = comparar_valores("evidencia_completa", [pares], [[f"n{i // 10}" for i in range(240)]])

    assert (poucas.veredito, muitas.veredito) == ("inconclusivo", "equivalente")


def test_falso_alarme_com_perguntas_correlacionadas() -> None:
    rng = np.random.default_rng(11)
    grupos = [f"nota{i // 5}" for i in range(120)]
    alarmes = {"solto": 0, "agrupado": 0}
    for _ in range(300):
        # Diferença real zero, mas a nota inteira muda junto.
        por_nota = rng.choice([0.0, 1.0, -1.0], p=[0.7, 0.15, 0.15], size=24)
        pares = [(max(0.0, -d), max(0.0, d)) for d in np.repeat(por_nota, 5)]
        for nome, g in (("solto", None), ("agrupado", [grupos])):
            m = comparar_valores("evidencia_completa", [pares], g)
            alarmes[nome] += m.veredito in ("melhorou", "piorou")
    assert alarmes["agrupado"] / 300 <= 0.05
    assert alarmes["solto"] / 300 > 0.15


def test_comparacao_usa_o_grupo_gravado_em_cada_pergunta() -> None:
    a, b = _rodada([False] * 12 + [True] * 48), _rodada([True] * 60)
    solta = comparar_rodadas(a, b).metricas[0]
    for rodada in (a, b):
        for i, item in enumerate(rodada.resumo["itens"]):
            item["grupo"] = f"nota{i // 12}"

    assert comparar_rodadas(a, b).metricas[0].inferior < solta.inferior
