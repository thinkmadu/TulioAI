<h1 align="center">Conjuntos de avaliação RAG (<code>tests/eval/</code>)</h1>

Este diretório armazena os conjuntos de referência (*golden sets*) em português usados para medir recuperação, citações, cobertura factual e abstenção sem depender de frameworks pesados.

## Separação entre público e local

- `golden_public.jsonl`: conjunto mínimo versionado no repositório, construído apenas sobre `data/knowledge_base/python_basico.md` (12 perguntas: 5 `exata`, 4 `semantica` e 3 `sem_resposta`). Garante reprodutibilidade para qualquer pessoa que clonar o projeto.
- `tests/eval/local/`: pasta ignorada pelo `.gitignore` para notas reais e perguntas estendidas do mantenedor (`corpus/` + `golden_ptbr.jsonl`), permitindo benchmarks completos com múltiplas notas e perguntas `multi_hop` sem publicar material pessoal ou de terceiros.

## Schema de cada linha JSONL

```json
{
  "id": "pub-01",
  "category": "exata",
  "question": "Pergunta em português",
  "answerable": true,
  "expected_sources": ["python_basico.md"],
  "expected_headings": ["O que é Python?"],
  "expected_facts": ["Guido van Rossum", "1991"]
}
```

| Campo | Descrição |
| --- | --- |
| `id` | Identificador único do item no arquivo. |
| `category` | Uma de quatro categorias: `exata`, `semantica`, `multi_hop` ou `sem_resposta`. |
| `question` | Pergunta natural em português do Brasil. |
| `answerable` | `true` se a resposta existe no corpus; `false` para perguntas `sem_resposta`. |
| `expected_sources` | Lista de nomes de arquivos `.md` que sustentam a resposta (vazia se `answerable: false`). |
| `expected_headings` | Seções esperadas para apoiar checagem de citação (vazia se `answerable: false`). |
| `expected_facts` | Termos ou fatos essenciais esperados na resposta (vazia se `answerable: false`). |

## Categorias e alvo de distribuição

| Categoria | Papel na avaliação |
| --- | --- |
| `exata` | Valida busca lexical (FTS5/BM25) em siglas, comandos, fórmulas e nomes de funções. |
| `semantica` | Valida busca densa e reranking em perguntas parafraseadas e conceituais. |
| `multi_hop` | Exige reunir evidências de dois ou mais arquivos Markdown. |
| `sem_resposta` | Mede abstenção correta quando a informação não está na base. |

## Execução

Indexe antes a pasta que o conjunto avalia (`uv run tulioai index`). Sem opções, o comando usa `golden_public.jsonl`:

```bash
uv run tulioai eval --sem-reranker                                      # conjunto público, só a busca
uv run tulioai eval --dataset tests/eval/local/golden_ptbr.jsonl        # conjunto local, com reranker
```
