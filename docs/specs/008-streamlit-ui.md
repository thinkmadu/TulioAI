# Spec 008: Interface Streamlit com streaming, fontes e testes AppTest

Issue: `#27` (segunda parte da Spec `007`). Depende das Specs `005` e `007` (parte 1).

## Objetivo

Entregar uma interface web fina e testável em `src/tulioai/_streamlit_app.py`, construída sobre `criar_contexto()`, `criar_rag()` e `criar_store_historico()`, sem lógica de domínio duplicada.

## Requisitos

- **Bootstrap único:** lê configurações via `criar_contexto()`; se `db_path` não existir, exibe `st.error` orientando rodar `tulioai index` sem criar banco vazio.
- **Chat e streaming:** `st.chat_input` envia ao pressionar Enter e limpa o campo; a resposta sai em fluxo com `st.write_stream`.
- **Segurança de renderização:** perguntas, respostas, caminhos e seções das fontes são exibidos via `st.text` (sem interpolação crua em `st.markdown`).
- **Citações e fontes:** após o streaming, executa `validar_citacoes` e sinaliza citações não verificadas em `st.warning`; o expander `Fontes` mostra `[indice]`, caminho, seção, score e trecho de apoio.
- **Gestão de sessões:** barra lateral com `Nova conversa`, `selectbox` para retomar conversas salvas e `Excluir conversa` (cascata no SQLite). A sessão só é criada no SQLite quando o primeiro turno conclui sem erro.
- **Erros:** `OllamaError`, `IndiceIncompativelError` e `ValueError` são exibidos em `st.error` sem traceback.
- **Legado:** `streamlit_interface.py` permanece removido (já excluído no PR `#39`).

## Critérios de aceitação

- **CA-1 Sem índice:** `AppTest` sem banco mostra erro com `tulioai index` e não cria arquivo `.db`.
- **CA-2 Envio e persistência:** enviar pergunta via `chat_input` exibe resposta em fluxo, aviso de citação não verificada, expander `Fontes` com trecho e score, e persiste usuário + assistente no SQLite.
- **CA-3 Sessões:** barra lateral lista conversas existentes, permite selecionar para recarregar mensagens e excluir com remoção no SQLite.
- **CA-4 Falha do Ollama:** `OllamaIndisponivelError` aparece em `st.error` sem exceção não tratada nem criação de sessão vazia.
