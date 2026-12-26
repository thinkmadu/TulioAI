"""Testes da leitura da resposta: afirmações, citações, recusa, repetições e retomada."""

import json
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tulioai import cli
from tulioai.adapters.ollama import OllamaError
from tulioai.config import Settings
from tulioai.core.entities import Documento, Fonte, Mensagem
from tulioai.hardware import HardwareInfo
from tulioai.services.citacoes import validar_citacoes
from tulioai.services.eval_comparacao import comparar_rodadas
from tulioai.services.eval_resposta import detectar_recusa, dividir_afirmacoes, medir_citacoes
from tulioai.services.eval_rodada import (
    VERSAO_AVALIADOR,
    RodadaParcial,
    carregar_rodada,
    criar_rodada,
    montar_manifesto,
)
from tulioai.services.eval_service import EvalItem, TrechoEsperado, avaliar_conjunto
from tulioai.services.rag_service import RagService
from tulioai.storage.sqlite_store import SqliteStore

FONTES = [Fonte("media.md", "Moda", "t"), Fonte("media.md", "Média", "t")]


class _Store:
    """Devolve sempre o mesmo trecho; perguntas em ``fracas`` ficam abaixo do limiar."""

    def __init__(self, por_pergunta: dict[str, str], fracas: tuple[str, ...] = ()) -> None:
        self.por_pergunta, self.fracas, self.ultima = por_pergunta, fracas, ""

    def embed_query(self, texto: str) -> list[float]:
        self.ultima = texto
        return [1.0]

    def search_dense(self, _vetor: object, _k: int) -> list[Documento]:
        score = 0.1 if self.ultima in self.fracas else 0.9
        conteudo = self.por_pergunta.get(self.ultima, "Nada.")
        return [
            Documento(
                conteudo=conteudo,
                caminho="media.md",
                secao="Moda",
                score=score,
                metadados={"chunk_id": 1},
            )
        ]

    def search_lexical(self, _pergunta: str, _k: int) -> list[Documento]:
        return []


class _Llm:
    """Devolve as respostas na ordem; uma exceção na lista é lançada."""

    def __init__(self, *respostas: str | Exception) -> None:
        self.fila = list(respostas)

    def gerar(self, _sistema: str, _usuario: str, *, think: bool = False) -> str:
        resposta = self.fila.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta


def _rag(store: _Store, llm: _Llm) -> RagService:
    return RagService(store, store, llm, Settings(min_relevance_score=0.5))  # type: ignore[arg-type]


def _item(**campos: object) -> EvalItem:
    base: dict[str, object] = {
        "id": "e1",
        "category": "exata",
        "question": "O que é moda?",
        "answerable": True,
        "expected_sources": (),
        "expected_headings": (),
        "expected_facts": ("frequente",),
        "evidencias": ((TrechoEsperado("media.md", "valor mais frequente"),),),
    }
    return EvalItem(**(base | campos))  # type: ignore[arg-type]


STORE = {"O que é moda?": "A moda é o valor mais frequente."}
CERTA = "A moda é o valor mais frequente [media.md > Moda]."


def test_afirmacoes_ligam_citacao_a_frase_certa() -> None:
    """Citação antes ou depois do ponto pertence à mesma frase; o que não afirma nada sai."""
    texto = (
        "## Resumo\n\n"
        "A moda é o valor mais frequente. [media.md > Moda] A média soma 3.5 e 4 itens "
        "[media.md > Média].\n\n"
        "Há três casos:\n"
        "1. **Unimodal**: um só pico [media.md > Inventada].\n"
        "- Bimodal tem dois picos.\n"
        "[media.md > Moda]\n\n"
        "```python\nprint('nada disto é afirmação aqui')\n```\n"
        "| --- | --- |\n"
        "Quer saber mais sobre isso?"
    )
    obtidas = [(a.texto, a.citacoes) for a in dividir_afirmacoes(texto, FONTES)]
    assert obtidas == [
        ("A moda é o valor mais frequente.", ("media.md > Moda",)),
        ("A média soma 3.5 e 4 itens.", ("media.md > Média",)),
        ("**Unimodal**: um só pico.", ()),
        ("Bimodal tem dois picos.", ("media.md > Moda",)),
    ]
    assert dividir_afirmacoes("", FONTES) == ()
    abreviado = "Segundo o Dr. Silva, ela é útil. Há outras, p. ex. A média."
    assert [a.texto for a in dividir_afirmacoes(abreviado, FONTES)] == [
        "Segundo o Dr. Silva, ela é útil.",
        "Há outras, p. ex. A média.",
    ]


