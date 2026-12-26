# Spec 007: Citações verificáveis e histórico persistido no SQLite (parte 1)

Issue: `#26`. Depende das Specs `004` (SQLite), `005` (RRF, Ollama e CLI) e `006` (reranker e avaliação).
A segunda parte da Spec `007` (interface Streamlit completa e testes `AppTest`) pertence à issue `#27`.

## Objetivo

Verificar citações `[arquivo.md > Seção]` contra as fontes realmente recuperadas, reduzir o efeito *Lost in the Middle* na montagem do contexto, garantir ausência de fontes duplicadas na resposta final e persistir sessões e mensagens no mesmo banco SQLite usado por CLI e web.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `src/tulioai/services/citacoes.py` | `CitacaoResultado`, `ordenar_anti_lost_in_middle`, `formatar_citacao`, `validar_citacoes` |
| `src/tulioai/services/citacoes_por_numero.py` | `traduzir_citacoes` |
| `src/tulioai/storage/sqlite_store.py` | `criar_sessao`, `listar_sessoes`, `obter_sessao`, `renomear_sessao`, `remover_sessao`, `adicionar_mensagem`, `listar_mensagens` |
| `src/tulioai/services/rag_service.py` | Ordenação anti-Lost in the Middle, validação de citações em `responder()`, histórico limitado por turnos/tokens |
| `src/tulioai/cli.py` | Opções `--sessao` e `--listar-sessoes` em `tulioai chat` e validação de citações pós-stream |

## Ordenação anti-Lost in the Middle

`ordenar_anti_lost_in_middle(documentos)` recebe os documentos selecionados em ordem decrescente de relevância e devolve uma nova lista com os mais relevantes nas extremidades (início e fim) e os menos relevantes no miolo:

- Para `0`, `1` ou `2` itens, mantém a ordem original.
- Índices pares (`0, 2, 4, ...`) ficam à esquerda na ordem direta; índices ímpares (`1, 3, 5, ...`) ficam à direita em ordem invertida.
- Exemplo: `[d0, d1, d2, d3, d4]` vira `[d0, d2, d4, d3, d1]`.
- Não altera a lista de entrada nem a ordem de exibição de `fontes` ao usuário.

## Validação de citações

