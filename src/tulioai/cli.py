"""Interface de linha de comando unificada do TulioAI."""

import json
import subprocess
import sys
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, NoReturn

import structlog
import typer
from rich.console import Console
from rich.table import Table

from tulioai.adapters.ollama import OllamaEmbedder, OllamaError, OllamaLLM
from tulioai.adapters.reranker import FastEmbedReranker
from tulioai.bootstrap import criar_contexto
from tulioai.cli_juiz import registrar_comandos_juiz
from tulioai.config import Settings
from tulioai.core.entities import Fonte, Mensagem
from tulioai.hardware import detectar_hardware, selecionar_perfil
from tulioai.ingestion import listar_notas
from tulioai.services.citacoes import validar_citacoes
from tulioai.services.eval_comparacao import comparar_rodadas
from tulioai.services.eval_relatorio import formatar_comparacao, gravar_relatorio
from tulioai.services.eval_rodada import (
    RodadaParcial,
    carregar_rodada,
    criar_rodada,
    montar_manifesto,
    serializar_rodada,
)
from tulioai.services.eval_service import (
    avaliar_conjunto,
    carregar_golden,
    formatar_acertos_sem_notas,
    formatar_relatorio_eval,
)
from tulioai.services.index_service import conferir_base, indexar_base, montar_assinatura
from tulioai.services.rag_service import RagService
from tulioai.storage.sqlite_store import IndiceIncompativelError, SqliteStore, ler_base_indexada

app = typer.Typer(no_args_is_help=True, add_completion=False)
_DATASET_PADRAO = Path("tests/eval/golden_public.jsonl")


def _sair_com_erro(exc: Exception) -> NoReturn:
    """Imprime mensagem curta de erro em vermelho na saída de erro e encerra com 1."""
    typer.echo(typer.style(str(exc), fg=typer.colors.RED), err=True)
    raise typer.Exit(1)


def _mostrar_versao(valor: bool) -> None:
    """Exibe a versão instalada do pacote e encerra quando ``--version`` é usado."""
    if valor:
        typer.echo(f"tulioai {version('tulioai')}")
        raise typer.Exit(0)


def _criar_reranker(settings: Settings) -> FastEmbedReranker | None:
    """Cria o reranker ONNX respeitando ``settings.hardware_profile``."""
    if not settings.reranker_enabled:
        return None
    info = detectar_hardware(
        ollama_base_url=settings.ollama_base_url,
        consultar_ollama=False,
    )
    perfil = selecionar_perfil(info, settings.hardware_profile)
    if not perfil.usar_reranker:
        return None
    return FastEmbedReranker(
        settings.reranker_model,
        threads=perfil.threads_onnx,
        providers=perfil.providers_onnx,
        cuda=perfil.usar_cuda,
    )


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
        yield RagService(store, embedder, llm, settings, reranker=_criar_reranker(settings))


@contextmanager
def criar_store_historico(settings: Settings) -> Iterator[SqliteStore]:
    """Abre o banco SQLite para leitura ou gravação do histórico de sessões."""
    with SqliteStore(settings.db_path, settings.embedding_model, settings.embedding_dim) as store:
        yield store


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