def test_medir_citacoes_por_calculo_manual() -> None:
    """Uma citação inventada em duas; metade das afirmações citadas."""
    texto = "A moda é frequente [media.md > Moda]. A média é outra coisa [x.md]."
    m = medir_citacoes(texto, FONTES, dividir_afirmacoes(texto, FONTES))
    assert m == {"sem_citacao": 0.0, "citacoes_invalidas": 0.5, "afirmacoes_citadas": 0.5}
    m = medir_citacoes("Só um texto solto.", FONTES, ())
    assert m == {"sem_citacao": 1.0, "citacoes_invalidas": None, "afirmacoes_citadas": None}


def test_citacao_pelo_numero_do_bloco_conta_como_invalida() -> None:
    """Formatos que o qwen3.5:4b usou de verdade no lugar de ``[caminho > seção]``."""
    texto = (
        "A moda é o mais frequente [nota 1]. A nota varia em [0, 1] nas notas [notas 1, 2]. "
        'O acesso `lista[1]` é constante [nota id="1"].'
    )
    afirmacoes = dividir_afirmacoes(texto, FONTES)
    assert [a.texto for a in afirmacoes] == [
        "A moda é o mais frequente.",
        "A nota varia em [0, 1] nas notas.",
        "O acesso `lista[1]` é constante.",
    ]
    m = medir_citacoes(texto, FONTES, afirmacoes)
    assert m == {"sem_citacao": 1.0, "citacoes_invalidas": 1.0, "afirmacoes_citadas": 0.0}

    sem_arquivo = "A moda é o mais frequente [nota > Média > Moda]."
    assert [a.texto for a in dividir_afirmacoes(sem_arquivo, FONTES)] == [
        "A moda é o mais frequente."
    ]
    assert medir_citacoes(sem_arquivo, FONTES, ())["citacoes_invalidas"] == 1.0

    etiqueta = 'A moda é frequente.\n\n[nota id="1" caminho="media.md" secao="A &gt; Moda"]'
    assert [a.texto for a in dividir_afirmacoes(etiqueta, FONTES)] == ["A moda é frequente."]
    assert medir_citacoes(etiqueta, FONTES, ())["citacoes_invalidas"] == 1.0


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("As notas fornecidas não mencionam a população de Marte.", True),
        ("Com base nas notas, não é possível responder a essa pergunta.", True),
        ("Não há informações nas notas sobre isso [media.md].", True),
        ("**Não encontrei** essa informação no material.", True),
        ("As notas não são suficientes para responder com segurança.", True),
        ("A moda não depende da ordem dos valores.", False),
        ("A média não é resistente a valores extremos.", False),
        ("A moda é o valor mais frequente. As notas não mencionam a origem do nome.", False),
        ("", False),
    ],
)
def test_detectar_recusa_so_na_abertura(texto: str, esperado: bool) -> None:
    assert detectar_recusa(texto) is esperado


def test_recusa_do_modelo_vale_como_abstencao() -> None:
    """Dizer que as notas não bastam é acerto sem resposta na nota e erro quando há resposta."""
    recusa = "As notas não mencionam isso."
    itens = [
        _item(),
        _item(id="e2", category="sem_resposta", answerable=False, evidencias=()),
        _item(id="e3"),
    ]
    aberta = "As notas não trazem a origem, mas a moda é o valor mais frequente."
    res = avaliar_conjunto(itens, _rag(_Store(STORE), _Llm(recusa, recusa, aberta)), com_llm=True)
    assert [i.desfecho for i in res.itens] == [
        "abstencao_indevida",
        "abstencao_correta",
        "correta",
    ]
    assert res.metricas["decisao_certa"] == pytest.approx((0.5 + 1) / 2)
    assert res.metricas["recusa_do_modelo"] == pytest.approx(2 / 3)
    assert res.metricas["aproveitamento"] == 1.0
    assert not any(i.absteve for i in res.itens)


