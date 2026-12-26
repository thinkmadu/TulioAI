# Resultados da avaliação

Medições do TulioAI feitas em 26/12/2026 com o avaliador da [spec 010](specs/010-avaliacao.md). A primeira, chamada aqui de linha de base, encontrou dois defeitos; a segunda mede a v0.3.0, que os corrige. O texto mostra onde o sistema acerta, onde erra e o que cada peça acrescenta.

## Em resumo

- **A v0.3.0 responde com todos os fatos em 92,5% das perguntas que têm resposta nas notas.** Na linha de base eram 73,3%.
- **O maior defeito era recusar demais.** Com o limiar antigo (`MIN_RELEVANCE_SCORE=0.70`), o sistema se calava em 25,0% das perguntas que as notas respondem. Com 0,64, em 3,3%.
- **O segundo defeito eram as citações:** 57,7% das respostas saíam sem nenhuma citação válida. Agora são 13,6%.
- **A busca traz todos os trechos necessários em 89,2% das perguntas**, igual à linha de base.
- **O que ainda falha:** diante de uma frase vaga, como “me explica aquele código”, o sistema escolhe um assunto e responde em vez de perguntar.
- **O reranker melhora a busca, mas custa cerca de 31 segundos por pergunta** no notebook de referência.

## O que foi medido

