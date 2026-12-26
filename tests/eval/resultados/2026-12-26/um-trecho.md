# Comparação de rodadas de avaliação

## Veredito

- Evidência completa: piorou (80,8% para 55,8%, diferença de −25,0 pontos, intervalo de −34,4 a −15,5, 120 perguntas).
- Decisão certa: equivalente (59,6% para 59,6%, diferença de 0,0 pontos, intervalo de −3,1 a +3,1, 160 perguntas).

O que mudou de A para B:

- `top_k_rerank`: `5` para `1`

## O que aconteceu com cada pergunta

![Desfechos das perguntas em A e B](um-trecho-desfechos.svg)

## Diferenças

![Diferenças com intervalo](um-trecho-diferencas.svg)

| Métrica | A | B | Diferença | Intervalo | p | n | Veredito |
|---|---|---|---|---|---|---|---|
| Evidência completa | 80,8% | 55,8% | −25,0 | −34,4 a −15,5 | 0,000 | 120 | `piorou` |
| Decisão certa | 59,6% | 59,6% | 0,0 | −3,1 a +3,1 | 1,000 | 160 | `equivalente` |
| Recall de evidência | 83,8% | 64,2% | −19,6 | −27,3 a −11,9 | 0,000 | 120 | diagnóstico |
| MRR de evidência | 78,1% | 72,5% | −5,6 | −9,4 a −2,0 | 0,000 | 120 | diagnóstico |
| Evidência perdida no corte | 0,0% | 0,0% | 0,0 | −1,7 a +2,3 | 1,000 | 120 | diagnóstico |
| Precisão do contexto | 21,0% | 72,5% | +51,5 | +41,7 a +59,4 | 0,000 | 120 | diagnóstico |
| Recall de nota | 93,8% | 76,2% | −17,5 | −24,4 a −10,7 | 0,000 | 120 | diagnóstico |
| Ganho com pergunta reescrita | 25,0% | 43,8% | +18,8 | −15,0 a +48,4 | 0,375 | 16 | diagnóstico |
| Abstenção indevida | 23,3% | 23,3% | 0,0 | −1,7 a +2,3 | 1,000 | 120 | diagnóstico |
| Resposta indevida | 57,5% | 57,5% | 0,0 | −5,1 a +6,7 | 1,000 | 40 | diagnóstico |

## Por categoria

Desfechos certos e intervalo de Wilson de 95%. São poucos casos por linha: serve para achar onde olhar, não para concluir.

| Categoria | A | B |
|---|---|---|
| `exata` | 37/40 (80% a 97%) | 34/40 (71% a 93%) |
| `multi_hop` | 16/24 (47% a 82%) | 0/24 (0% a 14%) |
| `seguimento` | 6/16 (18% a 61%) | 3/16 (7% a 43%) |
| `sem_resposta` | 17/40 (29% a 58%) | 17/40 (29% a 58%) |
| `semantica` | 20/40 (35% a 65%) | 16/40 (26% a 55%) |

## Quando responder

![Curva de risco e cobertura](um-trecho-risco-cobertura.svg)

## Qualidade contra tempo

![Qualidade contra tempo](um-trecho-tempo.svg)

| Etapa (mediana / p95, em segundos) | A | B |
|---|---|---|
| Vetor da pergunta | 0,44 / 1,17 | 0,39 / 0,96 |
| Busca | 0,01 / 0,01 | 0,01 / 0,01 |
| Total | 0,45 / 1,17 | 0,40 / 0,97 |

## Perguntas que mudaram

### Passaram a errar

