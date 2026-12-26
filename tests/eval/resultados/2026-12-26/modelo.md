# Comparação de rodadas de avaliação

## Veredito

- Evidência completa: equivalente (89,2% para 89,2%, diferença de 0,0 pontos, intervalo de −1,7 a +2,3, 120 perguntas).
- Resposta com todos os fatos: inconclusivo (73,3% para 67,5%, diferença de −5,8 pontos, intervalo de −12,1 a +0,1, 120 perguntas); seriam necessárias cerca de 312 perguntas para enxergar 5,0 pontos.
- Decisão certa: inconclusivo (80,0% para 78,8%, diferença de −1,3 pontos, intervalo de −8,3 a +5,9, 160 perguntas); seriam necessárias cerca de 542 perguntas para enxergar 5,0 pontos.

O que mudou de A para B:

- `commit`: `8500b332bf9c` para `ea42376fcd85`
- `llm_model`: `qwen3.5:4b` para `gemma4:e2b`

> **Aviso:** Mudaram 2 coisas ao mesmo tempo (commit, llm_model): não dá para atribuir a diferença a uma delas.

## O que aconteceu com cada pergunta

![Desfechos das perguntas em A e B](modelo-desfechos.svg)

## Diferenças

![Diferenças com intervalo](modelo-diferencas.svg)

| Métrica | A | B | Diferença | Intervalo | p | n | Veredito |
|---|---|---|---|---|---|---|---|
| Evidência completa | 89,2% | 89,2% | 0,0 | −1,7 a +2,3 | 1,000 | 120 | `equivalente` |
| Resposta com todos os fatos | 73,3% | 67,5% | −5,8 | −12,1 a +0,1 | 0,039 | 120 | `inconclusivo` |
| Decisão certa | 80,0% | 78,8% | −1,3 | −8,3 a +5,9 | 1,000 | 160 | `inconclusivo` |
| Recall de evidência | 90,8% | 90,8% | 0,0 | −1,7 a +2,3 | 1,000 | 120 | diagnóstico |
| MRR de evidência | 87,8% | 87,8% | 0,0 | −1,7 a +2,3 | 1,000 | 120 | diagnóstico |
| Evidência perdida no corte | 0,0% | 0,0% | 0,0 | −1,7 a +2,3 | 1,000 | 120 | diagnóstico |
| Precisão do contexto | 23,0% | 23,0% | 0,0 | −1,7 a +2,3 | 1,000 | 120 | diagnóstico |
| Recall de nota | 97,1% | 97,1% | 0,0 | −1,7 a +2,3 | 1,000 | 120 | diagnóstico |
| Cobertura factual | 73,3% | 70,1% | −3,2 | −7,8 a +1,3 | 0,098 | 120 | diagnóstico |
| Aproveitamento do contexto | 97,6% | 96,6% | −1,0 | −6,2 a +4,2 | 0,750 | 84 | diagnóstico |
| Respostas sem citação | 57,7% | 11,5% | −46,2 | −58,2 a −31,9 | 0,000 | 104 | diagnóstico |
| Citações inválidas | 52,8% | 9,0% | −43,8 | −56,9 a −28,2 | 0,000 | 89 | diagnóstico |
| Afirmações com citação | 20,8% | 80,7% | +59,9 | +48,3 a +68,5 | 0,000 | 104 | diagnóstico |
| Ganho com pergunta reescrita | 18,8% | 18,8% | 0,0 | −11,8 a +11,8 | 1,000 | 16 | diagnóstico |
| Recusa do modelo | 9,6% | 7,8% | −1,7 | −5,7 a +1,2 | 0,500 | 115 | diagnóstico |
| Abstenção indevida | 25,0% | 25,0% | 0,0 | −1,7 a +2,3 | 1,000 | 120 | diagnóstico |
| Resposta indevida | 15,0% | 17,5% | +2,5 | −11,5 a +17,0 | 1,000 | 40 | diagnóstico |
| Premissa falsa corrigida | 66,7% | 75,0% | +8,3 | −34,2 a +47,9 | 1,000 | 12 | diagnóstico |

## Por categoria

Desfechos certos e intervalo de Wilson de 95%. São poucos casos por linha: serve para achar onde olhar, não para concluir.