São 160 perguntas sobre 24 notas de estudo: 120 têm resposta nas notas e 40 não têm. As notas e as perguntas estão em [`tests/eval/`](https://github.com/thinkmadu/TulioAI/tree/main/tests/eval) e foram **escritas com IA**. Metade das perguntas serve para ajustar o sistema (`desenvolvimento`) e metade só para confirmar (`teste`).

A coluna v0.3.0 foi medida no código que deu origem a essa versão, antes do lançamento.

Configuração: `qwen3.5:4b`, `embeddinggemma-2`, reranker `BAAI/bge-reranker-v2-m3`, 5 trechos por pergunta e uma resposta por pergunta, na [máquina de referência](baseline-hardware.md).

## Antes e depois

| Métrica | Linha de base | v0.3.0 | O que quer dizer |
| --- | --- | --- | --- |
| Evidência completa | 89,2% | 89,2% | A busca trouxe todos os trechos necessários |
| Resposta com todos os fatos | 73,3% | 92,5% | Entre as 120 perguntas com resposta |
| Abstenção indevida | 25,0% | 3,3% | Recusou, mas a resposta estava nas notas |
| Resposta indevida | 15,0% | 15,0% | Respondeu, mas as notas não tinham a resposta |
| Decisão certa | 80,0% | 90,8% | Média entre responder quando deve e recusar quando deve |
| Respostas sem citação válida | 57,7% | 13,6% | Entre as respostas dadas |

Os ganhos em fatos (+19,2 pontos, intervalo de +9,0 a +29,5) e em decisão certa (+10,8, intervalo de +4,0 a +17,8) recebem o veredito `melhorou`. **A v0.3.0 trocou o limiar e o formato das citações ao mesmo tempo**, então esta comparação mede o conjunto. O efeito do limiar sozinho está mais abaixo.

O que aconteceu em cada tipo de pergunta:

| Categoria | Certas antes | Certas na v0.3.0 | Erros na v0.3.0 |
| --- | --- | --- | --- |
| `exata` | 35 de 40 | 38 de 40 | 2 incompletas |
| `semantica` | 24 de 40 | 36 de 40 | 3 recusas indevidas, 1 incompleta |
| `multi_hop` | 23 de 24 | 23 de 24 | 1 incompleta |
| `seguimento` | 6 de 16 | 14 de 16 | 1 recusa indevida, 1 incompleta |
| `sem_resposta` | 34 de 40 | 34 de 40 | 6 respostas indevidas |

Lemos uma a uma as respostas marcadas como erro:

- **Três das 5 incompletas estão certas.** O avaliador procura o fato por texto e não reconheceu, por exemplo, “09 de janeiro de 1822” no lugar de “9 de janeiro de 1822”. Mantivemos a contagem, porque ajustar o gabarito depois de ver a resposta inflaria o resultado.
- **Das 6 respostas indevidas, 4 são frases vagas** que mereciam um pedido de esclarecimento. As outras 2 corrigem uma premissa falsa, mas sem citação válida.

**Premissa falsa** é uma pergunta que parte de um erro, como “por que a variância fica negativa?”. Corrigir o erro citando a nota conta como acerto: isso aconteceu em 10 das 12, contra 8 na linha de base.

## O que cada peça muda

A coluna da direita traz o intervalo da diferença, de 98,3% para compensar o fato de testarmos três métricas de uma vez. O cálculo trata as perguntas sobre a mesma nota como um grupo, porque elas costumam acertar ou errar juntas. Se ele não inclui zero, a mudança é maior do que o acaso explicaria.

| Mudança | Métrica | Antes | Depois | Intervalo da diferença |
| --- | --- | --- | --- | --- |
| Ligar o reranker | Evidência completa | 80,8% | 89,2% | +0,2 a +17,6 |
| Limiar de 0,70 para 0,64 | Resposta com todos os fatos | 73,3% | 93,3% | +11,3 a +29,7 |
| Limiar de 0,70 para 0,64 | Decisão certa | 80,0% | 90,4% | +5,1 a +16,0 |
| Enviar 1 trecho em vez de 5 | Evidência completa | 80,8% | 55,8% | −32,3 a −16,9 |

A última linha é um teste do próprio avaliador: piorar o sistema de propósito precisa aparecer como piora, e apareceu. Ela foi medida sem o reranker.

Relatórios com gráficos: [reranker](https://github.com/thinkmadu/TulioAI/blob/main/tests/eval/resultados/2026-12-26/reranker.md), [v0.3.0 contra a linha de base](https://github.com/thinkmadu/TulioAI/blob/main/tests/eval/resultados/2026-12-26/v030.md), [reranker compactado](https://github.com/thinkmadu/TulioAI/blob/main/tests/eval/resultados/2026-12-26/int8.md), [limiar](https://github.com/thinkmadu/TulioAI/blob/main/tests/eval/resultados/2026-12-26/limiar.md), [um trecho](https://github.com/thinkmadu/TulioAI/blob/main/tests/eval/resultados/2026-12-26/um-trecho.md) e [modelo](https://github.com/thinkmadu/TulioAI/blob/main/tests/eval/resultados/2026-12-26/modelo.md).

### Limiar de abstenção

Antes de chamar o modelo, o sistema compara a nota do melhor trecho com o limiar e recusa se ela for menor. O problema é que essa nota separa mal: perguntas com e sem resposta têm valores parecidos (AUROC de 0,61, em que 0,5 é sorteio e 1 é separação perfeita). Nas perguntas cujo assunto não está nas notas, ela separa melhor: 0,80. Já uma premissa falsa ou uma frase vaga pode trazer trechos com nota alta, e aí só o modelo consegue perceber o problema.

| Limiar | Respostas com todos os fatos | Abstenção indevida | Resposta indevida |
| --- | --- | --- | --- |
| 0,70 (linha de base) | 73,3% | 25,0% | 15,0% |
| 0,68 | 85,0% | 13,3% | 15,0% |
| 0,66 | 90,0% | 7,5% | 15,0% |
| 0,64 (padrão atual) | 93,3% | 4,2% | 15,0% |

O valor 0,64 foi o melhor na metade de `desenvolvimento`, e a metade de `teste` confirmou: de 70,0% para 90,0%. Valores abaixo dele não foram medidos com resposta gerada. **O padrão passou para 0,64 na v0.3.0.** O custo: nas notas pessoais usadas como segundo conjunto, 0,70 barra 7 das 8 perguntas sem resposta e 0,64 barra 3. As outras chegam ao modelo, que precisa recusar por conta própria. Quem já definiu `MIN_RELEVANCE_SCORE` no `.env` continua com o valor escolhido.

Só as 35 perguntas com nota entre 0,64 e 0,70 foram respondidas de novo. As outras 125 repetem a linha de base, porque o limiar não muda nada para elas. Das 7 perguntas sem resposta que o limiar novo deixa passar, o modelo recusou todas, tanto nesta medição quanto na da v0.3.0.

### Reranker

O reranker lê os 30 candidatos da busca e escolhe os 5 melhores. O ganho veio com um custo: a mediana de 31 segundos é cerca de metade do tempo total por pergunta (60 segundos). Sem GPU dedicada, desligá-lo com `RERANKER_ENABLED=false` é uma troca razoável.

Há um meio-termo: a versão compactada do mesmo modelo (`RERANKER_MODEL=BAAI/bge-reranker-v2-m3-int8`) levou 10 segundos por pergunta (mediana) e trouxe a evidência completa em 90,0% dos casos, contra 89,2% da original. O veredito é `equivalente`. Foi medida só na busca, sem gerar respostas, e por enquanto não é o padrão.

A abstenção não muda com ele, porque usa a nota da busca, calculada antes.

### Modelo gerador (exploratória)

O `gemma4:e2b` respondeu às mesmas perguntas, com os mesmos trechos. As duas colunas são anteriores à v0.3.0, com o limiar em 0,70 e as citações antigas.

| Métrica | `qwen3.5:4b` (linha de base) | `gemma4:e2b` |
| --- | --- | --- |
| Resposta com todos os fatos | 73,3% | 67,5% |
| Respostas sem citação válida | 57,7% | 11,5% |
| Tempo de geração (mediana, 79 perguntas) | 34,3 s | 7,9 s |

O `gemma4:e2b` citava melhor e gerou mais rápido, em parte porque escreve respostas mais curtas. Em fatos, a diferença de 5,8 pontos ficou `inconclusivo` (intervalo de −11,8 a +0,3): faltam perguntas para saber se ele é mesmo pior. O sinal de alerta está nas perguntas que juntam várias notas (`multi_hop`), em que acertou 18 de 24, contra 23 do `qwen3.5:4b`. Um ponto a favor: ele pediu esclarecimento em 4 das 6 frases vagas, e o `qwen3.5:4b`, em nenhuma.

Os tempos consideram só o trecho da medição sem outros programas pesados na máquina. A comparação é exploratória: serve para decidir o que medir a seguir, não para trocar o modelo.

## Citações e sustentação

- Na linha de base, o modelo escrevia `[nota 1]` em vez do nome da nota, e a citação não valia. A v0.3.0 troca o número pelo nome, e as respostas sem citação válida caíram de 57,7% para 13,6%. Contando só as 104 perguntas respondidas nas duas medições, a queda é de 57,7% para 16,3%.
- O que sobra tem causa conhecida em parte: em 4 respostas o modelo copiou o exemplo do formato (`[caminho > seção]`), e em 2 usou colchetes duplos.
- Segundo um juiz automático, os trechos enviados sustentam 95% das afirmações na linha de base e 94% na v0.3.0. **Isso é só indício:** o juiz ainda não foi calibrado com rótulos de uma pessoa e é o mesmo modelo que escreve as respostas.

## Limites

- Perguntas e notas foram escritas com IA. Perguntas de pessoas costumam ser mais curtas e ambíguas.
- São 24 notas. Em cofres com centenas delas, a busca tem mais com o que se confundir.
- Cada pergunta foi respondida uma vez, então a variação do modelo entre gerações não foi medida.
- Outros programas usaram a máquina durante parte das medições, sobretudo na da v0.3.0: trate os tempos como aproximados.

## Repetir a medição

```bash
export KNOWLEDGE_BASE_PATH=tests/eval/corpus DB_PATH=avaliacao.db
uv run tulioai index
uv run tulioai eval --dataset tests/eval/golden_corpus.jsonl --com-llm --saida minha-rodada.json
uv run tulioai eval comparar tests/eval/resultados/2026-12-26/linha-de-base.json minha-rodada.json
```

A rodada completa leva cerca de 3 horas nessa máquina e continua de onde parou se for interrompida. O [guia dos conjuntos](https://github.com/thinkmadu/TulioAI/blob/main/tests/eval/README.md) explica cada métrica.
