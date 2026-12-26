"""Comparação pareada entre duas rodadas de avaliação, com incerteza e veredito."""

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal

import numpy as np

from tulioai.services.eval_rodada import (
    VALOR_ANTES_DO_CAMPO,
    VERSAO_AVALIADOR,
    Rodada,
    usou_sem_notas,
)
from tulioai.services.eval_service import DESFECHOS_CERTOS

Veredito = Literal["equivalente", "melhorou", "piorou", "inconclusivo"]

METRICAS_PRINCIPAIS = ("evidencia_completa", "resposta_correta", "decisao_certa")
METRICAS_DIAGNOSTICO = (
    "evidencia_recall",
    "evidencia_mrr",
    "evidencia_perdida_no_corte",
    "precisao_contexto",
    "recall_fonte",
    "cobertura_factual",
    "aproveitamento",
    "sem_citacao",
    "citacoes_invalidas",
    "afirmacoes_citadas",
    "afirmacoes_sustentadas",
    "precisao_citacao",
    "ganho_reescrita",
    "recusa_do_modelo",
    "abstencao_indevida",
    "resposta_indevida",
    "premissa_corrigida",
    "pediu_esclarecimento",
)
MARGEM_EQUIVALENCIA = 0.05
"""Diferença de até 5 pontos é tratada como irrelevante na prática."""

CONFIANCA = 1 - 0.05 / len(METRICAS_PRINCIPAIS)
"""95% repartidos entre as métricas principais (Bonferroni), fixos mesmo se faltar alguma."""

MIN_GRUPOS_EQUIVALENCIA = 20
"""Com menos notas, não ver mudança diz pouco: `equivalente` vira `inconclusivo`."""

_REAMOSTRAS = 10_000
_MAX_ENUMERACAO = 14
_SEMENTE = 20261225
_Z_CONFIANCA = 2.394
_Z_PODER = 0.842


class RodadasIncompativeisError(ValueError):
    """Sinaliza rodadas que não mediram a mesma coisa."""


@dataclass(frozen=True)
class DiferencaMetrica:
    """Diferença de uma métrica entre as rodadas A e B, sempre como B menos A.

    Attributes:
        nome: Nome da métrica.
        principal: Se ela gera veredito.
        n: Perguntas pareadas em que a métrica se aplica nas duas rodadas.
        valor_a: Média na rodada A, sobre as perguntas pareadas.
        valor_b: Média na rodada B, sobre as perguntas pareadas.
        diferenca: ``valor_b - valor_a``.
        inferior: Limite inferior do intervalo da diferença.
        superior: Limite superior do intervalo da diferença.
        p_valor: Teste de aleatorização bilateral.
        veredito: Conclusão, ou ``None`` nas métricas de diagnóstico.
        perguntas_necessarias: Estimativa de perguntas para enxergar a margem com
            80% de poder, informada quando o resultado é inconclusivo por falta delas.
        exige_sustentacao: Se ``resposta_correta`` também cobrou apoio nas notas.
    """

    nome: str
    principal: bool
    n: int
    valor_a: float
    valor_b: float
    diferenca: float
    inferior: float
    superior: float
    p_valor: float
    veredito: Veredito | None = None
    perguntas_necessarias: int | None = None
    exige_sustentacao: bool = False


@dataclass(frozen=True)
class MudancaItem:
    """Pergunta cujo desfecho mudou entre certo e errado."""

    id: str
    categoria: str
    antes: str
    depois: str


@dataclass(frozen=True)
class Comparacao:
    """Resultado completo da comparação entre duas rodadas."""

    rodada_a: Rodada
    rodada_b: Rodada
    mudancas_configuracao: dict[str, tuple[Any, Any]]
    avisos: tuple[str, ...]
    metricas: tuple[DiferencaMetrica, ...]
    pioraram: tuple[MudancaItem, ...]
    melhoraram: tuple[MudancaItem, ...]


def _regra_sustentacao(rodada: Rodada) -> dict[str, Any] | None:
    """Juiz que pesa em ``resposta_correta``, ou ``None`` se ele não foi aprovado."""
    juiz = rodada.manifesto.get("juiz") or {}
    return juiz if juiz.get("aprovado") else None


def _mesmo_juiz(a: Rodada, b: Rodada) -> bool:
    """Notas de juízes ou cortes diferentes não se comparam."""
    campos = ("modelo", "digest", "instrucao", "corte")
    ja, jb = a.manifesto.get("juiz") or {}, b.manifesto.get("juiz") or {}
    return all(ja.get(c) == jb.get(c) for c in campos)


