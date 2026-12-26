"""Testes do juiz de sustentação: julgamento, amostra, rótulos, calibração e comandos."""

import json
import math
import random
from collections.abc import Sequence
from dataclasses import asdict, replace
from datetime import date, timedelta
from pathlib import Path

import httpx
import numpy as np
import pytest
from typer.testing import CliRunner

from tulioai import cli, cli_juiz
from tulioai.adapters.ollama import OllamaError, OllamaJuiz
from tulioai.services.eval_calibracao import (
    Amostra,
    Calibracao,
    ItemAmostra,
    RegistroRotulo,
    Rotulo,
    calibrar,
    caminho_rotulos,
    carregar_amostra,
    carregar_rotulos,
    corrigir_taxa,
    gravar_amostra,
    gravar_rotulo,
    listar_pendentes,
    sortear_amostra,
)
from tulioai.services.eval_comparacao import RodadasIncompativeisError, comparar_rodadas
from tulioai.services.eval_juiz import descrever_juiz, julgar_rodada
from tulioai.services.eval_relatorio import montar_relatorio
from tulioai.services.eval_resposta import Afirmacao, EvalResposta
from tulioai.services.eval_rodada import (
    VERSAO_AVALIADOR,
    Rodada,
    carregar_rodada,
    criar_rodada,
    serializar_rodada,
)
from tulioai.services.eval_service import (
    EvalResultadoItem,
    TrechoContexto,
    consolidar_respostas,
    resumir,
)

HOJE = date(2026, 12, 25)
MODA = TrechoContexto("media.md", "Moda", "A moda é o valor mais frequente. Pode haver duas modas.")
MEDIA = TrechoContexto("media.md", "Média", "A média soma os valores e divide pelo total.")


class _Juiz:
    """Sustenta só a frase que aparece igual nos trechos; conta as chamadas."""

    def __init__(self, nome: str = "duble", **_: object) -> None:
        self.nome, self.chamadas = nome, 0

    @property
    def identidade(self) -> dict[str, str]:
        return {"modelo": self.nome}

    def pontuar(self, trechos: Sequence[str], afirmacao: str) -> float:
        self.chamadas += 1
        return 0.99 if afirmacao.replace("**", "") in "\n".join(trechos) else 0.1


def _item(id_: str, *afirmacoes: Afirmacao, cobertura: float = 1.0) -> EvalResultadoItem:
    metricas: dict[str, float | None] = {
        "respondeu": 1.0,
        "abstencao_indevida": 0.0,
        "cobertura_factual": cobertura,
        "resposta_correta": float(cobertura == 1.0),
    }
    return consolidar_respostas(
        EvalResultadoItem(
            id=id_,
            category="exata",
            answerable=True,
            absteve=False,
            melhor_score=0.9,
            desfecho="correta",
            metricas={"evidencia_completa": 1.0},
            tempos={"total": 1.0},
            fontes_recuperadas=("media.md",),
            chunks=(1, 2),
            respostas=(EvalResposta("texto", False, metricas, afirmacoes),),
            contexto=(MODA, MEDIA),
        )
    )


CERTA = Afirmacao("A moda é o **valor** mais frequente.", ("media.md > Moda",))
CITA_ERRADO = Afirmacao("A moda é o valor mais frequente.", ("media.md > Média",))
INVENTADA = Afirmacao("A moda foi criada em 1895.")


def _rodada(*itens: EvalResultadoItem) -> Rodada:
    manifesto = {
        "versao_avaliador": VERSAO_AVALIADOR,
        "configuracao": {"com_llm": True, "min_relevance_score": 0.5},
        "dataset": {"nome": "g", "sha256": "d", "parte": None},
        "corpus": {"notas": 1, "sha256": "c"},
    }
    return criar_rodada(manifesto, resumir(itens))


def _calibracao(juiz: _Juiz | None = None, *, aprovado: bool = True) -> Calibracao:
    return Calibracao(
        juiz=descrever_juiz(juiz or _Juiz()),
        n=100,
        n_nao_sustentadas=40,
        sensibilidade=0.9,
        especificidade=0.8,
        erro_sensibilidade=0.03,
        erro_especificidade=0.05,
        youden=0.7,
        youden_inferior=0.6,
        youden_superior=0.8,
        n_repeticoes=20,
        concordancia=0.95,
        kappa=0.9,
        aprovado=aprovado,
    )


def _ollama(resposta: dict[str, object], pedidos: list[dict[str, object]]) -> OllamaJuiz:
    def atender(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "m:1", "digest": "abc"}]})
        pedidos.append(json.loads(request.content))
        return httpx.Response(200, json=resposta)

    cliente = httpx.Client(transport=httpx.MockTransport(atender), base_url="http://ollama")
    return OllamaJuiz("m:1", client=cliente)


