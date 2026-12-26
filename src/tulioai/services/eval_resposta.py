"""Leitura de uma resposta gerada: afirmações, citações e recusa do modelo, sem usar modelo."""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from tulioai.core.entities import Fonte
from tulioai.services.citacoes import remover_citacoes, substituir_citacoes, validar_citacoes
from tulioai.services.citacoes_por_numero import MARCADOR_DE_LINHA, RE_CERCA

_RE_MARCADOR = re.compile(MARCADOR_DE_LINHA)
_RE_SEPARADOR_TABELA = re.compile(r"^(?=[^|]*\|)(?=[^-]*-)[\s:|-]+$")
_RE_TITULO_OU_LINHA = re.compile(r"^(?:\s*#{1,6}\s|\s*[-*_]{3,}\s*$|(?=[^|]*\|)[\s:|-]+$)")
# Fim de frase: pontuação seguida de espaço e de começo de frase. "p. ex. x" e "3.5" não quebram.
_RE_FIM_FRASE = re.compile(
    r"(?<=[.!?])(?<!\b[A-Za-z]\.)(?<!\b(?:Dr|Sr|ex|Ex|nº|Eq)\.)(?<!\b(?:Dra|Sra|Fig|art)\.)(?<!\bProf\.)[*_)\"”]*\s+(?=[*_(\"“`]*[A-ZÀ-Ý0-9])"
)
_RE_PONTO_ANTES_DA_VAGA = re.compile(r"([.!?])((?:[ \t]*\ue000\d+\ue001)+)")
_RE_VAGA = re.compile(r"\ue000(\d+)\ue001")
# O modelo às vezes cita pelo número do bloco ("[nota 1]", '[nota id="1"]', "[1]") ou sem o
# arquivo ("[nota > Seção]"). Vários números só contam com a palavra "nota": "[0, 1]" sozinho é
# intervalo ou lista de dados. Colado a uma palavra, como em "v[0]", o número é índice.
_RE_CITACAO_POR_NUMERO = re.compile(
    r"(?i)\[(?:notas?\s*(?:>|(?:id\s*=\s*)?[\"']?\d)[^\[\]\n]*\]|(?<![\w)\]]\[)\d{1,2}\](?:\[\d{1,2}\])*)(?!\()"
)
_RE_CODIGO_EM_LINHA = re.compile(r"`[^`\n]*`")
_MIN_PALAVRAS = 3

_ALVO = r"(?:notas?|contexto|material|trechos?|textos?|documentos?|informac\w+|evidencias?)"
_NEGACAO_SOBRE_NOTA = (
    r"nao (?:\w+ )?(?:cont\w+|menciona\w*|traz\w*|inform\w+|apresenta\w*|abord\w+|"
    r"especific\w+|fornec\w+|tra(?:ta|z)\w*|descrev\w+|bast\w+|cobr\w+|explic\w+|discut\w+|"
    r"inclu\w+|cit\w+|diz\w*|fala\w*|define\w*|sao suficientes|e suficiente|permite\w*|"
    r"possu\w+|tem|ha|detalh\w+|indic\w+)"
)
_RE_RECUSA = re.compile(
    rf"\b{_ALVO}\b[^.!?]{{0,80}}?\b{_NEGACAO_SOBRE_NOTA}\b"
    rf"|\bnao (?:ha|encontrei|existem?|foi encontrad\w+|foram encontrad\w+|consta\w*|localizei)\b"
    rf"[^.!?]{{0,80}}?\b{_ALVO}\b"
    r"|\bnao (?:e possivel|posso|consigo|sei|da para) (?:\w+ ){0,3}?"
    r"(?:respond\w+|determin\w+|afirm\w+|inform\w+|dizer|"
    r"explic\w+|descrev\w+|detalh\w+|estim\w+)\b"
)
_VERBO_DE_PEDIDO = (
    r"(?:especifi\w+|esclare\w+|fornec\w+|inform\w+|indi(?:que|car)|dizer|diga|"
    r"detalh\w+|expli(?:que|car) melhor|reformul\w+)"
)
_RE_PEDIDO = re.compile(
    rf"\b(?:por favor|preciso que voce)\b[^.!?]{{0,40}}?\b{_VERBO_DE_PEDIDO}\b"
    rf"|\b(?:poderia|pode|consegue)\b[^.!?]{{0,20}}?\b{_VERBO_DE_PEDIDO}\b[^.!]*\?"
    r"|\b(?:preciso de|dar|de|forneca|fornecer) mais (?:contexto|detalhes|informac\w+)\b"
    r"|\bvoce (?:se refere|quer dizer|(?:quer|gostaria de) saber|esta falando|fala|"
    r"esta perguntando)\b[^.!]*\?"
    r"|\bnao (?:ficou|esta) clar[oa]\b|\bnao (?:entendi|compreendi)\b"
    r"|\b(?:pergunta|frase|pedido)\b[^.!?]{0,60}?\b(?:vag[oa]|ambigu[oa]|incomplet[oa])\b"
)
_RE_FIM_ORACAO = re.compile(r"\n|[:;]\s")


