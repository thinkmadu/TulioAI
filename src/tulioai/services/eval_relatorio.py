"""Relatório de uma comparação: texto do terminal, Markdown e gráficos SVG."""

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from html import escape
from pathlib import Path
from typing import Any

from tulioai.services.eval_calibracao import corrigir_taxa
from tulioai.services.eval_comparacao import (
    CONFIANCA,
    MARGEM_EQUIVALENCIA,
    Comparacao,
    DiferencaMetrica,
    curva_risco_cobertura,
    intervalo_wilson,
)
from tulioai.services.eval_rodada import Rodada
from tulioai.services.eval_service import DESFECHOS_CERTOS, ROTULO_SUSTENTADA, ROTULOS

_AZUL, _LARANJA, _AQUA, _AMARELO = "#257de0", "#f47230", "#00b894", "#f2a600"
_FUNDO, _TINTA, _TINTA_FRACA, _GRADE = "#ffffff", "#191919", "#666666", "#e2e2e2"
_RE_HASH = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_LARGURA = 720
_LARGURA_CARACTERE = 6.6

_ROTULOS_DESFECHO = {
    "correta": "Correta",
    "incompleta": "Faltou fato",
    "sem_sustentacao": "Afirmou sem apoio",
    "evidencia_completa": "Achou tudo",
    "evidencia_incompleta": "Faltou evidência",
    "abstencao_indevida": "Absteve-se sem motivo",
    "sem_gabarito": "Sem gabarito",
    "abstencao_correta": "Absteve-se certo",
    "premissa_corrigida": "Corrigiu a premissa",
    "pediu_esclarecimento": "Pediu esclarecimento",
    "resposta_indevida": "Respondeu sem ter base",
}
_CORES_DESFECHO = {
    "correta": _AZUL,
    "evidencia_completa": _AZUL,
    "incompleta": _LARANJA,
    "sem_sustentacao": _AMARELO,
    "evidencia_incompleta": _LARANJA,
    "abstencao_indevida": _AQUA,
    "sem_gabarito": _AMARELO,
    "abstencao_correta": _AZUL,
    "premissa_corrigida": _AQUA,
    "pediu_esclarecimento": _AMARELO,
    "resposta_indevida": _LARANJA,
}
_ETAPAS = {
    "embedding": "Vetor da pergunta",
    "busca": "Busca",
    "reranker": "Reordenação",
    "geracao": "Geração",
}


_AVISO_ETAPAS = (
    "Os desfechos por pergunta não foram comparados: só uma das rodadas gerou respostas."
)


def _numero(valor: float, casas: int = 1, *, sinal: bool = False) -> str:
    """Formata número com vírgula decimal e sinal de menos tipográfico."""
    arredondado = round(valor, casas) + 0.0
    texto = f"{arredondado:{'+' if sinal and arredondado else ''}.{casas}f}"
    return texto.replace("-", "−").replace(".", ",")


def _porcento(valor: float) -> str:
    return f"{_numero(valor * 100)}%"


def _pontos(valor: float, *, sinal: bool = True) -> str:
    return _numero(valor * 100, sinal=sinal)


def _rotulo(metrica: DiferencaMetrica) -> str:
    if metrica.exige_sustentacao:
        return ROTULO_SUSTENTADA
    return ROTULOS.get(metrica.nome, metrica.nome)


def _faixa(metrica: DiferencaMetrica) -> str:
    return f"{_pontos(metrica.inferior)} a {_pontos(metrica.superior)}"


def _principais(comparacao: Comparacao) -> list[DiferencaMetrica]:
    return [m for m in comparacao.metricas if m.principal]


def descrever_veredito(metrica: DiferencaMetrica) -> str:
    """Escreve em uma frase o veredito, a diferença, o intervalo e o tamanho da amostra."""
    frase = (
        f"{_rotulo(metrica)}: {metrica.veredito} "
        f"({_porcento(metrica.valor_a)} para {_porcento(metrica.valor_b)}, diferença de "
        f"{_pontos(metrica.diferenca)} pontos, intervalo de {_faixa(metrica)}, "
        f"{metrica.n} perguntas)"
    )
    if metrica.perguntas_necessarias is not None:
        frase += (
            f"; seriam necessárias cerca de {metrica.perguntas_necessarias} perguntas "
            f"para enxergar {_pontos(MARGEM_EQUIVALENCIA, sinal=False)} pontos"
        )
    return frase + "."


