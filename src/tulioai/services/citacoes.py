"""Validação de citações em respostas e ordenação anti-Lost in the Middle."""

import html
import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from tulioai.core.entities import Documento, Fonte

_RE_CITACAO = re.compile(
    r"(?<!\[)\[([^\[\]\n>]+?\.md(?:\s*>\s*[^\s\[\]\n][^\[\]\n]*| \(não verificada\))?)\](?!\()",
    re.IGNORECASE,
)
_SUFIXO_NAO_VERIFICADA = " (não verificada)"


@dataclass(frozen=True)
class CitacaoResultado:
    """Resultado da validação de citações contra as fontes recuperadas.

    Attributes:
        texto_validado: Texto com citações inválidas sinalizadas ou removidas.
        citacoes_validas: Citações únicas confirmadas nas fontes recuperadas.
        citacoes_invalidas: Citações únicas ausentes nas fontes recuperadas.
    """

    texto_validado: str
    citacoes_validas: tuple[str, ...]
    citacoes_invalidas: tuple[str, ...]


def _normalizar_texto(texto: str) -> str:
    """Decodifica entidades HTML, remove acentos, reduz para minúsculas e colapsa espaços."""
    decodificado = html.unescape(texto)
    decomposto = unicodedata.normalize("NFKD", decodificado)
    sem_acento = "".join(ch for ch in decomposto if not unicodedata.combining(ch))
    return " ".join(sem_acento.casefold().split())


def _normalizar_caminho(caminho: str) -> str:
    """Decodifica entidades HTML e normaliza separadores para formato POSIX."""
    limpo = html.unescape(caminho).strip().replace("\\", "/")
    return PurePosixPath(limpo).as_posix().casefold() if limpo else ""


def ordenar_anti_lost_in_middle(documentos: Sequence[Documento]) -> list[Documento]:
    """Posiciona os documentos mais relevantes nas extremidades do contexto.

    Reduz a perda de atenção no meio da janela de contexto (efeito *Lost in the
    Middle*): índices pares ficam no início em ordem direta e índices ímpares no
    final em ordem invertida.

    Args:
        documentos: Documentos em ordem decrescente de relevância.

    Returns:
        Nova lista reordenada sem mutar a sequência de entrada.
    """
    if len(documentos) <= 2:
        return list(documentos)
    inicio = list(documentos[0::2])
    fim = list(reversed(documentos[1::2]))
    return inicio + fim


def formatar_citacao(fonte: Fonte) -> str:
    """Formata uma fonte no padrão ``[caminho > seção]`` ou ``[caminho]``.

    Args:
        fonte: Fonte recuperada para a resposta.

    Returns:
        Texto formatado da citação.
    """
    # Colchete na seção quebraria a leitura da citação; o arquivo sozinho continua válido.
    if fonte.secao and fonte.secao.strip() and not re.search(r"[\[\]\n]", fonte.secao):
        return f"[{fonte.caminho} > {fonte.secao.strip()}]"
    return f"[{fonte.caminho}]"


def _secao_bate(secao_citada: str, secao_fonte: str | None) -> bool:
    """Verifica se a seção citada corresponde à trilha completa ou a um segmento."""
    if not secao_fonte or not secao_fonte.strip():
        return False
    alvo = _normalizar_texto(secao_citada)
    if not alvo:
        return False
    completa = _normalizar_texto(secao_fonte)
    if alvo == completa:
        return True
    segmentos = {_normalizar_texto(parte) for parte in secao_fonte.split(">")}
    segmentos.discard("")
    return alvo in segmentos


