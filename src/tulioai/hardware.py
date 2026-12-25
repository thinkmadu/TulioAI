"""Detecção de hardware, filtragem de GPU legada e perfis de execução."""

import math
import os
import platform
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from tulioai.adapters.ollama import criar_cliente_ollama
from tulioai.config import HardwareProfileName

VRAM_MINIMA_MIB = 4096
COMPUTE_CAP_MINIMA = 7.5
_RAM_LOW_TOTAL_MIB = 12288
_RAM_LOW_AVAIL_MIB = 4096
_RAM_GPU_HIGH_MIB = 8192
_FLAGS_SIMD = ("avx2", "avx512f", "avx512_vnni")
_RE_MEMINFO = re.compile(r"^(MemTotal|MemAvailable):\s+(\d+)\s+kB$", re.MULTILINE)
_RE_VRAM_MIB = re.compile(r"\b(\d+)\s*MiB", re.IGNORECASE)


@dataclass(frozen=True)
class GpuInfo:
    """Informações e elegibilidade de uma GPU detectada via ``nvidia-smi``.

    Attributes:
        nome: Nome comercial da placa de vídeo.
        vram_mib: Memória de vídeo total em MiB.
        compute_cap: Compute Capability da GPU, ou ``None`` se indisponível.
        ignorada: Indica se a GPU foi descartada por incompatibilidade.
        motivo_exclusao: Razão legível pela qual a GPU foi ignorada.
    """

    nome: str
    vram_mib: int
    compute_cap: float | None
    ignorada: bool
    motivo_exclusao: str | None = None


@dataclass(frozen=True)
class HardwareInfo:
    """Retrato do hardware local e da disponibilidade do Ollama.

    Attributes:
        so: Nome do sistema operacional (ex.: ``Linux``, ``Darwin``).
        arquitetura: Arquitetura do processador (ex.: ``x86_64``, ``arm64``).
        cpu_threads: Quantidade lógica de threads de CPU.
        ram_total_mib: Memória RAM total estimada em MiB.
        ram_disponivel_mib: Memória RAM disponível estimada em MiB.
        flags_simd: Instruções vetoriais relevantes detectadas na CPU.
        gpus: GPUs NVIDIA encontradas pelo ``nvidia-smi``.
        ollama_ativo: Indica se o servidor Ollama respondeu a ``/api/tags``.
        modelos_ollama: Nomes de modelos disponíveis no Ollama local.
    """

    so: str
    arquitetura: str
    cpu_threads: int
    ram_total_mib: int
    ram_disponivel_mib: int
    flags_simd: tuple[str, ...]
    gpus: tuple[GpuInfo, ...]
    ollama_ativo: bool
    modelos_ollama: tuple[str, ...]


@dataclass(frozen=True)
class HardwareProfile:
    """Perfil de execução derivado do hardware detectado.

    Attributes:
        nome: Nome canônico do perfil selecionado.
        providers_onnx: Execution providers recomendados para o ONNX Runtime.
        usar_cuda: Habilita CUDA apenas quando há GPU NVIDIA elegível.
        threads_onnx: Quantidade de threads sugerida para inferência ONNX em CPU.
        context_window_sugerido: Janela de contexto padrão recomendada em tokens.
        llm_sugerido: Modelo de linguagem sugerido no Ollama.
        usar_reranker: Indica se o reranker ONNX deve ficar ligado por padrão.
        notas: Observações operacionais (ex.: GPUs ignoradas e restrição float16).
    """

    nome: str
    providers_onnx: tuple[str, ...]
    usar_cuda: bool
    threads_onnx: int
    context_window_sugerido: int
    llm_sugerido: str
    usar_reranker: bool
    notas: tuple[str, ...] = ()