def _logprobs(**chances: float) -> dict[str, object]:
    tokens = [{"token": t, "logprob": math.log(p)} for t, p in chances.items()]
    return {"logprobs": [{"top_logprobs": tokens}]}


def test_juiz_usa_a_chance_de_sim_contra_nao() -> None:
    pedidos: list[dict[str, object]] = []
    juiz = _ollama(_logprobs(Sim=0.5, sim=0.1, Não=0.2, Talvez=0.2), pedidos)
    assert juiz.pontuar(["[Moda]\nTexto."], "Afirmação.") == pytest.approx(0.75)
    assert "Texto." in str(pedidos[0]["messages"])
    assert "Afirmação." in str(pedidos[0]["messages"])
    assert juiz.identidade["digest"] == "abc"
    assert _ollama(_logprobs(Talvez=0.9), []).pontuar(["x"], "y") == 0.0
    with pytest.raises(OllamaError, match="Atualize o Ollama"):
        _ollama({"message": {"content": "sim"}}, []).pontuar(["x"], "y")


def test_juiz_ausente_diz_como_baixar() -> None:
    cliente = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"models": []})),
        base_url="http://ollama",
    )
    with pytest.raises(OllamaError, match="ollama pull m:1"):
        _ = OllamaJuiz("m:1", client=cliente).identidade


def test_sem_calibracao_a_sustentacao_nao_muda_o_veredito() -> None:
    """CA-8: juiz sem aprovação, ou reprovado, só gera diagnóstico."""
    rodada = _rodada(_item("p1", CERTA, INVENTADA), _item("p2", CITA_ERRADO))
    for calibracao in (None, _calibracao(aprovado=False)):
        julgada = julgar_rodada(rodada, _Juiz(), calibracao=calibracao)
        assert [i["desfecho"] for i in julgada.resumo["itens"]] == ["correta", "correta"]
        assert julgada.resumo["metricas"]["resposta_correta"] == 1.0
        assert julgada.resumo["metricas"]["afirmacoes_sustentadas"] == pytest.approx(0.75)
        assert julgada.resumo["metricas"]["precisao_citacao"] == pytest.approx(0.5)
        assert julgada.manifesto["juiz"]["aprovado"] is False


def test_juiz_aprovado_exige_sustentacao_e_volta_atras() -> None:
    itens = (_item("p1", CERTA, INVENTADA), _item("p2", CERTA), _item("p3", INVENTADA, cobertura=0))
    juiz = _Juiz()
    julgada = julgar_rodada(_rodada(*itens), juiz, calibracao=_calibracao())
    assert [i["desfecho"] for i in julgada.resumo["itens"]] == [
        "sem_sustentacao",
        "correta",
        "incompleta",
    ]
    assert julgada.resumo["metricas"]["resposta_correta"] == pytest.approx(1 / 3)
    assert juiz.chamadas == 6

    # Trocar a calibração não pontua de novo, e tirar a calibração desfaz a exigência.
    de_volta = julgar_rodada(julgada, juiz)
    assert juiz.chamadas == 6
    assert [i["desfecho"] for i in de_volta.resumo["itens"]] == ["correta", "correta", "incompleta"]

    outro = _Juiz("outro")
    julgar_rodada(julgada, outro)
    assert outro.chamadas == 6
    with pytest.raises(ValueError, match="outro juiz"):
        julgar_rodada(julgada, outro, calibracao=_calibracao())

    # Interromper a troca de juiz não deixa para trás a exigência do anterior.
    parciais: list[Rodada] = []
    julgar_rodada(julgada, outro, ao_julgar=lambda parcial, *_: parciais.append(parcial))
    primeira = parciais[0].resumo
    assert [i["desfecho"] for i in primeira["itens"]] == ["correta", "correta", "incompleta"]
    assert "afirmacoes_sustentadas" not in primeira["itens"][1]["metricas"]
    vazia = replace(itens[0], respostas=())
    with pytest.raises(ValueError, match="não tem respostas"):
        julgar_rodada(_rodada(vazia), juiz)


def test_julgar_recusa_rodada_sem_notas() -> None:
    rodada = _rodada(_item("p1", Afirmacao("A média soma tudo.", ())))
    rodada.manifesto["configuracao"] = {"sem_notas": True}
    with pytest.raises(ValueError, match="--sem-notas"):
        julgar_rodada(rodada, _Juiz())


