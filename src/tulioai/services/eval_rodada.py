"""Registro de uma rodada de avaliação: o que foi medido, com qual versão e onde."""

import hashlib
import json
import platform
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

import httpx

from tulioai.adapters.ollama import criar_cliente_ollama
from tulioai.config import Settings
from tulioai.hardware import HardwareInfo
from tulioai.services.eval_service import EvalResumo
from tulioai.services.index_service import VERSAO_INGESTAO

VERSAO_AVALIADOR = 3
"""Muda quando o cálculo de alguma métrica muda: rodadas de versões distintas não se comparam."""

_CAMPOS_CONFIGURACAO = (
    "embedding_model",
    "embedding_dim",
    "llm_model",
    "reranker_model",
    "chunk_size",
    "chunk_overlap",
    "top_k_retrieval",
    "top_k_rerank",
    "min_relevance_score",
    "context_window",
    "max_history_tokens",
    "max_history_turns",
    "temperature",
    "max_new_tokens",
)


@dataclass(frozen=True)
class Rodada:
    """Rodada de avaliação pronta para gravar em JSON.

    Attributes:
        manifesto: Versão do código, configuração, hashes, modelos e hardware.
        resumo: Métricas agregadas e resultado de cada pergunta.
    """

    manifesto: dict[str, Any]
    resumo: dict[str, Any]


def calcular_hash_corpus(notas: dict[str, str]) -> str:
    """Resume caminhos e conteúdos indexados em um único SHA-256.

    Args:
        notas: Mapa de caminho da nota para o SHA-256 do seu conteúdo.
    """
    linhas = "\n".join(f"{caminho}\t{sha}" for caminho, sha in sorted(notas.items()))
    return hashlib.sha256(linhas.encode()).hexdigest()


def _consultar_git(
    argumentos: list[str], runner: Callable[..., subprocess.CompletedProcess[str]]
) -> str | None:
    """Executa um comando git de leitura na pasta do código em uso."""
    try:
        res = runner(
            ["git", "-C", str(Path(__file__).parent), *argumentos],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout.strip() if res.returncode == 0 else None


def _consultar_digests(settings: Settings, usar_llm: bool) -> dict[str, str | None]:
    """Obtém o digest dos modelos no Ollama; um nome pode apontar para pesos novos."""
    usados = [settings.embedding_model, *([settings.llm_model] if usar_llm else [])]
    digests: dict[str, str | None] = dict.fromkeys(usados)
    try:
        with criar_cliente_ollama(settings.ollama_base_url, httpx.Timeout(5.0)) as client:
            modelos = client.get("/api/tags").raise_for_status().json().get("models", [])
    except (httpx.HTTPError, ValueError, AttributeError):
        return digests
    for modelo in modelos if isinstance(modelos, list) else ():
        if not isinstance(modelo, dict):
            continue
        nome = str(modelo.get("name", ""))
        for usado in usados:
            if nome in (usado, f"{usado}:latest"):
                digests[usado] = modelo.get("digest")
    return digests


def montar_manifesto(
    settings: Settings,
    dataset: Path,
    notas: dict[str, str],
    hardware: HardwareInfo,
    *,
    usa_reranker: bool,
    com_llm: bool,
    pergunta_autonoma: bool,
    parte: str | None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> dict[str, Any]:
    """Reúne tudo o que pode explicar uma diferença entre duas rodadas.

    Caminhos do computador ficam de fora: o resultado do conjunto público é versionado.

    Args:
        settings: Configuração efetiva da rodada.
        dataset: Arquivo de perguntas usado.
        notas: Mapa de caminho da nota indexada para o SHA-256 do conteúdo.
        hardware: Máquina em que a rodada rodou.
        usa_reranker: Se o reranker de fato participou, já considerado o perfil.
        com_llm: Se houve geração de respostas.
        pergunta_autonoma: Se as perguntas de seguimento foram trocadas pela reescrita.
        parte: Divisão avaliada, ou ``None`` para o conjunto inteiro.
        runner: Função de subprocesso, injetável em testes.
    """
    configuracao: dict[str, Any] = {
        campo: getattr(settings, campo) for campo in _CAMPOS_CONFIGURACAO
    }
    configuracao["versao_ingestao"] = VERSAO_INGESTAO
    configuracao["usa_reranker"] = usa_reranker
    configuracao["com_llm"] = com_llm
    configuracao["pergunta_autonoma"] = pergunta_autonoma
    estado = _consultar_git(["status", "--porcelain", "--untracked-files=no"], runner)
    return {
        "versao_avaliador": VERSAO_AVALIADOR,
        "data": datetime.now(UTC).isoformat(timespec="seconds"),
        "versao": version("tulioai"),
        "commit": _consultar_git(["rev-parse", "HEAD"], runner),
        "codigo_alterado": None if estado is None else bool(estado),
        "dataset": {
            "nome": dataset.name,
            "sha256": hashlib.sha256(dataset.read_bytes()).hexdigest(),
            "parte": parte,
        },
        "corpus": {"notas": len(notas), "sha256": calcular_hash_corpus(notas)},
        "configuracao": configuracao,
        "modelos": _consultar_digests(settings, com_llm),
        "hardware": {
            "so": hardware.so,
            "arquitetura": hardware.arquitetura,
            "cpu_threads": hardware.cpu_threads,
            "ram_total_mib": hardware.ram_total_mib,
            "python": platform.python_version(),
        },
    }


def criar_rodada(manifesto: dict[str, Any], resumo: EvalResumo) -> Rodada:
    """Une manifesto e métricas em um registro serializável."""
    return Rodada(manifesto=manifesto, resumo=asdict(resumo))


def serializar_rodada(rodada: Rodada) -> str:
    """Converte a rodada em JSON legível e estável para comparação em diff."""
    return json.dumps(asdict(rodada), ensure_ascii=False, indent=2) + "\n"


def carregar_rodada(caminho: Path) -> Rodada:
    """Lê uma rodada gravada por ``serializar_rodada``.

    Raises:
        FileNotFoundError: Se o arquivo não existir.
        ValueError: Se o conteúdo não for uma rodada.
    """
    if not caminho.is_file():
        raise FileNotFoundError(f"Rodada não encontrada: {caminho}")
    try:
        bruto = json.loads(caminho.read_text(encoding="utf-8"))
        manifesto, resumo = bruto["manifesto"], bruto["resumo"]
        if not isinstance(manifesto, dict) or not isinstance(resumo, dict):
            raise TypeError("manifesto e resumo devem ser objetos")
        if not isinstance(resumo["itens"], list):
            raise TypeError("itens deve ser uma lista")
        return Rodada(manifesto=manifesto, resumo=resumo)
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Arquivo não é uma rodada de avaliação: {caminho}") from exc
