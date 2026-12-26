# Comparação de rodadas de avaliação

## Veredito

- Evidência completa: melhorou (80,8% para 89,2%, diferença de +8,3 pontos, intervalo de +1,1 a +15,7, 120 perguntas).
- Decisão certa: equivalente (59,6% para 59,6%, diferença de 0,0 pontos, intervalo de −3,1 a +3,1, 160 perguntas).

O que mudou de A para B:

- `commit`: `ea42376fcd85` para `8500b332bf9c`
- `com_llm`: não para sim
- `usa_reranker`: não para sim

> **Aviso:** Mudaram 2 coisas ao mesmo tempo (commit, usa_reranker): não dá para atribuir a diferença a uma delas.

## O que aconteceu com cada pergunta

![Desfechos das perguntas em A e B](reranker-desfechos.svg)

## Diferenças

![Diferenças com intervalo](reranker-diferencas.svg)

| Métrica | A | B | Diferença | Intervalo | p | n | Veredito |
|---|---|---|---|---|---|---|---|
| Evidência completa | 80,8% | 89,2% | +8,3 | +1,1 a +15,7 | 0,013 | 120 | `melhorou` |
| Decisão certa | 59,6% | 59,6% | 0,0 | −3,1 a +3,1 | 1,000 | 160 | `equivalente` |
| Recall de evidência | 83,8% | 90,8% | +7,1 | +0,8 a +13,5 | 0,010 | 120 | diagnóstico |
| MRR de evidência | 78,1% | 87,8% | +9,6 | +2,9 a +16,4 | 0,001 | 120 | diagnóstico |
| Evidência perdida no corte | 0,0% | 0,0% | 0,0 | −1,7 a +2,3 | 1,000 | 120 | diagnóstico |
| Precisão do contexto | 21,0% | 23,0% | +2,0 | −0,5 a +4,5 | 0,006 | 120 | diagnóstico |
| Recall de nota | 93,8% | 97,1% | +3,3 | −0,7 a +8,1 | 0,078 | 120 | diagnóstico |
| Ganho com pergunta reescrita | 25,0% | 18,8% | −6,2 | −26,2 a +11,8 | 1,000 | 16 | diagnóstico |

## Quando responder

![Curva de risco e cobertura](reranker-risco-cobertura.svg)

## Qualidade contra tempo

![Qualidade contra tempo](reranker-tempo.svg)

| Etapa (mediana / p95, em segundos) | A | B |
|---|---|---|
| Vetor da pergunta | 0,44 / 1,17 | 0,11 / 2,87 |
| Busca | 0,01 / 0,01 | 0,00 / 0,01 |
| Reordenação | não rodou | 31,19 / 45,77 |
| Geração | não rodou | 37,22 / 94,60 |
| Total | 0,45 / 1,17 | 59,81 / 132,77 |

## Perguntas que mudaram

Os desfechos por pergunta não foram comparados: só uma das rodadas gerou respostas.

## Limites

- As conclusões valem para este conjunto de perguntas e estas notas, não para qualquer base.
- `inconclusivo` não quer dizer igual: quer dizer que a amostra não permite saber.
- A sustentação das afirmações nas notas não foi medida nas duas rodadas.

## Manifesto

Conjunto `golden_corpus.jsonl` (`793abb15bba6`), parte completa, sobre 24 notas (`2b5bcde75e40`). Avaliador versão 4.

| Campo | A | B |
|---|---|---|
| Data | `2026-12-26T02:14:41+00:00` | `2026-12-26T03:21:47+00:00` |
| Versão | `0.2.0` | `0.2.0` |
| Commit | `ea42376fcd85` | `8500b332bf9c` |
| Código com mudança não commitada | não | não |
| `embedding_model` | `embeddinggemma-2` | `embeddinggemma-2` |
| `embedding_dim` | `768` | `768` |
| `llm_model` | `qwen3.5:4b` | `qwen3.5:4b` |
| `reranker_model` | `BAAI/bge-reranker-v2-m3` | `BAAI/bge-reranker-v2-m3` |
| `chunk_size` | `1000` | `1000` |
| `chunk_overlap` | `200` | `200` |
| `top_k_retrieval` | `30` | `30` |
| `top_k_rerank` | `5` | `5` |
| `min_relevance_score` | `0.7` | `0.7` |
| `context_window` | `4096` | `4096` |
| `max_history_tokens` | `1000` | `1000` |
| `max_history_turns` | `5` | `5` |
| `temperature` | `0.1` | `0.1` |
| `max_new_tokens` | `768` | `768` |
| `versao_ingestao` | `1` | `1` |
| `usa_reranker` | não | sim |
| `com_llm` | não | sim |
| `pergunta_autonoma` | não | não |
| `repeticoes` | `1` | `1` |
| `embeddinggemma-2` | `f4981a15b998` | `f4981a15b998` |
| `qwen3.5:4b` | ausente | `d8b0f5e9760c` |
| `so` | `Linux` | `Linux` |
| `arquitetura` | `x86_64` | `x86_64` |
| `cpu_threads` | `8` | `8` |
| `ram_total_mib` | `19773` | `19773` |
| `python` | `3.12.3` | `3.12.3` |
