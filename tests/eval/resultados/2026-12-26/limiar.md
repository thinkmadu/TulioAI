# Comparação de rodadas de avaliação

## Veredito

- Evidência completa: equivalente (89,2% para 89,2%, diferença de 0,0 pontos, intervalo de −2,2 a +2,0, 120 perguntas).
- Resposta com todos os fatos: melhorou (73,3% para 93,3%, diferença de +20,0 pontos, intervalo de +11,3 a +29,7, 120 perguntas).
- Decisão certa: melhorou (80,0% para 90,4%, diferença de +10,4 pontos, intervalo de +5,1 a +16,0, 160 perguntas).

O que mudou de A para B:

- `min_relevance_score`: `0.7` para `0.64`

## O que aconteceu com cada pergunta

![Desfechos das perguntas em A e B](limiar-desfechos.svg)

## Diferenças

![Diferenças com intervalo](limiar-diferencas.svg)

| Métrica | A | B | Diferença | Intervalo | p | n | Veredito |
|---|---|---|---|---|---|---|---|
| Evidência completa | 89,2% | 89,2% | 0,0 | −2,2 a +2,0 | 1,000 | 120 | `equivalente` |
| Resposta com todos os fatos | 73,3% | 93,3% | +20,0 | +11,3 a +29,7 | 0,000 | 120 | `melhorou` |
| Decisão certa | 80,0% | 90,4% | +10,4 | +5,1 a +16,0 | 0,000 | 160 | `melhorou` |
| Recall de evidência | 90,8% | 90,8% | 0,0 | −2,2 a +2,0 | 1,000 | 120 | diagnóstico |
| MRR de evidência | 87,8% | 87,8% | 0,0 | −2,2 a +2,0 | 1,000 | 120 | diagnóstico |
| Evidência perdida no corte | 0,0% | 0,0% | 0,0 | −2,2 a +2,0 | 1,000 | 120 | diagnóstico |
| Precisão do contexto | 23,0% | 23,0% | 0,0 | −2,2 a +2,0 | 1,000 | 120 | diagnóstico |
| Recall de nota | 97,1% | 97,1% | 0,0 | −2,2 a +2,0 | 1,000 | 120 | diagnóstico |
| Cobertura factual | 73,3% | 93,3% | +20,0 | +11,3 a +29,7 | 0,000 | 120 | diagnóstico |
| Aproveitamento do contexto | 97,6% | 97,6% | 0,0 | −3,1 a +2,9 | 1,000 | 84 | diagnóstico |
| Respostas sem citação | 57,7% | 57,7% | 0,0 | −2,5 a +2,4 | 1,000 | 104 | diagnóstico |
| Citações inválidas | 54,3% | 54,3% | 0,0 | −2,8 a +2,7 | 1,000 | 94 | diagnóstico |
| Afirmações com citação | 20,8% | 20,8% | 0,0 | −2,5 a +2,4 | 1,000 | 104 | diagnóstico |
| Afirmações sustentadas | 95,2% | 95,2% | 0,0 | −2,5 a +2,4 | 1,000 | 104 | diagnóstico |
| Citações que sustentam a afirmação | 96,8% | 96,8% | 0,0 | −6,0 a +5,9 | 1,000 | 43 | diagnóstico |
| Ganho com pergunta reescrita | 18,8% | 18,8% | 0,0 | −11,8 a +11,8 | 1,000 | 16 | diagnóstico |
| Recusa do modelo | 9,6% | 9,6% | 0,0 | −2,2 a +2,3 | 1,000 | 115 | diagnóstico |
| Abstenção indevida | 25,0% | 4,2% | −20,8 | −30,6 a −12,0 | 0,000 | 120 | diagnóstico |
| Resposta indevida | 15,0% | 15,0% | 0,0 | −5,1 a +6,7 | 1,000 | 40 | diagnóstico |
| Premissa falsa corrigida | 66,7% | 66,7% | 0,0 | −20,2 a +15,2 | 1,000 | 12 | diagnóstico |
| Pediu esclarecimento | 0,0% | 0,0% | 0,0 | −35,4 a +35,4 | 1,000 | 4 | diagnóstico |

## Por categoria

Desfechos certos e intervalo de Wilson de 95%. São poucos casos por linha: serve para achar onde olhar, não para concluir.

| Categoria | A | B |
|---|---|---|
| `exata` | 35/40 (74% a 95%) | 38/40 (83% a 99%) |
| `multi_hop` | 23/24 (80% a 99%) | 24/24 (86% a 100%) |
| `seguimento` | 6/16 (18% a 61%) | 14/16 (64% a 97%) |
| `sem_resposta` | 34/40 (71% a 93%) | 34/40 (71% a 93%) |
| `semantica` | 24/40 (45% a 74%) | 36/40 (77% a 96%) |

## Quando responder

![Curva de risco e cobertura](limiar-risco-cobertura.svg)

## Qualidade contra tempo

![Qualidade contra tempo](limiar-tempo.svg)

