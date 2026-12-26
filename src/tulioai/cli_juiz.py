"""Comandos de ``tulioai eval`` que medem e calibram a sustentação das respostas."""

import hashlib
import json
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from rich.console import Console
from rich.markup import escape
from rich.text import Text

from tulioai.adapters.ollama import OllamaJuiz
from tulioai.config import Settings
from tulioai.services.eval_calibracao import (
    Amostra,
    Calibracao,
    ItemAmostra,
    RegistroRotulo,
    Rotulo,
    calibrar,
    caminho_rotulos,
    carregar_amostra,
    carregar_calibracao,
    carregar_rotulos,
    corrigir_taxa,
    gravar_amostra,
    gravar_rotulo,
    listar_pendentes,
    ordenar_por_semelhanca,
    palavras_relevantes,
    sortear_amostra,
)
from tulioai.services.eval_juiz import julgar_rodada
from tulioai.services.eval_rodada import (
    Rodada,
    carregar_rodada,
    remedir_rodada,
    serializar_rodada,
)
from tulioai.services.eval_service import ROTULO_SUSTENTADA, ROTULOS, carregar_golden

_TECLAS: dict[str, Rotulo] = {"s": "sustentada", "n": "nao_sustentada", "x": "nao_se_aplica"}
_AJUDA_ROTULOS = """[bold]Os trechos sustentam a afirmação?[/bold]
  s  sim: tudo o que ela diz está nos trechos, mesmo com outras palavras
  n  não: alguma parte falta nos trechos ou os contradiz, ainda que seja verdade
  x  não se aplica: não afirma nada sobre o assunto (saudação, aviso, frase cortada)
  v  volta à anterior    q  salva e sai"""


def _sair_com_erro(exc: Exception) -> NoReturn:
    typer.echo(typer.style(str(exc), fg=typer.colors.RED), err=True)
    raise typer.Exit(1)


def _gravar_rodada(rodada: Rodada, destino: Path) -> None:
    """Troca o arquivo de uma vez, para uma queda não deixar JSON pela metade."""
    temporario = destino.with_name(destino.name + ".tmp")
    temporario.write_text(serializar_rodada(rodada), encoding="utf-8")
    temporario.replace(destino)


def julgar(
    rodada: Annotated[Path, typer.Argument(help="Rodada gravada com --com-llm --saida.")],
    calibracao: Annotated[
        Path | None,
        typer.Option("--calibracao", help="Calibração aprovada, para a sustentação valer."),
    ] = None,
) -> None:
    """Confere se os trechos enviados sustentam cada afirmação das respostas.

    As notas são gravadas na própria rodada. Se parar no meio, rode de novo: ele continua.

    Args:
        rodada: Arquivo da rodada, atualizado no lugar.
        calibracao: Arquivo de ``eval calibrar``; sem ele, a sustentação é só diagnóstico.
    """

    def _salvar(parcial: Rodada, feitas: int, total: int) -> None:
        _gravar_rodada(parcial, rodada)
        if sys.stderr.isatty():
            typer.echo(f"\r{feitas}/{total} perguntas", nl=False, err=True)

    try:
        aprovacao = carregar_calibracao(calibracao) if calibracao is not None else None
        juiz = OllamaJuiz(base_url=Settings().ollama_base_url)
        julgada = julgar_rodada(
            carregar_rodada(rodada), juiz, calibracao=aprovacao, ao_julgar=_salvar
        )
        _gravar_rodada(julgada, rodada)
    except (ValueError, OSError, RuntimeError) as exc:
        _sair_com_erro(exc)

    metricas = julgada.resumo["metricas"]
    registro = julgada.manifesto["juiz"]
    aprovado = registro["aprovado"]
    for nome, rotulo in (
        ("afirmacoes_sustentadas", "Afirmações sustentadas (nota do juiz, sem correção)"),
        ("precisao_citacao", "Citações que sustentam a afirmação"),
        ("resposta_correta", ROTULO_SUSTENTADA if aprovado else ROTULOS["resposta_correta"]),
    ):
        if (valor := metricas.get(nome)) is not None:
            typer.echo(f"{rotulo}: {valor:.3f}")
    if aprovado:
        taxa = corrigir_taxa(julgada.resumo["itens"], registro["corte"], registro["calibracao"])
        if taxa is not None:
            valor, inferior, superior = taxa
            typer.echo(
                f"Afirmações sustentadas, corrigidas pelos erros do juiz: {valor:.3f} "
                f"(de {inferior:.3f} a {superior:.3f})"
            )
    else:
        typer.echo(
            "Sem calibração aprovada, isto é só indício e não muda a resposta correta. "
            "Próximo passo: tulioai eval amostrar."
        )


