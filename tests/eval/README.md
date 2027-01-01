<h1 align="center">Conjuntos de avaliação RAG (<code>tests/eval/</code>)</h1>

Este diretório armazena os conjuntos de referência (*golden sets*) em português usados para medir recuperação, citações, cobertura factual e abstenção sem depender de frameworks pesados.

## Separação entre público e local

- `golden_public.jsonl`: conjunto mínimo versionado no repositório, construído apenas sobre `data/knowledge_base/python_basico.md` (12 perguntas: 5 `exata`, 4 `semantica` e 3 `sem_resposta`). Garante reprodutibilidade para qualquer pessoa que clonar o projeto.
- `golden_corpus.jsonl` e `corpus/`: conjunto principal, com 160 perguntas sobre 24 notas de estudo escritas para este projeto (40 `exata`, 40 `semantica`, 24 `multi_hop`, 16 `seguimento` e 40 `sem_resposta`). Metade é `desenvolvimento` e metade é `teste`. As notas e as perguntas foram redigidas com IA; o teste `tests/unit/test_eval_corpus.py` confere se cada evidência existe literalmente na nota.
- `golden_confirmacao.jsonl`: conjunto **lacrado**, com 60 perguntas novas sobre as mesmas 24 notas (12 `exata`, 12 `semantica`, 12 `multi_hop`, 8 `seguimento` e 16 `sem_resposta`). Foi redigido por outro modelo, sem ver o conjunto principal nem resultado de rodada, e revisado contra as notas. A regra de uso está em [Conjunto lacrado](#conjunto-lacrado).
- `tests/eval/local/`: pasta ignorada pelo `.gitignore` para notas reais e perguntas estendidas do mantenedor (`corpus/` + `golden_ptbr.jsonl`), permitindo benchmarks completos com múltiplas notas e perguntas `multi_hop` sem publicar material pessoal ou de terceiros.

- `resultados/`: rodadas e relatórios públicos, por data. A leitura deles está em [`docs/avaliacao.md`](../../docs/avaliacao.md).

## Conjunto lacrado

Quem escolhe uma configuração olhando um conjunto de perguntas acaba ajustando o sistema a ele. As duas metades do conjunto principal já foram usadas assim, então `golden_confirmacao.jsonl` existe para responder uma pergunta só: a mudança escolhida funciona em perguntas que ninguém olhou?

1. Rode-o apenas no fechamento de uma versão, uma vez, com a versão publicada e a candidata.
2. Não o use para escolher limiar, prompt, modelo ou quantidade de trechos.
3. O critério de aprovação é escrito antes da rodada.
4. Depois de lido, ele deixa de ser lacrado: a versão seguinte precisa de perguntas novas.

Com 60 perguntas, ele detecta uma perda grande, não um ganho de 5 pontos.

## Schema de cada linha JSONL

```json
{
  "id": "pub-01",
  "category": "exata",
  "question": "Pergunta em português",
  "answerable": true,
  "expected_sources": ["python_basico.md"],
  "expected_headings": ["O que é Python?"],
  "expected_facts": ["Guido van Rossum", "1991"],
  "evidencias": [
    {"fonte": "python_basico.md", "trecho": "Foi criada por Guido van Rossum e lançada em 1991."}
  ]
}
```

| Campo | Descrição |
| --- | --- |
| `id` | Identificador único do item no arquivo. |
| `category` | Uma de cinco categorias: `exata`, `semantica`, `multi_hop`, `seguimento` ou `sem_resposta`. |
| `question` | Pergunta natural em português do Brasil. |
| `answerable` | `true` se a resposta existe no corpus; `false` para perguntas `sem_resposta`. |
| `expected_sources` | Lista de nomes de arquivos `.md` que sustentam a resposta. Vazia se `answerable: false`, menos em `premissa_falsa`: ali, é a nota que desmente a pergunta. |
| `expected_headings` | Seções esperadas para apoiar checagem de citação (vazia se `answerable: false`). |
| `expected_facts` | Fatos esperados na resposta. Uma lista interna reúne formas equivalentes, como `["1991", "mil novecentos e noventa e um"]`. Em `premissa_falsa`, são os fatos que corrigem a pergunta. |
| `evidencias` | Trechos literais (até 200 caracteres) sem os quais não dá para responder. Uma lista interna reúne trechos alternativos. Opcional: sem ela, as métricas de evidência não são calculadas. |
| `historico` | Conversa anterior, como lista de `{"role", "content"}`. Obrigatório em `seguimento`. |
| `pergunta_autonoma` | A pergunta reescrita para não depender do histórico. Obrigatório em `seguimento`. |
| `parte` | `desenvolvimento` (para ajustar limiar e prompt) ou `teste` (só para fechar versão). Opcional. |
| `subtipo` | Detalhe da categoria, como `premissa_falsa`. Opcional. |

## Categorias e alvo de distribuição

| Categoria | Papel na avaliação |
| --- | --- |
| `exata` | Valida busca lexical (FTS5/BM25) em siglas, comandos, fórmulas e nomes de funções. |
| `semantica` | Valida busca densa e reranking em perguntas parafraseadas e conceituais. |
| `multi_hop` | Exige reunir evidências de dois ou mais arquivos Markdown. |
| `seguimento` | Mede perguntas que dependem da conversa anterior, como “e quando usar cada uma?”. |
| `sem_resposta` | Mede abstenção correta quando a informação não está na base. |

## Execução

Com o Ollama ativo e o corpus indexado:

```bash
tulioai eval                                  # só busca, no conjunto público
tulioai eval --sem-reranker                   # sem o reranker, bem mais rápido
tulioai eval --com-llm --saida rodada.json    # gera respostas e grava a rodada
tulioai eval --sem-notas                      # o que o modelo acerta de memória
```

O `--sem-notas` faz as perguntas respondíveis ao modelo sem buscar nem enviar trecho nenhum. As que ele acerta assim são listadas no fim: nelas, uma resposta certa não prova que a busca ajudou. O `comparar` aceita uma rodada dessas contra uma normal, avisa e mede só o acerto dos fatos nas perguntas em comum.

Com `--saida`, cada pergunta é gravada assim que termina. Se o Ollama cair no meio, rode o mesmo comando: ele continua de onde parou. O arquivo `.parcial` some quando a rodada termina.

No fechamento de versão, use `--com-llm --repeticoes 3`: o modelo varia de uma geração para outra, e a média por pergunta reduz esse ruído.

### O que é medido na resposta

| Métrica | Significado |
| --- | --- |
| `resposta_correta` | Todos os fatos esperados aparecem na resposta. |
| `aproveitamento` | Fatos presentes quando a busca entregou toda a evidência. Baixo aqui é erro do modelo, não da busca. |
| `recusa_do_modelo` | O limiar deixou passar, mas o modelo disse que as notas não bastam. Conta como abstenção. |
| `premissa_corrigida` | A pergunta supunha algo falso, e a resposta trouxe a correção com citação da nota esperada. Conta como acerto. |
| `pediu_esclarecimento` | O modelo só pediu que a pessoa explicasse melhor. Medido só em frase vaga, onde é acerto; numa pergunta que as notas respondem, conta em `abstencao_indevida`. |
| `sem_citacao` | Respostas sem nenhuma citação válida. |
| `citacoes_invalidas` | Citações que não apontam para uma nota enviada, inclusive as numéricas, como `[nota 1]`. |
| `afirmacoes_citadas` | Afirmações que trazem citação válida. |
| `afirmacoes_sustentadas` | Afirmações apoiadas pelos trechos enviados, segundo o juiz local. |
| `precisao_citacao` | Afirmações com citação que o próprio trecho citado sustenta. |
| `ganho_reescrita` | Quanto a busca melhoraria se a pergunta de seguimento viesse completa. |
| `auroc_abstencao` | Chance de uma pergunta com resposta ter score maior que uma sem resposta. |
| `auroc_sem_nota` | O mesmo, sem premissa falsa e frase vaga, que falam de assunto presente nas notas. É o que o limiar consegue separar. |

A recusa é reconhecida por expressões na primeira frase, como “as notas não mencionam”. É uma aproximação: uma recusa escrita de outro jeito conta como resposta.

Em pergunta de premissa falsa, como “por que a variância fica negativa?”, há dois acertos: recusar ou corrigir. A correção só vale com todos os fatos esperados **e** uma citação válida da nota que desmente a pergunta. Corrigir sem citar conta como `resposta_indevida`. A conferência é por palavras: uma resposta que aceita a premissa e, no mesmo texto, repete a frase da correção ainda passaria. Por isso, leia as respostas marcadas como `premissa_corrigida` antes de publicar um número.

A busca é medida mesmo quando o limiar manda o sistema se abster. Assim, `evidencia_completa` mostra erro de busca, e `abstencao_indevida` mostra erro na decisão. As definições estão na [spec 010](../../docs/specs/010-avaliacao.md).

O arquivo de `--saida` guarda respostas e nomes de notas. Rodada feita sobre notas pessoais deve ficar em `tests/eval/local/`.

## Conferir se as notas sustentam a resposta

Uma resposta pode trazer o fato certo e, junto, algo que não está nas notas. Um segundo pedido ao modelo local (`qwen3.5:4b`, o juiz) lê os trechos enviados e diz se eles sustentam cada afirmação:

```bash
tulioai eval julgar rodada.json
```

Leva cerca de 5 segundos por afirmação sem GPU dedicada. O comando grava as notas na própria rodada e continua de onde parou se for interrompido.

**O juiz erra, então ele só vale depois de calibrado.** Sem isso, a sustentação aparece como indício e não muda nenhum veredito. Para calibrar:

1. `tulioai eval amostrar rodada.json --saida amostra.jsonl` sorteia 120 afirmações.
2. `tulioai eval rotular amostra.jsonl` mostra uma por vez, sem a nota do juiz. Dá para sair e continuar depois.
3. `tulioai eval rotular amostra.jsonl --repetir`, **em outro dia**, refaz 20 para medir a sua própria consistência.
4. `tulioai eval calibrar amostra.jsonl --saida calibracao.json` diz se o juiz foi aprovado.
5. `tulioai eval julgar rodada.json --calibracao calibracao.json` aplica o resultado, sem pontuar de novo.

A aprovação exige 100 afirmações rotuladas, 40 delas sem apoio, 20 repetições e sensibilidade + especificidade − 1 de pelo menos 0,60. O juiz padrão é também o modelo que escreve as respostas, e pode ser mais tolerante com o próprio texto. A calibração mede esse erro nas afirmações dele; ao comparar modelos geradores diferentes, leia a sustentação com essa ressalva.

Aprovado, `resposta_correta` passa a exigir todos os fatos e nenhuma afirmação sem apoio, e surge o desfecho `sem_sustentacao`.

## Comparar duas rodadas

```bash
tulioai eval --saida a.json                                 # antes da mudança
tulioai eval --saida b.json                                 # depois da mudança
tulioai eval comparar a.json b.json --relatorio relatorio.md
```

O comando compara pergunta a pergunta e dá um veredito para cada métrica principal:

| Veredito | Intervalo da diferença (B menos A) |
| --- | --- |
| `equivalente` | Inteiro dentro de 5 pontos para mais ou para menos |
| `melhorou` | Inteiro acima de zero |
| `piorou` | Inteiro abaixo de zero |
| `inconclusivo` | Qualquer outro caso: faltam perguntas para saber |

Rodadas com perguntas, notas ou versão do avaliador diferentes são recusadas. Se mudar mais de uma configuração, o comando avisa que não dá para atribuir a causa.

### Aproveitar uma rodada antiga

Quando o avaliador ou o gabarito muda, as rodadas gravadas antes deixam de ser comparáveis com as novas. Para não gerar tudo de novo:

```bash
tulioai eval remedir antiga.json --saida remedida.json
```

O comando mede outra vez as respostas já gravadas e não chama o modelo. A rodada original não muda, e a nova registra de qual versão veio. As métricas do juiz saem; `tulioai eval julgar remedida.json` as refaz e só pontua as afirmações que mudaram. Se a rodada usava calibração, repita a opção `--calibracao`.

**Use só se o texto das perguntas e as notas continuam iguais.** A rodada não guarda a pergunta, então o comando confere apenas identificador, categoria e se há resposta.
