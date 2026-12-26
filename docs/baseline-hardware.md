# Baseline de hardware e ambiente de referência

Registro técnico do ambiente de referência usado para calibrar os perfis de execução e o benchmark da modernização do TulioAI (issue `#19`).

## Hardware e runtime verificados

| Componente | Estado verificado | Implicação no TulioAI |
| --- | --- | --- |
| Sistema operacional | Ubuntu 26.04.1 LTS (Kernel `7.0.0-48-generic`, x86_64) | Ambiente nativo principal de desenvolvimento. |
| CPU | 8 threads com `avx2`, `avx512f` e `avx512_vnni` | Base para busca vetorial SIMD e reranking ONNX na CPU. |
| Memória RAM | 19 GiB total (`19.773 MiB`; `14.210 MiB` disponíveis no início da medição de 22/12/2026) | Limitar contexto padrão a `4096` tokens e priorizar modelos 2B a 4B quantizados. |
| GPU integrada | Intel Iris Xe (TGL GT2, `/dev/dri/renderD128` e `libOpenCL.so.1`, sem `libze_loader`) | GPU via OpenVINO exige instalar Intel Level Zero no SO; fica como opção futura. |
| GPU dedicada | NVIDIA GeForce MX350 (`2048 MiB` VRAM, Driver `580.196.07`, CUDA `13.0`, CC `6.1`) | Ignorada pelo `HardwareProfile` (CC `< 7.5` e VRAM `< 4096 MiB`). No Ollama `0.40.25`, `cuda_v13` descarta a placa e há fallback automático para `cuda_v12` (`1,9 GiB`). |
| Python e gerenciador | Python `3.12.3` e `uv 0.11.27` | `.python-version` fixado em `3.12`. |
| SQLite | `3.46.1`, `enable_load_extension=True`, FTS5 `unicode61 remove_diacritics 2` | Busca lexical em português sem sensibilidade a acentos validada localmente. |
| Runtime LLM | Ollama `0.40.25` em `127.0.0.1:11434` (`embeddinggemma-2:latest`, `qwen3.5:4b`, `gemma4:e2b`) | Testado localmente com bypass de proxy para loopback (`trust_env=False` / `NO_PROXY=127.0.0.1,localhost`). |
| Reranker ONNX | `BAAI/bge-reranker-v2-m3` (`fastembed 0.10.0`, `CPUExecutionProvider`, 4 threads) | Peso baixado (`2,29 GB`); carga inicial em `144,04 s` (com download) e pico `VmHWM` de `2.119,6 MiB` (`2.343,8 MiB` ao final do eval). |

## Medições Ollama (22/12/2026)

Condições: `num_ctx=4096`, `temperature=0.1`, `num_predict=256`, `think=false`, warmup prévio e descarregamento do modelo anterior (`keep_alive=0`) entre trocas. `embeddinggemma-2` medido em 3 lotes de 10 trechos em português (`title: none | text: ...`); LLMs medidos em 3 prompts didáticos distintos em português.

| Modelo | Modo / dimensão | Throughput | Pico de RSS (`ollama`) | Observações |
| --- | --- | --- | --- | --- |
| `embeddinggemma-2:latest` | embed `768` | `0,224 s`/lote (`22,4 ms`/texto) | `1.693,2 MiB` | Rodadas: `0,241`, `0,224`, `0,222 s`; norma média `1,0000`. |
| `embeddinggemma-2:latest` | embed `512` | `0,213 s`/lote (`21,3 ms`/texto) | `1.694,8 MiB` | Rodadas: `0,215`, `0,205`, `0,213 s`; norma média `1,0000`. |
| `embeddinggemma-2:latest` | embed `256` | `0,212 s`/lote (`21,2 ms`/texto) | `1.694,3 MiB` | Rodadas: `0,204`, `0,212`, `0,213 s`; norma média `1,0000`. |
| `qwen3.5:4b` | `think=false` | mediana `5,45 tokens/s` (`5,19`–`5,82`) | `3.658,7 MiB` | Prompt eval `33,1`–`35,2 tokens/s`; warmup `6,13 s`; `wall_s` de `16,0` a `41,3 s`. |
| `gemma4:e2b` | `think=false` | mediana `8,06 tokens/s` (`6,55`–`8,40`) | `4.762,7 MiB` | Prompt eval `138,5`–`158,2 tokens/s`; warmup `9,54 s`; `wall_s` de `13,4` a `30,9 s`. Mais rápido, porém `+1.104 MiB` de RSS sobre o `qwen3.5:4b`. |

## Avaliação RAG offline e com reranker (22/12/2026)

Executada com `embeddinggemma-2` (`768`), `min_relevance_score=0.35` (padrão atual) e `BAAI/bge-reranker-v2-m3` em CPU (4 threads). O corpus local (`tests/eval/local/corpus/`) não é versionado.

