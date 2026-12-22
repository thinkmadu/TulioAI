"""Testes unitários dos adaptadores Ollama e da CLI do TulioAI."""

import json
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from tulioai import cli
from tulioai.adapters.ollama import (
    OllamaEmbedder,
    OllamaError,
    OllamaIndisponivelError,
    OllamaLLM,
)
from tulioai.config import Settings
from tulioai.core.entities import Fonte, Resposta
from tulioai.services.index_service import FalhaIndexacao, ResultadoIndexacao
from tulioai.services.rag_service import RespostaStream


def _cliente_mock(handler: object) -> httpx.Client:
    """Cria cliente httpx apontando para MockTransport sem rede."""
    return httpx.Client(
        transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
        base_url="http://ollama",
    )


def test_embedder_envia_payload_e_prefixos_embeddinggemma() -> None:
    """CA-5: envia dimensions, truncate e prefixos do EmbeddingGemma, respeitando lista vazia."""
    requisicoes: list[tuple[str, dict[str, object]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        corpo = json.loads(request.content.decode("utf-8"))
        requisicoes.append((request.url.path, corpo))
        entradas = corpo["input"]
        vetores = [[float(idx + 1), 0.5, 0.25, 0.0] for idx in range(len(entradas))]
        return httpx.Response(200, json={"embeddings": vetores})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://ollama")
    embedder = OllamaEmbedder("embeddinggemma-2", 4, client=client)

    assert embedder.embed_documents([]) == []
    assert requisicoes == []

    q_vec = embedder.embed_query("o que é RRF?")
    d_vecs = embedder.embed_documents(["nota A", "nota B"])

    assert q_vec == [1.0, 0.5, 0.25, 0.0]
    assert d_vecs == [[1.0, 0.5, 0.25, 0.0], [2.0, 0.5, 0.25, 0.0]]
    assert requisicoes[0] == (
        "/api/embed",
        {
            "model": "embeddinggemma-2",
            "input": ["task: search result | query: o que é RRF?"],
            "dimensions": 4,
            "truncate": True,
        },
    )
    assert requisicoes[1][1]["input"] == [
        "title: none | text: nota A",
        "title: none | text: nota B",
    ]

    outro = OllamaEmbedder("nomic-embed-text", 4, client=client)
    outro.embed_query("texto cru")
    assert requisicoes[2][1]["input"] == ["texto cru"]


def test_embedder_rejeita_contagem_dimensao_nao_finito_e_erro_json() -> None:
    """CA-5: contagem divergente, dimensão incorreta, NaN/Inf ou error lançam OllamaError."""

    def handler_contagem(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2, 0.3, 0.4]]})

    client_cont = httpx.Client(
        transport=httpx.MockTransport(handler_contagem),
        base_url="http://ollama",
    )
    with pytest.raises(OllamaError, match="Quantidade de embeddings"):
        OllamaEmbedder("embeddinggemma-2", 4, client=client_cont).embed_documents(["a", "b"])

    def handler_dim(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2, 0.3]]})

    client_dim = httpx.Client(
        transport=httpx.MockTransport(handler_dim),
        base_url="http://ollama",
    )
    with pytest.raises(OllamaError, match="Dimensão de embedding"):
        OllamaEmbedder("embeddinggemma-2", 4, client=client_dim).embed_query("a")

    def handler_nan(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text='{"embeddings": [[NaN, 0.2, 0.3, 0.4]]}')

    client_nan = httpx.Client(
        transport=httpx.MockTransport(handler_nan),
        base_url="http://ollama",
    )
    with pytest.raises(OllamaError, match="não finitos"):
        OllamaEmbedder("embeddinggemma-2", 4, client=client_nan).embed_query("a")

    def handler_erro_200(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": "sem memória no runner"})

    client_erro = httpx.Client(
        transport=httpx.MockTransport(handler_erro_200),
        base_url="http://ollama",
    )
    with pytest.raises(OllamaError, match="sem memória no runner"):
        OllamaEmbedder("embeddinggemma-2", 4, client=client_erro).embed_query("a")


def test_llm_stream_tres_fragmentos_e_payload() -> None:
    """CA-6: NDJSON com três fragmentos devolve em ordem e envia think e options."""
    corpos: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        corpo = json.loads(request.content.decode("utf-8"))
        corpos.append(corpo)
        if corpo["stream"]:
            ndjson = "\n".join(
                [
                    json.dumps({"message": {"content": "Olá"}, "done": False}),
                    json.dumps({"message": {"content": ", "}, "done": False}),
                    json.dumps({"message": {"content": "mundo!"}, "done": False}),
                    json.dumps({"message": {"content": ""}, "done": True}),
                    json.dumps({"message": {"content": "ignorado"}, "done": False}),
                ]
            )
            return httpx.Response(200, text=ndjson)
        return httpx.Response(200, json={"message": {"content": "resposta completa"}, "done": True})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://ollama")
    llm = OllamaLLM("qwen3.5:4b", temperatura=0.2, max_tokens=256, janela=2048, client=client)

    partes = list(llm.gerar_stream("sistema", "usuário", think=False))
    assert partes == ["Olá", ", ", "mundo!"]
    assert corpos[0] == {
        "model": "qwen3.5:4b",
        "messages": [
            {"role": "system", "content": "sistema"},
            {"role": "user", "content": "usuário"},
        ],
        "think": False,
        "stream": True,
        "options": {"temperature": 0.2, "num_predict": 256, "num_ctx": 2048},
    }

    assert llm.gerar("sistema", "usuário", think=True) == "resposta completa"
    assert corpos[1]["think"] is True
    assert corpos[1]["stream"] is False


def test_llm_stream_erro_no_meio_apos_fragmentos() -> None:
    """CA-6: linha error no meio do NDJSON lança OllamaError após entregar fragmentos anteriores."""

    def handler(_request: httpx.Request) -> httpx.Response:
        ndjson = "\n".join(
            [
                json.dumps({"message": {"content": "parte 1"}, "done": False}),
                json.dumps({"message": {"content": " parte 2"}, "done": False}),
                json.dumps({"error": "memória insuficiente"}),
            ]
        )
        return httpx.Response(200, text=ndjson)

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://ollama")
    llm = OllamaLLM("qwen3.5:4b", client=client)

    recebidos: list[str] = []
    with pytest.raises(OllamaError, match="memória insuficiente"):
        for fragmento in llm.gerar_stream("s", "u"):
            recebidos.append(fragmento)
    assert recebidos == ["parte 1", " parte 2"]

    def handler_json_invalido(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="{json quebrado")

    client_inv = httpx.Client(
        transport=httpx.MockTransport(handler_json_invalido),
        base_url="http://ollama",
    )
    with pytest.raises(OllamaError, match="JSON inválida"):
        list(OllamaLLM("qwen3.5:4b", client=client_inv).gerar_stream("s", "u"))


def test_erros_http_e_conexao_recusada() -> None:
    """CA-7: conexão recusada vira OllamaIndisponivelError; 404 sugere ollama pull."""

    def handler_recusada(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("recusada", request=request)

    client_off = httpx.Client(
        transport=httpx.MockTransport(handler_recusada),
        base_url="http://ollama",
    )
    with pytest.raises(OllamaIndisponivelError, match="ollama serve") as erro_off:
        OllamaEmbedder("embeddinggemma-2", 4, client=client_off).embed_query("oi")
    assert "http://ollama" in str(erro_off.value)

    with pytest.raises(OllamaIndisponivelError, match="ollama serve"):
        list(OllamaLLM("qwen3.5:4b", client=client_off).gerar_stream("s", "u"))

    def handler_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timeout", request=request)

    client_timeout = httpx.Client(
        transport=httpx.MockTransport(handler_timeout),
        base_url="http://ollama",
    )
    with pytest.raises(OllamaIndisponivelError, match="ollama serve"):
        OllamaEmbedder("embeddinggemma-2", 4, client=client_timeout).embed_query("oi")

    def handler_404(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model not found"})

    client_404 = httpx.Client(
        transport=httpx.MockTransport(handler_404),
        base_url="http://ollama",
    )
    with pytest.raises(OllamaError, match="ollama pull qwen3.5:4b"):
        OllamaLLM("qwen3.5:4b", client=client_404).gerar("s", "u")
    with pytest.raises(OllamaError, match="ollama pull qwen3.5:4b"):
        list(OllamaLLM("qwen3.5:4b", client=client_404).gerar_stream("s", "u"))
    with pytest.raises(OllamaError, match="ollama pull embeddinggemma-2"):
        OllamaEmbedder("embeddinggemma-2", 4, client=client_404).embed_query("oi")

    def handler_500(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "falha interna no runner"})

    client_500 = httpx.Client(
        transport=httpx.MockTransport(handler_500),
        base_url="http://ollama",
    )
    with pytest.raises(OllamaError, match="falha interna no runner"):
        OllamaLLM("qwen3.5:4b", client=client_500).gerar("s", "u")
    with pytest.raises(OllamaError, match="falha interna no runner"):
        list(OllamaLLM("qwen3.5:4b", client=client_500).gerar_stream("s", "u"))


class _FakeRag:
    """Serviço RAG falso para testar a saída dos comandos da CLI."""

    def __init__(self) -> None:
        self.perguntas: list[str] = []
        self._fontes = [Fonte(caminho="redes/tcp.md", secao="Handshake", relevancia_score=0.9)]

    def responder(self, pergunta: str) -> Resposta:
        self.perguntas.append(pergunta)
        return Resposta(texto="Resposta direta [1].", fontes=self._fontes, confianca=0.9)

    def responder_stream(self, pergunta: str) -> RespostaStream:
        self.perguntas.append(pergunta)
        return RespostaStream(
            fontes=self._fontes,
            confianca=0.9,
            absteve=False,
            fragmentos=iter(["Resposta ", "em fluxo [1]."]),
        )


def test_cli_help_e_version() -> None:
    """CA-8: --help e --version saem com código 0."""
    runner = CliRunner()

    res_help = runner.invoke(cli.app, ["--help"])
    assert res_help.exit_code == 0
    assert "index" in res_help.output
    assert "chat" in res_help.output
    assert "ui" in res_help.output

    res_ver = runner.invoke(cli.app, ["--version"])
    assert res_ver.exit_code == 0
    assert res_ver.output.strip() == f"tulioai {version('tulioai')}"


def test_cli_chat_imprime_resposta_fontes_e_erro_sem_traceback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """CA-8: chat imprime resposta e fontes; erro do Ollama sai com 1 sem traceback."""
    runner = CliRunner()
    banco = tmp_path / "idx.db"
    banco.touch()
    monkeypatch.setenv("DB_PATH", str(banco))
    fake_rag = _FakeRag()

    @contextmanager
    def _rag_falso(_settings: Settings) -> Iterator[_FakeRag]:
        yield fake_rag

    monkeypatch.setattr(cli, "criar_rag", _rag_falso)

    res_stream = runner.invoke(cli.app, ["chat", "Como funciona TCP?"])
    assert res_stream.exit_code == 0
    assert "Resposta em fluxo [1]." in res_stream.output
    assert "[1] redes/tcp.md (Handshake)" in res_stream.output

    res_sync = runner.invoke(cli.app, ["chat", "Como funciona TCP?", "--sem-stream"])
    assert res_sync.exit_code == 0
    assert "Resposta direta [1]." in res_sync.output

    res_loop = runner.invoke(cli.app, ["chat"], input="Pergunta 1\nsair\n")
    assert res_loop.exit_code == 0
    assert fake_rag.perguntas[-1] == "Pergunta 1"

    @contextmanager
    def _rag_com_erro(_settings: Settings) -> Iterator[_FakeRag]:
        raise OllamaIndisponivelError("Servidor parado; rode ollama serve")
        yield fake_rag

    monkeypatch.setattr(cli, "criar_rag", _rag_com_erro)
    res_erro = runner.invoke(cli.app, ["chat", "Falha?"])
    assert res_erro.exit_code == 1
    assert "ollama serve" in res_erro.output
    assert "Traceback" not in res_erro.output


def test_cli_index_e_ui(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """CA-8: index exibe resumo sem falhar em nota corrompida; ui repassa comando ao Streamlit."""
    runner = CliRunner()

    @contextmanager
    def _index_falso(_settings: Settings, _reconstruir: bool) -> Iterator[tuple[object, object]]:
        yield object(), object()

    def _indexar_falso(*_args: object, **_kwargs: object) -> ResultadoIndexacao:
        return ResultadoIndexacao(
            adicionadas=2,
            atualizadas=1,
            removidas=0,
            inalteradas=3,
            falhas=(FalhaIndexacao(caminho="quebrada.md", erro="UTF-8 inválido"),),
        )

    monkeypatch.setattr(cli, "criar_indexacao", _index_falso)
    monkeypatch.setattr(cli, "indexar_base", _indexar_falso)

    res_index = runner.invoke(cli.app, ["index", "--base", str(tmp_path)])
    assert res_index.exit_code == 0
    assert "Adicionadas: 2 | Atualizadas: 1 | Removidas: 0 | Inalteradas: 3" in res_index.output
    assert "quebrada.md" in res_index.output

    chamados: list[list[str]] = []

    def _run_falso(comando: list[str], *, check: bool = False) -> subprocess.CompletedProcess[str]:
        chamados.append(comando)
        return subprocess.CompletedProcess(comando, 0)

    monkeypatch.setattr(cli.subprocess, "run", _run_falso)
    res_ui = runner.invoke(cli.app, ["ui", "--porta", "9000"])
    assert res_ui.exit_code == 0
    assert chamados[0][:4] == [sys.executable, "-m", "streamlit", "run"]
    assert chamados[0][4].endswith("_streamlit_app.py")
    assert chamados[0][5:] == [
        "--server.port",
        "9000",
        "--server.address",
        "127.0.0.1",
        "--browser.gatherUsageStats",
        "false",
    ]


def test_cli_chat_sem_indice_e_index_sem_base(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Chat sem banco e index com pasta inexistente saem com 1 e mensagem curta."""
    runner = CliRunner()
    monkeypatch.setenv("DB_PATH", str(tmp_path / "nao_existe.db"))

    res_chat = runner.invoke(cli.app, ["chat", "Como funciona TCP?"])
    assert res_chat.exit_code == 1
    assert "tulioai index" in res_chat.output
    assert not (tmp_path / "nao_existe.db").exists()

    @contextmanager
    def _index_falso(_settings: Settings, _reconstruir: bool) -> Iterator[tuple[object, object]]:
        yield object(), object()

    monkeypatch.setattr(cli, "criar_indexacao", _index_falso)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "models_nao_criado" / "idx.db"))
    monkeypatch.setenv("ATLAS_OUTPUT_PATH", str(tmp_path / "atlas_nao_criado"))
    res_index = runner.invoke(cli.app, ["index", "--base", str(tmp_path / "sem_pasta")])
    assert res_index.exit_code == 1
    assert "Diretório base inexistente" in res_index.output
    assert "Traceback" not in res_index.output
    assert not (tmp_path / "models_nao_criado").exists()
    assert not (tmp_path / "atlas_nao_criado").exists()

    monkeypatch.setenv("EMBEDDING_DIM", "999")
    res_cfg = runner.invoke(cli.app, ["chat", "Oi?"])
    assert res_cfg.exit_code == 1
    assert "embedding_dim" in res_cfg.output
    assert "Traceback" not in res_cfg.output
