"""Tradução de citações por número, como ``[nota 1]``, para ``[arquivo.md > Seção]``.

O modelo vê cada nota como ``<nota id="1" caminho="..." secao="...">`` e costuma citar pelo
``id``, que não diz nada a quem lê a resposta. Como o número vem do bloco que o próprio
programa montou, a tradução é exata e não depende do modelo. O mesmo vale para a citação
que traz a seção e erra o arquivo, como ``[arquivo > Seção]``, se uma só nota tiver a seção.
"""

import html
import re
from collections.abc import Iterable, Iterator, Sequence
from pathlib import PurePosixPath

from tulioai.core.entities import Fonte
from tulioai.services.citacoes import citacao_corresponde, formatar_citacao

MARCADOR_DE_LINHA = r"^\s*(?:>\s*)*(?:[-*+]\s+|\d+[.)]\s+)?"
RE_CERCA = re.compile(MARCADOR_DE_LINHA + r"(`{3,}|~{3,})(.*)$")

# Colchete mais longo que isto não é citação: o texto segue sem esperar o fechamento.
_MAX_COLCHETE = 400
_NUMERO = r"[\"']?\d{1,2}[\"']?"
# "nota 1", 'nota id="1" caminho="..."', "nota 1 > Seção", "notas 1, 2 e 3".
_RE_COM_PALAVRA = re.compile(
    rf"notas?\s*(?:id\s*=\s*)?(?P<numeros>{_NUMERO}(?:\s*(?:,|;|\be\b)\s*(?:nota\s*)?{_NUMERO})*)"
    r"(?:\s*(?:>|&gt;|,?\s*(?:caminho|secao|seção)\s*=).*)?",
    re.IGNORECASE,
)
_RE_SO_NUMERO = re.compile(r"\d{1,2}")


def _completar_arquivo(conteudo: str, fontes: Sequence[Fonte]) -> str | None:
    """Completa ``arquivo > Seção`` e ``nota > Seção`` quando uma só nota tem a seção."""
    nome, separador, secao = (p.strip() for p in html.unescape(conteudo).partition(">"))
    if not separador or not secao:
        return None
    caminhos = {
        f.caminho
        for f in fontes
        if nome.casefold() in ("nota", PurePosixPath(f.caminho).stem.casefold())
        and citacao_corresponde(f.caminho, secao, [f])
    }
    return f"[{caminhos.pop()} > {secao}]" if len(caminhos) == 1 else None


def _traduzir(original: str, anterior: str, em_sequencia: bool, fontes: Sequence[Fonte]) -> str:
    """Devolve a citação por extenso, ou o colchete original se não for uma citação.

    Em colchetes duplos, só ``[[nota 1]]`` é citação; o resto é wikilink.
    """
    duplo = original.startswith("[[")
    if anterior == "[" or (duplo and not original.endswith("]]")):
        return original
    limpo = original.strip("[]").strip()
    if achado := _RE_COM_PALAVRA.fullmatch(limpo):
        numeros = [int(n) for n in re.findall(r"\d+", achado["numeros"])]
    elif duplo:
        return original
    elif _RE_SO_NUMERO.fullmatch(limpo) and (em_sequencia or not re.match(r"[\w)\]$\\]", anterior)):
        # Colado a uma palavra, como em "v[0]", o número é índice.
        numeros = [int(limpo)]
    else:
        return _completar_arquivo(limpo, fontes) or original
    if not all(1 <= n <= len(fontes) and fontes[n - 1].caminho for n in numeros):
        return original
    return " ".join(dict.fromkeys(formatar_citacao(fontes[n - 1]) for n in numeros))


def traduzir_citacoes(fragmentos: Iterable[str], fontes: Sequence[Fonte]) -> Iterator[str]:
    """Traduz as citações por número ou sem arquivo em um texto que chega aos pedaços.

    Só retém o texto entre ``[`` e ``]``, mais o caractere seguinte, que distingue uma
    citação de um link. Código, links, índices como ``v[0]`` e números fora da faixa
    ficam como estão.

    Args:
        fragmentos: Pedaços da resposta, na ordem.
        fontes: Notas na ordem dos números mostrados ao modelo, a partir de 1.

    Yields:
        Pedaços do texto traduzido, sem pedaços vazios.
    """
    linha = ""  # texto original da linha atual, para reconhecer código
    crases = 0  # crases seguidas até aqui
    codigo_aberto = 0  # crases que abriram o código em linha; fecha com a mesma quantidade
    cerca = ""
    pendente = ""  # colchete ainda sem decisão
    anterior = ""  # caractere antes do colchete
    traduziu_antes = False

    for fragmento in fragmentos:
        saida: list[str] = []
        for c in fragmento:
            falta_fechar = pendente.startswith("[[") and not pendente.endswith("]]")
            if pendente.endswith("]") and not (falta_fechar and c == "]"):
                traduzido = pendente
                # "[1](" é link e "[1]:" no começo da linha define um link.
                if c != "(" and not (c == ":" and linha.strip() == pendente):
                    traduzido = _traduzir(pendente, anterior, traduziu_antes, fontes)
                saida.append(traduzido)
                traduziu_antes = traduzido != pendente
                anterior, pendente = "]", ""
            elif pendente and (
                (c in "[\n" and pendente + c != "[[") or len(pendente) >= _MAX_COLCHETE
            ):
                saida.append(pendente)
                anterior, pendente = pendente[-1], ""
                traduziu_antes = False

            if c == "`":
                crases += 1
            elif crases:
                if codigo_aberto in (0, crases):
                    codigo_aberto = 0 if codigo_aberto else crases
                crases = 0

            if pendente:
                pendente += c
            elif c == "[" and not cerca and not codigo_aberto:
                pendente = c
            else:
                saida.append(c)
                anterior = c
                traduziu_antes = False

            if c == "\n":
                cerca = _atualizar_cerca(linha, cerca)
                linha, codigo_aberto = "", 0
            else:
                linha += c
        if saida:
            yield "".join(saida)
    if pendente:
        fechado = pendente.endswith("]")
        yield (_traduzir(pendente, anterior, traduziu_antes, fontes) if fechado else pendente)


def _atualizar_cerca(linha: str, cerca: str) -> str:
    """Devolve a cerca de código aberta depois desta linha, ou vazio."""
    achado = RE_CERCA.match(linha)
    if achado is None:
        return cerca
    if cerca:
        fechou = achado[1].startswith(cerca) and not achado[2].strip()
        return "" if fechou else cerca
    # Aberta e fechada na mesma linha não abre bloco.
    return "" if achado[1] in achado[2] else achado[1]