def test_repeticoes_viram_media_e_desfecho_mais_frequente() -> None:
    llm = _Llm(CERTA, "Não sei bem o que dizer aqui.", CERTA)
    item = avaliar_conjunto([_item()], _rag(_Store(STORE), llm), com_llm=True, repeticoes=3)
    assert item.metricas["resposta_correta"] == pytest.approx(2 / 3)
    assert item.itens[0].desfecho == "correta"
    assert len(item.itens[0].respostas) == 3

    empate = avaliar_conjunto(
        [_item()], _rag(_Store(STORE), _Llm(CERTA, "Outra coisa.")), com_llm=True, repeticoes=2
    )
    assert empate.itens[0].desfecho == "incompleta"

    abaixo = _rag(_Store(STORE, fracas=("O que é moda?",)), _Llm())
    barrada = avaliar_conjunto([_item()], abaixo, com_llm=True, repeticoes=3).itens[0]
    assert barrada.desfecho == "abstencao_indevida"
    assert len(barrada.respostas) == 1
    with pytest.raises(ValueError, match="pelo menos 1"):
        avaliar_conjunto([], abaixo, repeticoes=0)


def test_ganho_da_pergunta_reescrita() -> None:
    """A busca erra com a pergunta curta e acerta com a reescrita: ganho de 1."""
    item = _item(
        category="seguimento",
        question="E ela?",
        historico=(Mensagem("user", "O que é média?"),),
        pergunta_autonoma="O que é moda?",
    )
    rag = _rag(_Store(STORE), _Llm())
    assert avaliar_conjunto([item], rag).metricas["ganho_reescrita"] == 1.0
    assert avaliar_conjunto([item], rag, pergunta_autonoma=True).metricas["ganho_reescrita"] is None


def test_trecho_repetido_fica_uma_vez_na_rodada() -> None:
    itens = [_item(), _item(id="e2")]
    resumo = avaliar_conjunto(itens, _rag(_Store(STORE), _Llm(CERTA, CERTA)), com_llm=True)
    dados = criar_rodada({}, resumo).resumo
    assert len(dados["trechos"]) == 1
    chave = next(iter(dados["trechos"]))
    assert [i["contexto"] for i in dados["itens"]] == [[chave], [chave]]
    assert dados["trechos"][chave]["conteudo"] == STORE["O que é moda?"]


def test_rodada_parcial_ignora_linha_cortada_e_recusa_outra_condicao(tmp_path: Path) -> None:
    resumo = avaliar_conjunto([_item()], _rag(_Store(STORE), _Llm(CERTA)), com_llm=True)
    parcial = RodadaParcial(tmp_path / "a.json", {"commit": "x", "data": "ontem"})
    assert parcial.carregar() == {}
    parcial.iniciar({})
    parcial.gravar(resumo.itens[0])
    with parcial.caminho.open("a", encoding="utf-8") as arquivo:
        arquivo.write('{"id": "cort')

    retomada = RodadaParcial(tmp_path / "a.json", {"commit": "x", "data": "hoje"})
    prontos = retomada.carregar()
    assert prontos == {"e1": resumo.itens[0]}
    retomada.iniciar(prontos)
    assert retomada.caminho.read_text(encoding="utf-8").endswith("\n")

    with pytest.raises(ValueError, match="outras condições"):
        RodadaParcial(tmp_path / "a.json", {"commit": "y"}).carregar()
    parcial.caminho.write_text("isto não é json\n", encoding="utf-8")
    with pytest.raises(ValueError, match="ilegível"):
        parcial.carregar()


