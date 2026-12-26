"""Registro de uma rodada de avaliação: o que foi medido, com qual versão e onde."""

import hashlib
import json
import platform
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

import httpx

from tulioai.adapters.ollama import criar_cliente_ollama
from tulioai.config import Settings
from tulioai.hardware import HardwareInfo
from tulioai.services.eval_resposta import Afirmacao, EvalResposta
from tulioai.services.eval_service import (
    EvalItem,
    EvalResultadoItem,
    EvalResumo,
    TrechoContexto,
    remedir_item,
    resumir,
)
from tulioai.services.index_service import VERSAO_INGESTAO

VERSAO_AVALIADOR = 6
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
    "rrf_k",
    "peso_lexical",
    "reescrever_seguimento",
    "min_relevance_score",
    "context_window",
    "max_history_tokens",
    "max_history_turns",
    "temperature",
    "max_new_tokens",
)

VALOR_ANTES_DO_CAMPO = {"rrf_k": 60, "peso_lexical": 1.0, "reescrever_seguimento": "desligado"}
"""Comportamento fixo no código antes de virar configuração: rodadas antigas não têm o campo."""


@dataclass(frozen=True)
class Rodada:
    """Rodada de avaliação pronta para gravar em JSON.

    Attributes:
        manifesto: Versão do código, configuração, hashes, modelos e hardware.
        resumo: Métricas agregadas e resultado de cada pergunta.
    """

    manifesto: dict[str, Any]
    resumo: dict[str, Any]


