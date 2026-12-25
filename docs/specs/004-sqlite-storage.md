# Spec 004: Banco SQLite único e indexação incremental

## Objetivo

Trocar o índice FAISS por um arquivo SQLite com busca vetorial (`sqlite-vec`), busca textual em português (FTS5) e atualização só das notas que mudaram, sem desserializar `pickle` nem depender de LangChain.

## Fora de escopo

- Cliente Ollama de embeddings, fusão RRF e comando `tulioai index` (Spec `005`, issue `#24`).
- Leitura e gravação do histórico de conversas (issue `#26`); aqui só as tabelas são criadas.
- Resolver o alvo dos links (issue `#30`); aqui eles só são guardados.

## Módulos

### `src/tulioai/storage/sqlite_store.py`

- `IndiceIncompativelError(RuntimeError)`: modelo, dimensão ou versão do esquema diferente da gravada.
- `NotaIndexada(sha256: str, assinatura: str)`, `dataclass(frozen=True)`.
- `SqliteStore(db_path: Path, embedding_model: str, embedding_dim: int, *, reconstruir: bool = False)`: abre ou cria o banco, cria a pasta pai e serve como gerenciador de contexto; `fechar()` encerra a conexão. Atende a `VectorStoreProtocol`.
- `listar_indexadas() -> dict[str, NotaIndexada]`: por caminho.
- `gravar_nota(nota: Nota, chunks: Sequence[Chunk], vetores: Sequence[Sequence[Sequence[float]]], *, sha256: str, assinatura: str) -> None`: insere ou substitui a nota em uma transação. `vetores[i]` são os vetores de `chunks[i]`, com ao menos um.
- `remover_nota(caminho: str) -> bool`
- `search_dense(query_vector, k) -> list[Documento]` e `search_lexical(query, k) -> list[Documento]`

### `src/tulioai/services/index_service.py`

- `VERSAO_INGESTAO = 1`: sobe quando o parser ou a divisão mudam de resultado.
- `FalhaIndexacao(caminho: str, erro: str)` e `ResultadoIndexacao(adicionadas: int, atualizadas: int, removidas: int, inalteradas: int, falhas: tuple[FalhaIndexacao, ...])`, `dataclass(frozen=True)`.
- `textos_para_embedding(chunk: Chunk, chunk_size: int) -> list[str]`
- `indexar_base(raiz: Path, store: SqliteStore, embedder: EmbedderProtocol, *, chunk_size: int, chunk_overlap: int, tamanho_lote: int = 32) -> ResultadoIndexacao`

## Esquema (`PRAGMA user_version = 1`)

| Tabela | Conteúdo |
| --- | --- |
| `meta(chave, valor)` | `embedding_model` e `embedding_dim` |
| `notas(id, caminho único, titulo, sha256, assinatura, frontmatter JSON, tags JSON)` | uma linha por nota |
| `chunks(id, nota_id, indice, secao, texto, texto_contextual, metadados JSON)` | apaga em cascata com a nota |
| `vetores(id, chunk_id)` | liga cada vetor ao seu chunk; apaga em cascata |
| `chunks_vec` | `vec0` com `rowid = vetores.id` e distância de cosseno |
| `chunks_fts` | FTS5 sobre `chunks.texto_contextual` (conteúdo externo, `unicode61 remove_diacritics 2`), mantida por gatilhos |
| `links(id, nota_id, alvo, ancora, alias, embutido)` | apaga em cascata com a nota |
| `sessoes(id texto, titulo, modo, created_at, updated_at)` e `mensagens(id, sessao_id, role, content, fontes JSON, created_at)` | histórico, ainda vazio |

## Decisões