@dataclass(frozen=True)
class Afirmacao:
    """Frase ou item de lista da resposta, que pode ser conferido contra as notas.

    Attributes:
        texto: Afirmação sem citações nem marcação de lista.
        citacoes: Citações válidas ligadas a ela, como ``nota.md > Seção``.
        sustentacao: Maior nota do juiz contra todo o contexto, ou ``None`` sem juiz.
        sustentacao_citada: O mesmo, só contra os trechos citados.
    """

    texto: str
    citacoes: tuple[str, ...] = ()
    sustentacao: float | None = None
    sustentacao_citada: float | None = None


@dataclass(frozen=True)
class EvalResposta:
    """Uma geração do modelo e o que foi medido nela.

    Attributes:
        texto: Resposta completa, com as citações já validadas.
        recusou: ``True`` se o modelo disse que as notas não bastam.
        metricas: Métricas desta geração.
        afirmacoes: Afirmações da resposta; vazio quando houve recusa.
    """

    texto: str
    recusou: bool
    metricas: dict[str, float | None] = field(default_factory=dict)
    afirmacoes: tuple[Afirmacao, ...] = ()


def normalizar_texto(texto: str) -> str:
    """Remove acentos e converte para minúsculas para comparação lexical estável."""
    decomposto = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(ch for ch in decomposto if not unicodedata.combining(ch))
    return sem_acento.casefold()


def detectar_recusa(texto: str) -> bool:
    """Diz se a primeira frase declara que as notas não bastam para responder.

    É uma heurística de texto: só a abertura conta, porque uma resposta completa pode
    terminar avisando que um detalhe não está nas notas. A abertura é a primeira linha com
    conteúdo, sem contar título nem rótulo curto como "Resposta:".
    """
    for linha in remover_citacoes(texto).replace("**", "").splitlines():
        corrida = " ".join(linha.split())
        rotulo = corrida.endswith(":") and len(corrida.split()) < _MIN_PALAVRAS
        if not corrida or rotulo or _RE_TITULO_OU_LINHA.match(corrida):
            continue
        abertura = _RE_FIM_FRASE.split(corrida, maxsplit=1)[0]
        return bool(_RE_RECUSA.search(normalizar_texto(abertura)))
    return False


def detectar_pedido_esclarecimento(texto: str) -> bool:
    """Diz se a resposta só pede que a pessoa explique melhor a pergunta.

    Toda frase precisa ser pergunta, pedido ou aviso de que a frase é vaga. Avisar que é vaga
    e responder em seguida, ou responder e perguntar algo no fim, não conta.
    """
    # Quebra de linha e dois-pontos também separam: "a pergunta é vaga: a média é..." responde.
    oracoes = _RE_FIM_ORACAO.split(remover_citacoes(texto).replace("**", ""))
    frases = [f for oracao in oracoes for f in _RE_FIM_FRASE.split(oracao) if f.strip()]
    pedidos = [bool(_RE_PEDIDO.search(normalizar_texto(f))) for f in frases]
    return any(pedidos) and all(
        pedido or frase.rstrip().endswith("?")
        for pedido, frase in zip(pedidos, frases, strict=True)
    )


def _tirar_blocos_codigo(texto: str) -> str:
    """Remove blocos cercados, inclusive em lista, em citação e abertos e fechados na linha."""
    linhas: list[str] = []
    cerca = ""
    for linha in texto.splitlines():
        achado = RE_CERCA.match(linha)
        if cerca:
            if achado and achado[1].startswith(cerca) and not achado[2].strip():
                cerca = ""
        elif achado is None:
            linhas.append(linha)
        elif achado[1] in achado[2]:
            linhas.append(achado[2].split(achado[1], 1)[1])
        else:
            cerca = achado[1]
    return "\n".join(linhas)


