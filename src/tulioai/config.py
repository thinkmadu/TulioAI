"""Configuração centralizada do TulioAI baseada em pydantic-settings."""

from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ALLOWED_EMBEDDING_DIMS = (128, 256, 512, 768)
ModoSeguimento = Literal["desligado", "juntar", "reescrever"]
HardwareProfileName = Literal["auto", "cpu-light", "balanced", "gpu-high", "apple-silicon"]


class Settings(BaseSettings):
    """Configurações tipadas e validadas carregadas de ambiente ou ``.env``.

    Attributes:
        knowledge_base_path: Diretório raiz das notas Markdown do usuário.
        db_path: Caminho do banco SQLite único (vetores, FTS5, links e histórico).
        atlas_output_path: Diretório de saída gerada pelo Atlas B.
        ollama_base_url: URL base do servidor Ollama local.
        embedding_model: Modelo padrão de embeddings (Apache 2.0).
        embedding_dim: Dimensão Matryoshka do índice vetorial.
        llm_model: Modelo de linguagem padrão servido pelo Ollama.
        reranker_model: Modelo cross-encoder ONNX para reranking local.
        reranker_enabled: Ativa ou desativa a etapa de reranking.
        hardware_profile: Perfil de adaptação de hardware.
        chunk_size: Tamanho máximo aproximado de cada chunk em caracteres.
        chunk_overlap: Sobreposição em caracteres entre chunks consecutivos.
        top_k_retrieval: Quantidade de candidatos por buscador (denso e lexical).
        top_k_rerank: Quantidade de chunks finais enviados ao LLM.
        rrf_k: Amortecimento da fusão das buscas; menor dá mais peso aos primeiros lugares.
        peso_lexical: Peso da busca lexical na fusão, em relação à densa, que vale 1.
        reescrever_seguimento: Como buscar uma pergunta que depende da conversa: como foi
            digitada, junto da pergunta anterior ou reescrita pelo modelo.
        min_relevance_score: Limiar mínimo para responder sem abstenção.
        context_window: Janela de contexto padrão do modelo de linguagem.
        max_history_tokens: Teto aproximado de tokens do histórico no prompt.
        max_history_turns: Teto máximo de turnos anteriores enviados ao modelo.
        temperature: Temperatura de geração.
        max_new_tokens: Limite máximo de tokens gerados por resposta.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    knowledge_base_path: Path = Path("data/knowledge_base")
    db_path: Path = Path("models/tulioai.db")
    atlas_output_path: Path = Path("data/_atlas")

    ollama_base_url: str = "http://127.0.0.1:11434"
    embedding_model: str = "embeddinggemma-2"
    embedding_dim: int = 768
    llm_model: str = "qwen3.5:4b"
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    reranker_enabled: bool = True

    hardware_profile: HardwareProfileName = "auto"

    chunk_size: int = Field(default=1000, gt=0)
    chunk_overlap: int = Field(default=200, ge=0)
    top_k_retrieval: int = Field(default=30, ge=1)
    top_k_rerank: int = Field(default=5, ge=1)
    rrf_k: int = Field(default=60, ge=1)
    peso_lexical: float = Field(default=1.0, ge=0.0, allow_inf_nan=False)
    reescrever_seguimento: ModoSeguimento = "desligado"
    min_relevance_score: float = Field(default=0.64, ge=0.0, le=1.0)

    context_window: int = Field(default=4096, ge=512)
    max_history_tokens: int = Field(default=1000, gt=0)
    max_history_turns: int = Field(default=5, ge=0)
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    max_new_tokens: int = Field(default=768, ge=1)

    @model_validator(mode="after")
    def _validar_invariantes(self) -> "Settings":
        """Garante relações consistentes entre parâmetros interdependentes."""
        if self.embedding_dim not in ALLOWED_EMBEDDING_DIMS:
            raise ValueError(f"embedding_dim deve ser um de {ALLOWED_EMBEDDING_DIMS}")
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap deve ser estritamente menor que chunk_size")
        if self.top_k_rerank > self.top_k_retrieval:
            raise ValueError("top_k_rerank não pode ser maior que top_k_retrieval")
        return self