def test_julgamento_interrompido_continua(tmp_path: Path) -> None:
    arquivo = tmp_path / "r.json"

    class _Queda(Exception):
        pass

    def cair(parcial: Rodada, feitas: int, _total: int) -> None:
        arquivo.write_text(serializar_rodada(parcial), encoding="utf-8")
        if feitas == 1:
            raise _Queda

    rodada = _rodada(_item("p1", CERTA), _item("p2", INVENTADA))
    with pytest.raises(_Queda):
        julgar_rodada(rodada, _Juiz(), ao_julgar=cair)
    parcial = carregar_rodada(arquivo)
    assert parcial.manifesto["juiz"]["completo"] is False
    with pytest.raises(ValueError, match="ainda não foi julgada"):
        sortear_amostra(parcial, {})
    juiz = _Juiz()
    completa = julgar_rodada(parcial, juiz)
    assert juiz.chamadas == 1
    assert completa.resumo == julgar_rodada(rodada, _Juiz()).resumo


def test_comparacao_recusa_regras_de_sustentacao_diferentes() -> None:
    rodada = _rodada(_item("p1", CERTA, INVENTADA), _item("p2", CERTA))
    exigente = julgar_rodada(rodada, _Juiz(), calibracao=_calibracao())
    with pytest.raises(RodadasIncompativeisError, match="exige sustentação"):
        comparar_rodadas(rodada, exigente)
    texto, _ = montar_relatorio(comparar_rodadas(exigente, exigente), "r")
    assert "nenhuma afirmação sem apoio" in texto
    assert "já corrigidas pelos erros do juiz" in texto
    assert "Resposta correta e sustentada" in texto

    so_indicio = julgar_rodada(rodada, _Juiz())
    texto, _ = montar_relatorio(comparar_rodadas(so_indicio, so_indicio), "r")
    assert "não entra em nenhum veredito" in texto
    assert "Resposta com todos os fatos" in texto
    comparacao = comparar_rodadas(so_indicio, julgar_rodada(rodada, _Juiz("outro")))
    assert "afirmacoes_sustentadas" not in {m.nome for m in comparacao.metricas}
    texto, _ = montar_relatorio(comparar_rodadas(rodada, so_indicio), "r")
    assert "não foi medida nas duas" in texto


def _populacao(tamanho: int, semente: int) -> list[tuple[float, bool]]:
    """Notas e verdade com sensibilidade 0,85 e especificidade 0,80 no corte 0,5."""
    sorteio = random.Random(semente)  # noqa: S311
    casos = []
    for _ in range(tamanho):
        verdade = sorteio.random() < 0.8
        passa = sorteio.random() < (0.85 if verdade else 0.20)
        casos.append((sorteio.uniform(0.5, 1) if passa else sorteio.uniform(0, 0.5), verdade))
    return casos


def _rotulo(sustentada: bool) -> Rotulo:
    return "sustentada" if sustentada else "nao_sustentada"


def _amostrar_populacao(casos: list[tuple[float, bool]]) -> tuple[Amostra, list[RegistroRotulo]]:
    afirmacoes = [Afirmacao(f"Afirmação {i} aqui", (), n, None) for i, (n, _) in enumerate(casos)]
    rodada = _rodada(_item("p1", *afirmacoes))
    juiz = {**descrever_juiz(_Juiz()), "completo": True, "aprovado": False}
    rodada = Rodada(rodada.manifesto | {"juiz": juiz}, rodada.resumo)
    amostra = sortear_amostra(rodada, {"p1": "Qual?"})
    ontem = (HOJE - timedelta(days=1)).isoformat()
    rotulos = [
        RegistroRotulo(i.id, _rotulo(casos[int(i.afirmacao.split()[1])][1]), ontem)
        for i in amostra.itens
    ]
    return amostra, rotulos


def test_pesos_desfazem_o_vies_da_amostra() -> None:
    """Na média de muitas amostras, a calibração recupera as taxas verdadeiras."""
    resultados = [calibrar(*_amostrar_populacao(_populacao(600, s))) for s in range(25)]
    assert np.mean([r.sensibilidade for r in resultados]) == pytest.approx(0.85, abs=0.02)
    assert np.mean([r.especificidade for r in resultados]) == pytest.approx(0.80, abs=0.04)
    cobertura = np.mean([r.youden_inferior <= 0.65 <= r.youden_superior for r in resultados])
    assert cobertura >= 0.88