| Conjunto | Configuração | N | Indexação (1ª / 2ª) | `Recall@5` | `MRR@10` | Abstenção correta | Cobertura factual | Duração |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `golden_public.jsonl` | RRF sem reranker | 12 (9 resp. / 3 s/ resp.) | `4,62 s` / `0,00 s` | `1,0000` | `1,0000` | `0,0000` | n/a | `0,33 s` |
| `golden_public.jsonl` | RRF + `bge-reranker-v2-m3` | 12 (9 resp. / 3 s/ resp.) | `4,62 s` / `0,00 s` | `1,0000` | `1,0000` | `0,0000` | n/a | `119,26 s` |
| `golden_public.jsonl` | RRF + reranker + `qwen3.5:4b` | 12 (9 resp. / 3 s/ resp.) | `4,62 s` / `0,00 s` | `1,0000` | `1,0000` | `0,0000` | `0,8333` (`exata`: `0,90`, `semantica`: `0,75`) | `549,35 s` |
| `golden_ptbr.jsonl` (local) | RRF sem reranker | 40 (32 resp. / 8 s/ resp.) | `9,53 s` / `0,01 s` | `1,0000` | `0,9635` | `0,0000` | n/a | `3,96 s` |
| `golden_ptbr.jsonl` (local) | RRF + `bge-reranker-v2-m3` | 40 (32 resp. / 8 s/ resp.) | `9,53 s` / `0,01 s` | `1,0000` | `0,9844` | `0,0000` | n/a | `1.208,09 s` |

Detalhe por categoria em `golden_ptbr.jsonl` (`N=40`):

- Sem reranker: `exata` (`N=10`) `MRR@10=0,8833`, `semantica` (`N=14`) `1,0000`, `multi_hop` (`N=8`) `1,0000`.
- Com reranker: `exata` (`N=10`) `MRR@10=1,0000`, `semantica` (`N=14`) `1,0000`, `multi_hop` (`N=8`) `0,9375`.

## Distribuição do score denso e calibração de abstenção

Com `embeddinggemma-2` (`768`), o padrão `min_relevance_score=0.35` nunca abstém porque até perguntas fora do assunto retornam similaridade cosseno acima de `0,59`:

| Conjunto | Respondíveis (mín / med / máx) | Sem resposta (mín / med / máx) | Melhor ponto medido |
| --- | --- | --- | --- |
| `golden_public.jsonl` (`N=12`) | `0,7515` / `0,7755` / `0,8684` | `0,5979` / `0,5983` / `0,6766` | `0,70`: abstenção `1,000`, falsa abstenção `0,000` |
| `golden_ptbr.jsonl` (`N=40`) | `0,7347` / `0,7960` / `0,8745` | `0,6178` / `0,6561` / `0,7488` | `0,70`: abstenção `0,875` (`7/8`), falsa abstenção `0,000` (`0/32`); `0,75`: abstenção `1,000` (`8/8`), falsa abstenção `0,094` (`3/32`) |

> [!NOTE]
> Com base nesta medição, o padrão `min_relevance_score` em `src/tulioai/config.py` e `.env.example` foi ajustado de `0.35` para `0.70`. Vale revalidar o limiar em cofres maiores (dezenas ou centenas de notas).
>
> **Atualização de 26/12/2026:** com 160 perguntas sobre 24 notas, o padrão passou para `0.64` ([resultados](avaliacao.md)). No `golden_ptbr.jsonl`, o valor novo continua sem falsa abstenção (`0/32`), mas barra só `3/8` das perguntas sem resposta. As outras `5/8` chegam ao modelo, que precisa recusar.

## Síntese do baseline

- **O que mostra:** o `embeddinggemma-2` indexa rápido em `768`/`512`/`256` (`21`–`22 ms`/texto, norma `1,0`), o `gemma4:e2b` gera mais rápido que o `qwen3.5:4b` (`8,06` vs `5,45 tokens/s`) consumindo `1,1 GiB` a mais de RSS, o reranker `BAAI/bge-reranker-v2-m3` em CPU eleva o `MRR@10` em `golden_ptbr.jsonl` (`0,9635` → `0,9844`, `exata` `0,8833` → `1,0000`) ao custo de `~30 s`/pergunta (`305x` mais lento), e o limiar padrão `0.35` falha em abster (`0,000` nos dois conjuntos) enquanto `0.70` separa quase tudo sem falsa abstenção.
- **O que não mostra:** qualidade de recuperação e latência em cofres grandes (dezenas ou centenas de notas), cobertura factual do `qwen3.5:4b` em `golden_ptbr.jsonl` (`N=40`) ou do `gemma4:e2b`, nem o comportamento sob pouca RAM livre (havia `14,2 GiB` livres no início) ou com `CUDA_VISIBLE_DEVICES=""` forçando CPU pura no Ollama.
- **Por que é assim (com N e motivo da variação medida):** os corpora medidos são pequenos (`N=12` em 1 nota e `N=40` em 4 notas), o que satura `Recall@5` em `1,0000` e faz uma única troca de posição alterar `MRR@10` em `0,016`–`0,062`; a variação de throughput entre rodadas (`5,19`–`5,82 tokens/s` no `qwen3.5:4b` e `6,55`–`8,40 tokens/s` no `gemma4:e2b`) decorre do comprimento diferente dos 3 prompts (`83`–`256` tokens), do compartilhamento da MX350 via `cuda_v12` e de oscilações térmicas/RAM do notebook; e o tempo alto do reranker vem de executar um cross-encoder de `2,29 GB` em FP32 na CPU sobre todos os candidatos recuperados.
