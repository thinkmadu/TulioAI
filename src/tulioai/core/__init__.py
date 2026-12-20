"""Camada de domínio do TulioAI, independente de frameworks externos."""

from tulioai.core.entities import (
    Chunk,
    Documento,
    Fonte,
    Mensagem,
    ModoResposta,
    Pergunta,
    Resposta,
    Sessao,
)
from tulioai.core.ports import (
    EmbedderProtocol,
    GeneratorProtocol,
    LLMClientProtocol,
    RerankerProtocol,
    RetrieverProtocol,
    VectorStoreProtocol,
)
from tulioai.core.rules import RegrasDeDominio

__all__ = [
    "Chunk",
    "Documento",
    "EmbedderProtocol",
    "Fonte",
    "GeneratorProtocol",
    "LLMClientProtocol",
    "Mensagem",
    "ModoResposta",
    "Pergunta",
    "RegrasDeDominio",
    "RerankerProtocol",
    "Resposta",
    "RetrieverProtocol",
    "Sessao",
    "VectorStoreProtocol",
]