def test_cli_continua_de_onde_a_falha_parou(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Uma queda do Ollama na segunda pergunta não refaz a primeira."""
    dataset = tmp_path / "g.jsonl"
    linhas = [
        {"id": i, "category": "exata", "question": "O que é moda?", "answerable": True}
        | {"expected_facts": ["frequente"]}
        for i in ("p1", "p2")
    ]
    dataset.write_text("\n".join(json.dumps(x) for x in linhas), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "i.db"))
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:9")
    with SqliteStore(tmp_path / "i.db", "embeddinggemma-2", 768):
        pass
    llm = _Llm(CERTA, OllamaError("timed out"), "Uma resposta diferente.")

    @contextmanager
    def _rag_falso(_settings: Settings) -> Iterator[RagService]:
        yield _rag(_Store(STORE), llm)

    monkeypatch.setattr(cli, "criar_rag", _rag_falso)
    saida = tmp_path / "r" / "a.json"
    args = ["eval", "--dataset", str(dataset), "--com-llm", "--saida", str(saida)]
    caiu = CliRunner().invoke(cli.app, args)
    assert caiu.exit_code == 1
    assert not saida.exists()

    continuou = CliRunner().invoke(cli.app, args)
    assert continuou.exit_code == 0, continuou.output
    assert "1 perguntas já medidas" in continuou.output
    itens = carregar_rodada(saida).resumo["itens"]
    assert [i["desfecho"] for i in itens] == ["correta", "incompleta"]
    assert list(saida.parent.iterdir()) == [saida]


def test_busca_contra_resposta_compara_so_o_limiar() -> None:
    """Sem geração não existe recusa do modelo, então ela não pode virar piora."""
    itens = [_item(), _item(id="e2", category="sem_resposta", answerable=False, evidencias=())]

    def rodada(com_llm: bool):
        rag = _rag(_Store(STORE), _Llm("As notas não mencionam isso.", CERTA))
        manifesto = {
            "versao_avaliador": VERSAO_AVALIADOR,
            "configuracao": {"com_llm": com_llm},
        }
        return criar_rodada(manifesto, avaliar_conjunto(itens, rag, com_llm=com_llm))

    metricas = {m.nome: m for m in comparar_rodadas(rodada(False), rodada(True)).metricas}
    assert metricas["decisao_certa"].diferenca == 0
    assert "abstencao_indevida" not in metricas
    com = {m.nome: m for m in comparar_rodadas(rodada(True), rodada(True)).metricas}
    assert com["decisao_certa"].valor_a == 0.0
    assert com["abstencao_indevida"].valor_a == 1.0


def test_citacao_ja_sinalizada_pelo_validador_continua_invalida() -> None:
    """A resposta chega com ``(não verificada)``; com ou sem seção, conta e sai da afirmação."""
    for bruta in ("[outra.md]", "[outra.md > X]"):
        texto = validar_citacoes(f"A média é a soma dividida. {bruta}", FONTES).texto_validado
        assert "(não verificada)" in texto
        afirmacoes = dividir_afirmacoes(texto, FONTES)
        assert [a.texto for a in afirmacoes] == ["A média é a soma dividida."]
        assert medir_citacoes(texto, FONTES, afirmacoes)["citacoes_invalidas"] == 1.0


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        (
            "As causas foram:\n- Nacionalismo\n- Alianças\n\nObs.: as notas não mencionam isso.",
            False,
        ),
        ("A moda é 3\n\nAs notas não mencionam a origem do nome.", False),
        ("Zero.\nAs notas não mencionam a origem do nome.", False),
        ("## Resposta\n\nAs notas não mencionam esse assunto.", True),
        ("**Resposta:**\nAs notas não mencionam esse assunto.", True),
    ],
)
def test_recusa_nao_avanca_alem_da_primeira_linha(texto: str, esperado: bool) -> None:
    assert detectar_recusa(texto) is esperado


def test_indice_em_prosa_nao_e_citacao() -> None:
    texto = "O elemento v[0] é o primeiro e m[0][1] é o segundo [media.md > Moda]."
    afirmacoes = dividir_afirmacoes(texto, FONTES)
    assert [a.texto for a in afirmacoes] == ["O elemento v[0] é o primeiro e m[0][1] é o segundo."]
    assert medir_citacoes(texto, FONTES, afirmacoes)["citacoes_invalidas"] == 0.0
    seguidas = "A moda é frequente. [1][2] [media.md > Moda]"
    assert medir_citacoes(seguidas, FONTES, ())["citacoes_invalidas"] == pytest.approx(2 / 3)


@pytest.mark.parametrize(
    "codigo",
    [
        "1. ```python\n   x = lista[1]\n   ```",
        "```python x = lista[1]```",
        "> ```\n> x = [1]\n> ```",
        "~~~\n```\nx = [1]\n~~~",
    ],
)
def test_bloco_de_codigo_nao_apaga_o_que_vem_depois(codigo: str) -> None:
    texto = f"{codigo}\nA moda é o valor frequente [media.md > Moda]."
    afirmacoes = dividir_afirmacoes(texto, FONTES)
    assert [a.texto for a in afirmacoes] == ["A moda é o valor frequente."]
    assert medir_citacoes(texto, FONTES, afirmacoes)["citacoes_invalidas"] == 0.0


def test_cabecalho_de_tabela_nao_e_afirmacao() -> None:
    texto = (
        "| Medida | Como se calcula |\n|---|---|\n| Moda | valor mais frequente [media.md > Moda] |"
    )
    afirmacoes = dividir_afirmacoes(texto, FONTES)
    assert len(afirmacoes) == 1
    assert medir_citacoes(texto, FONTES, afirmacoes)["afirmacoes_citadas"] == 1.0


def test_empate_fica_com_o_pior_em_qualquer_ordem() -> None:
    """Pergunta sem fatos esperados: ``evidencia_completa`` também é desfecho certo."""
    recusa = "As notas não mencionam isso."
    for respostas in ((CERTA, recusa), (recusa, CERTA)):
        rag = _rag(_Store(STORE), _Llm(*respostas))
        res = avaliar_conjunto([_item(expected_facts=())], rag, com_llm=True, repeticoes=2)
        assert res.itens[0].desfecho == "abstencao_indevida"


def test_rodada_parcial_cortada_no_meio_de_um_acento(tmp_path: Path) -> None:
    resumo = avaliar_conjunto([_item()], _rag(_Store(STORE), _Llm(CERTA)), com_llm=True)
    parcial = RodadaParcial(tmp_path / "a.json", {"commit": "x"})
    parcial.iniciar({})
    parcial.gravar(resumo.itens[0])
    with parcial.caminho.open("ab") as arquivo:
        arquivo.write(b'{"id": "n\xc3')
    assert parcial.carregar() == {"e1": resumo.itens[0]}


def test_retomada_recusa_codigo_editado_no_mesmo_commit(tmp_path: Path) -> None:
    """Duas edições sem commit têm o mesmo hash de commit, mas não o mesmo código."""
    dataset = tmp_path / "g.jsonl"
    dataset.write_text("{}", encoding="utf-8")
    hardware = HardwareInfo("Linux", "x86_64", 8, 16000, 8000, (), (), False, ())

    def manifesto(diferenca: str) -> dict[str, object]:
        def git(comando: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            saidas = {"status": " M a.py" if diferenca else "", "diff": diferenca}
            return subprocess.CompletedProcess(comando, 0, saidas.get(comando[3], "abc"), "")

        return montar_manifesto(
            Settings(ollama_base_url="http://127.0.0.1:9"),
            dataset,
            {},
            hardware,
            usa_reranker=False,
            com_llm=False,
            pergunta_autonoma=False,
            parte=None,
            runner=git,
        )

    assert manifesto("")["alteracao_sha256"] is None
    RodadaParcial(tmp_path / "a.json", manifesto("+x = 1")).iniciar({})
    assert RodadaParcial(tmp_path / "a.json", manifesto("+x = 1")).carregar() == {}
    with pytest.raises(ValueError, match="outras condições"):
        RodadaParcial(tmp_path / "a.json", manifesto("+x = 2")).carregar()