def _citacao_corresponde(arquivo: str, secao: str | None, fontes: Sequence[Fonte]) -> bool:
    """Confere se o par ``(arquivo, secao)`` existe entre as fontes recuperadas."""
    arq_norm = _normalizar_caminho(arquivo)
    if not arq_norm:
        return False
    tem_diretorio = "/" in arq_norm
    arq_base = PurePosixPath(arq_norm).name
    for fonte in fontes:
        fonte_norm = _normalizar_caminho(fonte.caminho)
        if not fonte_norm:
            continue
        if tem_diretorio:
            if fonte_norm != arq_norm:
                continue
        elif fonte_norm != arq_norm and PurePosixPath(fonte_norm).name != arq_base:
            continue
        if secao is None or _secao_bate(secao, fonte.secao):
            return True
    return False


def validar_citacoes(
    texto: str,
    fontes: Sequence[Fonte],
    *,
    remover_invalidas: bool = False,
) -> CitacaoResultado:
    """Verifica citações ``[arquivo.md > Seção]`` contra as fontes recuperadas.

    Ignora links Markdown (``[rotulo](url)``) e wikilinks (``[[nota.md]]``).
    Usa regex linear (sem backtracking quadrático) e preserva a indentação de
    código fora da vizinhança imediata de citações removidas.

    Args:
        texto: Resposta gerada pelo modelo.
        fontes: Fontes recuperadas que embasam a resposta.
        remover_invalidas: Quando ``True``, remove citações inválidas em vez de
            sinalizá-las.

    Returns:
        ``CitacaoResultado`` com o texto ajustado e as citações válidas/inválidas.
    """
    validas: list[str] = []
    invalidas: list[str] = []
    vistas_validas: set[str] = set()
    vistas_invalidas: set[str] = set()
    pedacos: list[str] = []
    cursor = 0

    for match in _RE_CITACAO.finditer(texto):
        inicio, fim = match.span()
        bruto = match.group(1).strip()
        if ">" in bruto:
            arquivo, secao_bruta = (parte.strip() for parte in bruto.split(">", 1))
            secao: str | None = secao_bruta
            ja_marcada = secao_bruta.casefold().endswith(_SUFIXO_NAO_VERIFICADA)
            if ja_marcada:
                secao = secao_bruta[: -len(_SUFIXO_NAO_VERIFICADA)].strip()
        else:
            arquivo, secao = bruto, None
            ja_marcada = bruto.casefold().endswith(_SUFIXO_NAO_VERIFICADA)
            if ja_marcada:
                arquivo = bruto[: -len(_SUFIXO_NAO_VERIFICADA)].strip()

        chave = f"{arquivo} > {secao}" if secao is not None else arquivo
        if _citacao_corresponde(arquivo, secao, fontes) and not ja_marcada:
            if bruto not in vistas_validas:
                vistas_validas.add(bruto)
                validas.append(bruto)
            pedacos.append(texto[cursor:fim])
        else:
            if chave not in vistas_invalidas:
                vistas_invalidas.add(chave)
                invalidas.append(chave)
            if remover_invalidas:
                prefixo = texto[cursor:inicio]
                # Remove apenas espaços/tabs imediatamente antes da citação apagada,
                # sem tocar na indentação inicial de linhas de código.
                sem_espacos = prefixo.rstrip(" \t")
                if sem_espacos and not sem_espacos.endswith("\n"):
                    pedacos.append(sem_espacos)
                else:
                    pedacos.append(prefixo)
            else:
                pedacos.append(texto[cursor:inicio])
                pedacos.append(f"[{chave}{_SUFIXO_NAO_VERIFICADA}]")
        cursor = fim

    pedacos.append(texto[cursor:])
    return CitacaoResultado(
        texto_validado="".join(pedacos),
        citacoes_validas=tuple(validas),
        citacoes_invalidas=tuple(invalidas),
    )


def remover_citacoes(texto: str) -> str:
    """Tira as citações, para que o título de uma seção não conte como resposta."""
    return _RE_CITACAO.sub(" ", texto)


def substituir_citacoes(texto: str, funcao: Callable[[str], str]) -> str:
    """Troca cada citação pelo que ``funcao`` devolver para o conteúdo entre colchetes."""
    return _RE_CITACAO.sub(lambda m: funcao(m.group(1).strip()), texto)