def parsear_nvidia_smi(saida: str) -> tuple[GpuInfo, ...]:
    """Interpreta a saída CSV do ``nvidia-smi`` e descarta GPUs legadas.

    Args:
        saida: Texto retornado por
            ``nvidia-smi --query-gpu=name,memory.total,compute_cap --format=csv,noheader``.

    Returns:
        Tupla de ``GpuInfo`` com flag ``ignorada`` e motivo quando aplicável.
    """
    gpus: list[GpuInfo] = []
    for linha in saida.splitlines():
        partes = [parte.strip() for parte in linha.split(",")]
        if len(partes) < 3 or not partes[0]:
            continue
        nome = partes[0]
        match_vram = _RE_VRAM_MIB.search(partes[1])
        vram_mib = int(match_vram.group(1)) if match_vram else 0
        try:
            valor_cc = float(partes[2])
            compute_cap: float | None = (
                valor_cc if math.isfinite(valor_cc) and valor_cc > 0 else None
            )
        except ValueError:
            compute_cap = None

        motivos: list[str] = []
        if vram_mib < VRAM_MINIMA_MIB:
            motivos.append(f"VRAM ({vram_mib} MiB) abaixo de {VRAM_MINIMA_MIB} MiB")
        if compute_cap is None:
            motivos.append("Compute Capability indisponível")
        elif compute_cap < COMPUTE_CAP_MINIMA:
            motivos.append(f"Compute Capability ({compute_cap}) abaixo de {COMPUTE_CAP_MINIMA}")

        ignorada = bool(motivos)
        motivo = "; ".join(motivos) if motivos else None
        gpus.append(
            GpuInfo(
                nome=nome,
                vram_mib=vram_mib,
                compute_cap=compute_cap,
                ignorada=ignorada,
                motivo_exclusao=motivo,
            )
        )
    return tuple(gpus)


def _ler_meminfo_linux() -> tuple[int, int]:
    """Lê ``MemTotal`` e ``MemAvailable`` em MiB a partir de ``/proc/meminfo``."""
    caminho = Path("/proc/meminfo")
    if not caminho.is_file():
        return 0, 0
    valores = {
        m.group(1): int(m.group(2)) // 1024 for m in _RE_MEMINFO.finditer(caminho.read_text())
    }
    total = valores.get("MemTotal", 0)
    return total, valores.get("MemAvailable", total)


def _ler_flags_simd_linux() -> tuple[str, ...]:
    """Extrai flags SIMD suportadas a partir de ``/proc/cpuinfo``."""
    caminho = Path("/proc/cpuinfo")
    if not caminho.is_file():
        return ()
    for linha in caminho.read_text(encoding="utf-8", errors="ignore").splitlines():
        if linha.startswith("flags"):
            tokens = set(linha.split(":", 1)[-1].split())
            return tuple(flag for flag in _FLAGS_SIMD if flag in tokens)
    return ()