| Pergunta | Categoria | Antes | Depois |
|---|---|---|---|
| `g1-multi_hop-03` | `multi_hop` | Achou tudo | Faltou evidência |
| `g1-seguimento-02` | `seguimento` | Achou tudo | Faltou evidência |
| `g1-seguimento-03` | `seguimento` | Achou tudo | Faltou evidência |
| `g2-semantica-05` | `semantica` | Achou tudo | Faltou evidência |
| `g2-multi_hop-02` | `multi_hop` | Achou tudo | Faltou evidência |
| `g2-multi_hop-03` | `multi_hop` | Achou tudo | Faltou evidência |
| `g2-multi_hop-04` | `multi_hop` | Achou tudo | Faltou evidência |
| `g3-multi_hop-02` | `multi_hop` | Achou tudo | Faltou evidência |
| `g3-multi_hop-04` | `multi_hop` | Achou tudo | Faltou evidência |
| `g3-seguimento-02` | `seguimento` | Achou tudo | Faltou evidência |
| `g4-exata-01` | `exata` | Achou tudo | Faltou evidência |
| `g4-multi_hop-01` | `multi_hop` | Achou tudo | Faltou evidência |
| `g4-multi_hop-02` | `multi_hop` | Achou tudo | Faltou evidência |
| `g4-multi_hop-03` | `multi_hop` | Achou tudo | Faltou evidência |
| `g5-exata-03` | `exata` | Achou tudo | Faltou evidência |
| `g5-semantica-02` | `semantica` | Achou tudo | Faltou evidência |
| `g5-semantica-07` | `semantica` | Achou tudo | Faltou evidência |
| `g5-multi_hop-01` | `multi_hop` | Achou tudo | Faltou evidência |
| `g5-multi_hop-02` | `multi_hop` | Achou tudo | Faltou evidência |
| `g5-multi_hop-03` | `multi_hop` | Achou tudo | Faltou evidência |
| `g5-multi_hop-04` | `multi_hop` | Achou tudo | Faltou evidência |
| `g6-exata-03` | `exata` | Achou tudo | Faltou evidência |
| `g6-semantica-02` | `semantica` | Achou tudo | Faltou evidência |
| `g6-multi_hop-01` | `multi_hop` | Achou tudo | Faltou evidência |
| `g6-multi_hop-03` | `multi_hop` | Achou tudo | Faltou evidência |
| `g6-multi_hop-04` | `multi_hop` | Achou tudo | Faltou evidência |

### Passaram a acertar

Nenhuma.

## Limites

- As conclusões valem para este conjunto de perguntas e estas notas, não para qualquer base.
- `inconclusivo` não quer dizer igual: quer dizer que a amostra não permite saber.
- A sustentação das afirmações nas notas não foi medida nas duas rodadas.

## Manifesto

Conjunto `golden_corpus.jsonl` (`793abb15bba6`), parte completa, sobre 24 notas (`2b5bcde75e40`). Avaliador versão 4.

| Campo | A | B |
|---|---|---|
| Data | `2026-12-26T02:14:41+00:00` | `2026-12-26T02:16:14+00:00` |
| Versão | `0.2.0` | `0.2.0` |
| Commit | `ea42376fcd85` | `ea42376fcd85` |
| Código com mudança não commitada | não | não |
| `embedding_model` | `embeddinggemma-2` | `embeddinggemma-2` |
| `embedding_dim` | `768` | `768` |
| `llm_model` | `qwen3.5:4b` | `qwen3.5:4b` |
| `reranker_model` | `BAAI/bge-reranker-v2-m3` | `BAAI/bge-reranker-v2-m3` |
| `chunk_size` | `1000` | `1000` |
| `chunk_overlap` | `200` | `200` |
| `top_k_retrieval` | `30` | `30` |
| `top_k_rerank` | `5` | `1` |
| `min_relevance_score` | `0.7` | `0.7` |
| `context_window` | `4096` | `4096` |
| `max_history_tokens` | `1000` | `1000` |
| `max_history_turns` | `5` | `5` |
| `temperature` | `0.1` | `0.1` |
| `max_new_tokens` | `768` | `768` |
| `versao_ingestao` | `1` | `1` |
| `usa_reranker` | não | não |
| `com_llm` | não | não |
| `pergunta_autonoma` | não | não |
| `repeticoes` | `1` | `1` |
| `embeddinggemma-2` | `f4981a15b998` | `f4981a15b998` |
| `so` | `Linux` | `Linux` |
| `arquitetura` | `x86_64` | `x86_64` |
| `cpu_threads` | `8` | `8` |
| `ram_total_mib` | `19773` | `19773` |
| `python` | `3.12.3` | `3.12.3` |
