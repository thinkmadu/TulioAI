# Spec 002: Configuração única (`pydantic-settings`), bootstrap e empacotamento `uv`

## Objetivo

Centralizar o carregamento e validação de variáveis de ambiente em `tulioai.config.Settings`, fornecer uma factory única em `tulioai.bootstrap`, migrar o projeto para `src/tulioai/` gerenciado por `uv` em Python 3.12 e remover os scripts legados quebrados.

## Fora de escopo

- Publicação do site Zensical e workflow `docs.yml` (issue `#21`).
- Implementação da CLI `Typer` e ponto de entrada `tulioai` (issue `#24`).

## Schema de `Settings`

| Variável `.env` | Tipo | Padrão | Validação |
| --- | --- | --- | --- |
| `KNOWLEDGE_BASE_PATH` | `Path` | `data/knowledge_base` | caminho local |
| `DB_PATH` | `Path` | `models/tulioai.db` | quebra limpa (substitui `FAISS_PATH`) |
| `ATLAS_OUTPUT_PATH` | `Path` | `data/_atlas` | separado de `knowledge_base` |
| `OLLAMA_BASE_URL` | `str` | `http://127.0.0.1:11434` | URL base HTTP |
| `EMBEDDING_MODEL` | `str` | `embeddinggemma-2` | Apache 2.0 |
| `EMBEDDING_DIM` | `Literal[128, 256, 512, 768]` | `768` | Matryoshka |
| `LLM_MODEL` | `str` | `qwen3.5:4b` | Apache 2.0 |
| `RERANKER_MODEL` | `str` | `BAAI/bge-reranker-v2-m3` | Apache 2.0 |
| `RERANKER_ENABLED` | `bool` | `true` | booleano |
| `HARDWARE_PROFILE` | `Literal["auto", "cpu-light", "balanced", "gpu-high", "apple-silicon"]` | `auto` | perfil |
| `CHUNK_SIZE` | `int` | `1000` | `> 0` |
| `CHUNK_OVERLAP` | `int` | `200` | `>= 0` e `< CHUNK_SIZE` |
| `TOP_K_RETRIEVAL` | `int` | `30` | `>= 1` |
| `TOP_K_RERANK` | `int` | `5` | `>= 1` e `<= TOP_K_RETRIEVAL` |
| `RRF_K` | `int` | `60` | `>= 1` |
| `PESO_LEXICAL` | `float` | `1.0` | `>= 0` e finito |
| `REESCREVER_SEGUIMENTO` | `Literal["desligado", "juntar", "reescrever"]` | `desligado` | modo da busca com histórico |
| `MIN_RELEVANCE_SCORE` | `float` | `0.64` | `[0.0, 1.0]` |
| `CONTEXT_WINDOW` | `int` | `4096` | `>= 512` |
| `MAX_HISTORY_TOKENS` | `int` | `1000` | `> 0` |
| `MAX_HISTORY_TURNS` | `int` | `5` | `>= 0` |
| `TEMPERATURE` | `float` | `0.1` | `[0.0, 2.0]` |
| `MAX_NEW_TOKENS` | `int` | `768` | `>= 1` |

## Decisões de empacotamento

- Runtime principal sem PyTorch, sem LangChain, sem FAISS, sem `gdown` e sem `ragas`.
- Extra opcional `[local]` fixa wheel CPU explícita para `torch` via índice `pytorch-cpu` no `pyproject.toml`.
- Ferramentas `ruff` (regras Google `D`), `pyright` (`standard`), `pytest`, `pytest-cov`, `pre-commit` e `pip-audit` agrupadas no extra `[dev]`.
- Remoção de `main_new.py`, `setup_env.py`, `tests/test_installation.py` e `requirements.txt`.

## Critérios de aceitação

- **CA-1:** Dado valores inválidos (`CHUNK_OVERLAP >= CHUNK_SIZE`, `MIN_RELEVANCE_SCORE` fora de `[0, 1]`, `EMBEDDING_DIM` fora de `{128, 256, 512, 768}` ou `TOP_K_RERANK > TOP_K_RETRIEVAL`), quando `Settings` é instanciado, então falha explicitamente com `ValidationError`.
- **CA-2:** Dado um `.env` válido em diretório temporário, quando `criar_contexto` é chamado com `env_file`, então retorna `AppContext` com as configurações carregadas sem depender de subprocessos.
- **CA-3:** `uv lock --check`, `ruff check .`, `ruff format --check .`, `pyright`, `pytest` e `pip-audit --strict` terminam com código `0`.
