"""Valida o conjunto público de avaliação: 24 notas e 160 perguntas."""

from collections import Counter
from collections.abc import Sequence
from pathlib import Path

import pytest

from tulioai.config import Settings
from tulioai.ingestion import gerar_chunks, parsear_nota
from tulioai.services.eval_service import (
    EvalItem,
    carregar_golden,
    contem_fato,
    normalizar_trecho,
)

PASTA = Path(__file__).parents[1] / "eval"
DISTRIBUICAO = {
    "exata": 40,
    "semantica": 40,
    "multi_hop": 24,
    "seguimento": 16,
    "sem_resposta": 40,
}
SUBTIPOS = {"assunto_ausente", "quase_presente", "premissa_falsa", "frase_vaga"}


def ler_corpus(pasta: Path) -> dict[str, list[str]]:
    """Devolve, por nota, o texto original seguido do texto de cada chunk."""
    cfg = Settings.model_construct()
    corpus = {}
    for caminho in sorted(pasta.glob("*.md")):
        texto = caminho.read_text(encoding="utf-8")
        chunks = gerar_chunks(parsear_nota(texto, caminho.name), cfg.chunk_size, cfg.chunk_overlap)
        corpus[caminho.name] = [texto, *(c.texto for c in chunks)]
    return corpus


def listar_problemas(itens: Sequence[EvalItem], corpus: dict[str, list[str]]) -> list[str]:
    """Aponta gabarito que não se sustenta nas notas."""
    problemas = []
    for item in itens:
        if not item.answerable:
            if item.subtipo not in SUBTIPOS:
                problemas.append(f"{item.id}: subtipo ausente ou inválido")
            continue
        if not item.evidencias or not item.expected_facts:
            problemas.append(f"{item.id}: faltam evidencias ou expected_facts")
        fontes = set()
        trechos = []
        for alternativas in item.evidencias:
            for alt in alternativas:
                fontes.add(alt.fonte)
                trechos.append(alt.trecho)
                texto, *chunks = corpus.get(alt.fonte, [""])
                if alt.trecho not in texto:
                    problemas.append(f"{item.id}: trecho não é literal em {alt.fonte}")
                elif not any(normalizar_trecho(alt.trecho) in normalizar_trecho(c) for c in chunks):
                    problemas.append(f"{item.id}: trecho não cabe inteiro em um chunk")
        if fontes != set(item.expected_sources):
            problemas.append(f"{item.id}: expected_sources difere das fontes das evidências")
        if item.category == "multi_hop" and len({ev[0].fonte for ev in item.evidencias}) < 2:
            problemas.append(f"{item.id}: multi_hop com evidência de uma nota só")
        apoio = " ".join(trechos)
        for fato in item.expected_facts:
            if not contem_fato(apoio, fato):
                problemas.append(f"{item.id}: fato {fato!r} não aparece nas evidências")
            if contem_fato(item.question, fato):
                problemas.append(f"{item.id}: fato {fato!r} já está na pergunta")
    return problemas


def test_conjunto_publico_tem_gabarito_sustentado() -> None:
    itens = carregar_golden(PASTA / "golden_corpus.jsonl")
    corpus = ler_corpus(PASTA / "corpus")

    assert len(corpus) == 24
    assert listar_problemas(itens, corpus) == []
    assert Counter(i.category for i in itens) == DISTRIBUICAO
    assert Counter(i.category for i in itens if i.parte == "teste") == {
        categoria: total // 2 for categoria, total in DISTRIBUICAO.items()
    }
    assert {i.subtipo for i in itens if not i.answerable} == SUBTIPOS
    # Toda nota sustenta ao menos uma pergunta em cada parte do conjunto.
    for parte in ("desenvolvimento", "teste"):
        usadas = {f for i in itens if i.parte == parte for f in i.expected_sources}
        assert usadas == set(corpus)


@pytest.mark.parametrize(
    ("trecho", "fato", "motivo"),
    [
        ("a capital é Brasília", "Brasília", "literal"),
        ("A capital do Brasil é Brasília.", "Goiânia", "não aparece"),
        ("A capital do Brasil é Brasília.", "capital", "já está na pergunta"),
    ],
)
def test_validador_aponta_gabarito_ruim(
    tmp_path: Path, trecho: str, fato: str, motivo: str
) -> None:
    (tmp_path / "n.md").write_text("# N\n\nA capital do Brasil é Brasília.\n", encoding="utf-8")
    golden = tmp_path / "g.jsonl"
    golden.write_text(
        '{"id": "x", "category": "exata", "question": "Qual é a capital?", "answerable": true, '
        f'"expected_sources": ["n.md"], "expected_facts": ["{fato}"], '
        f'"evidencias": [{{"fonte": "n.md", "trecho": "{trecho}"}}]}}\n',
        encoding="utf-8",
    )

    problemas = listar_problemas(carregar_golden(golden), ler_corpus(tmp_path))

    assert len(problemas) >= 1
    assert any(motivo in p for p in problemas)
