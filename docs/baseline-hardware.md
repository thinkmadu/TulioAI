# Baseline de hardware e ambiente de referência

Registro técnico do ambiente de referência usado para calibrar os perfis de execução e o benchmark da modernização do TulioAI (issue #19).

## Hardware e runtime verificados (20/12/2026)

| Componente | Estado verificado | Implicação no TulioAI |
| --- | --- | --- |
| Sistema operacional | Ubuntu 26.04.1 LTS (Kernel `7.0.0-48-generic`, x86_64) | Ambiente nativo principal de desenvolvimento. |
| CPU | 8 threads com `avx512f` e `avx512_vnni` | Boa base para busca vetorial SIMD e reranking ONNX na CPU. |
| Memória RAM | 19 GiB total (~7,9 GiB disponíveis em uso cotidiano, 3,4 GiB em swap) | Limitar contexto padrão a `4096` tokens e priorizar modelos 2B a 4B quantizados. |
| GPU integrada | Intel Iris Xe (TGL GT2, `/dev/dri/renderD128` e `libOpenCL.so.1`, sem `libze_loader`) | GPU via OpenVINO exige instalar Intel Level Zero no SO; fica como opção futura. |
| GPU dedicada | NVIDIA GeForce MX350 (2048 MiB VRAM, Driver `580.196.07`, CUDA `13.0`) | Arquitetura Pascal (`sm_61`) sem suporte no CUDA 13; deve ser ignorada pelo `HardwareProfile`. |
| Python e gerenciador | Python `3.12.3` e `uv 0.11.27` | Fixar `.python-version` em `3.12`. |
| SQLite | `3.46.1`, `enable_load_extension=True`, FTS5 `unicode61 remove_diacritics 2` testado | Busca lexical em português sem sensibilidade a acentos validada localmente. |
| Runtimes LLM | Ollama e `llama.cpp` ainda não instalados no host | Pré-requisito para preencher as medições abaixo. |

## Medições Ollama (pendente)

A preencher após instalar o Ollama localmente e baixar `embeddinggemma-2`, `qwen3.5:4b` e `gemma4:e2b` (contexto `4096`):

| Modelo | Modo | Throughput (tokens/s) | Pico de RAM do processo | Observações |
| --- | --- | --- | --- | --- |
| `embeddinggemma-2` | embed | pendente | pendente | Validar também truncamento `768`/`512`/`256`. |
| `qwen3.5:4b` | `think=false` | pendente | pendente | Primeiro candidato do perfil `balanced`. |
| `gemma4:e2b` | padrão | pendente | pendente | Alternativa leve para sessões com pouca RAM livre. |

## Síntese do baseline (a preencher após medição)

- **O que mostra:** pendente de execução no Ollama local.
- **O que não mostra:** pendente de execução no Ollama local.
- **Por que é assim (com N e motivo da variação medida):** pendente de execução no Ollama local.