def _so_uma_sem_notas(a: Rodada, b: Rodada) -> bool:
    """Diz se a comparação é entre responder de memória e responder com as notas."""
    return usou_sem_notas(a) != usou_sem_notas(b)


def _filtrar_itens(rodada: Rodada, ids: set[str]) -> Rodada:
    """Deixa na rodada só as perguntas indicadas."""
    itens = [i for i in rodada.resumo["itens"] if i["id"] in ids]
    return replace(rodada, resumo=rodada.resumo | {"itens": itens})


def _conferir_compatibilidade(a: Rodada, b: Rodada) -> None:
    """Recusa rodadas de outro avaliador ou com perguntas ou corpus diferentes."""
    ma, mb = a.manifesto, b.manifesto
    for nome, manifesto in (("A", ma), ("B", mb)):
        versao = manifesto.get("versao_avaliador")
        if versao != VERSAO_AVALIADOR:
            raise RodadasIncompativeisError(
                f"A rodada {nome} foi gravada com a versão {versao or 'desconhecida'} do "
                f"avaliador, e a atual é a {VERSAO_AVALIADOR}. Rode tulioai eval de novo."
            )
    motivos = []
    for campo, chave, motivo in (
        ("dataset", "sha256", "conjunto de perguntas"),
        ("dataset", "parte", "parte do conjunto"),
        ("corpus", "sha256", "corpus indexado"),
    ):
        if ma.get(campo, {}).get(chave) != mb.get(campo, {}).get(chave):
            motivos.append(motivo)
    if (
        not _so_uma_sem_notas(a, b)
        and not motivos
        and {i["id"] for i in a.resumo["itens"]} != {i["id"] for i in b.resumo["itens"]}
    ):
        motivos.append("perguntas avaliadas")
    if _so_uma_sem_notas(a, b):
        if any(not r.manifesto["configuracao"].get("com_llm") for r in (a, b)):
            raise RodadasIncompativeisError(
                "A rodada sem as notas só se compara com uma que gerou respostas (--com-llm)."
            )
        if _regra_sustentacao(a) or _regra_sustentacao(b):
            raise RodadasIncompativeisError(
                "Uma das rodadas exige sustentação nas notas, e a outra respondeu sem elas. "
                "Use a rodada de antes de tulioai eval julgar --calibracao."
            )
    if _regra_sustentacao(a) != _regra_sustentacao(b):
        raise RodadasIncompativeisError(
            "Só uma das rodadas exige sustentação em resposta_correta, ou as calibrações são "
            "diferentes. Rode tulioai eval julgar nas duas com a mesma --calibracao."
        )
    if motivos:
        raise RodadasIncompativeisError(
            f"As rodadas não são comparáveis: diferem em {', '.join(motivos)}. "
            "Rode as duas de novo nas mesmas condições."
        )


def _listar_mudancas(a: Rodada, b: Rodada) -> dict[str, tuple[Any, Any]]:
    """Lista o que mudou de propósito entre as rodadas: código, modelos e configuração."""
    ma, mb = a.manifesto, b.manifesto
    mudancas: dict[str, tuple[Any, Any]] = {}
    if ma.get("commit") != mb.get("commit"):
        mudancas["commit"] = (ma.get("commit"), mb.get("commit"))
    for grupo in ("configuracao", "modelos"):
        padrao = VALOR_ANTES_DO_CAMPO if grupo == "configuracao" else {}
        ga, gb = padrao | ma.get(grupo, {}), padrao | mb.get(grupo, {})
        for chave in sorted(ga.keys() | gb.keys()):
            # Modelo ausente de um lado já aparece como mudança de configuração.
            if grupo == "modelos" and not (chave in ga and chave in gb):
                continue
            if ga.get(chave) != gb.get(chave):
                nome = f"pesos de {chave}" if grupo == "modelos" else chave
                mudancas[nome] = (ga.get(chave), gb.get(chave))
    return mudancas


def _listar_avisos(a: Rodada, b: Rodada, mudancas: dict[str, tuple[Any, Any]]) -> tuple[str, ...]:
    """Reúne ameaças à interpretação do resultado."""
    avisos = []
    causas = [m for m in mudancas if m not in ("com_llm", "repeticoes")]
    if _so_uma_sem_notas(a, b):
        avisos.append(
            "Uma das rodadas respondeu sem as notas: a comparação cobre só as perguntas em "
            "comum e o acerto dos fatos. Ignore os tempos."
        )
    if len(causas) > 1:
        avisos.append(
            f"Mudaram {len(causas)} coisas ao mesmo tempo ({', '.join(causas)}): "
            "não dá para atribuir a diferença a uma delas."
        )
    if a.manifesto.get("codigo_alterado") or b.manifesto.get("codigo_alterado"):
        avisos.append("Ao menos uma rodada usou código com mudança não commitada.")
    if a.manifesto.get("hardware") != b.manifesto.get("hardware"):
        avisos.append("Máquina ou versão do Python diferente entre as rodadas: ignore os tempos.")
    return tuple(avisos)


