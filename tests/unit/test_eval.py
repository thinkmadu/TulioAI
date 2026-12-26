"""Testes unitários do avaliador offline e do comando tulioai eval."""

import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from tulioai import cli
from tulioai.config import Settings
from tulioai.core.entities import Documento, Mensagem
from tulioai.hardware import HardwareInfo
from tulioai.ingestion import gerar_chunks, parsear_nota
from tulioai.services import eval_rodada
from tulioai.services.eval_rodada import (
    carregar_rodada,
    criar_rodada,
    montar_manifesto,
    serializar_rodada,
)
from tulioai.services.eval_service import (
    EvalItem,
    TrechoEsperado,
    _calcular_cobertura_factual,
    avaliar_conjunto,
    calcular_auroc,
    carregar_golden,
    contem_fato,
    formatar_relatorio_eval,
)
from tulioai.services.rag_service import MENSAGEM_ABSTENCAO, RagService
from tulioai.storage.sqlite_store import SqliteStore

RAIZ = Path(__file__).resolve().parents[2]


class _StorePorPergunta:
    """Store falso que associa busca densa ao texto da última consulta vetorizada."""

    def __init__(self, denso: dict[str, list[Documento]], lexical: dict[str, list[Documento]]):
        self._denso = denso
        self._lexical = lexical
        self.ultima = ""

    def search_dense(self, query_vector: Sequence[float], k: int) -> list[Documento]:
        return list(self._denso.get(self.ultima, [])[:k])

    def search_lexical(self, query: str, k: int) -> list[Documento]:
        return list(self._lexical.get(query, [])[:k])