def _mesma_etapa(a: Rodada, b: Rodada) -> bool:
    """Diz se as duas rodadas geraram respostas ou se as duas só buscaram."""
    com_llm_a, com_llm_b = (r.manifesto["configuracao"].get("com_llm") for r in (a, b))
    return com_llm_a == com_llm_b


def formatar_comparacao(comparacao: Comparacao) -> str:
    """Resume a comparação para o terminal: vereditos, avisos e perguntas que pioraram."""
    linhas = [descrever_veredito(m) for m in _principais(comparacao)]
    if not linhas:
        linhas.append("Nenhuma métrica principal pôde ser comparada nestas rodadas.")
    linhas += [f"Aviso: {aviso}" for aviso in comparacao.avisos]
    if not _mesma_etapa(comparacao.rodada_a, comparacao.rodada_b):
        return "\n".join([*linhas, _AVISO_ETAPAS])
    linhas.append(
        f"Perguntas que passaram a errar: {len(comparacao.pioraram)}; "
        f"que passaram a acertar: {len(comparacao.melhoraram)}."
    )
    linhas += [f"  {m.id} ({m.categoria}): {m.antes} -> {m.depois}" for m in comparacao.pioraram]
    return "\n".join(linhas)


def _texto(
    x: float, y: float, texto: str, *, cor: str = _TINTA, ancora: str = "start", extra: str = ""
) -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" fill="{cor}" text-anchor="{ancora}" {extra}>'
        f"{escape(texto)}</text>"
    )


def _linha(x1: float, y1: float, x2: float, y2: float, cor: str = _GRADE, extra: str = "") -> str:
    return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{cor}" {extra}/>'


def _svg(altura: float, titulo: str, subtitulo: str, corpo: Sequence[str]) -> str:
    """Monta o SVG com fundo sólido, para ser legível nos temas claro e escuro."""
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_LARGURA} {altura:.0f}" '
            f'width="{_LARGURA}" height="{altura:.0f}" role="img" '
            f'font-family="system-ui, sans-serif" font-size="12">',
            f"<title>{escape(titulo)}</title>",
            f'<rect width="100%" height="100%" fill="{_FUNDO}"/>',
            _texto(16, 26, titulo, extra='font-size="15" font-weight="600"'),
            _texto(16, 45, subtitulo, cor=_TINTA_FRACA),
            *corpo,
            "</svg>",
            "",
        ]
    )


def _legenda(itens: Sequence[tuple[str, str]], x: float, y: float) -> list[str]:
    corpo = []
    for nome, cor in itens:
        corpo.append(f'<rect x="{x:.1f}" y="{y - 9:.1f}" width="10" height="10" fill="{cor}"/>')
        corpo.append(_texto(x + 15, y, nome, cor=_TINTA_FRACA))
        x += 15 + len(nome) * _LARGURA_CARACTERE + 18
    return corpo


def _com_gabarito(rodada: Rodada) -> list[dict[str, Any]]:
    """Perguntas cujo desfecho dá para julgar.

    A abstenção numa pergunta sem gabarito também sai: se só os erros dela contassem, o
    acerto pareceria menor do que é.
    """
    return [
        i
        for i in rodada.resumo["itens"]
        if not i["answerable"]
        or any(i["metricas"].get(m) is not None for m in ("resposta_correta", "evidencia_completa"))
    ]


