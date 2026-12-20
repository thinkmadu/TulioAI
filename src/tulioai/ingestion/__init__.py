"""Módulo de leitura de notas Markdown e divisão em chunks."""

from tulioai.ingestion.chunker import gerar_chunks
from tulioai.ingestion.parser import (
    Bloco,
    LinkInterno,
    Nota,
    TipoBloco,
    carregar_nota,
    parsear_nota,
)
from tulioai.ingestion.paths import (
    CaminhoInseguroError,
    listar_notas,
    resolver_na_base,
)

__all__ = [
    "Bloco",
    "CaminhoInseguroError",
    "LinkInterno",
    "Nota",
    "TipoBloco",
    "carregar_nota",
    "gerar_chunks",
    "listar_notas",
    "parsear_nota",
    "resolver_na_base",
]
