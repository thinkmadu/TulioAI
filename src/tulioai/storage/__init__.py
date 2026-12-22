"""Camada de persistência e busca do TulioAI."""

from tulioai.storage.sqlite_store import (
    IndiceIncompativelError,
    NotaIndexada,
    SqliteStore,
)

__all__ = [
    "IndiceIncompativelError",
    "NotaIndexada",
    "SqliteStore",
]