def _executar_pergunta(
    rag: RagService,
    pergunta: str,
    *,
    sem_stream: bool,
    historico: list[Mensagem] | None = None,
) -> tuple[str, list[Fonte]]:
    """Consulta o ``RagService``, exibe a resposta e devolve texto validado e fontes."""
    if sem_stream:
        resposta = (
            rag.responder(pergunta, historico=historico) if historico else rag.responder(pergunta)
        )
        typer.echo(resposta.texto)
        _imprimir_fontes(resposta.fontes)
        return resposta.texto, resposta.fontes

    stream = (
        rag.responder_stream(pergunta, historico=historico)
        if historico
        else rag.responder_stream(pergunta)
    )
    partes: list[str] = []
    for fragmento in stream.fragmentos:
        partes.append(fragmento)
        typer.echo(fragmento, nl=False)
    typer.echo("")
    texto_bruto = "".join(partes)
    validacao = validar_citacoes(texto_bruto, stream.fontes)
    if validacao.citacoes_invalidas:
        lista = ", ".join(validacao.citacoes_invalidas)
        typer.echo(
            typer.style(f"Citações não verificadas: {lista}", fg=typer.colors.YELLOW),
            err=True,
        )
    _imprimir_fontes(stream.fontes)
    return validacao.texto_validado, stream.fontes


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
    # O padrão do structlog é stdout, que aqui pertence ao resultado (inclusive ao --json).
    # A função resolve sys.stderr a cada uso, porque ele pode ser redirecionado depois.
    structlog.configure(logger_factory=lambda *_: structlog.PrintLogger(sys.stderr))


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
    trocar_base: Annotated[
        bool,
        typer.Option(
            "--trocar-base",
            help="Autoriza remover do índice as notas da pasta indexada antes.",
        ),
    ] = False,
) -> None:
    """Indexa as notas Markdown no banco SQLite local.

    Args:
        reconstruir: Se verdadeiro, recria as tabelas do índice.
        base: Caminho alternativo da base de notas.
        trocar_base: Se verdadeiro, permite substituir as notas de outra pasta.
    """
    try:
        settings = criar_contexto().settings
        raiz = base if base is not None else settings.knowledge_base_path
        if not raiz.is_dir():
            raise FileNotFoundError(f"Diretório base inexistente: {raiz}")
        criar_contexto(criar_diretorios=True)
        if reconstruir and not trocar_base:
            # Reconstruir apaga as tabelas ao abrir o banco: a conferência vem antes.
            raiz_anterior, indexadas = ler_base_indexada(settings.db_path)
            atuais = {rel.as_posix() for rel in listar_notas(raiz)}
            conferir_base(raiz, raiz_anterior, indexadas, atuais)
        with criar_indexacao(settings, reconstruir) as (store, embedder):
            resultado = indexar_base(
                raiz,
                store,
                embedder,
                chunk_size=settings.chunk_size,
                chunk_overlap=settings.chunk_overlap,
                permitir_troca=trocar_base,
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
    sessao: Annotated[
        str | None,
        typer.Option("--sessao", help="Identificador da sessão persistida no SQLite."),
    ] = None,
    listar_sessoes: Annotated[
        bool,
        typer.Option("--listar-sessoes", help="Lista as sessões salvas e encerra."),
    ] = False,
) -> None:
    """Consulta as notas em modo pergunta única ou laço interativo.

    Args:
        pergunta: Texto da pergunta única, ou ``None`` para leitura contínua.
        sem_stream: Desativa exibição incremental quando verdadeiro.
        sessao: Identificador opcional para continuar ou criar sessão persistida.
        listar_sessoes: Quando verdadeiro, lista as sessões no banco e sai.
    """
    try:
        settings = criar_contexto().settings
        if not settings.db_path.exists():
            raise FileNotFoundError(
                f"Índice não encontrado em {settings.db_path}. Rode: tulioai index"
            )
        if listar_sessoes:
            with criar_store_historico(settings) as store:
                sessoes = store.listar_sessoes()
            if not sessoes:
                typer.echo("Nenhuma sessão salva.")
                return
            for item in sessoes:
                typer.echo(f"{item.id} | {item.modo} | {item.titulo}")
            return

        with ExitStack() as stack:
            store_hist: SqliteStore | None = None
            sessao_limpa: str | None = None
            historico: list[Mensagem] = []
            if sessao is not None:
                sessao_limpa = sessao.strip()
                if not sessao_limpa:
                    raise ValueError("sessao_id não pode ser vazio.")
                store_hist = stack.enter_context(criar_store_historico(settings))
                if store_hist.obter_sessao(sessao_limpa) is not None:
                    historico = store_hist.listar_mensagens(sessao_limpa)

            rag = stack.enter_context(criar_rag(settings))

            def _responder_e_salvar(texto_pergunta: str) -> None:
                texto_resp, fontes_resp = _executar_pergunta(
                    rag,
                    texto_pergunta,
                    sem_stream=sem_stream,
                    historico=historico,
                )
                if store_hist is not None and sessao_limpa is not None:
                    # Cria a sessão apenas após o primeiro turno concluir com sucesso.
                    titulo_inicial = texto_pergunta.strip()[:60] or f"Sessão {sessao_limpa}"
                    sessao_obj = store_hist.obter_ou_criar_sessao(sessao_limpa, titulo_inicial)
                    msg_u = store_hist.adicionar_mensagem(sessao_obj.id, "user", texto_pergunta)
                    msg_a = store_hist.adicionar_mensagem(
                        sessao_obj.id, "assistant", texto_resp, fontes_resp
                    )
                    historico.extend([msg_u, msg_a])

            if pergunta is not None:
                _responder_e_salvar(pergunta)
                return

            while True:
                typer.echo("Pergunta> ", nl=False)
                linha = sys.stdin.readline()
                if not linha:
                    break
                texto = linha.strip()
                if not texto or texto.lower() == "sair":
                    break
                _responder_e_salvar(texto)
    except (OllamaError, IndiceIncompativelError, ValueError, FileNotFoundError, KeyError) as exc:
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
        "--server.address",
        "127.0.0.1",
        "--browser.gatherUsageStats",
        "false",
    ]
    # Argumentos fixos: sys.executable, caminho interno, porta inteira e loopback.
    resultado = subprocess.run(comando, check=False)  # noqa: S603
    raise typer.Exit(resultado.returncode)