def desenhar_desfechos(a: Rodada, b: Rodada) -> str:
    """Barras empilhadas do que aconteceu com as perguntas, em A e em B."""
    x0, x1 = 60.0, _LARGURA - 24.0
    corpo: list[str] = []
    y = 74.0
    for respondivel, titulo in ((True, "A nota tem a resposta"), (False, "A nota não tem")):
        contagens = [
            Counter(i["desfecho"] for i in r.resumo["itens"] if i["answerable"] is respondivel)
            for r in (a, b)
        ]
        presentes = [d for d in _ROTULOS_DESFECHO if any(c[d] for c in contagens)]
        if not presentes:
            continue
        total = sum(contagens[0].values())
        corpo.append(_texto(16, y, f"{titulo} ({total} perguntas)", extra='font-weight="600"'))
        corpo += _legenda(
            [(_ROTULOS_DESFECHO[d], _CORES_DESFECHO[d]) for d in presentes], 16, y + 20
        )
        y += 34
        for nome, contagem in zip("AB", contagens, strict=True):
            corpo.append(_texto(16, y + 17, nome, extra='font-weight="600"'))
            x = x0
            for desfecho in presentes:
                largura = contagem[desfecho] / total * (x1 - x0)
                if not largura:
                    continue
                corpo.append(
                    f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(largura - 2, 1):.1f}" '
                    f'height="24" fill="{_CORES_DESFECHO[desfecho]}"/>'
                )
                rotulo = str(contagem[desfecho])
                if largura >= 26:
                    # Pílula clara: o texto não depende do contraste com a cor da barra.
                    meia = len(rotulo) * 3.6 + 5
                    centro = x + largura / 2 - 1
                    corpo.append(
                        f'<rect x="{centro - meia:.1f}" y="{y + 4:.1f}" width="{2 * meia:.1f}" '
                        f'height="16" rx="3" fill="{_FUNDO}"/>'
                    )
                    corpo.append(_texto(centro, y + 16.5, rotulo, ancora="middle"))
                x += largura
            y += 32
        y += 24
    julgadas = [_com_gabarito(r) for r in (a, b)]
    certos = [sum(i["desfecho"] in DESFECHOS_CERTOS for i in itens) for itens in julgadas]
    totais = [len(itens) for itens in julgadas]
    if totais[0] == totais[1]:
        resumo = f"{certos[0]} em A e {certos[1]} em B, de {totais[0]}"
    else:
        resumo = f"{certos[0]} de {totais[0]} em A e {certos[1]} de {totais[1]} em B"
    return _svg(
        y - 8,
        f"Perguntas com desfecho certo: {resumo}",
        "Número de perguntas por desfecho; azul é sempre o desfecho certo",
        corpo,
    )