def remedir(
    rodada: Annotated[Path, typer.Argument(help="Rodada gravada com --saida.")],
    saida: Annotated[Path, typer.Option("--saida", help="Arquivo novo, que não pode existir.")],
    dataset: Annotated[
        Path, typer.Option("--dataset", help="Conjunto de perguntas usado na rodada.")
    ] = Path("tests/eval/golden_corpus.jsonl"),
) -> None:
    """Refaz a medição de uma rodada gravada com o avaliador atual, sem gerar respostas.

    Args:
        rodada: Rodada antiga, que não é alterada.
        saida: Onde gravar a rodada remedida.
        dataset: Arquivo de perguntas; o gabarito pode ter mudado, as perguntas não.
    """
    try:
        if saida.exists():
            raise ValueError(f"{saida} já existe. Escolha outro arquivo.")
        remedida = remedir_rodada(carregar_rodada(rodada), carregar_golden(dataset), dataset)
        _gravar_rodada(remedida, saida)
    except (KeyError, ValueError, OSError) as exc:
        _sair_com_erro(exc)
    typer.echo(f"Rodada remedida em {saida}.")
    if juiz := remedida.manifesto.get("juiz"):
        # Sem a calibração, a rodada deixaria de exigir sustentação e viraria outra régua.
        opcao = " --calibracao <arquivo>" if juiz.get("calibracao") else ""
        typer.echo(f"Para refazer a sustentação: tulioai eval julgar {saida}{opcao}")


def amostrar(
    rodada: Annotated[Path, typer.Argument(help="Rodada já julgada.")],
    saida: Annotated[Path, typer.Option("--saida", help="Arquivo JSONL da amostra.")],
    dataset: Annotated[
        Path, typer.Option("--dataset", help="Conjunto de perguntas usado na rodada.")
    ] = Path("tests/eval/golden_corpus.jsonl"),
    total: Annotated[int, typer.Option("--total", min=1, help="Afirmações a sortear.")] = 120,
) -> None:
    """Sorteia afirmações para rotular e calibrar o juiz.

    Args:
        rodada: Rodada já pontuada por ``eval julgar``.
        saida: Onde gravar; um arquivo existente nunca é sobrescrito.
        dataset: Arquivo de perguntas, para mostrar cada uma a quem rotula.
        total: Quantas afirmações sortear.
    """
    try:
        origem = carregar_rodada(rodada)
        if (
            hashlib.sha256(dataset.read_bytes()).hexdigest()
            != origem.manifesto["dataset"]["sha256"]
        ):
            raise ValueError(f"A rodada não foi feita com {dataset}. Informe o certo em --dataset.")
        perguntas = {item.id: item.question for item in carregar_golden(dataset)}
        amostra = sortear_amostra(origem, perguntas, total)
        gravar_amostra(amostra, saida)
    except FileExistsError:
        _sair_com_erro(ValueError(f"{saida} já existe e pode ter rótulos. Use outro nome."))
    except (KeyError, ValueError, OSError) as exc:
        _sair_com_erro(exc)
    typer.echo(f"{len(amostra.itens)} afirmações em {saida}.")
    typer.echo(f"Próximo passo: tulioai eval rotular {saida}")


def _destacar(texto: str, palavras: set[str]) -> Text:
    """Realça as palavras em comum com a afirmação, para achar o ponto mais rápido."""
    destacado = Text()
    for i, linha in enumerate(texto.split("\n")):
        if i:
            destacado.append("\n")
        for j, palavra in enumerate(linha.split(" ")):
            if j:
                destacado.append(" ")
            comum = palavras & palavras_relevantes(palavra)
            destacado.append(palavra, style="bold cyan" if comum else "")
    return destacado


def _mostrar(console: Console, item: ItemAmostra, posicao: str) -> None:
    palavras = palavras_relevantes(item.afirmacao)
    console.rule(posicao)
    for trecho in reversed(ordenar_por_semelhanca(item)):
        # O mais parecido fica por último, perto da afirmação e da tecla.
        console.print(f"[dim]{escape(str(trecho['fonte']))} > {escape(str(trecho['secao']))}[/dim]")
        console.print(_destacar(trecho["conteudo"], palavras))
        console.print()
    console.print(Text(f"Pergunta: {item.pergunta}", style="dim"))
    console.print(Text(f"Afirmação: {item.afirmacao}", style="bold yellow"))


