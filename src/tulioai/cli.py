"""Interface de linha de comando unificada do TulioAI."""

import subprocess
import sys
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from tulioai.adapters.ollama import OllamaEmbedder, OllamaError, OllamaLLM
from tulioai.bootstrap import criar_contexto
from tulioai.config import Settings
from tulioai.core.entities import Fonte
from tulioai.services.index_service import indexar_base
from tulioai.services.rag_service import RagService
from tulioai.storage.sqlite_store import IndiceIncompativelError, SqliteStore

app = typer.Typer(no_args_is_help=True, add_completion=False)


def _sair_com_erro(exc: Exception) -> NoReturn:
    """Imprime mensagem curta de erro em vermelho na saída de erro e encerra com 1."""
    typer.echo(typer.style(str(exc), fg=typer.colors.RED), err=True)
    raise typer.Exit(1)


def _mostrar_versao(valor: bool) -> None:
    """Exibe a versão instalada do pacote e encerra quando ``--version`` é usado."""
    if valor:
        typer.echo(f"tulioai {version('tulioai')}")
        raise typer.Exit(0)


@contextmanager
def criar_rag(settings: Settings) -> Iterator[RagService]:
    """Abre banco e adaptadores do Ollama e entrega um ``RagService`` pronto.

    Args:
        settings: Configurações validadas da aplicação.

    Yields:
        Instância de ``RagService`` com recursos abertos até o fim do contexto.
    """
    with ExitStack() as stack:
        store = stack.enter_context(
            SqliteStore(settings.db_path, settings.embedding_model, settings.embedding_dim)
        )
        embedder = stack.enter_context(
            OllamaEmbedder(
                settings.embedding_model,
                settings.embedding_dim,
                base_url=settings.ollama_base_url,
            )
        )
        llm = stack.enter_context(
            OllamaLLM(
                settings.llm_model,
                temperatura=settings.temperature,
                max_tokens=settings.max_new_tokens,
                janela=settings.context_window,
                base_url=settings.ollama_base_url,
            )
        )
        yield RagService(store, embedder, llm, settings)


@contextmanager
def criar_indexacao(
    settings: Settings,
    reconstruir: bool,
) -> Iterator[tuple[SqliteStore, OllamaEmbedder]]:
    """Abre o banco SQLite e o embedder para indexação da base de notas.

    Args:
        settings: Configurações validadas da aplicação.
        reconstruir: Quando ``True``, recria as tabelas do índice.

    Yields:
        Tupla ``(store, embedder)`` gerenciada até o encerramento do contexto.
    """
    with ExitStack() as stack:
        store = stack.enter_context(
            SqliteStore(
                settings.db_path,
                settings.embedding_model,
                settings.embedding_dim,
                reconstruir=reconstruir,
            )
        )
        embedder = stack.enter_context(
            OllamaEmbedder(
                settings.embedding_model,
                settings.embedding_dim,
                base_url=settings.ollama_base_url,
            )
        )
        yield store, embedder


def _imprimir_fontes(fontes: list[Fonte]) -> None:
    """Imprime a lista numerada de fontes com caminho e seção."""
    if not fontes:
        return
    typer.echo("\nFontes:")
    for indice, fonte in enumerate(fontes, start=1):
        secao = f" ({fonte.secao})" if fonte.secao else ""
        typer.echo(f"[{indice}] {fonte.caminho}{secao}")


def _executar_pergunta(rag: RagService, pergunta: str, *, sem_stream: bool) -> None:
    """Consulta o ``RagService`` e exibe a resposta e as fontes."""
    if sem_stream:
        resposta = rag.responder(pergunta)
        typer.echo(resposta.texto)
        _imprimir_fontes(resposta.fontes)
        return

    stream = rag.responder_stream(pergunta)
    for fragmento in stream.fragmentos:
        typer.echo(fragmento, nl=False)
    typer.echo("")
    _imprimir_fontes(stream.fontes)


@app.callback()
def main(
    versao: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_mostrar_versao,
            is_eager=True,
            help="Exibe a versão instalada do TulioAI e encerra.",
        ),
    ] = False,
) -> None:
    """CLI do TulioAI para indexar e consultar notas locais."""


@app.command()
def index(
    reconstruir: Annotated[
        bool,
        typer.Option("--reconstruir", help="Recria o índice do zero antes de indexar."),
    ] = False,
    base: Annotated[
        Path | None,
        typer.Option("--base", help="Diretório alternativo das notas Markdown."),
    ] = None,
) -> None:
    """Indexa as notas Markdown no banco SQLite local.

    Args:
        reconstruir: Se verdadeiro, recria as tabelas do índice.
        base: Caminho alternativo da base de notas.
    """
    try:
        settings = criar_contexto().settings
        raiz = base if base is not None else settings.knowledge_base_path
        if not raiz.is_dir():
            raise FileNotFoundError(f"Diretório base inexistente: {raiz}")
        criar_contexto(criar_diretorios=True)
        with criar_indexacao(settings, reconstruir) as (store, embedder):
            resultado = indexar_base(
                raiz,
                store,
                embedder,
                chunk_size=settings.chunk_size,
                chunk_overlap=settings.chunk_overlap,
            )
    except (OllamaError, IndiceIncompativelError, ValueError, FileNotFoundError) as exc:
        _sair_com_erro(exc)

    typer.echo(
        f"Adicionadas: {resultado.adicionadas} | Atualizadas: {resultado.atualizadas} | "
        f"Removidas: {resultado.removidas} | Inalteradas: {resultado.inalteradas}"
    )
    for falha in resultado.falhas:
        typer.echo(f"Falha em {falha.caminho}: {falha.erro}", err=True)


@app.command()
def chat(
    pergunta: Annotated[
        str | None,
        typer.Argument(help="Pergunta única; omita para entrar em modo interativo."),
    ] = None,
    sem_stream: Annotated[
        bool,
        typer.Option("--sem-stream", help="Aguarda a resposta completa antes de exibir."),
    ] = False,
) -> None:
    """Consulta as notas em modo pergunta única ou laço interativo.

    Args:
        pergunta: Texto da pergunta única, ou ``None`` para leitura contínua.
        sem_stream: Desativa exibição incremental quando verdadeiro.
    """
    try:
        settings = criar_contexto().settings
        if not settings.db_path.exists():
            raise FileNotFoundError(
                f"Índice não encontrado em {settings.db_path}. Rode: tulioai index"
            )
        with criar_rag(settings) as rag:
            if pergunta is not None:
                _executar_pergunta(rag, pergunta, sem_stream=sem_stream)
                return

            while True:
                typer.echo("Pergunta> ", nl=False)
                linha = sys.stdin.readline()
                if not linha:
                    break
                texto = linha.strip()
                if not texto or texto.lower() == "sair":
                    break
                _executar_pergunta(rag, texto, sem_stream=sem_stream)
    except (OllamaError, IndiceIncompativelError, ValueError, FileNotFoundError) as exc:
        _sair_com_erro(exc)


@app.command()
def ui(
    porta: Annotated[
        int,
        typer.Option("--porta", min=1, max=65535, help="Porta do servidor Streamlit."),
    ] = 8501,
) -> None:
    """Inicia a interface web mínima do TulioAI no Streamlit.

    Args:
        porta: Número da porta HTTP usada pelo Streamlit.
    """
    caminho_app = Path(__file__).with_name("_streamlit_app.py")
    comando = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(caminho_app),
        "--server.port",
        str(porta),
    ]
    resultado = subprocess.run(comando, check=False)
    raise typer.Exit(resultado.returncode)
