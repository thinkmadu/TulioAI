# Comparação de rodadas de avaliação

## Veredito

- Evidência completa: equivalente (89,2% para 90,0%, diferença de +0,8 pontos, intervalo de −1,7 a +3,9, 120 perguntas).
- Decisão certa: equivalente (62,5% para 62,5%, diferença de 0,0 pontos, intervalo de −3,1 a +3,1, 160 perguntas).

O que mudou de A para B:

- `com_llm`: sim para não
- `reranker_model`: `BAAI/bge-reranker-v2-m3` para `BAAI/bge-reranker-v2-m3-int8`

## O que aconteceu com cada pergunta

![Desfechos das perguntas em A e B](int8-desfechos.svg)

## Diferenças

![Diferenças com intervalo](int8-diferencas.svg)

| Métrica | A | B | Diferença | Intervalo | p | n | Veredito |
|---|---|---|---|---|---|---|---|
| Evidência completa | 89,2% | 90,0% | +0,8 | −1,7 a +3,9 | 1,000 | 120 | `equivalente` |
| Decisão certa | 62,5% | 62,5% | 0,0 | −3,1 a +3,1 | 1,000 | 160 | `equivalente` |
| Recall de evidência | 90,8% | 91,2% | +0,4 | −1,7 a +2,7 | 1,000 | 120 | diagnóstico |
| MRR de evidência | 87,8% | 88,2% | +0,4 | −2,1 a +3,1 | 1,000 | 120 | diagnóstico |
| Evidência perdida no corte | 0,0% | 0,0% | 0,0 | −1,7 a +2,3 | 1,000 | 120 | diagnóstico |
| Precisão do contexto | 23,0% | 23,0% | 0,0 | −2,1 a +2,2 | 1,000 | 120 | diagnóstico |
| Recall de nota | 97,1% | 97,1% | 0,0 | −2,4 a +2,4 | 1,000 | 120 | diagnóstico |
| Ganho com pergunta reescrita | 18,8% | 18,8% | 0,0 | −11,8 a +11,8 | 1,000 | 16 | diagnóstico |

## Quando responder

![Curva de risco e cobertura](int8-risco-cobertura.svg)

## Qualidade contra tempo

![Qualidade contra tempo](int8-tempo.svg)

| Etapa (mediana / p95, em segundos) | A | B |
|---|---|---|
| Vetor da pergunta | 0,12 / 0,24 | 0,03 / 0,05 |
| Busca | 0,00 / 0,01 | 0,00 / 0,01 |
| Reordenação | 35,50 / 56,82 | 10,29 / 16,37 |
| Geração | 36,93 / 107,30 | não rodou |
| Total | 72,94 / 137,46 | 10,23 / 16,23 |

## Perguntas que mudaram

Os desfechos por pergunta não foram comparados: só uma das rodadas gerou respostas.

## Limites

- As conclusões valem para este conjunto de perguntas e estas notas, não para qualquer base.
- `inconclusivo` não quer dizer igual: quer dizer que a amostra não permite saber.
- A sustentação das afirmações nas notas não foi medida nas duas rodadas.

## Manifesto

Conjunto `golden_corpus.jsonl` (`f7f723280a8e`), parte completa, sobre 24 notas (`2b5bcde75e40`). Avaliador versão 5.

| Campo | A | B |
|---|---|---|
| Data | `2026-12-26T14:06:58+00:00` | `2026-12-26T13:35:22+00:00` |
| Versão | `0.2.0` | `0.2.0` |
| Commit | `4abdb9383d7f` | `4abdb9383d7f` |
| Código com mudança não commitada | não | não |
| `embedding_model` | `embeddinggemma-2` | `embeddinggemma-2` |
| `embedding_dim` | `768` | `768` |
| `llm_model` | `qwen3.5:4b` | `qwen3.5:4b` |
| `reranker_model` | `BAAI/bge-reranker-v2-m3` | `BAAI/bge-reranker-v2-m3-int8` |
| `chunk_size` | `1000` | `1000` |
| `chunk_overlap` | `200` | `200` |
| `top_k_retrieval` | `30` | `30` |
| `top_k_rerank` | `5` | `5` |
| `min_relevance_score` | `0.64` | `0.64` |
| `context_window` | `4096` | `4096` |
| `max_history_tokens` | `1000` | `1000` |
| `max_history_turns` | `5` | `5` |
| `temperature` | `0.1` | `0.1` |
| `max_new_tokens` | `768` | `768` |
| `versao_ingestao` | `1` | `1` |
| `usa_reranker` | sim | sim |
| `com_llm` | sim | não |
| `pergunta_autonoma` | não | não |
| `repeticoes` | `1` | `1` |
| `embeddinggemma-2` | `f4981a15b998` | `f4981a15b998` |
| `qwen3.5:4b` | `d8b0f5e9760c` | ausente |
| `so` | `Linux` | `Linux` |
| `arquitetura` | `x86_64` | `x86_64` |
| `cpu_threads` | `8` | `8` |
| `ram_total_mib` | `19773` | `19773` |
| `python` | `3.12.3` | `3.12.3` |
