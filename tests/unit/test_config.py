from pathlib import Path

import pytest
from pydantic import ValidationError

from tulioai.config import Settings


def test_settings_defaults_sem_env_file() -> None:
    cfg = Settings(_env_file=None)  # type: ignore[call-arg]
    assert cfg.db_path == Path("models/tulioai.db")
    assert cfg.embedding_model == "embeddinggemma-2"
    assert cfg.embedding_dim == 768
    assert cfg.llm_model == "qwen3.5:4b"
    assert cfg.reranker_model == "BAAI/bge-reranker-v2-m3"
    assert cfg.context_window == 4096
    assert cfg.min_relevance_score == 0.64
    assert cfg.max_history_tokens == 1000
    assert cfg.max_history_turns == 5


def test_settings_rejeita_overlap_maior_ou_igual_chunk_size() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, chunk_size=500, chunk_overlap=500)  # type: ignore[call-arg]


def test_settings_rejeita_limiar_fora_do_intervalo() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, min_relevance_score=1.2)  # type: ignore[call-arg]


def test_settings_rejeita_embedding_dim_invalida() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, embedding_dim=384)  # type: ignore[call-arg]


def test_settings_rejeita_top_k_rerank_maior_que_retrieval() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, top_k_retrieval=5, top_k_rerank=10)  # type: ignore[call-arg]