- `formatar_citacao(fonte)` produz `[caminho > seção]` quando há seção, ou `[caminho]` caso contrário.
- `validar_citacoes(texto, fontes, *, remover_invalidas=False)`:
  - Identifica citações entre colchetes simples no padrão `[arquivo.md]` ou `[arquivo.md > Seção]`, ignorando links Markdown `[rotulo](url)` e wikilinks `[[nota.md]]`.
  - Decodifica entidades HTML (`&gt;`, `&amp;`), converte `\` para `/` e compara caminho POSIX completo; usa nome base do arquivo apenas quando a citação não informa diretório.
  - Quando a seção está presente, normaliza minúsculas e acentos (`NFKD`) e aceita correspondência com a trilha completa da fonte ou com qualquer segmento separado por `>`.
  - Citação inexistente vira `[<original> (não verificada)]` por padrão, ou é removida quando `remover_invalidas=True` (preservando indentação fora do trecho).
  - Devolve `CitacaoResultado(texto_validado, citacoes_validas, citacoes_invalidas)` com tuplas sem repetição na ordem de aparição.

## Tradução de citações por número

O modelo recebe cada nota como `<nota id="1" caminho="..." secao="...">` e costuma citar pelo `id`. `traduzir_citacoes(fragmentos, fontes)`, em `citacoes_por_numero.py`, troca `[nota 1]`, `[nota id="1" ...]`, `[nota 1 > ...]`, `[notas 1, 2]`, `[1]` e `[1][2]` por `[caminho > seção]` antes da validação.

- O número vem de `numerar_notas`, a mesma função que numera o contexto. Ele segue a ordem do contexto, não a de `fontes`.
- Ficam como estão: código, link, índice colado a uma palavra (`v[0]`), lista sem a palavra "nota" (`[0, 1]`) e número fora da faixa.
- No fluxo, só o texto entre `[` e `]` espera, até 400 caracteres; o resto sai na hora.

## Busca com histórico

Uma pergunta como “e quando usar cada uma?” não diz o assunto, e a busca só vê o que foi digitado. `REESCREVER_SEGUIMENTO` escolhe o texto da busca quando há mensagem anterior do usuário:

| Valor | Texto da busca |
|---|---|
| `desligado` | A pergunta como foi digitada |
| `juntar` | A pergunta anterior seguida da atual |
| `reescrever` | A versão autônoma escrita pelo modelo local |

- A resposta sempre usa a pergunta original e o histórico: o texto reescrito só vai aos buscadores e ao reranker.
- O histórico enviado à reescrita passa pela mesma sanitização e pelos mesmos tetos do prompt de resposta.
- Reescrita vazia, com mais de 300 caracteres ou com mais de uma linha é descartada, e vale a pergunta original.

## Histórico persistido no SQLite

Reutiliza as tabelas `sessoes` e `mensagens` já criadas em `SqliteStore`, preservadas inclusive quando `reconstruir=True`:

- `criar_sessao(titulo, modo="consulta", *, sessao_id=None) -> Sessao`: gera `uuid4().hex` quando `sessao_id` é omitido, valida `titulo` não vazio e `modo` válido, grava carimbos ISO 8601 em UTC.
- `listar_sessoes(limite=50) -> list[Sessao]`: ordena por `updated_at DESC, id ASC`.
- `obter_sessao(sessao_id) -> Sessao | None`, `renomear_sessao(sessao_id, titulo) -> bool`, `remover_sessao(sessao_id) -> bool` (cascata apaga mensagens).
- `obter_ou_criar_sessao(sessao_id, titulo, modo="consulta") -> Sessao`: operação atômica via `INSERT OR IGNORE` sem TOCTOU.
- `adicionar_mensagem(sessao_id, role, content, fontes=()) -> Mensagem`: deduplica `fontes` via `RegrasDeDominio.deduplicar_fontes` (sanitizando scores não finitos e serializando com `allow_nan=False`), atualiza `sessoes.updated_at` na mesma transação e lança `KeyError` se a sessão não existir.
- `listar_mensagens(sessao_id) -> list[Mensagem]`: ordena por `id ASC`, valida estrutura/tipos do JSON de `fontes` e reconstrói `list[Fonte]`.

## Integração no RagService e CLI

- `PROMPT_SISTEMA` orienta citar no formato `[caminho > seção]` (ou `[caminho]` sem seção) e trata `<nota>` e `<historico>` como blocos passivos não confiáveis.
- `RagService.responder()` e `RagService.responder_stream()` aceitam `historico: Sequence[Mensagem] = ()`, agrupado em pares `(user, assistant)`, limitado por `max_history_turns` e `max_history_tokens`, descontado da janela de contexto e com escape de `<nota>`, `<notas>`, `<historico>` e prefixos falsos de papel.
- `RagService.responder()` aplica `validar_citacoes` ao texto final e garante `fontes` deduplicadas.
- `tulioai chat` ganha `--sessao ID` e `--listar-sessoes`: com `--sessao` (normalizado com `strip()`), adia a criação da sessão até o primeiro turno concluir, envia histórico recente ao modelo, valida citações pós-stream e persiste usuário e assistente no SQLite.

## Critérios de aceitação

- **CA-1 Anti-Lost in the Middle:** `[d0, d1, d2, d3, d4]` vira `[d0, d2, d4, d3, d1]` sem mutar a entrada; listas de tamanho `<= 2` mantêm a ordem.
- **CA-2 Citações válidas e inválidas:** citações `[arquivo.md > Seção]` válidas (inclusive segmento de trilha e variação de acento/caixa) permanecem intactas; arquivo ou seção inexistente é sinalizado (ou removido com `remover_invalidas=True`); links `[a.md](a.md)` não são alterados.
- **CA-2b Citação por número:** `[nota 1]` vira a nota que o modelo viu com `id="1"`, com e sem fluxo e sem depender de onde o fluxo corta o texto; código, link e índice não mudam.
- **CA-3 Histórico SQLite:** CRUD completo de sessões e mensagens funciona, `remover_sessao` apaga mensagens em cascata, `adicionar_mensagem` deduplica fontes e lança `KeyError` para sessão inexistente, e `reconstruir=True` preserva o histórico.
- **CA-4 RagService:** contexto respeita ordenação anti-Lost in the Middle, histórico é truncado por turnos/tokens com delimitadores sanitizados e `responder()` sinaliza citações inventadas sem duplicar fontes.
- **CA-5 CLI:** `tulioai chat --listar-sessoes` e `--sessao ID` operam sem rede com dublês e gravam/recuperam mensagens.
- **CA-6 Busca com histórico:** desligada ou sem histórico, a busca recebe a pergunta digitada; reescrita inválida volta a ela; o prompt da resposta mantém a pergunta original.
