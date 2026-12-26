# Spec 010: avaliação, comparação entre versões e relatório

Substitui o avaliador da Spec `006`. É pré-requisito para medir a revisão ativa da Spec `009`.

## Objetivo

Responder, a cada mudança, se o TulioAI melhorou, piorou, ficou equivalente ou se não dá para saber, com o tamanho da diferença e a incerteza.

O avaliador da Spec `006` não sustenta essa decisão:

- `Recall@5` deu `1,0` em todas as medições, porque confere só o arquivo.
- O conjunto público tem 12 perguntas sobre uma nota.
- A busca é reimplementada fora do `RagService`, logo pode divergir do que a pessoa usa.
- Não mede se a nota sustenta a resposta, nem perguntas de seguimento.
- Não guarda rodadas nem compara duas.

## O que medir

Cada pergunta recebe **um desfecho**, que é a visão principal:

| A nota tem a resposta? | Desfechos possíveis |
|---|---|
| Sim | `correta`, `incompleta`, `sem_sustentacao`, `abstencao_indevida` |
| Não | `abstencao_correta`, `premissa_corrigida`, `pediu_esclarecimento`, `resposta_indevida` |

**Três métricas principais**, as únicas que geram veredito:

| Métrica | Definição | Por quê |
|---|---|---|
| **Evidência completa@5** | Todos os trechos necessários estão entre os 5 enviados ao modelo | 5 é o `TOP_K_RERANK`, ou seja, o que o modelo de fato lê |
| **Resposta correta e sustentada** | Todos os fatos esperados presentes e nenhuma afirmação sem apoio no contexto | É o que importa para quem estuda |
| **Decisão certa de responder** | Média entre acerto nas respondíveis (respondeu) e nas sem resposta (se absteve, corrigiu a premissa falsa ou pediu esclarecimento em frase vaga) | Impede ganhar abstendo-se sempre ou nunca |

**Métricas de diagnóstico** (explicam a causa, sem veredito):

- **Busca:** recall de evidência@5, MRR@5, precisão do contexto (trechos inúteis podem atrapalhar o modelo) e evidência perdida no corte de tamanho.
- **Resposta:** cobertura de fatos, fração de afirmações sustentadas, aproveitamento do contexto (a evidência chegou e foi usada?).
- **Citação:** precisão, cobertura, citações inválidas e respostas sem nenhuma citação.
- **Abstenção:** abstenção indevida e resposta indevida separadas, AUROC do score denso, com e sem premissa falsa e frase vaga (que nenhum limiar separa, porque o assunto está nas notas), e curva risco-cobertura para escolher o limiar.
- **Seguimento:** pergunta como foi digitada contra a mesma pergunta reescrita à mão (`pergunta_autonoma`). A distância entre as duas é o ganho máximo de tratar o histórico na busca.
- **Custo:** p50 e p95 por etapa, tokens/s e pico de RAM. É a guardiã: qualidade maior com 30 s a mais por pergunta precisa aparecer junto.

Fora: nota única agregada (esconde a causa), BLEU/ROUGE, UDCG (exige probabilidade de token e rótulos de relevância) e nDCG (quase sempre há um só trecho relevante por pergunta).

### Base na literatura