class _EmbedderRastreador:
    def __init__(self, store: _StorePorPergunta) -> None:
        self._store = store
        self.chamadas = 0

    def embed_query(self, texto: str) -> list[float]:
        self._store.ultima = texto
        self.chamadas += 1
        return [1.0, 0.0]

    def embed_documents(self, textos: Sequence[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in textos]


class _FakeLLM:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def gerar(self, sistema: str, usuario: str, *, think: bool = False) -> str:
        self.prompts.append(usuario)
        return "Python foi criado por Guido van Rossum em 1991, com funcao def."

    def gerar_stream(self, sistema: str, usuario: str, *, think: bool = False) -> Iterator[str]:
        return iter([self.gerar(sistema, usuario, think=think)])


def _rag(store: _StorePorPergunta, cfg: Settings) -> tuple[RagService, _EmbedderRastreador]:
    embedder = _EmbedderRastreador(store)
    return RagService(store, embedder, _FakeLLM(), cfg), embedder  # type: ignore[arg-type]


def _doc(chunk_id: int, caminho: str, score: float, conteudo: str = "") -> Documento:
    return Documento(
        conteudo=conteudo or f"trecho {caminho}",
        caminho=caminho,
        secao="Intro",
        score=score,
        metadados={"chunk_id": chunk_id},
    )


def test_carregar_golden_publico_e_validar_schema(tmp_path: Path) -> None:
    """CA-5: carrega tests/eval/golden_public.jsonl e rejeita JSONL malformado."""
    itens = carregar_golden(RAIZ / "tests" / "eval" / "golden_public.jsonl")
    assert len(itens) == 12
    assert sum(1 for item in itens if not item.answerable) == 3

    invalido = tmp_path / "ruim.jsonl"
    invalido.write_text('{"id": "1", "category": "desconhecida"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="categoria inválida"):
        carregar_golden(invalido)

    incompat = tmp_path / "incompat.jsonl"
    incompat.write_text(
        json.dumps(
            {
                "id": "x1",
                "category": "sem_resposta",
                "question": "Pergunta?",
                "answerable": True,
                "expected_sources": [],
                "expected_headings": [],
                "expected_facts": [],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="incompatível"):
        carregar_golden(incompat)

    vazio = tmp_path / "vazio.jsonl"
    vazio.write_text(
        json.dumps(
            {
                "id": "x2",
                "category": "exata",
                "question": "Pergunta?",
                "answerable": True,
                "expected_sources": ["a.md"],
                "expected_headings": [],
                "expected_facts": [""],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="string vazia"):
        carregar_golden(vazio)


def test_avaliar_conjunto_metricas_recuperacao_e_cobertura() -> None:
    """Mede recall de nota, decisão de abster e cobertura factual sem acentos."""
    itens = [
        EvalItem(
            id="q1",
            category="exata",
            question="Quem criou Python?",
            answerable=True,
            expected_sources=("python_basico.md",),
            expected_headings=("O que é Python?",),
            expected_facts=("Guido van Rossum", "função def"),
        ),
        EvalItem(
            id="q2",
            category="multi_hop",
            question="Como A liga B?",
            answerable=True,
            expected_sources=("a.md", "b.md"),
            expected_headings=(),
            expected_facts=(),
        ),
        EvalItem(
            id="q3",
            category="sem_resposta",
            question="Qual a capital de Marte?",
            answerable=False,
            expected_sources=(),
            expected_headings=(),
            expected_facts=(),
        ),
    ]
    denso = {
        "Quem criou Python?": [
            _doc(1, "outro.md", 0.9),
            _doc(2, "notas/python_basico.md", 0.8),
        ],
        "Como A liga B?": [
            _doc(3, "a.md", 0.85),
            _doc(4, "c.md", 0.70),
        ],
        "Qual a capital de Marte?": [_doc(5, "x.md", 0.10)],
    }
    store = _StorePorPergunta(denso, {})
    rag, embedder = _rag(store, Settings(min_relevance_score=0.35))

    res_rec = avaliar_conjunto(itens, rag)
    assert res_rec.metricas["recall_fonte"] == pytest.approx(0.75)  # (1.0 + 0.5) / 2
    assert res_rec.metricas["decisao_certa"] == pytest.approx(1.0)
    assert res_rec.metricas["cobertura_factual"] is None
    # CA-3: sem evidências anotadas, a métrica fica ausente, não zero.
    assert res_rec.metricas["evidencia_completa"] is None

    res_llm = avaliar_conjunto(itens, rag, com_llm=True)
    assert res_llm.metricas["cobertura_factual"] == pytest.approx(1.0)
    assert res_llm.itens[2].resposta == MENSAGEM_ABSTENCAO
    # Com llm, cada item é recuperado exatamente uma vez (sem duplicar busca/embedding).
    assert embedder.chamadas == len(itens) * 2
    texto = formatar_relatorio_eval(res_llm)
    assert "Recall de nota: 0.750" in texto
    assert "Cobertura factual: 1.000" in texto


def _item(**campos: object) -> EvalItem:
    base: dict[str, object] = {
        "id": "e1",
        "category": "exata",
        "question": "Qual é?",
        "answerable": True,
        "expected_sources": (),
        "expected_headings": (),
        "expected_facts": (),
    }
    return EvalItem(**(base | campos))  # type: ignore[arg-type]


def _evidencia(fonte: str, *trechos: str) -> tuple[TrechoEsperado, ...]:
    return tuple(TrechoEsperado(fonte=fonte, trecho=t) for t in trechos)


def test_evidencia_ignora_marcacao_e_exige_a_nota_certa() -> None:
    """A evidência casa apesar de Markdown e quebra de linha, mas só na nota esperada."""
    docs = [
        _doc(1, "outra.md", 0.95, "A média é sensível a valores extremos."),
        _doc(2, "media.md", 0.90, "A **média** é\nsensível a `valores` extremos."),
        _doc(3, "media.md", 0.85, "Nada aqui."),
        _doc(4, "media.md", 0.80, "A mediana resiste."),
    ]
    item = _item(
        evidencias=(
            _evidencia("media.md", "média é sensível a valores extremos"),
            _evidencia("media.md", "forma que não existe", "mediana resiste"),
        )
    )
    rag, _ = _rag(_StorePorPergunta({"Qual é?": docs}, {}), Settings())
    m = avaliar_conjunto([item], rag).metricas
    assert m["evidencia_completa"] == 1.0
    assert m["evidencia_mrr"] == pytest.approx(0.5)
    assert m["precisao_contexto"] == pytest.approx(0.5)

    rag_curto, _ = _rag(_StorePorPergunta({"Qual é?": docs}, {}), Settings(top_k_rerank=2))
    m = avaliar_conjunto([item], rag_curto).metricas
    assert m["evidencia_completa"] == 0.0
    assert m["evidencia_recall"] == pytest.approx(0.5)


def test_evidencia_perdida_no_corte_de_tamanho() -> None:
    """Trecho recuperado que não cabe no contexto conta como perda do corte."""
    docs = [
        _doc(1, "a.md", 0.9, "palavra " * 400),
        _doc(2, "a.md", 0.8, "o fato procurado"),
    ]
    rag, _ = _rag(
        _StorePorPergunta({"Qual é?": docs}, {}), Settings(context_window=1400, max_new_tokens=768)
    )
    item = _item(evidencias=(_evidencia("a.md", "o fato procurado"),))
    m = avaliar_conjunto([item], rag).metricas
    assert m["evidencia_completa"] == 0.0
    assert m["evidencia_perdida_no_corte"] == 1.0


def test_abstencao_indevida_nao_conta_como_erro_de_busca() -> None:
    """CA-2: abaixo do limiar, a busca é medida e o erro vai para a decisão."""
    denso = {"Qual é?": [_doc(1, "a.md", 0.5, "o fato")], "Não há?": [_doc(2, "a.md", 0.9)]}
    itens = [
        _item(evidencias=(_evidencia("a.md", "o fato"),), expected_facts=("def",)),
        _item(id="e2", category="sem_resposta", question="Não há?", answerable=False),
    ]
    rag, _ = _rag(_StorePorPergunta(denso, {}), Settings(min_relevance_score=0.7))
    res = avaliar_conjunto(itens, rag, com_llm=True)
    assert res.metricas["evidencia_completa"] == 1.0
    assert res.metricas["abstencao_indevida"] == 1.0
    assert res.metricas["resposta_indevida"] == 1.0
    assert res.metricas["decisao_certa"] == 0.0
    assert res.metricas["cobertura_factual"] == 0.0
    assert res.metricas["auroc_abstencao"] == 0.0


def test_seguimento_usa_historico_ou_pergunta_autonoma() -> None:
    """A pergunta reescrita substitui a original e dispensa o histórico."""
    item = _item(
        category="seguimento",
        question="E ela?",
        historico=(Mensagem("user", "O que é média?"), Mensagem("assistant", "É a soma.")),
        pergunta_autonoma="E a mediana?",
    )
    store = _StorePorPergunta(
        {"E ela?": [_doc(1, "a.md", 0.9)], "E a mediana?": [_doc(2, "b.md", 0.9)]}, {}
    )
    llm = _FakeLLM()
    rag = RagService(store, _EmbedderRastreador(store), llm, Settings())  # type: ignore[arg-type]
    assert avaliar_conjunto([item], rag, com_llm=True).itens[0].chunks == (1,)
    res = avaliar_conjunto([item], rag, com_llm=True, pergunta_autonoma=True)
    assert res.itens[0].chunks == (2,)
    assert "O que é média?" in llm.prompts[0]
    assert "O que é média?" not in llm.prompts[1]


def test_auroc_por_calculo_manual() -> None:
    """Quatro pares: dois acertos, um empate e um erro dão 2,5/4."""
    assert calcular_auroc([0.9, 0.6], [0.6, 0.7]) == pytest.approx(2.5 / 4)
    assert calcular_auroc([], [0.1]) is None


@pytest.mark.parametrize(
    ("campos", "erro"),
    [
        ({"evidencias": [{"fonte": "a.md", "trecho": "x" * 201}]}, "passa de 200"),
        ({"evidencias": [{"fonte": "", "trecho": "x"}]}, "sem 'fonte'"),
        ({"evidencias": [{"fonte": "a.md", "trecho": "**"}]}, "sem 'trecho'"),
        ({"evidencias": [[]]}, "evidência vazia"),
        ({"category": "seguimento"}, "exige 'historico'"),
        ({"parte": "treino"}, "parte inválida"),
        ({"historico": [{"role": "system", "content": "x"}]}, "mensagem inválida"),
        ({"expected_facts": [[]]}, "expected_facts"),
        (
            {
                "category": "sem_resposta",
                "answerable": False,
                "evidencias": [{"fonte": "a.md", "trecho": "x"}],
            },
            "não pode ter 'evidencias'",
        ),
    ],
)
def test_schema_novo_recusa_linha_invalida(
    tmp_path: Path, campos: dict[str, object], erro: str
) -> None:
    """Campo novo inválido é recusado com o motivo."""
    base = {"id": "1", "category": "exata", "question": "Qual é?", "answerable": True}
    arquivo = tmp_path / "g.jsonl"
    arquivo.write_text(json.dumps(base | campos) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match=erro):
        carregar_golden(arquivo)


def test_manifesto_sem_caminho_pessoal_e_rodada_ida_e_volta(tmp_path: Path) -> None:
    """O manifesto não expõe caminhos do computador e a rodada sobrevive ao JSON."""
    dataset = tmp_path / "g.jsonl"
    dataset.write_text("{}", encoding="utf-8")
    cfg = Settings(
        db_path=tmp_path / "privado.db",
        knowledge_base_path=tmp_path,
        ollama_base_url="http://127.0.0.1:9",
    )
    hardware = HardwareInfo("Linux", "x86_64", 8, 16000, 8000, (), (), False, ())

    def _manifesto(notas: dict[str, str]) -> dict[str, object]:
        return montar_manifesto(
            cfg,
            dataset,
            notas,
            hardware,
            usa_reranker=False,
            com_llm=False,
            pergunta_autonoma=False,
            parte=None,
        )

    manifesto = _manifesto({"a.md": "1", "b.md": "2"})
    assert str(tmp_path) not in json.dumps(manifesto)
    assert manifesto["modelos"] == {"embeddinggemma-2": None}
    assert manifesto["corpus"] == _manifesto({"b.md": "2", "a.md": "1"})["corpus"]
    assert manifesto["corpus"] != _manifesto({"a.md": "1", "b.md": "3"})["corpus"]

    rag, _ = _rag(_StorePorPergunta({"Qual é?": [_doc(1, "a.md", 0.9)]}, {}), Settings())
    rodada = criar_rodada(manifesto, avaliar_conjunto([_item()], rag))
    arquivo = tmp_path / "r.json"
    arquivo.write_text(serializar_rodada(rodada), encoding="utf-8")
    assert serializar_rodada(carregar_rodada(arquivo)) == arquivo.read_text(encoding="utf-8")
    for invalido in ("[]", '{"manifesto": [], "resumo": [["a", 1]]}'):
        arquivo.write_text(invalido, encoding="utf-8")
        with pytest.raises(ValueError, match="não é uma rodada"):
            carregar_rodada(arquivo)


def test_cli_eval_com_dubles_e_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """CA-6: tulioai eval aceita --dataset, --sem-reranker, --parte, --saida e --json sem rede."""
    dataset = tmp_path / "mini.jsonl"
    linhas = [
        {
            "id": f"t{n}",
            "category": "exata",
            "question": "Quem criou Python?",
            "answerable": True,
            "expected_sources": ["python_basico.md"],
            "parte": parte,
        }
        for n, parte in enumerate(("desenvolvimento", "teste"))
    ]
    dataset.write_text("\n".join(json.dumps(x) for x in linhas), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "idx.db"))
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:9")
    runner = CliRunner()
    sem_indice = runner.invoke(cli.app, ["eval", "--dataset", str(dataset)])
    assert sem_indice.exit_code == 1
    assert not (tmp_path / "idx.db").exists()
    with SqliteStore(tmp_path / "idx.db", "embeddinggemma-2", 768):
        pass
    store = _StorePorPergunta({"Quem criou Python?": [_doc(1, "python_basico.md", 0.9)]}, {})

    @contextmanager
    def _rag_falso(settings: Settings) -> Iterator[RagService]:
        assert settings.reranker_enabled is False
        yield _rag(store, settings)[0]

    monkeypatch.setattr(cli, "criar_rag", _rag_falso)
    saida = tmp_path / "rodadas" / "a.json"
    args = ["eval", "--dataset", str(dataset), "--sem-reranker", "--parte", "teste"]
    res = runner.invoke(cli.app, [*args, "--saida", str(saida), "--json"])
    assert res.exit_code == 0, res.output
    dados = json.loads(res.output)
    assert dados == json.loads(saida.read_text(encoding="utf-8"))
    assert [i["id"] for i in dados["resumo"]["itens"]] == ["t1"]
    assert dados["resumo"]["metricas"]["recall_fonte"] == pytest.approx(1.0)
    assert dados["manifesto"]["configuracao"]["usa_reranker"] is False

    vazio = runner.invoke(cli.app, [*args[:-1], "inexistente"])
    assert vazio.exit_code == 1
    assert "Nenhuma pergunta" in vazio.output

    with SqliteStore(tmp_path / "idx.db", "embeddinggemma-2", 768) as real:
        nota = parsear_nota("# T\n\ntexto", "a.md")
        chunks = gerar_chunks(nota, 1000, 200)
        real.gravar_nota(nota, chunks, [[[1.0] + [0.0] * 767]], sha256="x", assinatura="1:9:9")
    defasado = runner.invoke(cli.app, args)
    assert defasado.exit_code == 1
    assert "outro tamanho de chunk" in defasado.output


@pytest.mark.parametrize(
    ("corpo", "esperado"),
    [
        ({"models": [{"name": "embeddinggemma-2:latest", "digest": "abc"}]}, "abc"),
        ({"models": None}, None),
        ({"models": ["x"]}, None),
    ],
)
def test_digests_do_ollama(
    monkeypatch: pytest.MonkeyPatch, corpo: dict[str, object], esperado: str | None
) -> None:
    cliente = httpx.Client(
        base_url="http://teste",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=corpo)),
    )
    monkeypatch.setattr(eval_rodada, "criar_cliente_ollama", lambda *_: cliente)

    assert eval_rodada._consultar_digests(Settings(), usar_llm=False) == {
        "embeddinggemma-2": esperado
    }


def test_fonte_respeita_pasta_e_auroc_conta_busca_vazia() -> None:
    doc = _doc(1, "redes/resumo.md", 0.9, "o fato")
    rag, _ = _rag(_StorePorPergunta({"Qual é?": [doc], "Não há?": [doc]}, {}), Settings())
    certa = _item(id="a", expected_sources=("resumo.md",))
    errada = _item(id="b", expected_sources=("estatistica/resumo.md",))
    vazia = _item(id="c", question="Sumiu?")
    negativa = _item(id="d", category="sem_resposta", question="Não há?", answerable=False)

    resumo = avaliar_conjunto([certa, errada, vazia, negativa], rag)

    assert [i.metricas.get("recall_fonte") for i in resumo.itens[:2]] == [1.0, 0.0]
    # Dois empates (0,5 cada) e uma respondível sem candidatos, abaixo da negativa.
    assert resumo.metricas["auroc_abstencao"] == pytest.approx(1 / 3)


def test_auroc_sem_nota_ignora_o_que_nenhum_limiar_separa() -> None:
    docs = {
        p: [_doc(1, "a.md", s, "x")] for p, s in (("Tem?", 0.8), ("Fora?", 0.5), ("Fale?", 0.9))
    }
    rag, _ = _rag(_StorePorPergunta(docs, {}), Settings())
    itens = [
        _item(id="a", question="Tem?"),
        _item(
            id="b",
            category="sem_resposta",
            question="Fora?",
            answerable=False,
            subtipo="assunto_ausente",
        ),
        _item(
            id="c",
            category="sem_resposta",
            question="Fale?",
            answerable=False,
            subtipo="frase_vaga",
        ),
    ]
    metricas = avaliar_conjunto(itens, rag).metricas

    assert (metricas["auroc_abstencao"], metricas["auroc_sem_nota"]) == (0.5, 1.0)


@pytest.mark.parametrize(
    ("texto", "fato", "esperado"),
    [
        ("Foi proposta em 1961.", "1", False),
        ("O valor é 1,5.", "1", False),
        ("O valor é 0,5.", "5", False),
        ("São 5 ou 10 partições.", "5", True),
        ("Há alguma exceção.", "uma", False),
        ("As entradas chegam ordenadas.", "ordenad", True),
        ("O saldo é de **2** `ATP`.", "2 ATP", True),
        ("Use d.get(k, 0).", "get(", True),
        ("Custa O(n).", ("linear", "O(n)"), True),
    ],
)
def test_fato_nao_casa_no_meio_de_palavra_ou_numero(
    texto: str, fato: str | tuple[str, ...], esperado: bool
) -> None:
    assert contem_fato(texto, fato) is esperado


def test_titulo_na_citacao_nao_conta_como_fato() -> None:
    texto = "Não sei explicar [bd.md > Índice Hash]."
    assert _calcular_cobertura_factual(texto, ["Hash"]) == 0.0