- **Histórico preservado:** `reconstruir=True` apaga e recria só o índice (`meta`, `notas`, `chunks`, `vetores`, `chunks_vec`, `chunks_fts`, `links`), nunca `sessoes` e `mensagens`. A mensagem de `IndiceIncompativelError` por modelo ou dimensão indica a reconstrução e nunca manda apagar o arquivo.
- **Versão futura:** `user_version` maior que a conhecida lança `IndiceIncompativelError`, mesmo com `reconstruir=True`.
- **Conexão:** WAL, `foreign_keys = ON` e espera de 5 segundos por banco ocupado. O carregamento de extensões é desligado logo após carregar o `sqlite-vec`. Python sem suporte a extensões gera `RuntimeError` com a causa.
- **Incremental:** a nota é reprocessada quando muda o SHA-256 dos bytes do arquivo ou a `assinatura` (`VERSAO_INGESTAO:chunk_size:chunk_overlap`). Os bytes são lidos uma vez só, e o hash e o parser usam essa mesma leitura.
- **Falhas:** arquivo ilegível (`OSError`, `UnicodeDecodeError`, `CaminhoInseguroError`) entra em `falhas`, mantém a versão indexada e não para as demais. Erro do `embedder` interrompe; as notas já gravadas ficam e a próxima execução continua dali.
- **Atomicidade:** os embeddings são calculados antes da transação, e cada nota é trocada inteira ou não é trocada.
- **Remoção:** nota indexada que não está mais em `listar_notas` é removida. Se a pasta mudou desde a última indexação (chave `raiz` em `meta`) ou nenhuma nota indexada existe na pasta atual, a remoção lança `BaseDivergenteError` antes de tocar no índice; `permitir_troca=True` (`--trocar-base` na CLI) autoriza.
- **Blocos acima do limite:** chunk com `excede_limite` é guardado inteiro, mas vira vários textos de embedding, cada um com o cabeçalho de contexto e até `chunk_size` caracteres do conteúdo, cortados em fim de linha quando possível. Juntos, os pedaços reproduzem o conteúdo exato. Os demais chunks geram um texto só, o `texto_contextual`.
- **Vetor inválido:** dimensão errada, valor não finito ou vetor nulo lança `ValueError`, na gravação e na busca. Quantidade de vetores diferente da de textos enviados ao `embedder` também.
- **Busca vetorial:** `score` é `1 - distância`. Um chunk aparece uma vez só, com o melhor dos seus vetores; a busca amplia os vizinhos até reunir `k` chunks, esgotar o índice ou chegar a 4096, o teto do `sqlite-vec`.
- **Busca textual:** a pergunta vira palavras entre aspas unidas por `OR`, então nenhum caractere dela é lido como operador do FTS5. `score` é o BM25 com sinal trocado (maior é melhor). Pergunta sem palavras devolve lista vazia.
- **Resultado:** `Documento` com `conteudo` (texto do chunk), `caminho`, `titulo`, `secao`, `score` e `metadados` do chunk mais `chunk_id`, `indice` e `texto_contextual`. Empate é resolvido pelo menor `chunk_id`. `k < 1` lança `ValueError`.

## Critérios de aceitação

- **CA-1 (português):** `regressao`, `regressão` e `REGRESSÃO` encontram o mesmo chunk na busca textual; `"`, `*`, `AND`, `(` e `-` na pergunta não geram erro.
- **CA-2 (vetorial):** o chunk de vetor mais próximo vem primeiro, e um chunk com vários vetores aparece uma vez só sem tirar lugar de outros.
- **CA-3 (incremental):** incluir, alterar e apagar uma nota afeta só ela: o `embedder` recebe apenas os textos dela, e o conteúdo antigo some das duas buscas. Sem mudança, o `embedder` não é chamado.
- **CA-4 (parâmetros):** mudar `chunk_size` ou `chunk_overlap` reprocessa todas as notas.
- **CA-5 (modelo):** abrir com outro modelo ou dimensão lança `IndiceIncompativelError`; com `reconstruir=True`, o índice fica vazio e as linhas de `sessoes` e `mensagens` continuam.
- **CA-6 (atomicidade):** uma gravação que falha no meio deixa a versão anterior da nota nas duas buscas.
- **CA-7 (falhas):** um arquivo que não é UTF-8 aparece em `falhas` e as outras notas são indexadas.
- **CA-8 (limpeza):** nenhuma tabela guarda linha órfã depois de atualizar e remover notas.
- **CA-9 (repositório):** não há `pickle`, `allow_dangerous_deserialization`, FAISS, `gdown`, `unstructured` nem LangChain no código ou no `uv.lock`.