def rotular(
    amostra: Annotated[Path, typer.Argument(help="Amostra gravada por eval amostrar.")],
    repetir: Annotated[
        bool, typer.Option("--repetir", help="Rotula 20 de novo, em outro dia.")
    ] = False,
) -> None:
    """Mostra uma afirmação por vez e grava se os trechos a sustentam.

    Cada resposta é salva na hora: dá para sair e continuar depois.

    Args:
        amostra: Arquivo da amostra; os rótulos ficam ao lado dela.
        repetir: Refaz 20 rótulos dados em outro dia, para medir a sua consistência.
    """
    console = Console()
    destino = caminho_rotulos(amostra)
    try:
        dados = carregar_amostra(amostra)
        rotulos = carregar_rotulos(destino)
    except (ValueError, OSError) as exc:
        _sair_com_erro(exc)
    hoje = date.today()
    pendentes = listar_pendentes(dados, rotulos, repetir=repetir, hoje=hoje)
    if not pendentes:
        if repetir and sum(r.repeticao for r in rotulos) == 0:
            typer.echo("Nada para repetir hoje: a repetição usa rótulos dados em outro dia.")
        else:
            typer.echo(f"Tudo rotulado. Próximo passo: tulioai eval calibrar {amostra}")
        return

    console.print(_AJUDA_ROTULOS)
    i = 0
    while i < len(pendentes):
        _mostrar(console, pendentes[i], f"{i + 1} de {len(pendentes)}")
        tecla = typer.prompt("s/n/x/v/q", prompt_suffix=": ").strip().lower()
        if tecla == "q":
            break
        if tecla == "v":
            i = max(0, i - 1)
        elif tecla in _TECLAS:
            registro = RegistroRotulo(
                pendentes[i].id, _TECLAS[tecla], hoje.isoformat(), repeticao=repetir
            )
            gravar_rotulo(registro, destino)
            i += 1
        else:
            console.print(_AJUDA_ROTULOS)
    typer.echo(f"Salvo em {destino}. Para continuar, rode o mesmo comando.")


def _descrever_calibracao(c: Calibracao, amostra: Amostra) -> str:
    def pct(valor: float) -> str:
        return f"{100 * valor:.0f}%"

    linhas = [
        f"Afirmações rotuladas: {c.n} de {len(amostra.itens)} ({c.n_nao_sustentadas} sem apoio)",
        f"O juiz reconhece {pct(c.sensibilidade)} das sustentadas (sensibilidade)",
        f"O juiz barra {pct(c.especificidade)} das não sustentadas (especificidade)",
        f"Sensibilidade + especificidade - 1: {c.youden:.2f} "
        f"(de {c.youden_inferior:.2f} a {c.youden_superior:.2f}; mínimo 0.60)",
    ]
    if c.concordancia is not None:
        kappa = "não calculável" if c.kappa is None else f"{c.kappa:.2f}"
        linhas.append(f"Rótulos iguais na repetição: {pct(c.concordancia)} (kappa {kappa})")
    if c.aprovado:
        linhas.append("APROVADO: a sustentação pode entrar no veredito.")
    else:
        linhas.append(f"NÃO APROVADO: {'; '.join(c.pendencias)}.")
    return "\n".join(linhas)


def calibrar_juiz(
    amostra: Annotated[Path, typer.Argument(help="Amostra já rotulada.")],
    saida: Annotated[
        Path | None, typer.Option("--saida", help="Grava a calibração em JSON.")
    ] = None,
) -> None:
    """Mede o juiz contra os seus rótulos e diz se ele pode entrar no veredito.

    Args:
        amostra: Arquivo da amostra; os rótulos são lidos ao lado dela.
        saida: Onde gravar o resultado, usado em ``eval julgar --calibracao``.
    """
    try:
        dados = carregar_amostra(amostra)
        resultado = calibrar(dados, carregar_rotulos(caminho_rotulos(amostra)))
        if saida is not None:
            texto = json.dumps(asdict(resultado), ensure_ascii=False, indent=2) + "\n"
            saida.write_text(texto, encoding="utf-8")
    except (ValueError, OSError) as exc:
        _sair_com_erro(exc)
    typer.echo(_descrever_calibracao(resultado, dados))


def registrar_comandos_juiz(grupo: typer.Typer) -> None:
    """Pendura os comandos de sustentação em ``tulioai eval``."""
    grupo.command()(remedir)
    grupo.command()(julgar)
    grupo.command()(amostrar)
    grupo.command()(rotular)
    grupo.command("calibrar")(calibrar_juiz)