def _acerto_decisao(item: dict[str, Any], *, so_limiar: bool) -> float:
    """Acerto da decisão de responder; ``so_limiar`` ignora a recusa escrita pelo modelo."""
    limiar = float(not item["absteve"])
    metricas = {} if so_limiar else item["metricas"]
    if item["answerable"]:
        return float(metricas.get("respondeu", limiar))
    return 1 - float(metricas.get("resposta_indevida", limiar))


@dataclass(frozen=True)
class _Estrato:
    """Diferenças de um conjunto de perguntas, somadas por grupo.

    Perguntas sobre a mesma nota acertam e erram juntas. Tratá-las como independentes
    estreitaria o intervalo, por isso sorteio e troca acontecem por grupo inteiro.
    """

    somas: np.ndarray
    tamanhos: np.ndarray

    @property
    def n(self) -> int:
        """Quantidade de perguntas."""
        return int(self.tamanhos.sum())

    @property
    def variancia(self) -> float:
        """Variância por pergunta, já inflada pela dependência dentro do grupo."""
        media = self.somas.sum() / self.n
        return float(((self.somas - self.tamanhos * media) ** 2).sum() / self.n)


def _agrupar(diferencas: np.ndarray, grupos: Sequence[str] | None) -> _Estrato:
    """Soma as diferenças por grupo; sem grupos, cada pergunta é um."""
    if grupos is None:
        return _Estrato(diferencas, np.ones(len(diferencas)))
    posicoes = {grupo: i for i, grupo in enumerate(dict.fromkeys(grupos))}
    indices = [posicoes[g] for g in grupos]
    return _Estrato(np.bincount(indices, weights=diferencas), np.bincount(indices).astype(float))


def _estratos(
    nome: str, pares: Sequence[tuple[Any, Any]], *, so_limiar: bool = False
) -> list[list[tuple[str, float, float]]]:
    """Separa ``(grupo, A, B)`` por pergunta; ``decisao_certa`` pesa as duas classes igual."""
    if nome == "decisao_certa":
        classes = [
            [
                (
                    a.get("grupo") or a["id"],
                    _acerto_decisao(a, so_limiar=so_limiar),
                    _acerto_decisao(b, so_limiar=so_limiar),
                )
                for a, b in pares
                if a["answerable"] is r
            ]
            for r in (True, False)
        ]
        return classes if all(classes) else []
    valores = [
        (a.get("grupo") or a["id"], float(va), float(vb))
        for a, b in pares
        if (va := a["metricas"].get(nome)) is not None
        and (vb := b["metricas"].get(nome)) is not None
    ]
    return [valores] if valores else []


def _intervalo(estratos: Sequence[_Estrato], rng: np.random.Generator) -> tuple[float, float]:
    """Bootstrap pareado da média dos estratos, por grupo; devolve os limites do intervalo.

    Cada estrato recebe duas diferenças fictícias opostas, de tamanho ``sqrt(1/2)``.
    É o equivalente, para médias, da correção de Agresti e Min para pares binários:
    sem ela, poucas perguntas sem nenhuma mudança dariam um intervalo de largura zero.
    Os estratos são sorteados em separado, mesmo que uma nota apareça nos dois.
    """
    medias = np.zeros(_REAMOSTRAS)
    for estrato in estratos:
        somas = np.concatenate([estrato.somas, [math.sqrt(0.5), -math.sqrt(0.5)]])
        tamanhos = np.concatenate([estrato.tamanhos, [1.0, 1.0]])
        g = len(somas)
        sorteio = rng.integers(0, g, size=(_REAMOSTRAS, g))
        medias += somas[sorteio].sum(axis=1) / tamanhos[sorteio].sum(axis=1)
    medias /= len(estratos)
    cauda = (1 - CONFIANCA) / 2
    inferior, superior = np.quantile(medias, [cauda, 1 - cauda])
    return float(inferior), float(superior)


