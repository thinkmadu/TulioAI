"""Testes headless da interface Streamlit via AppTest."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tulioai import cli
from tulioai.adapters.ollama import OllamaIndisponivelError
from tulioai.config import Settings
from tulioai.core.entities import Fonte, Mensagem
from tulioai.services.rag_service import RespostaStream
from tulioai.storage.sqlite_store import SqliteStore

APP_PATH = Path(__file__).resolve().parents[2] / "src" / "tulioai" / "_streamlit_app.py"


class _FakeRagUI:
    def __init__(self, erro: Exception | None = None) -> None:
        self._erro = erro

    def responder_stream(
        self,
        pergunta: str,
        *,
        historico: Sequence[Mensagem] = (),
    ) -> RespostaStream:
        if self._erro is not None:
            raise self._erro
        return RespostaStream(
            fontes=[
                Fonte(
                    caminho="redes/tcp.md",
                    secao="Handshake",
                    trecho="TCP usa três etapas: SYN, SYN-ACK e ACK.",
                    relevancia_score=0.88,
                )
            ],
            confianca=0.88,
            absteve=False,
            fragmentos=iter(["Resposta sobre ", "TCP [tcp.md > Handshake] e [fantasma.md > X]."]),
        )


def test_streamlit_sem_indice_mostra_erro_e_nao_cria_banco(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """CA-1: sem banco, exibe orientação para tulioai index e não cria arquivo .db."""
    banco = tmp_path / "ausente.db"
    monkeypatch.setenv("DB_PATH", str(banco))

    at = AppTest.from_file(str(APP_PATH)).run(timeout=10)
    assert not at.exception
    assert any("tulioai index" in err.value for err in at.error)
    assert not banco.exists()


def test_streamlit_envio_streaming_fontes_persistencia_e_sessoes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """CA-2/CA-3: envia pergunta, valida citações, persiste sessão e exclui pela barra lateral."""
    banco = tmp_path / "tulioai.db"
    monkeypatch.setenv("DB_PATH", str(banco))
    with SqliteStore(banco, "embeddinggemma-2", 768):
        pass

    @contextmanager
    def _rag_falso(_settings: Settings) -> Iterator[_FakeRagUI]:
        yield _FakeRagUI()

    monkeypatch.setattr(cli, "criar_rag", _rag_falso)

    at = AppTest.from_file(str(APP_PATH)).run(timeout=10)
    assert not at.exception
    assert not at.error

    at.chat_input(key="chat_input_principal").set_value("Como funciona TCP?").run(timeout=10)
    assert not at.exception
    assert any("não verificadas" in warn.value for warn in at.warning)
    assert any("fantasma.md > X" in txt.value for txt in at.text)
    assert any("redes/tcp.md (Handshake) | score: 0.88" in txt.value for txt in at.text)
    assert any("SYN, SYN-ACK e ACK" in txt.value for txt in at.text)

    with SqliteStore(banco, "embeddinggemma-2", 768) as store:
        sessoes = store.listar_sessoes()
        assert len(sessoes) == 1
        sid = sessoes[0].id
        msgs = store.listar_mensagens(sid)
        assert len(msgs) == 2
        assert "[fantasma.md > X (não verificada)]" in msgs[1].content

    # Recarrega interface: sessão salva aparece no selectbox e pode ser excluída.
    at2 = AppTest.from_file(str(APP_PATH)).run(timeout=10)
    assert not at2.exception
    at2.selectbox(key="select_sessao").set_value(sid).run(timeout=10)
    assert not at2.exception
    assert any("Como funciona TCP?" in txt.value for txt in at2.text)

    at2.button(key="btn_nova_conversa").click().run(timeout=10)
    assert not at2.exception
    assert at2.selectbox(key="select_sessao").value == ""

    at2.selectbox(key="select_sessao").set_value(sid).run(timeout=10)
    at2.button(key="btn_excluir_conversa").click().run(timeout=10)
    assert not at2.exception
    with SqliteStore(banco, "embeddinggemma-2", 768) as store:
        assert store.listar_sessoes() == []


def test_streamlit_erro_ollama_nao_cria_sessao_vazia(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """CA-4: OllamaIndisponivelError vira st.error sem traceback nem sessão órfã."""
    banco = tmp_path / "tulioai.db"
    monkeypatch.setenv("DB_PATH", str(banco))
    with SqliteStore(banco, "embeddinggemma-2", 768):
        pass

    @contextmanager
    def _rag_off(_settings: Settings) -> Iterator[_FakeRagUI]:
        yield _FakeRagUI(erro=OllamaIndisponivelError("Servidor parado; rode ollama serve"))

    monkeypatch.setattr(cli, "criar_rag", _rag_off)

    at = AppTest.from_file(str(APP_PATH)).run(timeout=10)
    at.chat_input(key="chat_input_principal").set_value("Pergunta?").run(timeout=10)
    assert not at.exception
    assert any("Erro ao processar a consulta." in err.value for err in at.error)
    assert any("ollama serve" in txt.value for txt in at.text)
    with SqliteStore(banco, "embeddinggemma-2", 768) as store:
        assert store.listar_sessoes() == []


@pytest.mark.parametrize("com_sessao_previa", [False, True])
def test_streamlit_conversa_nova_mantem_historico_entre_perguntas(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    com_sessao_previa: bool,
) -> None:
    """Perguntas seguidas ficam na mesma sessão, com ou sem conversas antigas salvas."""
    banco = tmp_path / "tulioai.db"
    monkeypatch.setenv("DB_PATH", str(banco))
    antiga: str | None = None
    with SqliteStore(banco, "embeddinggemma-2", 768) as store:
        if com_sessao_previa:
            antiga = store.criar_sessao("Conversa antiga").id
    tamanhos_historico: list[int] = []

    class _RagEspiao(_FakeRagUI):
        def responder_stream(
            self, pergunta: str, *, historico: Sequence[Mensagem] = ()
        ) -> RespostaStream:
            tamanhos_historico.append(len(historico))
            return super().responder_stream(pergunta, historico=historico)

    @contextmanager
    def _rag_espiao(_settings: Settings) -> Iterator[_FakeRagUI]:
        yield _RagEspiao()

    monkeypatch.setattr(cli, "criar_rag", _rag_espiao)

    at = AppTest.from_file(str(APP_PATH)).run(timeout=10)
    for pergunta in ("Pergunta um", "Pergunta dois", "Pergunta três"):
        at.chat_input(key="chat_input_principal").set_value(pergunta).run(timeout=10)
        assert not at.exception
    assert tamanhos_historico == [0, 2, 4]

    # "Nova conversa" logo depois de uma resposta não pode voltar para a sessão anterior.
    at.button(key="btn_nova_conversa").click().run(timeout=10)
    at.chat_input(key="chat_input_principal").set_value("Outro assunto").run(timeout=10)
    assert tamanhos_historico[-1] == 0

    if antiga is not None:
        # Escolher outra conversa logo após responder vence a sessão recém-criada.
        at.selectbox(key="select_sessao").set_value(antiga).run(timeout=10)
        assert at.selectbox(key="select_sessao").value == antiga
    with SqliteStore(banco, "embeddinggemma-2", 768) as store:
        assert len(store.listar_sessoes()) == 2 + int(com_sessao_previa)