| Etapa (mediana / p95, em segundos) | A | B |
|---|---|---|
| Vetor da pergunta | 0,11 / 2,87 | 0,11 / 8,94 |
| Busca | 0,00 / 0,01 | 0,00 / 0,01 |
| Reordenação | 31,19 / 45,77 | 31,45 / 42,64 |
| Geração | 37,22 / 94,60 | 34,69 / 94,37 |
| Total | 59,81 / 132,77 | 64,87 / 132,77 |

## Perguntas que mudaram

### Passaram a errar

Nenhuma.

### Passaram a acertar

| Pergunta | Categoria | Antes | Depois |
|---|---|---|---|
| `g1-semantica-01` | `semantica` | Absteve-se sem motivo | Correta |
| `g1-semantica-04` | `semantica` | Absteve-se sem motivo | Correta |
| `g1-seguimento-01` | `seguimento` | Absteve-se sem motivo | Correta |
| `g2-exata-04` | `exata` | Absteve-se sem motivo | Correta |
| `g2-semantica-03` | `semantica` | Absteve-se sem motivo | Correta |
| `g2-semantica-07` | `semantica` | Absteve-se sem motivo | Correta |
| `g3-semantica-06` | `semantica` | Absteve-se sem motivo | Correta |
| `g3-multi_hop-01` | `multi_hop` | Absteve-se sem motivo | Correta |
| `g3-seguimento-01` | `seguimento` | Absteve-se sem motivo | Correta |
| `g3-seguimento-03` | `seguimento` | Absteve-se sem motivo | Correta |
| `g4-exata-06` | `exata` | Absteve-se sem motivo | Correta |
| `g4-semantica-03` | `semantica` | Absteve-se sem motivo | Correta |
| `g4-semantica-04` | `semantica` | Absteve-se sem motivo | Correta |
| `g4-semantica-05` | `semantica` | Absteve-se sem motivo | Correta |
| `g4-seguimento-01` | `seguimento` | Absteve-se sem motivo | Correta |
| `g4-seguimento-02` | `seguimento` | Absteve-se sem motivo | Correta |
| `g4-seguimento-03` | `seguimento` | Absteve-se sem motivo | Correta |
| `g5-exata-04` | `exata` | Absteve-se sem motivo | Correta |
| `g6-semantica-01` | `semantica` | Absteve-se sem motivo | Correta |
| `g6-semantica-03` | `semantica` | Absteve-se sem motivo | Correta |
| `g6-semantica-04` | `semantica` | Absteve-se sem motivo | Correta |
| `g6-semantica-05` | `semantica` | Absteve-se sem motivo | Correta |
| `g6-seguimento-01` | `seguimento` | Absteve-se sem motivo | Correta |
| `g6-seguimento-02` | `seguimento` | Absteve-se sem motivo | Correta |

## Limites

- As conclusões valem para este conjunto de perguntas e estas notas, não para qualquer base.
- `inconclusivo` não quer dizer igual: quer dizer que a amostra não permite saber.
- A sustentação foi estimada por um juiz sem calibração aprovada: é indício para leitura humana e não entra em nenhum veredito.

## Manifesto

Conjunto `golden_corpus.jsonl` (`f7f723280a8e`), parte completa, sobre 24 notas (`2b5bcde75e40`). Avaliador versão 6.

| Campo | A | B |
|---|---|---|
| Data | `2026-12-26T03:21:47+00:00` | `2026-12-26T03:21:47+00:00` |
| Versão | `0.2.0` | `0.2.0` |
| Commit | `8500b332bf9c` | `8500b332bf9c` |
| Código com mudança não commitada | não | não |
| `embedding_model` | `embeddinggemma-2` | `embeddinggemma-2` |
| `embedding_dim` | `768` | `768` |
| `llm_model` | `qwen3.5:4b` | `qwen3.5:4b` |
| `reranker_model` | `BAAI/bge-reranker-v2-m3` | `BAAI/bge-reranker-v2-m3` |
| `chunk_size` | `1000` | `1000` |
| `chunk_overlap` | `200` | `200` |
| `top_k_retrieval` | `30` | `30` |
| `top_k_rerank` | `5` | `5` |
| `min_relevance_score` | `0.7` | `0.64` |
| `context_window` | `4096` | `4096` |
| `max_history_tokens` | `1000` | `1000` |
| `max_history_turns` | `5` | `5` |
| `temperature` | `0.1` | `0.1` |
| `max_new_tokens` | `768` | `768` |
| `versao_ingestao` | `1` | `1` |
| `usa_reranker` | sim | sim |
| `com_llm` | sim | sim |
| `pergunta_autonoma` | não | não |
| `repeticoes` | `1` | `1` |
| `embeddinggemma-2` | `f4981a15b998` | `f4981a15b998` |
| `qwen3.5:4b` | `d8b0f5e9760c` | `d8b0f5e9760c` |
| `so` | `Linux` | `Linux` |
| `arquitetura` | `x86_64` | `x86_64` |
| `cpu_threads` | `8` | `8` |
| `ram_total_mib` | `19773` | `19773` |
| `python` | `3.12.3` | `3.12.3` |
