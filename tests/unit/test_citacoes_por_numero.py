"""Testes da tradução de ``[nota 1]`` para ``[arquivo.md > Seção]``."""

import pytest

from tulioai.core.entities import Fonte
from tulioai.services.citacoes_por_numero import traduzir_citacoes

FONTES = [
    Fonte(caminho="tcp.md", secao="Handshake"),
    Fonte(caminho="udp.md"),
    Fonte(caminho="dns.md", secao="Tipos [A]"),
]
TCP, UDP, DNS = "[tcp.md > Handshake]", "[udp.md]", "[dns.md]"


def _traduzir(texto: str) -> str:
    """Traduz o texto inteiro e confere que o resultado não depende dos cortes do fluxo."""
    inteiro = "".join(traduzir_citacoes([texto], FONTES))
    assert "".join(traduzir_citacoes(texto, FONTES)) == inteiro
    assert "".join(traduzir_citacoes([texto[:5], "", texto[5:]], FONTES)) == inteiro
    return inteiro


@pytest.mark.parametrize(
    ("original", "esperado"),
    [
        ("Três etapas [nota 1].", f"Três etapas {TCP}."),
        ("Usa [Nota 2]", f"Usa {UDP}"),
        ('Usa [nota id="1"].', f"Usa {TCP}."),
        ('Usa [nota id="2" caminho="udp.md" secao=""].', f"Usa {UDP}."),
        ("Usa [nota 1 > Handshake].", f"Usa {TCP}."),
        ("Usa [notas 1, 2 e 3].", f"Usa {TCP} {UDP} {DNS}."),
        ("Usa [nota 1, nota 1].", f"Usa {TCP}."),
        ("Usa [1].", f"Usa {TCP}."),
        ("Usa [1][2].", f"Usa {TCP}{UDP}."),
        ("Fim [2]", f"Fim {UDP}"),
        ("```py\nv = [1]\n```\nUsa [1].", f"```py\nv = [1]\n```\nUsa {TCP}."),
        ("Use ``a ` b`` e veja [nota 1].", f"Use ``a ` b`` e veja {TCP}."),
        ("Chame `f()` antes [1].", f"Chame `f()` antes {TCP}."),
    ],
)
def test_traduz_numero_da_nota(original: str, esperado: str) -> None:
    """O número vira o arquivo e a seção que o modelo viu com aquele ``id``."""
    assert _traduzir(original) == esperado


@pytest.mark.parametrize(
    "texto",
    [
        "Índice v[0], v[1] e m[1][2].",
        "Intervalo [0, 1] e lista [1, 2].",
        "Código `x = [1]` na linha.",
        "Crase dupla ``x = [1]`` na linha.",
        "Comentário [nota 1: conferir amanhã].",
        "Wikilink [[nota 1]].",
        "[1]: https://exemplo.org",
        "- ~~~\n  [nota 1]\n  ~~~",
        "Link [1](https://exemplo.org) e [nota 1](a.md).",
        "Fora da faixa [nota 0], [nota 9], [nota 1, 9] e [9].",
        "Wikilink [[1]] e raiz $\\sqrt[3]{x}$.",
        "Já certo [tcp.md > Handshake].",
        "Sem número [nota > Handshake] e [nota de rodapé].",
        "Sem fechar [nota 1",
        "Quebra [nota\n1]",
        "Longo [" + "a" * 1000 + "] fim.",
        "",
    ],
)
def test_preserva_o_que_nao_e_citacao_por_numero(texto: str) -> None:
    """Código, índice, link e número desconhecido ficam como estão."""
    assert _traduzir(texto) == texto


def test_fluxo_so_retem_o_colchete() -> None:
    """O texto sai assim que chega; só o colchete aberto espera."""
    pedacos = traduzir_citacoes(iter(["Usa ", "[no", "ta 1", "]", ". Fim"]), FONTES)
    assert list(pedacos) == ["Usa ", f"{TCP}. Fim"]