def test_incerteza_inclui_as_que_nao_se_aplicam() -> None:
    """O erro padrão informado acompanha a variação real entre amostras."""
    sorteio = random.Random(7)  # noqa: S311
    resultados = []
    for semente in range(60):
        amostra, rotulos = _amostrar_populacao(_populacao(600, semente))
        trocados = [
            replace(r, rotulo="nao_se_aplica") if sorteio.random() < 0.4 else r for r in rotulos
        ]
        resultados.append(calibrar(amostra, trocados))
    real = np.std([r.sensibilidade for r in resultados])
    informado = np.mean([r.erro_sensibilidade for r in resultados])
    assert informado == pytest.approx(real, rel=0.25)


def test_faixas_acompanham_o_corte() -> None:
    """Com outro corte, só a primeira faixa é barrada, e a estimativa cai no intervalo."""
    casos = [(n / 400, n > 200) for n in range(400)]
    rodada = _rodada(
        _item("p1", *(Afirmacao(f"Frase {i}", (), n) for i, (n, _) in enumerate(casos)))
    )
    juiz = {**descrever_juiz(_Juiz()), "corte": 0.8, "completo": True}
    amostra = sortear_amostra(Rodada(rodada.manifesto | {"juiz": juiz}, rodada.resumo), {"p1": "?"})
    assert amostra.populacao == (320, 60, 20)
    rotulos = [RegistroRotulo(i.id, _rotulo(i.nota > 0.6), "2026-12-24") for i in amostra.itens]
    c = calibrar(amostra, rotulos)
    assert c.youden_inferior <= c.youden <= c.youden_superior