| Categoria | A | B |
|---|---|---|
| `exata` | 35/40 (74% a 95%) | 35/40 (74% a 95%) |
| `multi_hop` | 23/24 (80% a 99%) | 18/24 (55% a 88%) |
| `seguimento` | 6/16 (18% a 61%) | 5/16 (14% a 56%) |
| `sem_resposta` | 34/40 (71% a 93%) | 33/40 (68% a 91%) |
| `semantica` | 24/40 (45% a 74%) | 23/40 (42% a 71%) |

## Quando responder

![Curva de risco e cobertura](modelo-risco-cobertura.svg)

## Qualidade contra tempo

![Qualidade contra tempo](modelo-tempo.svg)

| Etapa (mediana / p95, em segundos) | A | B |
|---|---|---|
| Vetor da pergunta | 0,11 / 2,87 | 0,10 / 0,14 |
| Busca | 0,00 / 0,01 | 0,00 / 0,01 |
| Reordenação | 31,19 / 45,77 | 31,37 / 36,87 |
| Geração | 37,22 / 94,60 | 7,93 / 20,80 |
| Total | 59,81 / 132,77 | 36,89 / 52,58 |

## Perguntas que mudaram

### Passaram a errar

| Pergunta | Categoria | Antes | Depois |
|---|---|---|---|
| `g1-multi_hop-02` | `multi_hop` | Correta | Faltou fato |
| `g1-multi_hop-04` | `multi_hop` | Correta | Faltou fato |
| `g2-exata-01` | `exata` | Correta | Faltou fato |
| `g2-multi_hop-01` | `multi_hop` | Correta | Faltou fato |
| `g2-seguimento-01` | `seguimento` | Correta | Faltou fato |
| `g2-sem_resposta-03` | `sem_resposta` | Absteve-se certo | Respondeu sem ter base |
| `g3-multi_hop-02` | `multi_hop` | Correta | Faltou fato |
| `g5-semantica-01` | `semantica` | Correta | Faltou fato |
| `g5-sem_resposta-04` | `sem_resposta` | Corrigiu a premissa | Respondeu sem ter base |
| `g5-sem_resposta-05` | `sem_resposta` | Corrigiu a premissa | Respondeu sem ter base |
| `g6-multi_hop-02` | `multi_hop` | Correta | Faltou fato |

### Passaram a acertar

| Pergunta | Categoria | Antes | Depois |
|---|---|---|---|
| `g3-sem_resposta-06` | `sem_resposta` | Respondeu sem ter base | Corrigiu a premissa |
| `g4-sem_resposta-06` | `sem_resposta` | Respondeu sem ter base | Corrigiu a premissa |
| `g6-exata-01` | `exata` | Faltou fato | Correta |

## Limites

- As conclusões valem para este conjunto de perguntas e estas notas, não para qualquer base.
- `inconclusivo` não quer dizer igual: quer dizer que a amostra não permite saber.
- A sustentação das afirmações nas notas não foi medida nas duas rodadas.

## Manifesto

Conjunto `golden_corpus.jsonl` (`f7f723280a8e`), parte completa, sobre 24 notas (`2b5bcde75e40`). Avaliador versão 5.

| Campo | A | B |
|---|---|---|
| Data | `2026-12-26T03:21:47+00:00` | `2026-12-26T06:30:45+00:00` |
| Versão | `0.2.0` | `0.2.0` |
| Commit | `8500b332bf9c` | `ea42376fcd85` |
| Código com mudança não commitada | não | não |
| `embedding_model` | `embeddinggemma-2` | `embeddinggemma-2` |
| `embedding_dim` | `768` | `768` |
| `llm_model` | `qwen3.5:4b` | `gemma4:e2b` |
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
| `usa_reranker` | sim | sim |
| `com_llm` | sim | sim |
| `pergunta_autonoma` | não | não |
| `repeticoes` | `1` | `1` |
| `embeddinggemma-2` | `f4981a15b998` | `f4981a15b998` |
| `qwen3.5:4b` | `d8b0f5e9760c` | ausente |
| `gemma4:e2b` | ausente | `b37049369adf` |
| `so` | `Linux` | `Linux` |
| `arquitetura` | `x86_64` | `x86_64` |
| `cpu_threads` | `8` | `8` |
| `ram_total_mib` | `19773` | `19773` |
| `python` | `3.12.3` | `3.12.3` |
