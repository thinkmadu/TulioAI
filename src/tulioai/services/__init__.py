"""Serviços de aplicação e orquestração do TulioAI."""

from tulioai.services.eval_service import (
    EvalCategoriaResumo,
    EvalItem,
    EvalResultadoItem,
    EvalResumo,
    avaliar_conjunto,
    carregar_golden,
    formatar_relatorio_eval,
)
from tulioai.services.index_service import (
    VERSAO_INGESTAO,
    FalhaIndexacao,
    ResultadoIndexacao,
    indexar_base,
    textos_para_embedding,
)
from tulioai.services.rag_service import (
    MENSAGEM_ABSTENCAO,
    PROMPT_SISTEMA,
    RagService,
    RespostaStream,
    fundir_rrf,
    melhor_score_denso,
    montar_contexto,
)

__all__ = [
    "MENSAGEM_ABSTENCAO",
    "PROMPT_SISTEMA",
    "VERSAO_INGESTAO",
    "EvalCategoriaResumo",
    "EvalItem",
    "EvalResultadoItem",
    "EvalResumo",
    "FalhaIndexacao",
    "RagService",
    "RespostaStream",
    "ResultadoIndexacao",
    "avaliar_conjunto",
    "carregar_golden",
    "formatar_relatorio_eval",
    "fundir_rrf",
    "indexar_base",
    "melhor_score_denso",
    "montar_contexto",
    "textos_para_embedding",
]