@app.command()
def doctor(
    como_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o diagnóstico completo em JSON."),
    ] = False,
) -> None:
    """Diagnostica hardware, perfil ONNX, índice local e modelos no Ollama.

    Args:
        como_json: Quando verdadeiro, imprime o resultado estruturado em JSON.
    """
    try:
        settings = criar_contexto().settings
    except ValueError as exc:
        _sair_com_erro(exc)

    info = detectar_hardware(ollama_base_url=settings.ollama_base_url)
    perfil = selecionar_perfil(info, settings.hardware_profile)
    payload = {
        "hardware": asdict(info),
        "perfil": asdict(perfil),
        "indice_existe": settings.db_path.exists(),
        "db_path": str(settings.db_path),
        "embedding_model": settings.embedding_model,
        "llm_model": settings.llm_model,
        "reranker_model": settings.reranker_model,
        "reranker_enabled": settings.reranker_enabled,
    }
    if como_json:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    console = Console()
    tabela = Table(title="Diagnóstico TulioAI")
    tabela.add_column("Item", style="cyan")
    tabela.add_column("Valor")
    tabela.add_row("Sistema", f"{info.so} ({info.arquitetura})")
    tabela.add_row("CPU", f"{info.cpu_threads} threads | SIMD: {', '.join(info.flags_simd) or '-'}")
    tabela.add_row("RAM", f"{info.ram_disponivel_mib} / {info.ram_total_mib} MiB disponíveis")
    if info.gpus:
        for gpu in info.gpus:
            status = f"ignorada ({gpu.motivo_exclusao})" if gpu.ignorada else "elegível"
            tabela.add_row(
                "GPU", f"{gpu.nome} ({gpu.vram_mib} MiB, CC {gpu.compute_cap}): {status}"
            )
    else:
        tabela.add_row("GPU", "nenhuma GPU NVIDIA detectada")
    tabela.add_row("Perfil", f"{perfil.nome} | ONNX: {', '.join(perfil.providers_onnx)}")
    tabela.add_row(
        "Índice SQLite", f"{settings.db_path} ({'ok' if settings.db_path.exists() else 'ausente'})"
    )
    if info.ollama_ativo:
        modelos_txt = ", ".join(info.modelos_ollama) or "nenhum modelo baixado"
        tabela.add_row("Ollama", f"ativo ({modelos_txt})")
    else:
        tabela.add_row("Ollama", f"inacessível em {settings.ollama_base_url}")
    console.print(tabela)
    for nota in perfil.notas:
        typer.echo(f"Nota: {nota}")


eval_app = typer.Typer(help="Mede a qualidade do sistema e compara rodadas.")
app.add_typer(eval_app, name="eval")
registrar_comandos_juiz(eval_app)