def _estimar_perguntas(estratos: Sequence[_Estrato]) -> int | None:
    """Estima quantas perguntas enxergariam a margem com 80% de poder.

    Mantém a variação observada, a proporção entre os estratos e as perguntas por nota:
    a amostra cresce com notas novas. As duas diferenças fictícias do intervalo entram uma
    vez só, porque não crescem com a amostra.

    Returns:
        Total de perguntas, ou ``None`` se a amostra atual já basta para a margem.
    """
    alvo = (MARGEM_EQUIVALENCIA / (_Z_CONFIANCA + _Z_PODER)) ** 2
    atual = sum(e.n for e in estratos)
    total = atual
    while True:
        variancia = 0.0
        for estrato in estratos:
            n = estrato.n * total / atual
            variancia += (estrato.variancia * n + 1) / (n + 2) ** 2
        if variancia / len(estratos) ** 2 <= alvo:
            return total if total > atual else None
        total += max(1, total // 100)


def _testar_aleatorizacao(estratos: Sequence[_Estrato], rng: np.random.Generator) -> float:
    """Teste bilateral que troca ao acaso qual rodada é A e qual é B em cada grupo.

    Com até 14 grupos diferentes, enumera todas as trocas. Para métrica sim ou não, com uma
    pergunta por grupo, isso coincide com o teste de McNemar exato.
    """
    contribuicoes = np.concatenate([e.somas / (e.n * len(estratos)) for e in estratos])
    contribuicoes = contribuicoes[contribuicoes != 0]
    m = len(contribuicoes)
    if m == 0:
        return 1.0
    observado = abs(float(contribuicoes.sum())) - 1e-12
    if m <= _MAX_ENUMERACAO:
        bits = (np.arange(2**m)[:, None] >> np.arange(m)) & 1
        return float((np.abs((1 - 2 * bits) @ contribuicoes) >= observado).mean())
    sinais = 1 - 2 * rng.integers(0, 2, size=(_REAMOSTRAS, m))
    extremos = int((np.abs(sinais @ contribuicoes) >= observado).sum())
    return (extremos + 1) / (_REAMOSTRAS + 1)


def decidir_veredito(inferior: float, superior: float) -> Veredito:
    """Aplica a regra da spec 010 ao intervalo da diferença, nesta ordem."""
    if inferior >= -MARGEM_EQUIVALENCIA and superior <= MARGEM_EQUIVALENCIA:
        return "equivalente"
    if inferior > 0:
        return "melhorou"
    if superior < 0:
        return "piorou"
    return "inconclusivo"


def comparar_valores(
    nome: str,
    estratos: Sequence[Sequence[tuple[float, float]]],
    grupos: Sequence[Sequence[str]] | None = None,
) -> DiferencaMetrica:
    """Compara valores pareados ``(A, B)`` de uma métrica.

    Args:
        nome: Nome da métrica, que define se há veredito.
        estratos: Conjuntos de pares; o resultado é a média das médias deles.
        grupos: Nota de origem de cada par, na mesma forma de ``estratos``. Sem ela, as
            perguntas são tratadas como independentes.

    Returns:
        Diferença com intervalo, teste e, nas métricas principais, veredito.
    """
    rng = np.random.default_rng(_SEMENTE)
    matrizes = [np.asarray(e, dtype=float) for e in estratos]
    diferencas = [
        _agrupar(m[:, 1] - m[:, 0], grupos[i] if grupos else None) for i, m in enumerate(matrizes)
    ]
    valor_a = float(np.mean([m[:, 0].mean() for m in matrizes]))
    valor_b = float(np.mean([m[:, 1].mean() for m in matrizes]))
    inferior, superior = _intervalo(diferencas, rng)
    n = sum(d.n for d in diferencas)
    principal = nome in METRICAS_PRINCIPAIS
    veredito = decidir_veredito(inferior, superior) if principal else None
    if veredito == "equivalente" and min(len(d.somas) for d in diferencas) < (
        MIN_GRUPOS_EQUIVALENCIA
    ):
        veredito = "inconclusivo"
    necessarias = _estimar_perguntas(diferencas) if veredito == "inconclusivo" else None
    return DiferencaMetrica(
        nome=nome,
        principal=principal,
        n=n,
        valor_a=valor_a,
        valor_b=valor_b,
        diferenca=valor_b - valor_a,
        inferior=inferior,
        superior=superior,
        p_valor=_testar_aleatorizacao(diferencas, rng),
        veredito=veredito,
        perguntas_necessarias=necessarias,
    )


def comparar_rodadas(a: Rodada, b: Rodada) -> Comparacao:
    """Compara duas rodadas pergunta a pergunta.

    Args:
        a: Rodada de referência.
        b: Rodada candidata; diferença positiva significa que ela é maior.

    Returns:
        ``Comparacao`` com métricas, avisos e perguntas que mudaram de lado.

    Raises:
        RodadasIncompativeisError: Se avaliador, perguntas ou corpus forem diferentes.
    """
    _conferir_compatibilidade(a, b)
    so_uma_sem_notas = _so_uma_sem_notas(a, b)
    if so_uma_sem_notas:
        comuns = {i["id"] for i in a.resumo["itens"]} & {i["id"] for i in b.resumo["itens"]}
        a, b = _filtrar_itens(a, comuns), _filtrar_itens(b, comuns)
    itens_b = {item["id"]: item for item in b.resumo["itens"]}
    pares = [(item, itens_b[item["id"]]) for item in a.resumo["itens"]]

    # Busca e resposta não se comparam entre si: sem geração, não há recusa do modelo.
    mesma_etapa = a.manifesto["configuracao"].get("com_llm") == b.manifesto["configuracao"].get(
        "com_llm"
    )
    omitidas = set() if mesma_etapa else {"abstencao_indevida", "resposta_indevida"}
    if not _mesmo_juiz(a, b):
        omitidas |= {"afirmacoes_sustentadas", "precisao_citacao"}
    if so_uma_sem_notas:
        # Quem responde de memória nunca se abstém: a decisão não teria sentido.
        omitidas |= {"decisao_certa", "abstencao_indevida", "resposta_indevida"}
    exige = _regra_sustentacao(a) is not None
    metricas = [
        replace(
            comparar_valores(
                nome,
                [[(va, vb) for _, va, vb in e] for e in estratos],
                [[grupo for grupo, _, _ in e] for e in estratos],
            ),
            exige_sustentacao=exige and nome == "resposta_correta",
        )
        for nome in (*METRICAS_PRINCIPAIS, *METRICAS_DIAGNOSTICO)
        if nome not in omitidas and (estratos := _estratos(nome, pares, so_limiar=not mesma_etapa))
    ]

    pioraram: list[MudancaItem] = []
    melhoraram: list[MudancaItem] = []
    for item_a, item_b in pares if mesma_etapa else ():
        antes, depois = item_a["desfecho"], item_b["desfecho"]
        if "sem_gabarito" in (antes, depois):
            continue
        if (antes in DESFECHOS_CERTOS) == (depois in DESFECHOS_CERTOS):
            continue
        mudanca = MudancaItem(item_a["id"], item_a["category"], antes, depois)
        (pioraram if antes in DESFECHOS_CERTOS else melhoraram).append(mudanca)

    mudancas = _listar_mudancas(a, b)
    return Comparacao(
        rodada_a=a,
        rodada_b=b,
        mudancas_configuracao=mudancas,
        avisos=_listar_avisos(a, b, mudancas),
        metricas=tuple(metricas),
        pioraram=tuple(pioraram),
        melhoraram=tuple(melhoraram),
    )


def intervalo_wilson(acertos: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalo de Wilson para uma proporção, que não sai de [0, 1] com poucos casos."""
    if total <= 0:
        raise ValueError("O total deve ser positivo.")
    p = acertos / total
    denominador = 1 + z**2 / total
    centro = (p + z**2 / (2 * total)) / denominador
    raio = z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2)) / denominador
    return max(0.0, centro - raio), min(1.0, centro + raio)


def curva_risco_cobertura(itens: Sequence[dict[str, Any]]) -> list[tuple[float, float, float]]:
    """Calcula risco e cobertura para cada limiar possível de abstenção.

    Cobertura é a fração das perguntas que seriam respondidas. Risco é a fração, entre as
    respondidas, sem resposta nas notas ou com evidência incompleta. Pergunta sem score nunca
    é respondida, mas conta no total.

    Returns:
        Lista de ``(limiar, cobertura, risco)``, do limiar mais alto ao mais baixo. Vazia se
        nenhuma pergunta respondível tiver evidência anotada.
    """
    if not any(i["metricas"].get("evidencia_completa") is not None for i in itens):
        return []
    casos = [
        (i["melhor_score"], not i["answerable"] or i["metricas"]["evidencia_completa"] < 1)
        for i in itens
        if not i["answerable"] or i["metricas"].get("evidencia_completa") is not None
    ]
    pontos = []
    for limiar in sorted({s for s, _ in casos if s is not None}, reverse=True):
        erros = [erro for score, erro in casos if score is not None and score >= limiar]
        pontos.append((limiar, len(erros) / len(casos), sum(erros) / len(erros)))
    return pontos
