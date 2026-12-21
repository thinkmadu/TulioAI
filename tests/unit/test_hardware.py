"""Testes unitários de detecção de hardware, perfis e comando tulioai doctor."""

import json
import subprocess

import httpx
import pytest
from typer.testing import CliRunner

from tulioai import cli
from tulioai.hardware import (
    GpuInfo,
    HardwareInfo,
    detectar_hardware,
    diagnosticar_ollama,
    parsear_nvidia_smi,
    selecionar_perfil,
)


def test_parsear_nvidia_smi_ignora_gpu_legada_e_aceita_moderna() -> None:
    """CA-1: ignora MX350 (<4 GiB e CC<7.5) e aceita GPU com VRAM>=4 GiB e CC>=7.5."""
    saida = "\n".join(
        [
            "NVIDIA GeForce MX350, 2048 MiB, 6.1",
            "NVIDIA GeForce RTX 3060, 12288 MiB, 8.6",
            "NVIDIA GeForce GTX 1070, 8192 MiB, 6.1",
            "NVIDIA T400, 2048 MiB, 7.5",
            "NVIDIA Limite, 4096 MiB, 7.5",
            "NVIDIA Quase, 4096 MiB, 7.4",
            "NVIDIA NaN, 8192 MiB, NaN",
            "NVIDIA Inf, 8192 MiB, inf",
            "linha_invalida",
        ]
    )
    gpus = parsear_nvidia_smi(saida)
    assert len(gpus) == 8
    assert gpus[0].ignorada is True
    assert "2048 MiB" in (gpus[0].motivo_exclusao or "")
    assert "6.1" in (gpus[0].motivo_exclusao or "")
    assert gpus[1].ignorada is False
    assert gpus[1].motivo_exclusao is None
    assert gpus[2].ignorada is True
    assert "Compute Capability" in (gpus[2].motivo_exclusao or "")
    assert gpus[3].ignorada is True
    assert "VRAM" in (gpus[3].motivo_exclusao or "")
    assert gpus[4].ignorada is False
    assert gpus[5].ignorada is True
    assert gpus[6].ignorada is True
    assert gpus[6].compute_cap is None
    assert gpus[7].ignorada is True
    assert gpus[7].compute_cap is None


def test_selecionar_perfil_por_hardware_e_override() -> None:
    """CA-2: seleciona cpu-light, balanced, gpu-high e apple-silicon com segurança."""
    mx350 = GpuInfo("NVIDIA GeForce MX350", 2048, 6.1, True, "legada")
    rtx = GpuInfo("NVIDIA GeForce RTX 3060", 12288, 8.6, False, None)

    info_balanced = HardwareInfo(
        "Linux", "x86_64", 8, 19773, 9477, ("avx2", "avx512f"), (mx350,), True, ("qwen3.5:4b",)
    )
    perfil_bal = selecionar_perfil(info_balanced, "auto")
    assert perfil_bal.nome == "balanced"
    assert perfil_bal.usar_cuda is False
    assert perfil_bal.providers_onnx == ("CPUExecutionProvider",)
    assert perfil_bal.usar_reranker is True
    assert any("MX350" in nota for nota in perfil_bal.notas)
    assert any("float16" in nota for nota in perfil_bal.notas)

    perfil_forcado = selecionar_perfil(info_balanced, "gpu-high")
    assert perfil_forcado.usar_cuda is False
    assert perfil_forcado.providers_onnx == ("CPUExecutionProvider",)

    info_light = HardwareInfo("Linux", "x86_64", 4, 8192, 3000, ("avx2",), (), False, ())
    perfil_light = selecionar_perfil(info_light, "auto")
    assert perfil_light.nome == "cpu-light"
    assert perfil_light.llm_sugerido == "gemma4:e2b"
    assert perfil_light.usar_reranker is False

    info_gpu = HardwareInfo("Linux", "x86_64", 16, 32768, 24000, ("avx2",), (rtx,), True, ())
    perfil_gpu = selecionar_perfil(info_gpu, "auto")
    assert perfil_gpu.nome == "gpu-high"
    assert perfil_gpu.usar_cuda is True
    assert perfil_gpu.providers_onnx == ("CUDAExecutionProvider", "CPUExecutionProvider")

    info_mac = HardwareInfo("Darwin", "arm64", 10, 16384, 12000, (), (), True, ())
    perfil_mac = selecionar_perfil(info_mac, "auto")
    assert perfil_mac.nome == "apple-silicon"
    assert perfil_mac.usar_cuda is False


def test_detectar_hardware_e_diagnosticar_ollama_com_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    """CA-1/CA-6: coleta de hardware e Ollama funcionam sem rede nem GPU real."""
    monkeypatch.setattr("tulioai.hardware.shutil.which", lambda _cmd: "/usr/bin/nvidia-smi")

    def _fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout="NVIDIA GeForce MX350, 2048 MiB, 6.1\n")

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": [{"name": "embeddinggemma-2:latest"}]})

    client = httpx.Client(transport=httpx.MockTransport(_handler), base_url="http://ollama")
    info = detectar_hardware(
        ollama_base_url="http://ollama",
        client=client,
        runner=_fake_run,
        ler_meminfo=lambda: (16384, 8192),
        ler_flags_simd=lambda: ("avx2", "avx512f"),
    )
    assert info.ram_total_mib == 16384
    assert info.ollama_ativo is True
    assert info.modelos_ollama == ("embeddinggemma-2:latest",)
    assert info.gpus[0].ignorada is True

    def _handler_off(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("recusada", request=request)

    client_off = httpx.Client(transport=httpx.MockTransport(_handler_off), base_url="http://ollama")
    assert diagnosticar_ollama("http://ollama", client=client_off) == (False, ())

    def _handler_nao_ollama(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "ok"})

    client_outro = httpx.Client(
        transport=httpx.MockTransport(_handler_nao_ollama),
        base_url="http://ollama",
    )
    assert diagnosticar_ollama("http://ollama", client=client_outro) == (False, ())


def test_cli_doctor_texto_e_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """CA-6: tulioai doctor sai com 0 em texto e JSON mesmo com Ollama offline."""
    fake_info = HardwareInfo(
        "Linux",
        "x86_64",
        8,
        19773,
        9477,
        ("avx2", "avx512f"),
        (GpuInfo("NVIDIA GeForce MX350", 2048, 6.1, True, "VRAM abaixo de 4096 MiB"),),
        False,
        (),
    )
    monkeypatch.setattr(cli, "detectar_hardware", lambda **_kwargs: fake_info)
    runner = CliRunner()

    res_json = runner.invoke(cli.app, ["doctor", "--json"])
    assert res_json.exit_code == 0
    dados = json.loads(res_json.output)
    assert dados["perfil"]["nome"] == "balanced"
    assert dados["perfil"]["usar_cuda"] is False
    assert dados["hardware"]["gpus"][0]["ignorada"] is True

    res_txt = runner.invoke(cli.app, ["doctor"])
    assert res_txt.exit_code == 0
    assert "balanced" in res_txt.output
    assert "MX350" in res_txt.output
    assert "inacessível" in res_txt.output

    monkeypatch.setenv("EMBEDDING_DIM", "999")
    res_erro = runner.invoke(cli.app, ["doctor"])
    assert res_erro.exit_code == 1
    assert "Traceback" not in res_erro.output