@eval_app.callback(invoke_without_command=True)
def eval_cmd(
    ctx: typer.Context,
    dataset: Annotated[
        Path,
        typer.Option("--dataset", help="Caminho para o arquivo JSONL de avaliação."),
    ] = _DATASET_PADRAO,
    sem_reranker: Annotated[
        bool,
        typer.Option("--sem-reranker", help="Avalia apenas RRF sem aplicar o reranker ONNX."),
    ] = False,
    com_llm: Annotated[
        bool,
        typer.Option("--com-llm", help="Gera respostas no Ollama e mede cobertura factual."),
    ] = False,
    parte: Annotated[
        str | None,
        typer.Option("--parte", help="Avalia só 'desenvolvimento' ou 'teste'."),
    ] = None,
    pergunta_autonoma: Annotated[
        bool,
        typer.Option(
            "--pergunta-autonoma",
            help="Usa a versão reescrita das perguntas de seguimento.",
        ),
    ] = False,
    repeticoes: Annotated[
        int,
        typer.Option("--repeticoes", min=1, help="Gerações por pergunta, com --com-llm."),
    ] = 1,
    sem_notas: Annotated[
        bool,
        typer.Option(
            "--sem-notas",
            help="Gera respostas sem enviar notas, para saber o que o modelo acerta de memória.",
        ),
    ] = False,
    saida: Annotated[
        Path | None,
        typer.Option("--saida", help="Grava a rodada em JSON para comparar depois."),
    ] = None,
    como_json: Annotated[
        bool,
        typer.Option("--json", help="Emite a rodada completa em JSON."),
    ] = False,
) -> None:
    """Mede a busca, a abstenção e as respostas sobre um conjunto de perguntas.

    Args:
        ctx: Contexto do Typer, que informa se um subcomando foi chamado.
        dataset: Arquivo JSONL com as perguntas de referência.
        sem_reranker: Desativa o reranker durante a medição.
        com_llm: Habilita geração de respostas para calcular cobertura factual.
        parte: Divisão do conjunto a avaliar; sem ela, avalia tudo.
        pergunta_autonoma: Troca as perguntas de seguimento pela versão reescrita.
        repeticoes: Quantas vezes gerar cada resposta; as métricas viram a média.
        sem_notas: Gera respostas sem buscar nem enviar trechos, só nas perguntas respondíveis.
        saida: Arquivo em que a rodada é gravada; se a medição cair, o mesmo comando continua.
        como_json: Imprime a rodada em JSON no lugar do resumo.
    """
    if ctx.invoked_subcommand is not None:
        return
    com_llm = com_llm or sem_notas

    def _progresso(feitas: int, total: int) -> None:
        if sys.stderr.isatty():
            typer.echo(f"\r{feitas}/{total} perguntas", nl=feitas == total, err=True)

    try:
        settings = criar_contexto().settings
        if sem_reranker:
            settings = settings.model_copy(update={"reranker_enabled": False})
        if not settings.db_path.exists():
            raise FileNotFoundError(
                f"Índice não encontrado em {settings.db_path}. Rode: tulioai index"
            )
        itens = carregar_golden(dataset)
        if parte is not None:
            itens = [item for item in itens if item.parte == parte]
        if not itens:
            raise ValueError("Nenhuma pergunta para avaliar com esse conjunto e essa parte.")
        with criar_store_historico(settings) as store:
            indexadas = store.listar_indexadas()
        assinatura = montar_assinatura(settings.chunk_size, settings.chunk_overlap)
        if any(n.assinatura != assinatura for n in indexadas.values()):
            raise ValueError(
                "O índice foi criado com outro tamanho de chunk ou outra versão. "
                "Rode: tulioai index"
            )
        notas = {caminho: n.sha256 for caminho, n in indexadas.items()}
        with criar_rag(settings) as rag:
            manifesto = montar_manifesto(
                settings,
                dataset,
                notas,
                detectar_hardware(consultar_ollama=False),
                usa_reranker=rag.usa_reranker,
                com_llm=com_llm,
                pergunta_autonoma=pergunta_autonoma,
                parte=parte,
                repeticoes=repeticoes,
                sem_notas=sem_notas,
            )
            parcial = RodadaParcial(saida, manifesto) if saida is not None else None
            prontos = parcial.carregar() if parcial is not None else {}
            if parcial is not None:
                parcial.iniciar(prontos)
            if prontos:
                typer.echo(f"Continuando: {len(prontos)} perguntas já medidas.", err=True)
            resumo = avaliar_conjunto(
                itens,
                rag,
                com_llm=com_llm,
                pergunta_autonoma=pergunta_autonoma,
                repeticoes=repeticoes,
                sem_notas=sem_notas,
                prontos=prontos,
                ao_avaliar=parcial.gravar if parcial is not None else None,
                ao_concluir=_progresso,
            )
        rodada = serializar_rodada(criar_rodada(manifesto, resumo))
        if saida is not None and parcial is not None:
            saida.write_text(rodada, encoding="utf-8")
            parcial.concluir()
    except (
        OllamaError,
        IndiceIncompativelError,
        ValueError,
        OSError,
        RuntimeError,
    ) as exc:
        _sair_com_erro(exc)

    typer.echo(rodada if como_json else formatar_relatorio_eval(resumo))
    if sem_notas and not como_json:
        typer.echo(formatar_acertos_sem_notas(resumo))


@eval_app.command()
def comparar(
    rodada_a: Annotated[Path, typer.Argument(help="Rodada de referência (A), em JSON.")],
    rodada_b: Annotated[Path, typer.Argument(help="Rodada candidata (B), em JSON.")],
    relatorio: Annotated[
        Path | None,
        typer.Option("--relatorio", help="Grava o relatório Markdown e os gráficos SVG."),
    ] = None,
) -> None:
    """Diz se B melhorou, piorou ou equivale a A, com a incerteza da medição.

    Args:
        rodada_a: Arquivo gravado por ``tulioai eval --saida``.
        rodada_b: Arquivo da rodada a comparar com a primeira.
        relatorio: Caminho do Markdown; os gráficos ficam na mesma pasta.
    """
    try:
        comparacao = comparar_rodadas(carregar_rodada(rodada_a), carregar_rodada(rodada_b))
        gravados = gravar_relatorio(comparacao, relatorio) if relatorio is not None else []
    except (ValueError, OSError) as exc:
        _sair_com_erro(exc)

    typer.echo(formatar_comparacao(comparacao))
    if gravados:
        typer.echo(f"Relatório gravado em {gravados[0]} ({len(gravados) - 1} gráficos).")