def usou_sem_notas(rodada: Rodada) -> bool:
    """Diz se a rodada foi gerada sem enviar trechos ao modelo."""
    return bool(rodada.manifesto.get("configuracao", {}).get("sem_notas"))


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
    except (OSError, UnicodeDecodeError, subprocess.SubprocessError):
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
    repeticoes: int = 1,
    sem_notas: bool = False,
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
        repeticoes: Gerações por pergunta.
        sem_notas: Se o modelo respondeu sem receber trechos.
        runner: Função de subprocesso, injetável em testes.
    """
    configuracao: dict[str, Any] = {
        campo: getattr(settings, campo) for campo in _CAMPOS_CONFIGURACAO
    }
    configuracao["versao_ingestao"] = VERSAO_INGESTAO
    configuracao["usa_reranker"] = usa_reranker
    configuracao["com_llm"] = com_llm
    configuracao["pergunta_autonoma"] = pergunta_autonoma
    configuracao["repeticoes"] = repeticoes if com_llm else 1
    if sem_notas:
        # Só aparece quando ligado: rodadas antigas não têm o campo e seguem comparáveis.
        configuracao["sem_notas"] = True
    estado = _consultar_git(["status", "--porcelain", "--untracked-files=no"], runner)
    diferenca = _consultar_git(["diff", "HEAD"], runner) if estado else None
    return {
        "versao_avaliador": VERSAO_AVALIADOR,
        "data": datetime.now(UTC).isoformat(timespec="seconds"),
        "versao": version("tulioai"),
        "commit": _consultar_git(["rev-parse", "HEAD"], runner),
        "codigo_alterado": None if estado is None else bool(estado),
        # Distingue duas edições sobre o mesmo commit: a retomada não pode misturá-las.
        "alteracao_sha256": (hashlib.sha256(diferenca.encode()).hexdigest() if diferenca else None),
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
    """Une manifesto e métricas em um registro serializável.

    O mesmo trecho serve a várias perguntas: o texto fica uma vez em ``trechos``, e cada
    pergunta guarda só as chaves, na ordem de relevância.
    """
    dados = asdict(resumo)
    trechos: dict[str, dict[str, Any]] = {}
    for item in dados["itens"]:
        chaves = []
        for trecho in item["contexto"]:
            bruto = json.dumps(trecho, ensure_ascii=False, sort_keys=True).encode()
            chave = hashlib.sha256(bruto).hexdigest()[:16]
            trechos[chave] = trecho
            chaves.append(chave)
        item["contexto"] = chaves
    dados["trechos"] = trechos
    return Rodada(manifesto=manifesto, resumo=dados)


def restaurar_itens(rodada: Rodada) -> list[EvalResultadoItem]:
    """Desfaz ``criar_rodada``: devolve cada pergunta com o texto dos seus trechos."""
    trechos = rodada.resumo.get("trechos", {})
    return [
        _ler_resultado({**item, "contexto": [trechos[c] for c in item["contexto"]]})
        for item in rodada.resumo["itens"]
    ]


def remedir_rodada(rodada: Rodada, itens: Sequence[EvalItem], dataset: Path) -> Rodada:
    """Aplica o avaliador e o gabarito atuais a uma rodada gravada, sem gerar respostas.

    Serve para comparar uma rodada antiga com uma nova depois que o avaliador muda. Só o
    gabarito pode ter mudado: a pergunta que o modelo respondeu precisa ser a mesma, e isso
    a rodada não guarda. As métricas do juiz saem; ``julgar_rodada`` as refaz com as notas
    que continuam valendo.

    Args:
        rodada: Rodada gravada por qualquer versão do avaliador.
        itens: Perguntas de ``dataset``, com o gabarito atual.
        dataset: Arquivo de onde ``itens`` saiu, para o hash do manifesto.

    Raises:
        ValueError: Se alguma pergunta da rodada não existir no conjunto ou tiver mudado de tipo.
    """
    por_id = {item.id: item for item in itens}
    resultados = restaurar_itens(rodada)
    for r in resultados:
        atual = por_id.get(r.id)
        if atual is None or (atual.category, atual.answerable) != (r.category, r.answerable):
            raise ValueError(f"A pergunta {r.id} da rodada não corresponde à de {dataset}.")
    anterior = rodada.manifesto
    origem = anterior.get("remedida_de") or {
        "versao_avaliador": anterior["versao_avaliador"],
        "dataset_sha256": anterior["dataset"]["sha256"],
    }
    sha256 = hashlib.sha256(dataset.read_bytes()).hexdigest()
    manifesto = anterior | {
        "versao_avaliador": VERSAO_AVALIADOR,
        "dataset": anterior["dataset"] | {"nome": dataset.name, "sha256": sha256},
        "remedida_de": origem,
    }
    if juiz := anterior.get("juiz"):
        manifesto["juiz"] = juiz | {"aprovado": False, "completo": False}
    sem_notas = usou_sem_notas(rodada)
    remedidos = [remedir_item(por_id[r.id], r, sem_notas=sem_notas) for r in resultados]
    return criar_rodada(manifesto, resumir(remedidos))


class RodadaParcial:
    """Guarda cada pergunta assim que termina, para uma falha não perder horas de medição.

    O arquivo fica ao lado da saída, com sufixo ``.parcial``: a primeira linha é o manifesto
    e cada linha seguinte é o resultado de uma pergunta.
    """

    def __init__(self, saida: Path, manifesto: dict[str, Any]) -> None:
        """Prepara a gravação para a rodada que será salva em ``saida``."""
        self.caminho = saida.with_name(saida.name + ".parcial")
        self._manifesto = manifesto

    def _condicoes(self, manifesto: dict[str, Any]) -> dict[str, Any]:
        """Tudo no manifesto, menos a data, precisa ser igual para continuar."""
        return {k: v for k, v in manifesto.items() if k != "data"}

    def carregar(self) -> dict[str, EvalResultadoItem]:
        """Lê os resultados já gravados, ou devolve vazio se não houver arquivo.

        Raises:
            ValueError: Se o arquivo for de outra versão, configuração ou conjunto.
        """
        if not self.caminho.is_file():
            return {}
        linhas = self.caminho.read_bytes().split(b"\n")
        try:
            # Sem quebra no fim, a última linha foi interrompida no meio da gravação.
            brutos = [json.loads(linha) for linha in linhas[:-1]]
            iguais = bool(brutos) and self._condicoes(brutos[0]) == self._condicoes(self._manifesto)
            itens = [_ler_resultado(b) for b in brutos[1:]] if iguais else []
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Rodada parcial ilegível: {self.caminho}. Apague-a.") from exc
        if not iguais:
            raise ValueError(
                f"Há uma rodada parcial feita em outras condições em {self.caminho}. "
                "Apague-a ou use outro arquivo em --saida."
            )
        return {item.id: item for item in itens}

    def iniciar(self, prontos: dict[str, EvalResultadoItem]) -> None:
        """Regrava o arquivo só com o que está íntegro."""
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        registros = [self._manifesto, *(asdict(item) for item in prontos.values())]
        temporario = self.caminho.with_name(self.caminho.name + ".tmp")
        temporario.write_text("".join(map(_serializar_linha, registros)), encoding="utf-8")
        temporario.replace(self.caminho)

    def gravar(self, item: EvalResultadoItem) -> None:
        """Acrescenta o resultado de uma pergunta."""
        with self.caminho.open("a", encoding="utf-8") as arquivo:
            arquivo.write(_serializar_linha(asdict(item)))

    def concluir(self) -> None:
        """Remove o arquivo parcial depois que a rodada completa foi gravada."""
        self.caminho.unlink(missing_ok=True)


def _serializar_linha(registro: dict[str, Any]) -> str:
    return json.dumps(registro, ensure_ascii=False) + "\n"


def _ler_resultado(bruto: dict[str, Any]) -> EvalResultadoItem:
    """Reconstrói o resultado de uma pergunta a partir do JSON."""
    respostas = tuple(
        EvalResposta(
            **{
                **resposta,
                "afirmacoes": tuple(
                    Afirmacao(**{**a, "citacoes": tuple(a["citacoes"])})
                    for a in resposta["afirmacoes"]
                ),
            }
        )
        for resposta in bruto["respostas"]
    )
    return EvalResultadoItem(
        **{
            **bruto,
            "fontes_recuperadas": tuple(bruto["fontes_recuperadas"]),
            "chunks": tuple(bruto["chunks"]),
            "respostas": respostas,
            "contexto": tuple(TrechoContexto(**t) for t in bruto["contexto"]),
        }
    )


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
