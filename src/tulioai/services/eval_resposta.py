"""Leitura de uma resposta gerada: afirmações, citações e recusa do modelo, sem usar modelo."""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field

from tulioai.core.entities import Fonte
from tulioai.services.citacoes import remover_citacoes, substituir_citacoes, validar_citacoes

_RE_BLOCO_CODIGO = re.compile(r"(?ms)^[ \t]*(```|~~~).*?(?:^[ \t]*\1[ \t]*$|\Z)")
_RE_MARCADOR = re.compile(r"^\s*(?:>\s*)*(?:[-*+]\s+|\d+[.)]\s+)?")
_RE_TITULO_OU_LINHA = re.compile(r"^\s*(?:#{1,6}\s|[-*_]{3,}\s*$|\|?[\s:|-]+\|[\s:|-]*$)")
# Fim de frase: pontuação seguida de espaço e de começo de frase. "p. ex. x" e "3.5" não quebram.
_RE_FIM_FRASE = re.compile(
    r"(?<=[.!?])(?<!\b[A-Za-z]\.)(?<!\b(?:Dr|Sr|ex|Ex|nº|Eq)\.)(?<!\b(?:Dra|Sra|Fig|art)\.)(?<!\bProf\.)[*_)\"”]*\s+(?=[*_(\"“`]*[A-ZÀ-Ý0-9])"
)
_RE_PONTO_ANTES_DA_VAGA = re.compile(r"([.!?])((?:[ \t]*\ue000\d+\ue001)+)")
_RE_VAGA = re.compile(r"\ue000(\d+)\ue001")
# O modelo às vezes cita pelo número do bloco: "[nota 1]", '[nota id="1"]', "[1]". Vários números
# só contam com a palavra "nota": "[0, 1]" sozinho é intervalo ou lista de dados.
_RE_CITACAO_POR_NUMERO = re.compile(
    r"(?i)\[(?:notas?\s*(?:id\s*=\s*)?[\"']?\d[^\[\]\n]*|\d{1,2})\](?!\()"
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
    r"(?:respond\w+|determin\w+|afirm\w+|inform\w+|dizer)\b"
)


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
    terminar avisando que um detalhe não está nas notas.
    """
    corrido = " ".join(remover_citacoes(texto).replace("**", "").split())
    return bool(_RE_RECUSA.search(normalizar_texto(_RE_FIM_FRASE.split(corrido, maxsplit=1)[0])))


def _tirar_codigo(texto: str) -> str:
    """Remove código, onde ``[1]`` é índice de lista e não citação."""
    return _RE_CODIGO_EM_LINHA.sub(" ", _RE_BLOCO_CODIGO.sub("\n", texto))


def medir_citacoes(
    texto: str, fontes: Sequence[Fonte], afirmacoes: Sequence[Afirmacao]
) -> dict[str, float | None]:
    """Mede o formato das citações, sem julgar se a nota sustenta a afirmação.

    Citação pelo número do bloco conta como inválida: quem lê não tem como abri-la.
    """
    resultado = validar_citacoes(texto, fontes)
    por_numero = _RE_CITACAO_POR_NUMERO.findall(_tirar_codigo(texto))
    validas = len(resultado.citacoes_validas)
    invalidas = len(resultado.citacoes_invalidas) + len(set(por_numero))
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

    Ficam de fora títulos, blocos de código, perguntas, frases que só anunciam uma lista e
    pedaços com menos de três palavras. Citação depois do ponto final pertence à frase anterior.

    Args:
        texto: Resposta gerada.
        fontes: Fontes enviadas ao modelo, que definem quais citações são válidas.
    """
    citadas: list[str] = []

    def _guardar(bruto: str) -> str:
        citadas.append(bruto)
        return f" \ue000{len(citadas) - 1}\ue001"

    corrido = substituir_citacoes(_RE_BLOCO_CODIGO.sub("\n", texto), _guardar)
    corrido = _RE_PONTO_ANTES_DA_VAGA.sub(r"\2\1", corrido)
    validas = {
        i for i, c in enumerate(citadas) if validar_citacoes(f"[{c}]", fontes).citacoes_validas
    }
    afirmacoes: list[Afirmacao] = []
    for linha in corrido.splitlines():
        if _RE_TITULO_OU_LINHA.match(linha):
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
