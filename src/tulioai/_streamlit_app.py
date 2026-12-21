"""Interface Streamlit mínima para consulta às notas no TulioAI."""

import streamlit as st

from tulioai.adapters.ollama import OllamaError
from tulioai.bootstrap import criar_contexto
from tulioai.cli import criar_rag
from tulioai.storage.sqlite_store import IndiceIncompativelError


def renderizar() -> None:
    """Renderiza a página mínima de consulta em streaming."""
    st.title("TulioAI")
    pergunta = st.chat_input("Faça uma pergunta sobre suas notas")
    if not pergunta:
        return

    with st.chat_message("user"):
        st.text(pergunta)

    try:
        settings = criar_contexto().settings
        if not settings.db_path.exists():
            st.error(f"Índice não encontrado em {settings.db_path}. Rode: tulioai index")
            return
        with criar_rag(settings) as rag, st.chat_message("assistant"):
            resposta = rag.responder_stream(pergunta)
            st.write_stream(resposta.fragmentos)
            if resposta.fontes:
                with st.expander("Fontes"):
                    for indice, fonte in enumerate(resposta.fontes, start=1):
                        secao = f" ({fonte.secao})" if fonte.secao else ""
                        st.text(f"[{indice}] {fonte.caminho}{secao}")
    except (OllamaError, IndiceIncompativelError, ValueError) as exc:
        st.error(str(exc))


if __name__ == "__main__":
    renderizar()
