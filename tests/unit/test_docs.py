"""Garante que a referência da API acompanhe os módulos públicos."""

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def _modulos_publicos() -> set[str]:
    src = RAIZ / "src"
    return {
        ".".join(arquivo.relative_to(src).with_suffix("").parts)
        for arquivo in (src / "tulioai").rglob("*.py")
        if not arquivo.name.startswith("_")
    }


def _modulos_documentados() -> set[str]:
    paginas = (RAIZ / "docs" / "referencia").glob("*.md")
    return {
        modulo
        for pagina in paginas
        for modulo in re.findall(r"^::: (\S+)$", pagina.read_text(encoding="utf-8"), re.M)
    }


def test_todo_modulo_publico_tem_pagina_de_referencia():
    assert _modulos_publicos() == _modulos_documentados()


def test_toda_pagina_de_docs_esta_na_navegacao():
    config = (RAIZ / "zensical.toml").read_text(encoding="utf-8")
    docs = RAIZ / "docs"
    paginas = {p.relative_to(docs).as_posix() for p in docs.rglob("*.md")}
    assert paginas == set(re.findall(r'"([^"]+\.md)"', config))