def desenhar_diferencas(metricas: Sequence[DiferencaMetrica]) -> str:
    """Diferenças B menos A com intervalo, margem de equivalência e linha no zero."""
    x0, x1 = 170.0, _LARGURA - 130.0
    limite = max(
        [abs(v) * 100 for m in metricas for v in (m.inferior, m.superior)]
        + [2 * MARGEM_EQUIVALENCIA * 100]
    )
    passo = next(p for p in (5, 10, 20, 25, 50) if limite / p <= 4 or p == 50)
    limite = passo * -(-limite // passo)

    def px(pontos: float) -> float:
        return x0 + (pontos + limite) / (2 * limite) * (x1 - x0)

    topo, base = 66.0, 66.0 + 44 * len(metricas)
    margem = MARGEM_EQUIVALENCIA * 100
    corpo = [
        f'<rect x="{px(-margem):.1f}" y="{topo:.1f}" width="{px(margem) - px(-margem):.1f}" '
        f'height="{base - topo:.1f}" fill="#f1f1f1"/>'
    ]
    marca = -limite
    while marca <= limite:
        cor = _TINTA_FRACA if marca == 0 else _GRADE
        corpo.append(_linha(px(marca), topo, px(marca), base, cor))
        corpo.append(
            _texto(
                px(marca),
                base + 16,
                _numero(marca, 0, sinal=True),
                cor=_TINTA_FRACA,
                ancora="middle",
            )
        )
        marca += passo
    for i, m in enumerate(metricas):
        y = topo + 22 + 44 * i
        corpo.append(_texto(16, y + 4, _rotulo(m)))
        corpo.append(
            _linha(
                px(m.inferior * 100),
                y,
                px(m.superior * 100),
                y,
                _AZUL,
                'stroke-width="2" stroke-linecap="round"',
            )
        )
        corpo.append(
            f'<circle cx="{px(m.diferenca * 100):.1f}" cy="{y:.1f}" r="5" fill="{_AZUL}" '
            f'stroke="{_FUNDO}" stroke-width="2"/>'
        )
        corpo.append(_texto(x1 + 14, y - 2, m.veredito or "", extra='font-weight="600"'))
        corpo.append(_texto(x1 + 14, y + 13, f"{_pontos(m.diferenca)} pontos", cor=_TINTA_FRACA))
    corpo.append(
        _texto(
            (x0 + x1) / 2,
            base + 34,
            "Diferença em pontos percentuais (B menos A)",
            cor=_TINTA_FRACA,
            ancora="middle",
        )
    )
    contagem = Counter(m.veredito for m in metricas)
    titulo = "B contra A: " + ", ".join(f"{v} em {n}" for v, n in contagem.most_common())
    return _svg(
        base + 46,
        titulo,
        f"Ponto: diferença medida. Linha: intervalo de {_porcento(CONFIANCA)}. "
        "Faixa cinza: diferença irrelevante",
        corpo,
    )


def desenhar_risco_cobertura(a: Rodada, b: Rodada) -> str | None:
    """Curva do erro contra a fração respondida, com o limiar atual marcado.

    Returns:
        SVG, ou ``None`` se as rodadas não tiverem perguntas com evidência anotada.
    """
    curvas = [curva_risco_cobertura(r.resumo["itens"]) for r in (a, b)]
    if not all(curvas):
        return None
    limiares = [r.manifesto["configuracao"]["min_relevance_score"] for r in (a, b)]
    mesma_curva = curvas[0] == curvas[1]
    iguais = mesma_curva and limiares[0] == limiares[1]
    x0, x1, y0, y1 = 64.0, _LARGURA - 40.0, 96.0, 330.0
    teto = max(risco for curva in curvas for _, _, risco in curva)
    teto = min(1.0, max(0.2, -(-teto * 10 // 1) / 10))

    def px(cobertura: float) -> float:
        return x0 + cobertura * (x1 - x0)

    def py(risco: float) -> float:
        return y1 - risco / teto * (y1 - y0)

    if iguais:
        nomes = ["A e B (iguais)"]
    elif mesma_curva:
        nomes = ["A e B (mesma curva), limiar de A", "Limiar de B"]
    else:
        nomes = ["Rodada A", "Rodada B"]
    corpo = _legenda(list(zip(nomes, (_AZUL, _LARANJA), strict=False)), 16, 68)
    for i in range(5):
        risco, cobertura = teto * i / 4, i / 4
        corpo.append(_linha(x0, py(risco), x1, py(risco)))
        corpo.append(
            _texto(
                x0 - 8, py(risco) + 4, _numero(risco * 100, 0) + "%", cor=_TINTA_FRACA, ancora="end"
            )
        )
        corpo.append(
            _texto(
                px(cobertura),
                y1 + 18,
                _numero(cobertura * 100, 0) + "%",
                cor=_TINTA_FRACA,
                ancora="middle",
            )
        )
    pontos_atuais = []
    for nome, limiar, curva, cor in zip("AB", limiares, curvas, (_AZUL, _LARANJA), strict=True):
        if iguais and nome == "B":
            break
        pontos = " ".join(f"{px(c):.1f},{py(r):.1f}" for _, c, r in curva)
        if nome == "A" or not mesma_curva:
            corpo.append(
                f'<polyline points="{pontos}" fill="none" stroke="{cor}" stroke-width="2"/>'
            )
        atuais = [(c, r) for score, c, r in curva if score >= limiar]
        if not atuais:
            pontos_atuais.append(f"nenhuma resposta em {'A e B' if iguais else nome}")
        else:
            c, r = atuais[-1]
            pontos_atuais.append(f"{_porcento(r)} em {'A e B' if iguais else nome}")
            corpo.append(
                f'<circle cx="{px(c):.1f}" cy="{py(r):.1f}" r="6" fill="{cor}" '
                f'stroke="{_FUNDO}" stroke-width="2"/>'
            )
    corpo.append(
        _texto(
            (x0 + x1) / 2,
            y1 + 38,
            "Perguntas respondidas (cobertura)",
            cor=_TINTA_FRACA,
            ancora="middle",
        )
    )
    titulo = "Risco no limiar atual: " + " e ".join(pontos_atuais)
    return _svg(
        y1 + 50,
        titulo,
        "Risco: parte das respondidas sem base nas notas ou com evidência incompleta. "
        "Círculo: limiar atual",
        corpo,
    )


def desenhar_qualidade_tempo(a: Rodada, b: Rodada, metrica: DiferencaMetrica) -> str | None:
    """Qualidade contra tempo mediano por pergunta, um ponto por rodada."""
    casos = []
    for nome, rodada, cor in (("A", a, _AZUL), ("B", b, _LARANJA)):
        valor = rodada.resumo["metricas"].get(metrica.nome)
        tempo = rodada.resumo["tempos"].get("total", {}).get("p50")
        if valor is None or tempo is None:
            return None
        casos.append((nome, cor, float(tempo), float(valor)))
    x0, x1, y0, y1 = 64.0, _LARGURA - 60.0, 70.0, 270.0
    maximo = max(tempo for _, _, tempo, _ in casos) * 1.15 or 1.0
    corpo = []
    for i in range(5):
        x, y = x0 + (x1 - x0) * i / 4, y1 - (y1 - y0) * i / 4
        corpo.append(_linha(x0, y, x1, y))
        corpo.append(_texto(x0 - 8, y + 4, f"{25 * i}%", cor=_TINTA_FRACA, ancora="end"))
        corpo.append(
            _texto(
                x,
                y1 + 18,
                _numero(maximo * i / 4, 2 if maximo < 4 else 0),
                cor=_TINTA_FRACA,
                ancora="middle",
            )
        )
    for i, (nome, cor, tempo, valor) in enumerate(casos):
        cx, cy = x0 + tempo / maximo * (x1 - x0), y1 - valor * (y1 - y0)
        corpo.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6" fill="{cor}" '
            f'stroke="{_FUNDO}" stroke-width="2"/>'
        )
        # Rótulos em lados opostos do ponto, para não se sobreporem.
        corpo.append(
            _texto(cx, cy + (20 if i else -12), nome, ancora="middle", extra='font-weight="600"')
        )
    corpo.append(
        _texto(
            (x0 + x1) / 2,
            y1 + 38,
            "Tempo mediano por pergunta (segundos)",
            cor=_TINTA_FRACA,
            ancora="middle",
        )
    )
    (_, _, ta, _), (_, _, tb, _) = casos
    return _svg(
        y1 + 50,
        f"Tempo mediano por pergunta: {_numero(ta, 2)} s em A e {_numero(tb, 2)} s em B",
        f"Eixo vertical: {_rotulo(metrica).lower()}",
        corpo,
    )


def _tabela(cabecalho: Sequence[str], linhas: Sequence[Sequence[str]]) -> list[str]:
    return [
        "| " + " | ".join(cabecalho) + " |",
        "|" + "---|" * len(cabecalho),
        *("| " + " | ".join(linha) + " |" for linha in linhas),
        "",
    ]


def _proporcao(itens: Sequence[Mapping[str, Any]]) -> str:
    if not itens:
        return "sem gabarito"
    acertos = sum(i["desfecho"] in DESFECHOS_CERTOS for i in itens)
    inferior, superior = intervalo_wilson(acertos, len(itens))
    faixa = f"{_numero(inferior * 100, 0)}% a {_numero(superior * 100, 0)}%"
    return f"{acertos}/{len(itens)} ({faixa})"


def _valor(valor: Any) -> str:
    if isinstance(valor, bool):
        return "sim" if valor else "não"
    if valor is None:
        return "ausente"
    texto = str(valor)
    return f"`{texto[:12]}`" if _RE_HASH.fullmatch(texto) else f"`{texto}`"


def _secao_tempos(a: Rodada, b: Rodada) -> list[str]:
    linhas = []
    for etapa in (*_ETAPAS, "total"):
        ta, tb = (r.resumo["tempos"].get(etapa) for r in (a, b))
        if ta or tb:
            linhas.append(
                [_ETAPAS.get(etapa, "Total")]
                + [
                    f"{_numero(t['p50'], 2)} / {_numero(t['p95'], 2)}" if t else "não rodou"
                    for t in (ta, tb)
                ]
            )
    return _tabela(["Etapa (mediana / p95, em segundos)", "A", "B"], linhas)


def _secao_mudancas(comparacao: Comparacao) -> list[str]:
    linhas = ["## Perguntas que mudaram", ""]
    if not _mesma_etapa(comparacao.rodada_a, comparacao.rodada_b):
        return [*linhas, _AVISO_ETAPAS, ""]
    for titulo, mudancas in (
        ("Passaram a errar", comparacao.pioraram),
        ("Passaram a acertar", comparacao.melhoraram),
    ):
        linhas += [f"### {titulo}", ""]
        if not mudancas:
            linhas += ["Nenhuma.", ""]
            continue
        linhas += _tabela(
            ["Pergunta", "Categoria", "Antes", "Depois"],
            [
                [
                    f"`{m.id}`",
                    f"`{m.categoria}`",
                    _ROTULOS_DESFECHO[m.antes],
                    _ROTULOS_DESFECHO[m.depois],
                ]
                for m in mudancas
            ],
        )
    return linhas


def _secao_manifesto(comparacao: Comparacao) -> list[str]:
    a, b = comparacao.rodada_a.manifesto, comparacao.rodada_b.manifesto
    campos = [
        ("Data", "data"),
        ("Versão", "versao"),
        ("Commit", "commit"),
        ("Código com mudança não commitada", "codigo_alterado"),
    ]
    linhas = [[titulo, _valor(a.get(c)), _valor(b.get(c))] for titulo, c in campos]
    for grupo in ("configuracao", "modelos", "hardware"):
        ga, gb = a.get(grupo, {}), b.get(grupo, {})
        linhas += [
            [f"`{c}`", _valor(ga.get(c)), _valor(gb.get(c))] for c in dict.fromkeys([*ga, *gb])
        ]
    dataset, corpus = a["dataset"], a["corpus"]
    return [
        "## Manifesto",
        "",
        f"Conjunto `{dataset['nome']}` ({_valor(dataset['sha256'])}), parte "
        f"{dataset['parte'] or 'completa'}, sobre {corpus['notas']} notas "
        f"({_valor(corpus['sha256'])}). Avaliador versão {a['versao_avaliador']}.",
        "",
        *_tabela(["Campo", "A", "B"], linhas),
    ]


def _descrever_sustentacao(a: Rodada, b: Rodada) -> list[str]:
    """Diz se a sustentação foi medida, se pesa no veredito e qual é a taxa corrigida."""
    juizes = [r.manifesto.get("juiz") or {} for r in (a, b)]
    if not all(j.get("completo") for j in juizes):
        return ["A sustentação das afirmações nas notas não foi medida nas duas rodadas."]
    if not all(j.get("aprovado") for j in juizes):
        return [
            "A sustentação foi estimada por um juiz sem calibração aprovada: é indício para "
            "leitura humana e não entra em nenhum veredito."
        ]
    frases = ["`resposta_correta` exige todos os fatos e nenhuma afirmação sem apoio nas notas."]
    for nome, rodada, juiz in zip("AB", (a, b), juizes, strict=True):
        calibracao = juiz["calibracao"]
        if taxa := corrigir_taxa(rodada.resumo["itens"], juiz["corte"], calibracao):
            valor, inferior, superior = taxa
            frases.append(
                f"Afirmações sustentadas em {nome}, já corrigidas pelos erros do juiz: "
                f"{_porcento(valor)} (de {_porcento(inferior)} a {_porcento(superior)}). O juiz "
                f"reconhece {_porcento(calibracao['sensibilidade'])} das sustentadas e barra "
                f"{_porcento(calibracao['especificidade'])} das não sustentadas."
            )
    return frases


def montar_relatorio(comparacao: Comparacao, prefixo: str) -> tuple[str, dict[str, str]]:
    """Monta o relatório em Markdown e os gráficos que ele referencia.

    Args:
        comparacao: Resultado de ``comparar_rodadas``.
        prefixo: Início do nome dos arquivos SVG, gravados ao lado do Markdown.

    Returns:
        Texto Markdown e mapa de nome de arquivo para conteúdo SVG.
    """
    a, b = comparacao.rodada_a, comparacao.rodada_b
    principais = _principais(comparacao)
    graficos: dict[str, str] = {}

    def imagem(nome: str, descricao: str, svg: str | None) -> list[str]:
        if svg is None:
            return []
        arquivo = f"{prefixo}-{nome}.svg"
        graficos[arquivo] = svg
        return [f"![{descricao}]({arquivo})", ""]

    linhas = ["# Comparação de rodadas de avaliação", "", "## Veredito", ""]
    linhas += [f"- {descrever_veredito(m)}" for m in principais] or [
        "Nenhuma métrica principal pôde ser comparada nestas rodadas."
    ]
    linhas.append("")
    if comparacao.mudancas_configuracao:
        linhas += ["O que mudou de A para B:", ""]
        linhas += [
            f"- `{nome}`: {_valor(antes)} para {_valor(depois)}"
            for nome, (antes, depois) in comparacao.mudancas_configuracao.items()
        ]
        linhas.append("")
    linhas += [f"> **Aviso:** {aviso}\n" for aviso in comparacao.avisos]

    linhas += ["## O que aconteceu com cada pergunta", ""]
    linhas += imagem("desfechos", "Desfechos das perguntas em A e B", desenhar_desfechos(a, b))

    linhas += ["## Diferenças", ""]
    if principais:
        linhas += imagem("diferencas", "Diferenças com intervalo", desenhar_diferencas(principais))
    linhas += _tabela(
        ["Métrica", "A", "B", "Diferença", "Intervalo", "p", "n", "Veredito"],
        [
            [
                _rotulo(m),
                _porcento(m.valor_a),
                _porcento(m.valor_b),
                _pontos(m.diferenca),
                _faixa(m),
                _numero(m.p_valor, 3),
                str(m.n),
                f"`{m.veredito}`" if m.veredito else "diagnóstico",
            ]
            for m in comparacao.metricas
        ],
    )

    if _mesma_etapa(a, b):
        linhas += [
            "## Por categoria",
            "",
            "Desfechos certos e intervalo de Wilson de 95%. "
            "São poucos casos por linha: serve para achar onde olhar, não para concluir.",
            "",
        ]
        categorias = sorted({i["category"] for i in a.resumo["itens"]})
        linhas += _tabela(
            ["Categoria", "A", "B"],
            [
                [f"`{c}`"]
                + [_proporcao([i for i in _com_gabarito(r) if i["category"] == c]) for r in (a, b)]
                for c in categorias
            ],
        )

    curva = desenhar_risco_cobertura(a, b)
    if curva:
        linhas += ["## Quando responder", ""]
        linhas += imagem("risco-cobertura", "Curva de risco e cobertura", curva)

    linhas += ["## Qualidade contra tempo", ""]
    if principais:
        qualidade = next((m for m in principais if m.nome == "resposta_correta"), principais[0])
        linhas += imagem(
            "tempo", "Qualidade contra tempo", desenhar_qualidade_tempo(a, b, qualidade)
        )
    linhas += _secao_tempos(a, b)
    linhas += _secao_mudancas(comparacao)
    linhas += [
        "## Limites",
        "",
        "- As conclusões valem para este conjunto de perguntas e estas notas, não para "
        "qualquer base.",
        "- `inconclusivo` não quer dizer igual: quer dizer que a amostra não permite saber.",
        *(f"- {frase}" for frase in _descrever_sustentacao(a, b)),
        "",
    ]
    linhas += _secao_manifesto(comparacao)
    return "\n".join(linhas).rstrip() + "\n", graficos


def gravar_relatorio(comparacao: Comparacao, destino: Path) -> list[Path]:
    """Grava o relatório e os gráficos na mesma pasta.

    Args:
        comparacao: Resultado de ``comparar_rodadas``.
        destino: Caminho do arquivo Markdown.

    Returns:
        Arquivos gravados, com o Markdown em primeiro lugar.
    """
    texto, graficos = montar_relatorio(comparacao, destino.stem)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(texto, encoding="utf-8")
    gravados = [destino]
    for nome, svg in graficos.items():
        caminho = destino.parent / nome
        caminho.write_text(svg, encoding="utf-8")
        gravados.append(caminho)
    return gravados