def _listar_citacoes_por_numero(texto: str) -> set[str]:
    """Lista ``[nota 1]`` e ``[1]`` fora de código, onde ``[1]`` é índice de lista."""
    sem_codigo = _RE_CODIGO_EM_LINHA.sub(" ", _tirar_blocos_codigo(texto))
    return set(re.findall(r"\[[^\]]+\]", " ".join(_RE_CITACAO_POR_NUMERO.findall(sem_codigo))))


def medir_citacoes(
    texto: str, fontes: Sequence[Fonte], afirmacoes: Sequence[Afirmacao]
) -> dict[str, float | None]:
    """Mede o formato das citações, sem julgar se a nota sustenta a afirmação.

    Citação pelo número do bloco conta como inválida: quem lê não tem como abri-la.
    """
    resultado = validar_citacoes(texto, fontes)
    validas = len(resultado.citacoes_validas)
    invalidas = len(resultado.citacoes_invalidas) + len(_listar_citacoes_por_numero(texto))
    total = validas + invalidas
    return {
        "sem_citacao": float(validas == 0),
        "citacoes_invalidas": invalidas / total if total else None,
        "afirmacoes_citadas": (
            sum(bool(a.citacoes) for a in afirmacoes) / len(afirmacoes) if afirmacoes else None
        ),
    }


def _tirar_citacao_por_numero(frase: str) -> str:
    """Remove ``[nota 1]`` da frase, mas preserva o que está entre crases."""
    partes = re.split(r"(`[^`\n]*`)", frase)
    return "".join(p if p.startswith("`") else _RE_CITACAO_POR_NUMERO.sub("", p) for p in partes)


def dividir_afirmacoes(texto: str, fontes: Sequence[Fonte]) -> tuple[Afirmacao, ...]:
    """Divide a resposta em afirmações e liga cada citação válida à sua frase.

    Ficam de fora títulos, cabeçalhos de tabela, blocos de código, perguntas, frases que só
    anunciam uma lista e pedaços com menos de três palavras. Citação depois do
    ponto final pertence à frase anterior.

    Args:
        texto: Resposta gerada.
        fontes: Fontes enviadas ao modelo, que definem quais citações são válidas.
    """
    citadas: list[str] = []

    def _guardar(bruto: str) -> str:
        citadas.append(bruto)
        return f" \ue000{len(citadas) - 1}\ue001"

    corrido = substituir_citacoes(_tirar_blocos_codigo(texto), _guardar)
    corrido = _RE_PONTO_ANTES_DA_VAGA.sub(r"\2\1", corrido)
    validas = {
        i for i, c in enumerate(citadas) if validar_citacoes(f"[{c}]", fontes).citacoes_validas
    }
    afirmacoes: list[Afirmacao] = []
    for linha, seguinte in pairwise([*corrido.splitlines(), ""]):
        cabecalho = "|" in linha and _RE_SEPARADOR_TABELA.match(seguinte)
        if cabecalho or _RE_TITULO_OU_LINHA.match(linha):
            continue
        for frase in _RE_FIM_FRASE.split(_RE_MARCADOR.sub("", linha, count=1)):
            indices = [int(i) for i in _RE_VAGA.findall(frase)]
            limpa = _tirar_citacao_por_numero(_RE_VAGA.sub("", frase)).strip(" |\t")
            limpa = re.sub(r"\s+([.,;:!?])", r"\1", " ".join(limpa.split()))
            citacoes = tuple(dict.fromkeys(citadas[i] for i in indices if i in validas))
            if len(re.findall(r"\w+", limpa)) < _MIN_PALAVRAS:
                # Citação sozinha na linha sustenta a frase que veio antes dela.
                if citacoes and afirmacoes:
                    ultima = afirmacoes[-1]
                    juntas = tuple(dict.fromkeys((*ultima.citacoes, *citacoes)))
                    afirmacoes[-1] = Afirmacao(ultima.texto, juntas)
                continue
            if limpa.endswith(("?", ":")):
                continue
            afirmacoes.append(Afirmacao(limpa, citacoes))
    return tuple(afirmacoes)
