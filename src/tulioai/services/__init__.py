"""Serviços de aplicação e orquestração do TulioAI."""

from tulioai.services.citacoes import (
    CitacaoResultado,
    formatar_citacao,
    ordenar_anti_lost_in_middle,
    validar_citacoes,
)
from tulioai.services.eval_rodada import (
    VERSAO_AVALIADOR,
    Rodada,
    carregar_rodada,
    criar_rodada,
    montar_manifesto,
    serializar_rodada,
)
from tulioai.services.eval_service import (
    EvalCategoriaResumo,
    EvalItem,
    EvalResultadoItem,
    EvalResumo,
    TrechoEsperado,
    avaliar_conjunto,
    carregar_golden,
    formatar_relatorio_eval,
)
from tulioai.services.index_service import (
    VERSAO_INGESTAO,
    BaseDivergenteError,
    FalhaIndexacao,
    ResultadoIndexacao,
    indexar_base,
    textos_para_embedding,
)
from tulioai.services.rag_service import (
    MENSAGEM_ABSTENCAO,
    PROMPT_SISTEMA,
    RagService,
    Recuperacao,
    RespostaStream,
    fundir_rrf,
    melhor_score_denso,
    montar_contexto,
)

__all__ = [
    "MENSAGEM_ABSTENCAO",
    "PROMPT_SISTEMA",
    "VERSAO_AVALIADOR",
    "VERSAO_INGESTAO",
    "BaseDivergenteError",
    "CitacaoResultado",
    "EvalCategoriaResumo",
    "EvalItem",
    "EvalResultadoItem",
    "EvalResumo",
    "FalhaIndexacao",
    "RagService",
    "Recuperacao",
    "RespostaStream",
    "ResultadoIndexacao",
    "Rodada",
    "TrechoEsperado",
    "avaliar_conjunto",
    "carregar_golden",
    "carregar_rodada",
    "criar_rodada",
    "formatar_citacao",
    "formatar_relatorio_eval",
    "fundir_rrf",
    "indexar_base",
    "melhor_score_denso",
    "montar_contexto",
    "montar_manifesto",
    "ordenar_anti_lost_in_middle",
    "serializar_rodada",
    "textos_para_embedding",
    "validar_citacoes",
]
