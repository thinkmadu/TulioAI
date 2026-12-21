# Spec 006: Reranker ONNX, HardwareProfile e avaliador offline

Issue: `#25`. Depende das Specs `004` (SQLite) e `005` (RRF, Ollama e CLI).

## Objetivo

Adicionar reordenação semântica local sem PyTorch (`BAAI/bge-reranker-v2-m3` via `fastembed` ONNX), detecção segura de hardware com diagnóstico em `tulioai doctor` e avaliação objetiva em Python puro no comando `tulioai eval`.

## Restrições e licenças

- Nenhum pacote novo em `pyproject.toml`: usa apenas biblioteca padrão e dependências já declaradas (`fastembed`, `httpx`, `typer`, `rich`, `pydantic`).
- Proibido `Jina Reranker v3.5` (CC BY-NC) e `ragas` (puxa `langchain-core`).
- Jamais ativar `float16` no `embeddinggemma-2`.
- GPUs NVIDIA com menos de `4096 MiB` de VRAM ou Compute Capability abaixo de `7.5` são ignoradas automaticamente para evitar falhas em CUDA 13+.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `src/tulioai/hardware.py` | `GpuInfo`, `HardwareInfo`, `HardwareProfile`, `detectar_hardware`, `parsear_nvidia_smi`, `selecionar_perfil`, `diagnosticar_ollama` |
| `src/tulioai/adapters/reranker.py` | `FastEmbedReranker` implementando `RerankerProtocol` |
| `src/tulioai/services/eval_service.py` | `EvalItem`, `EvalResultadoItem`, `EvalCategoriaResumo`, `EvalResumo`, `carregar_golden`, `avaliar_conjunto`, `formatar_relatorio_eval` |
| `src/tulioai/services/rag_service.py` | Parâmetro opcional `reranker` em `RagService` |
| `src/tulioai/cli.py` | Subcomandos `tulioai doctor` e `tulioai eval`, e injeção opcional do reranker em `criar_rag` |

## HardwareProfile e `tulioai doctor`

- `parsear_nvidia_smi(saida)`: lê linhas CSV `nome, VRAM MiB, compute_cap`. Marca `ignorada=True` se `vram_mib < 4096` ou `compute_cap is None` ou `compute_cap < 7.5`.
- `detectar_hardware(...)`: lê SO/arquitetura (`platform`), threads de CPU (`os.cpu_count`), RAM (`MemTotal` e `MemAvailable` em `/proc/meminfo` no Linux), flags SIMD (`avx2`, `avx512f`, `avx512_vnni`), GPUs (`nvidia-smi` via `shutil.which`) e status do Ollama (`GET /api/tags`, timeout curto de 3 s). Dependências injetáveis para teste sem hardware real.
- `selecionar_perfil(info, preferencia="auto")`:
  - `apple-silicon`: macOS `arm64`, `CPUExecutionProvider`, `usar_cuda=False`, `context_window_sugerido=4096`, `llm_sugerido="qwen3.5:4b"`, `usar_reranker=True`.
  - `gpu-high`: GPU NVIDIA elegível com `vram_mib >= 8192`, `CUDAExecutionProvider` + `CPUExecutionProvider`, `usar_cuda=True`, `context_window_sugerido=8192`, `llm_sugerido="qwen3.5:4b"`, `usar_reranker=True`.
  - `cpu-light`: sem GPU elegível e (`ram_total_mib < 12288` ou `ram_disponivel_mib < 4096`), `CPUExecutionProvider`, `usar_cuda=False`, `context_window_sugerido=2048`, `llm_sugerido="gemma4:e2b"`, `usar_reranker=False`.
  - `balanced`: demais casos, `CPUExecutionProvider`, `usar_cuda=False`, `threads_onnx=max(1, cpu_threads // 2)`, `context_window_sugerido=4096`, `llm_sugerido="qwen3.5:4b"`, `usar_reranker=True`.
  - Quando o usuário força um perfil por `HARDWARE_PROFILE`, respeita o nome pedido, mas nunca ativa CUDA sem GPU NVIDIA elegível.
- `tulioai doctor [--json]`: exibe hardware, GPUs (com motivo quando ignoradas), perfil selecionado, banco SQLite e status dos modelos no Ollama. Sai com `0` em diagnóstico normal (mesmo com Ollama parado) e `1` em configuração inválida.

