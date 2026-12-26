"""Sustentação das afirmações: aplica o juiz local a uma rodada já gravada."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any, Protocol

from tulioai.core.entities import Fonte
from tulioai.services.citacoes import validar_citacoes
from tulioai.services.eval_calibracao import Calibracao
from tulioai.services.eval_resposta import Afirmacao, EvalResposta, dividir_frases
from tulioai.services.eval_rodada import Rodada, criar_rodada, restaurar_itens
from tulioai.services.eval_service import (
    EvalResultadoItem,
    TrechoContexto,
    consolidar_respostas,
    resumir,
)

CORTE_SUSTENTACAO = 0.95
"""Nota mínima para contar como sustentada. Fixada em 28 pares antes da calibração."""

_METRICAS_DO_JUIZ = ("afirmacoes_sustentadas", "precisao_citacao")


class JuizProtocol(Protocol):
    """Contrato mínimo de um juiz de sustentação."""

    @property
    def identidade(self) -> dict[str, str]:
        """O que identifica o juiz e seus pesos."""
        ...

    def pontuar(self, premissas: Sequence[str], afirmacao: str) -> list[float]:
        """Nota de 0 a 1 de cada premissa como apoio da afirmação."""
        ...


def descrever_juiz(juiz: JuizProtocol) -> dict[str, Any]:
    """Reúne o que precisa ser igual para duas notas serem comparáveis."""
    return {**juiz.identidade, "corte": CORTE_SUSTENTACAO, "premissa": "frase"}


def _pontuar_afirmacao(
    afirmacao: Afirmacao, contexto: Sequence[TrechoContexto], juiz: JuizProtocol
) -> Afirmacao:
    """Dá a maior nota entre as frases do contexto e entre as dos trechos citados."""
    limpa = afirmacao.texto.replace("**", "").replace("`", "")
    premissas: list[str] = []
    das_citadas: list[bool] = []
    for trecho in contexto:
        fonte = [Fonte(trecho.fonte, trecho.secao)]
        citado = any(validar_citacoes(f"[{c}]", fonte).citacoes_validas for c in afirmacao.citacoes)
        frases = dividir_frases(trecho.conteudo)
        premissas += frases
        das_citadas += [citado] * len(frases)
    notas = juiz.pontuar(premissas, limpa)
    citadas = [n for n, citado in zip(notas, das_citadas, strict=True) if citado]
    return replace(
        afirmacao,
        sustentacao=max(notas, default=0.0),
        sustentacao_citada=max(citadas, default=0.0) if afirmacao.citacoes else None,
    )


def _julgar_item(item: EvalResultadoItem, juiz: JuizProtocol) -> EvalResultadoItem:
    respostas = tuple(
        replace(
            resposta,
            afirmacoes=tuple(
                a if a.sustentacao is not None else _pontuar_afirmacao(a, item.contexto, juiz)
                for a in resposta.afirmacoes
            ),
        )
        for resposta in item.respostas
    )
    return replace(item, respostas=respostas)


def _sem_notas(item: EvalResultadoItem) -> EvalResultadoItem:
    """Descarta as notas de outro juiz e tudo o que elas mudaram nas métricas."""
    respostas = []
    for r in item.respostas:
        medidas = _medir_sustentacao(r, CORTE_SUSTENTACAO, aprovado=False).metricas
        limpas = tuple(replace(a, sustentacao=None, sustentacao_citada=None) for a in r.afirmacoes)
        restantes = {k: v for k, v in medidas.items() if k not in _METRICAS_DO_JUIZ}
        respostas.append(replace(r, metricas=restantes, afirmacoes=limpas))
    metricas = {k: v for k, v in item.metricas.items() if k not in _METRICAS_DO_JUIZ}
    return consolidar_respostas(replace(item, metricas=metricas, respostas=tuple(respostas)))


def _medir_sustentacao(resposta: EvalResposta, corte: float, *, aprovado: bool) -> EvalResposta:
    """Recalcula as métricas da resposta; só o juiz aprovado muda ``resposta_correta``."""
    metricas = dict(resposta.metricas)
    notas = [a.sustentacao or 0.0 for a in resposta.afirmacoes]
    citadas = [
        a.sustentacao_citada for a in resposta.afirmacoes if a.sustentacao_citada is not None
    ]
    if notas:
        metricas["afirmacoes_sustentadas"] = sum(n >= corte for n in notas) / len(notas)
    if citadas:
        metricas["precisao_citacao"] = sum(n >= corte for n in citadas) / len(citadas)
    if (cobertura := metricas.get("cobertura_factual")) is not None:
        apoiada = not aprovado or all(n >= corte for n in notas)
        metricas["resposta_correta"] = float(cobertura == 1.0 and apoiada)
    return replace(resposta, metricas=metricas)


def julgar_rodada(
    rodada: Rodada,
    juiz: JuizProtocol,
    *,
    calibracao: Calibracao | None = None,
    ao_julgar: Callable[[Rodada, int, int], None] | None = None,
) -> Rodada:
    """Pontua cada afirmação da rodada e recalcula as métricas.

    Notas já dadas pelo mesmo juiz são aproveitadas: dá para retomar um julgamento
    interrompido ou aplicar a calibração depois, sem pontuar de novo.

    Args:
        rodada: Rodada gravada com ``--com-llm``.
        juiz: Juiz de sustentação.
        calibracao: Resultado de ``calibrar``. Sem ela, ou reprovada, a sustentação vira só
            diagnóstico e não muda ``resposta_correta`` nem o desfecho.
        ao_julgar: Recebe a rodada parcial, as perguntas feitas e o total.

    Raises:
        ValueError: Se a rodada não tiver respostas ou a calibração for de outro juiz.
    """
    descricao = descrever_juiz(juiz)
    if calibracao is not None and calibracao.juiz != descricao:
        raise ValueError("A calibração é de outro juiz ou de outro corte. Calibre de novo.")
    itens = restaurar_itens(rodada)
    if not any(item.respostas for item in itens):
        raise ValueError("A rodada não tem respostas. Rode tulioai eval com --com-llm --saida.")
    anterior = rodada.manifesto.get("juiz") or {}
    if {k: anterior.get(k) for k in descricao} != descricao:
        itens = [_sem_notas(item) for item in itens]

    manifesto = rodada.manifesto | {"juiz": descricao | {"aprovado": False, "completo": False}}
    for i, item in enumerate(itens):
        pendente = any(a.sustentacao is None for r in item.respostas for a in r.afirmacoes)
        if not pendente:
            continue
        itens[i] = _julgar_item(item, juiz)
        if ao_julgar is not None:
            ao_julgar(criar_rodada(manifesto, resumir(itens)), i + 1, len(itens))

    aprovado = calibracao is not None and calibracao.aprovado
    corte = descricao["corte"]
    medidos = [
        consolidar_respostas(
            replace(
                item,
                respostas=tuple(
                    _medir_sustentacao(r, corte, aprovado=aprovado) for r in item.respostas
                ),
            )
        )
        for item in itens
    ]
    registro = descricao | {"aprovado": aprovado, "completo": True}
    if calibracao is not None:
        registro["calibracao"] = calibracao.resumo()
    return criar_rodada(rodada.manifesto | {"juiz": registro}, resumir(medidos))
