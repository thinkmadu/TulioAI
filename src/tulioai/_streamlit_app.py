"""Interface web Streamlit do TulioAI com streaming, fontes e histórico."""

import streamlit as st

from tulioai.adapters.ollama import OllamaError
from tulioai.bootstrap import criar_contexto
from tulioai.cli import criar_rag, criar_store_historico
from tulioai.core.entities import Fonte, Mensagem
from tulioai.services.citacoes import validar_citacoes
from tulioai.storage.sqlite_store import IndiceIncompativelError


def _renderizar_fontes(fontes: list[Fonte]) -> None:
    """Exibe painel expansível de fontes com caminho, seção, score e trecho."""
    if not fontes:
        return
    with st.expander("Fontes"):
        for indice, fonte in enumerate(fontes, start=1):
            secao = f" ({fonte.secao})" if fonte.secao else ""
            score_txt = (
                f" | score: {fonte.relevancia_score:.2f}"
                if fonte.relevancia_score is not None
                else ""
            )
            st.text(f"[{indice}] {fonte.caminho}{secao}{score_txt}")
            if fonte.trecho:
                st.text(fonte.trecho)


def _renderizar_barra_lateral(sessoes_ids: list[str], titulos: dict[str, str]) -> str | None:
    """Renderiza gestão de sessões na barra lateral e devolve a sessão ativa."""
    with st.sidebar:
        st.header("Conversas")
        # A sessão criada no turno anterior só entra no seletor agora: o Streamlit não
        # deixa mudar o valor de um widget depois de desenhá-lo.
        recem_criada = st.session_state.pop("sessao_recem_criada", None)
        if recem_criada is not None and not st.session_state.get("select_sessao"):
            st.session_state["sessao_id"] = recem_criada
            st.session_state["select_sessao"] = recem_criada
        if st.button("Nova conversa", key="btn_nova_conversa", use_container_width=True):
            st.session_state["sessao_id"] = None
            st.session_state["select_sessao"] = ""

        atual = st.session_state.get("sessao_id")
        if not sessoes_ids:
            st.caption("Nenhuma conversa salva ainda.")
            return atual if isinstance(atual, str) else None

        opcoes: list[str] = ["", *sessoes_ids]
        atual_str = atual if isinstance(atual, str) and atual in sessoes_ids else ""
        if st.session_state.get("select_sessao") not in opcoes:
            st.session_state["select_sessao"] = atual_str
        indice_padrao = opcoes.index(atual_str) if atual_str in opcoes else 0

        def _rotulo_sessao(sid: str) -> str:
            return "Nova conversa" if not sid else titulos.get(sid, sid)

        escolhida = st.selectbox(
            "Retomar conversa",
            options=opcoes,
            index=indice_padrao,
            format_func=_rotulo_sessao,
            key="select_sessao",
        )
        sessao_selecionada: str | None = escolhida if escolhida else None
        st.session_state["sessao_id"] = sessao_selecionada
        return sessao_selecionada


def _persistir_turno(
    settings_db_exists: bool,
    sessao_id: str | None,
    pergunta: str,
    texto_validado: str,
    fontes: list[Fonte],
) -> str:
    """Cria a sessão se necessário e grava usuário e assistente no SQLite."""
    if not settings_db_exists:
        return sessao_id or ""
    settings = criar_contexto().settings
    with criar_store_historico(settings) as store:
        if sessao_id is None:
            titulo = pergunta.strip()[:60] or "Conversa"
            sessao = store.criar_sessao(titulo)
            sid = sessao.id
        else:
            sessao = store.obter_ou_criar_sessao(sessao_id, pergunta.strip()[:60] or "Conversa")
            sid = sessao.id
        store.adicionar_mensagem(sid, "user", pergunta)
        store.adicionar_mensagem(sid, "assistant", texto_validado, fontes)
    return sid


def renderizar() -> None:
    """Renderiza a interface completa de consulta com streaming e histórico."""
    st.set_page_config(page_title="TulioAI", layout="centered")
    st.title("TulioAI")

    try:
        settings = criar_contexto().settings
    except ValueError as exc:
        st.error(str(exc))
        return

    if not settings.db_path.exists():
        st.error(f"Índice não encontrado em {settings.db_path}. Rode: tulioai index")
        return

    try:
        with criar_store_historico(settings) as store:
            sessoes = store.listar_sessoes()
            titulos = {s.id: s.titulo for s in sessoes}
            sessao_ids = [s.id for s in sessoes]
            sessao_ativa = _renderizar_barra_lateral(sessao_ids, titulos)

            if sessao_ativa is not None:
                with st.sidebar:
                    if st.button(
                        "Excluir conversa",
                        key="btn_excluir_conversa",
                        use_container_width=True,
                    ):
                        store.remover_sessao(sessao_ativa)
                        st.session_state["sessao_id"] = None
                        st.rerun()
                historico: list[Mensagem] = store.listar_mensagens(sessao_ativa)
            else:
                historico = []
    except (IndiceIncompativelError, ValueError) as exc:
        st.error(str(exc))
        return

    for msg in historico:
        with st.chat_message(msg.role):
            st.text(msg.content)
            if msg.role == "assistant":
                _renderizar_fontes(msg.fontes)

    pergunta = st.chat_input("Faça uma pergunta sobre suas notas", key="chat_input_principal")
    if not pergunta:
        return

    with st.chat_message("user"):
        st.text(pergunta)

    try:
        with criar_rag(settings) as rag, st.chat_message("assistant"):
            resposta = (
                rag.responder_stream(pergunta, historico=historico)
                if historico
                else rag.responder_stream(pergunta)
            )
            placeholder = st.empty()
            partes: list[str] = []
            for fragmento in resposta.fragmentos:
                partes.append(fragmento)
                placeholder.text("".join(partes))
            texto_final = "".join(partes)
            validacao = validar_citacoes(texto_final, resposta.fontes)
            placeholder.text(validacao.texto_validado)
            if validacao.citacoes_invalidas:
                lista = ", ".join(validacao.citacoes_invalidas)
                st.warning("Citações não verificadas detectadas.")
                st.text(lista)
            _renderizar_fontes(resposta.fontes)
        novo_id = _persistir_turno(
            settings.db_path.exists(),
            sessao_ativa,
            pergunta,
            validacao.texto_validado,
            resposta.fontes,
        )
        st.session_state["sessao_id"] = novo_id
        if sessao_ativa is None:
            st.session_state["sessao_recem_criada"] = novo_id
    except (OllamaError, IndiceIncompativelError, ValueError) as exc:
        st.error("Erro ao processar a consulta.")
        st.text(str(exc))


if __name__ == "__main__":
    renderizar()