## Reranker ONNX

- `FastEmbedReranker(modelo="BAAI/bge-reranker-v2-m3", *, threads=None, providers=("CPUExecutionProvider",), cuda=False, cache_dir=None, batch_size=32, backend=None)`.
- Rejeita modelos contendo `jina-reranker-v3` ou `jina-reranker-v2-base-multilingual` (CC BY-NC) com `ValueError`.
- `_criar_reranker` respeita `selecionar_perfil(detectar_hardware(consultar_ollama=False), settings.hardware_profile)`.
- Carregamento preguiçoso (`TextCrossEncoder`) apenas na primeira chamada de `rerank()` quando `backend` não é injetado.
- Função pura: não altera os `Documento` de entrada; copia `metadados`, preserva `score_denso` e grava `score_reranker`; atualiza `score` para `float(score_reranker)`.
- Valida contagem igual à entrada e valores finitos (`math.isfinite`), lançando `RuntimeError` em falha.
- Ordena por `score_reranker` decrescente, desempata por `score_denso` decrescente (`None` por último) e depois `chunk_id` crescente; corta em `top_k`.
- No `RagService`: quando `reranker` é fornecido e `settings.reranker_enabled=True`, `fundir_rrf` mantém até `top_k_retrieval` candidatos e o reranker seleciona até `top_k_rerank`. `Fonte.relevancia_score` continua usando `score_denso`.

## Avaliador offline (`tulioai eval`)

- Lê JSONL com schema de `tests/eval/README.md` (`id`, `category`, `question`, `answerable`, `expected_sources`, `expected_headings`, `expected_facts`).
- Compara fontes por caminho POSIX completo ou nome base do arquivo (`Path(caminho).name`).
- Métricas em Python puro (uma única etapa de recuperação e reranking por pergunta; arquivos únicos deduplicados após o ranking antes do corte em `10`; caminhos vazios ignorados; `expected_sources` deduplicadas):
  - `Recall@5` (perguntas respondíveis): fração de `expected_sources` distintas entre os 5 primeiros arquivos únicos recuperados.
  - `MRR@10` (perguntas respondíveis): `1 / pos` da primeira fonte esperada entre os 10 primeiros arquivos únicos (ou `0.0`).
  - `abstencao_correta` (perguntas `sem_resposta`): fração em que `absteve=True`.
  - `cobertura_factual` (perguntas respondíveis com `expected_facts`, apenas com `--com-llm`): fração de fatos encontrados no texto da resposta (minúsculas, sem acentos).
- `tulioai eval [--dataset CAMINHO] [--sem-reranker] [--com-llm] [--json]`: padrão `tests/eval/golden_public.jsonl`, modo somente-recuperação por padrão. Sai com `0` em sucesso e `1` em erro de configuração, arquivo, índice ou Ollama.

## Critérios de aceitação

- **CA-1 Hardware:** `parsear_nvidia_smi` ignora GPUs com `< 4096 MiB` ou `compute_cap < 7.5` (como MX350 `2048 MiB`, `6.1`) e aceita GPUs modernas (`>= 4096 MiB` e `>= 7.5`).
- **CA-2 Perfis:** `selecionar_perfil` escolhe `cpu-light`, `balanced`, `gpu-high` e `apple-silicon` conforme hardware e nunca liga CUDA sem GPU elegível.
- **CA-3 Reranker:** `FastEmbedReranker` não carrega o modelo no `__init__`, rejeita `jina-reranker-v3`, valida contagem e valores finitos, reordena sem mutar entradas e respeita `top_k`.
- **CA-4 RagService:** com reranker ativo, envia candidatos até `top_k_retrieval` e mantém `top_k_rerank`, preservando `score_denso` nas fontes; com `reranker_enabled=False`, não chama o reranker.
- **CA-5 Eval:** `carregar_golden` valida `tests/eval/golden_public.jsonl`; `avaliar_conjunto` calcula `Recall@5`, `MRR@10`, `abstencao_correta` e `cobertura_factual` corretamente (incluindo acentuação).
- **CA-6 CLI:** `tulioai doctor [--json]` e `tulioai eval [--json] [--sem-reranker]` funcionam com dublês sem rede e sem baixar modelos.
- **CA-7:** nenhum pacote novo e nenhum teste dependente de rede ou GPU real.