| Fonte | O que sustenta |
|---|---|
| [RAGChecker](https://arxiv.org/html/2408.08067v2) | Avaliar por afirmação e separar busca de geração. Correlação com humanos 61,9, contra 48,3 da melhor linha de base (dados dos autores) |
| [Redefining Retrieval Evaluation](https://arxiv.org/html/2510.21440v1) | nDCG e MRR preveem só em parte a resposta final (Spearman 0,45 a 0,67 nas linhas conferidas); trechos parecidos sem a resposta atrapalham |
| [ALCE](https://arxiv.org/pdf/2305.14627) | Precisão e cobertura de citação por inferência textual (85,1% e 77,6% de acerto contra humanos, em inglês) |
| [UAEval4RAG](https://aclanthology.org/2025.acl-long.415/) e [AUGRC](https://arxiv.org/abs/2407.01032) | Tipos de pergunta sem resposta; limites da área sob a curva risco-cobertura, por isso mostramos a curva e o ponto escolhido |
| [MTRAG-UN](https://arxiv.org/html/2602.23184) | Em perguntas dependentes do histórico, reescrever elevou o Recall@5 de 0,39 para 0,52 |
| [Error Bars to Evals](https://arxiv.org/html/2411.00640v1) e [Smucker et al.](https://ciir-publications.cs.umass.edu/getpdf.php?id=744) | Comparar pergunta a pergunta, informar incerteza, planejar o tamanho e usar teste de aleatorização |
| [Multilingual LLM-as-a-Judge](https://aclanthology.org/2025.findings-emnlp.587/) e [How to Report LLM-as-a-Judge](https://arxiv.org/html/2511.21140v3) | Juiz automático é inconsistente entre línguas (kappa de Fleiss médio de cerca de 0,3 em 25 línguas); exige calibração humana e correção |
| [Synthetic Benchmarks](https://arxiv.org/html/2508.11758v1) | Perguntas sintéticas ordenam bem configurações de busca, mas **não** modelos geradores. A precisão do contexto foi inconsistente, por isso ela é só diagnóstico aqui |

## Conjunto de perguntas

- **Corpus público novo:** 24 notas de estudo originais em português, em `tests/eval/corpus/`, com temas vizinhos de propósito (como média e mediana), para a busca poder errar.
- **160 perguntas:** 40 `exata`, 40 `semantica`, 24 `multi_hop`, 16 `seguimento` e 40 `sem_resposta`, estas divididas entre assunto ausente, quase presente, premissa falsa e frase vaga.
- **Metade desenvolvimento, metade teste.** Limiar e prompt só se ajustam no desenvolvimento. O teste roda no fechamento de versão.
- **Gabarito por trecho literal:** campo novo `evidencias`, com nota e trecho de até 200 caracteres (igual ao `CHUNK_OVERLAP`). Continua valendo se o tamanho dos chunks mudar, diferente de um ID de chunk. Fatos e evidências aceitam alternativas.
- **Origem:** notas e perguntas redigidas com apoio de IA, com cada evidência conferida por validador e amostra revisada pela mantenedora. Para comparar modelos geradores, valem as perguntas escritas por pessoas.
- **Conjunto local:** as 40 perguntas sobre notas reais ganham `evidencias` e viram uma segunda leitura. Continuam fora do git e não são enviadas a modelo externo.

## Premissa falsa

Decisão da mantenedora em 26/12/2026: corrigir a premissa citando a nota é acerto, como recusar. Na primeira medição, 10 das 14 respostas indevidas eram desse tipo.

- **`premissa_corrigida`:** todos os fatos da correção aparecem e há citação válida de uma nota de `expected_sources`.
- **`abstencao_correta`:** o sistema ou o modelo recusou.
- **`resposta_indevida`:** qualquer outro caso, inclusive a correção sem citação válida.

`expected_facts` precisa aparecer na nota esperada e não na pergunta, e um teste reprova, para cada uma das 12 perguntas, uma resposta que aceita a premissa. A regra entrou na versão 5 do avaliador.

## Frase vaga

Em pergunta como "aquele negócio do meio", pedir esclarecimento é acerto (`pediu_esclarecimento`), como recusar. Vale só quando a resposta inteira é pedido, pergunta ou aviso de que a frase é vaga: avisar e responder em seguida continua `resposta_indevida`. Numa pergunta que as notas respondem, pedir esclarecimento conta como `abstencao_indevida`. A regra entrou na versão 6 do avaliador.

## Quem julga se a nota sustenta a resposta

1. Fatos esperados e formato da citação: código, sem modelo.
2. Sustentação: o `qwen3.5:4b`, pelo Ollama, lê os trechos e responde se eles sustentam a afirmação. A nota é a chance de “sim” contra “não”, com corte 0,5. **Revisado em 25/12/2026:** o primeiro candidato, um modelo de inferência textual ([mDeBERTa multilíngue](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7)), foi descartado. Em 60 afirmações do tamanho das reais (34 apoiadas, tiradas de respostas do sistema, e 26 falsas, escritas trocando um fato), a melhor soma sensibilidade + especificidade − 1 dele foi 0,41, em qualquer forma de dividir os trechos. A do `qwen3.5:4b` foi 0,87, e a do `gemma4:e2b`, 0,72. São rótulos de triagem, feitos pelo Claude: servem para escolher o candidato, não para aprová-lo. Ressalva: o juiz é o mesmo modelo que escreve as respostas.
3. **Calibração antes de confiar:** a mantenedora rotula 100 afirmações sem ver o voto do juiz, com ao menos 40 não sustentadas, e repete 20 em outro dia.
4. **Regra fixada agora:** o juiz só entra no veredito se sensibilidade + especificidade − 1 for ≥ 0,60 (corte de projeto, não da literatura). A taxa sai corrigida, com a incerteza da calibração.
5. **Se não passar:** ele só indica respostas para leitura humana. A métrica principal vira "resposta com todos os fatos", e o relatório avisa que a sustentação não foi medida.

## Comparação entre versões

`tulioai eval comparar A.json B.json`:

1. **As rodadas são comparáveis?** Cada uma grava commit, configuração, hash do corpus e das perguntas, digest dos modelos, versão do avaliador e hardware. Corpus, perguntas ou avaliador diferentes: recusa. Mais de uma configuração alterada: avisa que não dá para atribuir a causa. `tulioai eval remedir` traz uma rodada antiga para o avaliador atual sem gerar respostas. Uma rodada `--sem-notas`, em que o modelo responde de memória, só se compara com uma normal no acerto dos fatos e nas perguntas em comum.
2. **Diferença pergunta a pergunta:** bootstrap pareado (10.000 reamostras, semente fixa) e teste de aleatorização. Os dois sorteiam a **nota de origem** inteira, não a pergunta: perguntas da mesma nota acertam e erram juntas, e tratá-las como independentes estreitaria o intervalo ([Error Bars to Evals](https://arxiv.org/html/2411.00640v1)). A nota é a primeira de `expected_sources`; sem fonte esperada, a pergunta é o próprio grupo. Com uma pergunta por grupo e métrica sim/não, o teste equivale ao McNemar exato. `numpy` basta.
3. **Veredito**, com intervalo de 98,3% (95% ajustado para três métricas) e margem de 5 pontos, aplicado nesta ordem:

| Intervalo da diferença | Veredito |
|---|---|
| Inteiro dentro de ±5 pontos | `equivalente` |
| Inteiro acima de zero | `melhorou` |
| Inteiro abaixo de zero | `piorou` |
| Qualquer outro caso | `inconclusivo` |

4. **Lista do que mudou:** perguntas que passaram a acertar e a errar, com o desfecho antes e depois.

O intervalo recebe a correção de Agresti e Min para pares: duas diferenças fictícias opostas nas respondíveis e duas nas sem resposta. Sem ela, dez perguntas sem nenhuma mudança dariam um intervalo de largura zero e um `equivalente` falso. Como ela vale por pergunta, e não por nota, `equivalente` exige também ao menos 20 grupos.

**O que cada tamanho enxerga** (menor diferença detectável com 80% de poder e 5% de erro, supondo que 20% das perguntas mudem de resultado; o ajuste para três métricas aumenta um pouco estes valores):

| Perguntas pareadas | Diferença mínima |
|---|---|
| 40 (hoje) | cerca de 20 pontos |
| 80 | cerca de 14 pontos |
| 160 | cerca de 10 pontos |

Ou seja, ganhos de 2 ou 3 pontos continuarão `inconclusivo`, e o relatório dirá isso. As conclusões valem para este corpus, não para qualquer cofre.

**Repetição:** a busca roda uma vez, depois de confirmado que é determinística. A geração roda uma vez no dia a dia e três no fechamento de versão, com média por pergunta antes de comparar.

## Como apresentar

Relatório Markdown gerado pelo comando e publicado em `docs/avaliacao.md`, nesta ordem:

1. **Veredito em uma frase**, com diferença, intervalo e número de perguntas.
2. **Barras empilhadas dos desfechos**, versão A contra B.
3. **Diferenças com intervalo** e linha no zero, para as três métricas principais.
4. **Tabela por categoria**, com acertos/total e intervalo de Wilson, sem veredito por serem poucos casos.
5. **Curva risco-cobertura** com o limiar atual marcado.
6. **Qualidade contra tempo** por configuração.
7. **Perguntas que pioraram**, limites e manifesto da rodada.

Gráficos em SVG gerados por código próprio, sem dependência nova. No terminal, só os itens 1, 3 e 7. Resultados públicos ficam em `tests/eval/resultados/`; os locais, em `tests/eval/local/`.

## Arquivos

| Arquivo | Mudança |
|---|---|
| `src/tulioai/services/rag_service.py` | `recuperar()` público, usado por `responder`, `responder_stream` e pelo avaliador; opção de seguir abaixo do limiar |
| `src/tulioai/services/eval_service.py` | Carrega o conjunto, executa pelo `RagService` e calcula as métricas |
| `src/tulioai/services/eval_comparacao.py` | Compatibilidade entre rodadas, estatística pareada e vereditos |
| `src/tulioai/services/eval_relatorio.py` | Relatório Markdown e gráficos SVG |
| `src/tulioai/services/eval_juiz.py` | Sustentação das afirmações pelo juiz local |
| `src/tulioai/services/eval_calibracao.py` | Amostra, rótulos humanos e regra de aprovação do juiz |
| `src/tulioai/cli.py` | `eval` vira grupo; `tulioai eval --dataset ...` continua funcionando |
| `tests/eval/` | Corpus, perguntas, validador e resultados públicos |

## Ordem de entrega

1. Avaliador sobre o `RagService`, evidências, métricas de busca e abstenção, tempos e manifesto.
2. Comparação, vereditos e relatório.
3. Conjunto público e validador.
4. Desfechos, afirmações, citações, seguimento, juiz e calibração.
5. Linha de base e comparações: reranker, limiar de abstenção e modelo gerador (esta, exploratória).

## Critérios de aceitação

- **CA-1 Mesmo sistema:** o avaliador usa `RagService`; em perguntas únicas, os trechos selecionados são idênticos aos da v0.2.0.
- **CA-2 Erros separados:** busca errada e abstenção indevida aparecem em métricas diferentes.
- **CA-3 Conjuntos antigos:** arquivos sem `evidencias` continuam carregando, e as métricas de evidência ficam ausentes, não zero.
- **CA-4 Comparação:** uma rodada contra ela mesma dá diferença zero e `equivalente`, desde que haja perguntas suficientes (com poucas, o certo é `inconclusivo`); melhora, piora e amostra insuficiente simuladas dão o veredito esperado.
- **CA-5 Falso alarme:** em simulação sem diferença real, a taxa de vereditos de mudança fica perto da nominal, inclusive quando as perguntas da mesma nota mudam juntas.
- **CA-6 Recusa:** corpus, perguntas ou avaliador diferentes impedem a comparação, com o motivo na mensagem.
- **CA-7 Validador:** o CI falha se uma evidência não existir literalmente na nota, se houver ID repetido ou distribuição errada.
- **CA-8 Juiz:** sem calibração aprovada, a sustentação não entra em veredito.
- **CA-9 Sensibilidade:** `TOP_K_RERANK=1` sai como `piorou` em evidência completa.
- **CA-10 CI:** nenhum teste exige Ollama, rede ou GPU.
- **CA-11 Conjunto lacrado:** `golden_confirmacao.jsonl` não repete pergunta nem evidência do conjunto principal e só roda no fechamento de versão.
- **CA-12 Sem notas:** `--sem-notas` não envia nenhum trecho ao modelo.

## Fora do escopo

- Teste com pessoas e efeito na aprendizagem: tratados na Spec `009`.
- Medição completa no CI: roda no computador local, em série, e leva até cerca de 3 h para 160 perguntas no hardware de referência.
