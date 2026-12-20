"""Serviços de aplicação e orquestração do TulioAI."""

from tulioai.services.index_service import (
    VERSAO_INGESTAO,
    FalhaIndexacao,
    ResultadoIndexacao,
    indexar_base,
    textos_para_embedding,
)

__all__ = [
    "VERSAO_INGESTAO",
    "FalhaIndexacao",
    "ResultadoIndexacao",
    "indexar_base",
    "textos_para_embedding",
]
