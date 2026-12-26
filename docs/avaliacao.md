# Resultados da avaliação

Primeira medição completa do TulioAI, feita em 26/12/2026 com o avaliador da [spec 010](specs/010-avaliacao.md). Ela mostra onde o sistema acerta, onde erra e o que cada peça acrescenta.

## Em resumo

- **A busca encontra o que precisa em 89% das perguntas**, e com a evidência em mãos o modelo quase nunca erra os fatos.
- **O maior defeito é recusar demais.** Com o limiar usado na medição (`MIN_RELEVANCE_SCORE=0.70`), o sistema se calava em 25% das perguntas que as notas respondem.
- **Baixar o limiar para 0,64 sobe as respostas com todos os fatos de 73,3% para 93,3%.** Nas perguntas liberadas, o próprio modelo recusou 6 das 7 que as notas não respondem.
- **O reranker melhora a busca, mas custa cerca de 31 segundos por pergunta** no notebook de referência.
- **As citações são o segundo defeito:** 58% das respostas saem sem nenhuma citação válida. Com o `gemma4:e2b`, foram cerca de 11%.

## O que foi medido

São 160 perguntas sobre 24 notas de estudo: 120 têm resposta nas notas e 40 não têm. As notas e as perguntas estão em [`tests/eval/`](https://github.com/thinkmadu/TulioAI/tree/main/tests/eval) e foram **escritas com IA**. Metade das perguntas serve para ajustar o sistema (`desenvolvimento`) e metade só para confirmar (`teste`).

Configuração: `qwen3.5:4b`, `embeddinggemma-2`, reranker `BAAI/bge-reranker-v2-m3`, 5 trechos por pergunta e uma resposta por pergunta, na [máquina de referência](baseline-hardware.md).

## Linha de base

| Métrica | Valor | O que quer dizer |
| --- | --- | --- |
| Evidência completa | 89,2% | A busca trouxe todos os trechos necessários |
| Resposta com todos os fatos | 73,3% | Entre as 120 perguntas com resposta |
| Abstenção indevida | 25,0% | Recusou, mas a resposta estava nas notas |
| Resposta indevida | 35,0% | Respondeu, mas as notas não tinham a resposta |
| Decisão certa | 70,0% | Média entre responder quando deve e recusar quando deve |

O que aconteceu em cada tipo de pergunta:

| Categoria | Certas | Erro mais comum |
| --- | --- | --- |
| `exata` | 35 de 40 | 3 recusas indevidas |
| `semantica` | 24 de 40 | 16 recusas indevidas |
| `multi_hop` | 23 de 24 | 1 recusa indevida |
| `seguimento` | 6 de 16 | 10 recusas indevidas |
| `sem_resposta` | 26 de 40 | 14 respostas indevidas |

Das 32 perguntas com resposta que falharam, 30 foram recusas. Só em 2 o sistema respondeu e deixou um fato de fora.

**A taxa de resposta indevida parece pior do que é.** Das 14, 10 são perguntas com premissa falsa, como “por que a variância fica negativa?”. Nelas, o modelo corrigiu a premissa com base nas notas. O avaliador ainda conta isso como erro, porque a regra espera uma recusa.

## O que cada peça muda

A coluna da direita traz o intervalo de 95% da diferença. Se ele não inclui zero, a mudança é maior do que o acaso explicaria.

| Mudança | Métrica | Antes | Depois | Intervalo da diferença |
| --- | --- | --- | --- | --- |
| Ligar o reranker | Evidência completa | 80,8% | 89,2% | +1,1 a +15,7 |
| Limiar de 0,70 para 0,64 | Resposta com todos os fatos | 73,3% | 93,3% | +11,2 a +28,7 |
| Limiar de 0,70 para 0,64 | Decisão certa | 70,0% | 79,2% | +2,7 a +15,1 |
| Enviar 1 trecho em vez de 5 | Evidência completa | 80,8% | 55,8% | −34,4 a −15,5 |

A última linha é um teste do próprio avaliador: piorar o sistema de propósito precisa aparecer como piora, e apareceu. Ela foi medida sem o reranker.

Relatórios com gráficos: [reranker](https://github.com/thinkmadu/TulioAI/blob/main/tests/eval/resultados/2026-12-26/reranker.md), [limiar](https://github.com/thinkmadu/TulioAI/blob/main/tests/eval/resultados/2026-12-26/limiar.md), [um trecho](https://github.com/thinkmadu/TulioAI/blob/main/tests/eval/resultados/2026-12-26/um-trecho.md) e [modelo](https://github.com/thinkmadu/TulioAI/blob/main/tests/eval/resultados/2026-12-26/modelo.md).

### Limiar de abstenção

Antes de chamar o modelo, o sistema compara a nota do melhor trecho com o limiar e recusa se ela for menor. O problema é que essa nota separa mal: perguntas com e sem resposta têm valores parecidos (AUROC de 0,61, em que 0,5 é sorteio).

| Limiar | Respostas com todos os fatos | Abstenção indevida | Resposta indevida |
| --- | --- | --- | --- |
| 0,70 (padrão na medição) | 73,3% | 25,0% | 35,0% |
| 0,68 | 85,0% | 13,3% | 37,5% |
| 0,66 | 90,0% | 7,5% | 37,5% |
| 0,64 | 93,3% | 4,2% | 37,5% |

O valor 0,64 foi o melhor na metade de `desenvolvimento`, e a metade de `teste` confirmou: de 70,0% para 90,0%. Valores abaixo dele não foram medidos com resposta gerada. **O padrão passou para 0,64 depois desta medição.** O custo: nas notas pessoais usadas como segundo conjunto, 0,70 barra 7 das 8 perguntas sem resposta e 0,64 barra 3. As outras chegam ao modelo, que precisa recusar por conta própria. Quem já definiu `MIN_RELEVANCE_SCORE` no `.env` continua com o valor escolhido.

Só as 35 perguntas com nota entre 0,64 e 0,70 foram respondidas de novo. As outras 125 repetem a linha de base, porque o limiar não muda nada para elas.

### Reranker

O reranker lê os 30 candidatos da busca e escolhe os 5 melhores. O ganho veio com um custo: a mediana de 31 segundos é cerca de metade do tempo total por pergunta (60 segundos). Sem GPU dedicada, desligá-lo com `RERANKER_ENABLED=false` é uma troca razoável.

A abstenção não muda com ele, porque usa a nota da busca, calculada antes.

### Modelo gerador (exploratória)

O `gemma4:e2b` respondeu às mesmas perguntas, com os mesmos trechos.

| Métrica | `qwen3.5:4b` (padrão) | `gemma4:e2b` |
| --- | --- | --- |
| Resposta com todos os fatos | 73,3% | 67,5% |
| Respostas sem citação válida | 57,7% | 11,5% |
| Tempo de geração (mediana, 79 perguntas) | 34,3 s | 7,9 s |

O `gemma4:e2b` cita melhor e gera mais rápido, em parte porque escreve respostas mais curtas. Em fatos, a diferença de 5,8 pontos ficou `inconclusivo` (intervalo de −12,1 a +0,1): faltam perguntas para saber se ele é mesmo pior. O sinal de alerta está nas perguntas que juntam várias notas (`multi_hop`), em que acertou 18 de 24, contra 23 do `qwen3.5:4b`.

Os tempos consideram só o trecho da medição sem outros programas pesados na máquina. A comparação é exploratória: serve para decidir o que medir a seguir, não para trocar o modelo.

## Citações e sustentação

- 58% das respostas não têm nenhuma citação válida. O modelo costuma escrever `[nota 1]` em vez do nome da nota.
- Segundo um juiz automático, 95% das afirmações são sustentadas pelos trechos enviados. **Isso é só indício:** o juiz ainda não foi calibrado com rótulos de uma pessoa e é o mesmo modelo que escreve as respostas.

## Limites

- Perguntas e notas foram escritas com IA. Perguntas de pessoas costumam ser mais curtas e ambíguas.
- São 24 notas. Em cofres com centenas delas, a busca tem mais com o que se confundir.
- Cada pergunta foi respondida uma vez, então a variação do modelo entre gerações não foi medida.
- Outros programas usaram a máquina durante parte da medição: trate os tempos como aproximados.

## Repetir a medição

```bash
export KNOWLEDGE_BASE_PATH=tests/eval/corpus DB_PATH=avaliacao.db
uv run tulioai index
uv run tulioai eval --dataset tests/eval/golden_corpus.jsonl --com-llm --saida minha-rodada.json
uv run tulioai eval comparar tests/eval/resultados/2026-12-26/linha-de-base.json minha-rodada.json
```

A rodada completa leva cerca de 3 horas nessa máquina e continua de onde parou se for interrompida. O [guia dos conjuntos](https://github.com/thinkmadu/TulioAI/blob/main/tests/eval/README.md) explica cada métrica.
