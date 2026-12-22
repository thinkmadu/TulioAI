# Spec 003: Leitura de notas Markdown e divisão em chunks

## Objetivo

Substituir os três fluxos de leitura por um parser único, baseado na árvore sintática do Markdown, que extrai títulos, frontmatter, tags e links e divide cada nota em chunks com trilha de títulos determinística, sem ler nada fora da base.

## Fora de escopo

- Embeddings, banco SQLite, hash e indexação incremental (Spec `004`).
- Remoção de `core/`, `services/`, `infrastructure/` e dos scripts legados (issue `#23`).
- Resolver o alvo dos links internos para arquivos existentes (issue `#30`).

## Módulos (`src/tulioai/ingestion/`)

### `paths.py`

- `CaminhoInseguroError(ValueError)`
- `resolver_na_base(raiz: Path, caminho: Path | str) -> Path`: caminho relativo é lido a partir de `raiz`. Devolve o caminho resolvido ou lança `CaminhoInseguroError` quando ele sai da raiz (por `..`, caminho absoluto ou symlink).
- `listar_notas(raiz: Path) -> list[Path]`: arquivos `.md` em ordem determinística, como caminhos relativos à raiz. Ignora pastas e arquivos ocultos (`.obsidian`, `.trash`) e todo symlink, inclusive o que aponta para dentro da base, para não indexar a mesma nota duas vezes. Raiz inexistente lança `FileNotFoundError`.

### `parser.py`

- `TipoBloco = Literal["texto", "codigo", "tabela", "formula"]`
- `LinkInterno(alvo: str, ancora: str | None = None, alias: str | None = None, embutido: bool = False)`
- `Bloco(tipo: TipoBloco, texto: str, trilha: tuple[str, ...] = ())`
- `Nota(caminho: str, titulo: str, frontmatter: dict[str, Any], tags: tuple[str, ...], links: tuple[LinkInterno, ...], blocos: tuple[Bloco, ...])`
- `parsear_nota(texto: str, caminho: str) -> Nota`: função pura.
- `carregar_nota(raiz: Path, caminho: Path | str) -> Nota`: valida com `resolver_na_base`, lê em UTF-8 (com ou sem BOM) e grava `caminho` relativo à raiz no formato POSIX.

As três estruturas são `dataclass(frozen=True)`.

### `chunker.py`

- `gerar_chunks(nota: Nota, chunk_size: int, chunk_overlap: int) -> list[Chunk]`: usa `tulioai.core.entities.Chunk`.

## Decisões

- **Texto original:** o bloco é recortado das linhas da fonte, nunca reconstruído a partir da árvore. Final de linha é normalizado para `\n`.
- **Trilha:** só títulos de primeiro nível da árvore contam; título dentro de citação ou lista é texto. Um título de nível `n` encerra todos os de nível maior ou igual a `n`. O título e o separador horizontal (`---`) não geram bloco; definição de referência (`[g]: guia.md`) gera bloco de texto.
- **Fórmula:** bloco aberto por linha que começa com `$$` vai até a próxima linha que contém `$$`, inclusive, e nada dentro dele é interpretado como Markdown. Sem fechamento, ou quando a linha de abertura já fecha a fórmula e continua com texto (`$$a$$ é assim`), é texto comum.
- **Título da nota:** primeiro `title` ou `titulo` textual do frontmatter, depois o primeiro título de nível 1, depois o nome do arquivo sem extensão.
- **Frontmatter:** lido com `yaml.safe_load`, só quando a primeira linha é `---` e existe fechamento. YAML inválido (inclusive data inexistente) ou que não seja mapa vira `{}` com aviso no log, sem derrubar a leitura; o trecho sai do corpo nos dois casos.
- **Tags:** as do frontmatter (`tags`, como lista ou texto separado por vírgula ou espaço) vêm antes das escritas no corpo (`#tag`, `#area/tema`). São guardadas sem `#`, sem repetição (comparação sem diferenciar maiúsculas) e na ordem de aparição. Tag só com dígitos não é tag.
- **Links:** `[[alvo]]`, `[[alvo#ancora|alias]]`, `![[alvo]]` e link Markdown relativo para `.md` (decodificando `%20`). URL externa não entra. `[[#ancora]]` tem `alvo` vazio.
- **Código:** tag e link dentro de código em bloco, código em linha ou fórmula em bloco são ignorados.
- **Divisão:** blocos da mesma trilha são unidos com linha em branco até `chunk_size`; chunk nunca mistura trilhas. Texto maior que `chunk_size` é cortado em espaço e só no meio da palavra se ela sozinha não couber.
- **Blocos indivisíveis:** código, tabela e fórmula de primeiro nível nunca são cortados; dentro de lista ou citação, fazem parte do texto dela e podem ser. Se um deles passa de `chunk_size`, forma um chunk próprio com `metadados["excede_limite"] = True`, e cabe ao indexador decidir o que fazer.
- **Overlap:** dentro da mesma trilha, o chunk seguinte começa com o final do texto anterior, com no máximo `chunk_overlap` caracteres e início em começo de palavra. Nunca repete trecho de bloco indivisível, e o total continua dentro de `chunk_size`: se não couber com o próximo bloco, o overlap é reduzido ou descartado.
- **Campos do `Chunk`:** `secao` é a trilha unida por ` > `; `texto_contextual` é `caminho`, seguido de ` > ` e a seção quando houver, linha em branco e o texto; `indice` começa em 0 e cresce de um em um na nota; `metadados` tem `titulo`, `tags` (lista) e `excede_limite` (sempre presente).

## Critérios de aceitação

- **CA-1 (código):** Dado um bloco de 4 crases contendo um de 3 crases e linhas `# comentário`, quando a nota é lida, então existe um único bloco `codigo` intacto e nenhum comentário entra na trilha.
- **CA-2 (fórmula):** Dado um bloco `$$` com linha em branco e linha iniciada por `#`, então existe um único bloco `formula` intacto.
- **CA-3 (trilha):** Dado títulos que pulam de nível e voltam, então a trilha de cada bloco contém só os títulos ainda abertos, e duas leituras da mesma nota geram chunks iguais.
- **CA-4 (overlap):** Dado um texto longo em uma seção, então cada chunk a partir do segundo começa com um sufixo não vazio do anterior, de até `chunk_overlap` caracteres, e todos respeitam `chunk_size`.
- **CA-5 (sem perda):** Com `chunk_overlap=0`, toda palavra do texto de origem, fora títulos e separadores, aparece nos chunks, na ordem original.
- **CA-6 (links):** Links com alias, âncora, incorporação, alias escapado em tabela (`\|`) e Markdown relativo são extraídos; os de dentro de código não.
- **CA-7 (caminhos):** `../fora.md`, caminho absoluto externo e symlink para fora da base lançam `CaminhoInseguroError`; `listar_notas` não devolve symlink nem arquivo oculto.
- **CA-8 (validação):** `chunk_size <= 0`, `chunk_overlap < 0` e `chunk_overlap >= chunk_size` lançam `ValueError` em `gerar_chunks`, e `Settings` recusa o mesmo par inválido.