def test_amostra_e_cega_e_nao_sobrescreve(tmp_path: Path) -> None:
    amostra, _ = _amostrar_populacao(_populacao(400, 1))
    assert len(amostra.itens) == 120
    assert sum(amostra.populacao) == 400
    por_faixa = [sum(i.faixa == f for i in amostra.itens) for f in range(3)]
    assert por_faixa == [73, 24, 23]
    assert [i.faixa for i in amostra.itens] != sorted(i.faixa for i in amostra.itens)
    destino = tmp_path / "a.jsonl"
    gravar_amostra(amostra, destino)
    assert asdict(carregar_amostra(destino)) == asdict(amostra)
    with pytest.raises(FileExistsError):
        gravar_amostra(amostra, destino)
    destino.write_text("[]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="não é uma amostra"):
        carregar_amostra(destino)


def test_regra_de_aprovacao_exige_tudo() -> None:
    amostra, rotulos = _amostrar_populacao([(0.99, True)] * 200 + [(0.2, False)] * 200)
    sem_repetir = calibrar(amostra, rotulos)
    assert sem_repetir.youden == 1.0
    assert sem_repetir.youden_inferior < 1.0
    assert not sem_repetir.aprovado
    assert sem_repetir.pendencias == ("0 de 20 repetições em outro dia",)

    pendentes = listar_pendentes(amostra, rotulos, repetir=True, hoje=HOJE)
    assert len(pendentes) == 20
    primeiros: dict[str, Rotulo] = {r.id: r.rotulo for r in rotulos}
    repeticoes = [
        RegistroRotulo(i.id, primeiros[i.id], HOJE.isoformat(), repeticao=True) for i in pendentes
    ]
    aprovada = calibrar(amostra, [*rotulos, *repeticoes])
    assert aprovada.aprovado
    assert aprovada.kappa == 1.0
    assert listar_pendentes(amostra, [*rotulos, *repeticoes], repetir=True, hoje=HOJE) == []

    no_mesmo_dia = [replace(r, data=rotulos[0].data) for r in repeticoes]
    assert calibrar(amostra, [*rotulos, *no_mesmo_dia]).n_repeticoes == 0
    com_faixa_vazia = replace(amostra, populacao=(200, 50, 200))
    assert (
        "há uma faixa de notas sem nenhum rótulo" in calibrar(com_faixa_vazia, rotulos).pendencias
    )

    poucos = calibrar(amostra, rotulos[:50])
    assert "50 de 100 afirmações rotuladas" in poucos.pendencias
    trocados = [replace(r, rotulo=_rotulo(r.rotulo == "nao_sustentada")) for r in rotulos]
    assert "o juiz erra mais do que a regra permite" in calibrar(amostra, trocados).pendencias
    with pytest.raises(ValueError, match="Faltam rótulos"):
        calibrar(amostra, [])


def test_repeticao_so_vale_em_outro_dia() -> None:
    amostra, rotulos = _amostrar_populacao(_populacao(300, 2))
    de_hoje = [replace(r, data=HOJE.isoformat()) for r in rotulos]
    assert listar_pendentes(amostra, de_hoje, repetir=True, hoje=HOJE) == []
    fora = [replace(r, rotulo="nao_se_aplica") for r in rotulos]
    assert listar_pendentes(amostra, fora, repetir=True, hoje=HOJE) == []


def test_taxa_corrigida_por_calculo_manual() -> None:
    """Observado 0,69, sensibilidade 0,9 e especificidade 0,8: (0,69 + 0,8 − 1) / 0,7 = 0,7."""
    itens = [
        {"respostas": [{"afirmacoes": [{"sustentacao": 1.0 if i < 69 else 0.0}]}]}
        for i in range(100)
    ]
    taxa = corrigir_taxa(itens, 0.95, _calibracao().resumo())
    assert taxa is not None
    valor, inferior, superior = taxa
    assert valor == pytest.approx(0.7)
    assert inferior < 0.6 < 0.8 < superior
    assert corrigir_taxa([], 0.95, _calibracao().resumo()) is None


def test_comandos_do_julgamento_a_calibracao(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Percorre os quatro comandos; quem rotula não vê a nota do juiz."""
    dataset = tmp_path / "g.jsonl"
    linhas = [
        {"id": i, "category": "exata", "question": f"Pergunta {i}?", "answerable": True}
        for i in ("p1", "p2")
    ]
    dataset.write_text("\n".join(json.dumps(x) for x in linhas), encoding="utf-8")
    rodada = _rodada(_item("p1", CERTA, INVENTADA), _item("p2", CITA_ERRADO))
    rodada.manifesto["dataset"]["sha256"] = cli_juiz.hashlib.sha256(
        dataset.read_bytes()
    ).hexdigest()
    arquivo, amostra = tmp_path / "r.json", tmp_path / "a.jsonl"
    arquivo.write_text(serializar_rodada(rodada), encoding="utf-8")
    monkeypatch.setattr(cli_juiz, "OllamaJuiz", _Juiz)
    executar = CliRunner().invoke

    julgou = executar(cli.app, ["eval", "julgar", str(arquivo)])
    assert julgou.exit_code == 0, julgou.output
    assert "só indício" in julgou.output

    args = ["eval", "amostrar", str(arquivo), "--saida", str(amostra)]
    assert executar(cli.app, args).exit_code == 1
    args += ["--dataset", str(dataset)]
    assert executar(cli.app, args).exit_code == 0
    assert "já existe" in executar(cli.app, args).output

    # Tecla inválida mostra a ajuda, "v" volta e refaz, "q" sai com tudo salvo.
    primeira = executar(cli.app, ["eval", "rotular", str(amostra)], input="k\ns\nv\nn\nq\n")
    assert primeira.exit_code == 0, primeira.output
    assert "0.99" not in primeira.output
    assert "0.1" not in primeira.output
    assert [r.rotulo for r in carregar_rotulos(caminho_rotulos(amostra))] == ["nao_sustentada"]
    executar(cli.app, ["eval", "rotular", str(amostra)], input="s\nx\n")
    assert len(carregar_rotulos(caminho_rotulos(amostra))) == 3
    assert "Tudo rotulado" in executar(cli.app, ["eval", "rotular", str(amostra)]).output
    repetiu = executar(cli.app, ["eval", "rotular", str(amostra), "--repetir"])
    assert "outro dia" in repetiu.output

    calibracao = tmp_path / "c.json"
    args = ["eval", "calibrar", str(amostra), "--saida", str(calibracao)]
    calibrou = executar(cli.app, args)
    assert calibrou.exit_code == 0, calibrou.output
    assert "NÃO APROVADO: 2 de 100 afirmações rotuladas" in calibrou.output
    args = ["eval", "julgar", str(arquivo), "--calibracao", str(calibracao)]
    assert executar(cli.app, args).exit_code == 0
    assert carregar_rodada(arquivo).manifesto["juiz"]["aprovado"] is False


def test_rotulo_refeito_vale_o_ultimo(tmp_path: Path) -> None:
    destino = tmp_path / "a.rotulos.jsonl"
    gravar_rotulo(RegistroRotulo("a001", "sustentada", "2026-12-25"), destino)
    gravar_rotulo(RegistroRotulo("a001", "nao_sustentada", "2026-12-25"), destino)
    gravar_rotulo(RegistroRotulo("a001", "sustentada", "2026-12-26", repeticao=True), destino)
    assert [r.rotulo for r in carregar_rotulos(destino)] == ["nao_sustentada", "sustentada"]
    destino.write_text("{}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="ilegível"):
        carregar_rotulos(destino)


def test_item_da_amostra_nao_revela_origem_no_codigo() -> None:
    item = ItemAmostra("a001", "P?", "A.", (), 0.5, 1, "g1-sem_resposta-01")
    assert item.origem not in item.id