def _consultar_nvidia_smi(
    runner: Callable[..., subprocess.CompletedProcess[str]],
) -> tuple[GpuInfo, ...]:
    """Consulta ``nvidia-smi`` se disponível no ``PATH``."""
    binario = shutil.which("nvidia-smi")
    if not binario:
        return ()
    try:
        resultado = runner(
            [
                binario,
                "--query-gpu=name,memory.total,compute_cap",
                "--format=csv,noheader",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return ()
    if resultado.returncode != 0:
        return ()
    return parsear_nvidia_smi(resultado.stdout)


def diagnosticar_ollama(
    base_url: str,
    *,
    client: httpx.Client | None = None,
) -> tuple[bool, tuple[str, ...]]:
    """Verifica se o servidor Ollama está ativo e lista os modelos baixados.

    Args:
        base_url: URL base do servidor Ollama.
        client: Cliente HTTP opcional injetado em testes.

    Returns:
        Tupla ``(ativo, modelos)``. Retorna ``(False, ())`` em falha de conexão.
    """
    fechar = client is None
    http = client or criar_cliente_ollama(base_url, httpx.Timeout(3.0, connect=2.0))
    try:
        resp = http.get("/api/tags")
        if resp.is_error:
            return False, ()
        dados = resp.json()
        if not isinstance(dados, dict):
            return False, ()
        brutos = dados.get("models")
        if not isinstance(brutos, list):
            return False, ()
        nomes = tuple(
            str(item["name"]) for item in brutos if isinstance(item, dict) and item.get("name")
        )
        return True, nomes
    except (httpx.HTTPError, ValueError):
        return False, ()
    finally:
        if fechar:
            http.close()


def detectar_hardware(
    *,
    ollama_base_url: str = "http://127.0.0.1:11434",
    consultar_ollama: bool = True,
    client: httpx.Client | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    ler_meminfo: Callable[[], tuple[int, int]] = _ler_meminfo_linux,
    ler_flags_simd: Callable[[], tuple[str, ...]] = _ler_flags_simd_linux,
) -> HardwareInfo:
    """Coleta informações de CPU, RAM, GPU e servidor Ollama.

    Args:
        ollama_base_url: URL base do Ollama consultada em ``/api/tags``.
        consultar_ollama: Quando ``False``, pula a chamada HTTP ao Ollama.
        client: Cliente HTTP opcional injetado em testes.
        runner: Função de execução de subprocesso injetável para testes.
        ler_meminfo: Provedor ``(total_mib, disponivel_mib)`` injetável.
        ler_flags_simd: Provedor de flags SIMD injetável.

    Returns:
        Instância de ``HardwareInfo`` com o estado observado.
    """
    ram_total, ram_disp = ler_meminfo()
    gpus = _consultar_nvidia_smi(runner)
    if consultar_ollama:
        ollama_ativo, modelos = diagnosticar_ollama(ollama_base_url, client=client)
    else:
        ollama_ativo, modelos = False, ()
    return HardwareInfo(
        so=platform.system(),
        arquitetura=platform.machine(),
        cpu_threads=os.cpu_count() or 1,
        ram_total_mib=ram_total,
        ram_disponivel_mib=ram_disp,
        flags_simd=ler_flags_simd(),
        gpus=gpus,
        ollama_ativo=ollama_ativo,
        modelos_ollama=modelos,
    )


def selecionar_perfil(
    info: HardwareInfo,
    preferencia: HardwareProfileName = "auto",
) -> HardwareProfile:
    """Seleciona o perfil de execução seguro com base no hardware detectado.

    Args:
        info: Dados de hardware coletados por ``detectar_hardware``.
        preferencia: Perfil desejado ou ``"auto"`` para detecção automática.

    Returns:
        ``HardwareProfile`` com providers ONNX e limites adequados.
    """
    gpus_validas = [gpu for gpu in info.gpus if not gpu.ignorada]
    notas = [
        f"GPU ignorada: {gpu.nome} ({gpu.motivo_exclusao})" for gpu in info.gpus if gpu.ignorada
    ]
    notas.append("EmbeddingGemma 2 deve permanecer em float32/quantização suportada (sem float16).")
    threads_cpu = max(1, info.cpu_threads // 2)

    if preferencia == "auto":
        if info.so.lower() == "darwin" and info.arquitetura.lower() in ("arm64", "aarch64"):
            nome = "apple-silicon"
        elif any(gpu.vram_mib >= _RAM_GPU_HIGH_MIB for gpu in gpus_validas):
            nome = "gpu-high"
        elif (
            not gpus_validas
            and info.ram_total_mib > 0
            and (
                info.ram_total_mib < _RAM_LOW_TOTAL_MIB
                or info.ram_disponivel_mib < _RAM_LOW_AVAIL_MIB
            )
        ):
            nome = "cpu-light"
        else:
            nome = "balanced"
    else:
        nome = preferencia

    if nome == "gpu-high" and gpus_validas:
        return HardwareProfile(
            nome="gpu-high",
            providers_onnx=("CUDAExecutionProvider", "CPUExecutionProvider"),
            usar_cuda=True,
            threads_onnx=threads_cpu,
            context_window_sugerido=8192,
            llm_sugerido="qwen3.5:4b",
            usar_reranker=True,
            notas=tuple(notas),
        )
    if nome == "gpu-high" and not gpus_validas:
        notas.append("Nenhuma GPU NVIDIA elegível encontrada; usando CPUExecutionProvider.")
        return HardwareProfile(
            nome="gpu-high",
            providers_onnx=("CPUExecutionProvider",),
            usar_cuda=False,
            threads_onnx=threads_cpu,
            context_window_sugerido=4096,
            llm_sugerido="qwen3.5:4b",
            usar_reranker=True,
            notas=tuple(notas),
        )
    if nome == "apple-silicon":
        return HardwareProfile(
            nome="apple-silicon",
            providers_onnx=("CPUExecutionProvider",),
            usar_cuda=False,
            threads_onnx=threads_cpu,
            context_window_sugerido=4096,
            llm_sugerido="qwen3.5:4b",
            usar_reranker=True,
            notas=tuple(notas),
        )
    if nome == "cpu-light":
        return HardwareProfile(
            nome="cpu-light",
            providers_onnx=("CPUExecutionProvider",),
            usar_cuda=False,
            threads_onnx=max(1, min(threads_cpu, 2)),
            context_window_sugerido=2048,
            llm_sugerido="gemma4:e2b",
            usar_reranker=False,
            notas=tuple(notas),
        )
    return HardwareProfile(
        nome="balanced",
        providers_onnx=("CPUExecutionProvider",),
        usar_cuda=False,
        threads_onnx=threads_cpu,
        context_window_sugerido=4096,
        llm_sugerido="qwen3.5:4b",
        usar_reranker=True,
        notas=tuple(notas),
    )
