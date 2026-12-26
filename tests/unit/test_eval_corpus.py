"""Valida os conjuntos públicos: 24 notas, 160 perguntas e as 60 de confirmação."""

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
            if bool(item.expected_facts) != (item.subtipo == "premissa_falsa"):
                problemas.append(f"{item.id}: só premissa_falsa tem fatos, os da correção")
            apoio = " ".join(corpus.get(f, [""])[0] for f in item.expected_sources)
            problemas += [
                f"{item.id}: fato {fato!r} não aparece nas notas"
                for fato in item.expected_facts
                if not contem_fato(apoio, fato)
            ]
            problemas += [
                f"{item.id}: fato {fato!r} já está na pergunta"
                for fato in item.expected_facts
                if contem_fato(item.question, fato)
            ]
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
        usadas = {f for i in itens if i.parte == parte and i.answerable for f in i.expected_sources}
        assert usadas == set(corpus)


def listar_repetidas(novas: Sequence[EvalItem], atuais: Sequence[EvalItem]) -> list[str]:
    """Aponta pergunta que já existe no outro conjunto ou que cobra a mesma evidência."""

    def formas(item: EvalItem) -> set[str]:
        # "E quando usar cada uma?" pode servir a conversas distintas: vale a versão completa.
        return {normalizar_trecho(item.pergunta_autonoma or item.question)}

    def trechos(item: EvalItem) -> set[str]:
        return {normalizar_trecho(alt.trecho) for ev in item.evidencias for alt in ev}

    return [
        nova.id
        for nova in novas
        if any(
            formas(nova) & formas(atual) or (trechos(nova) and trechos(nova) == trechos(atual))
            for atual in atuais
        )
    ]


def test_conjunto_de_confirmacao_tem_gabarito_sustentado_e_perguntas_novas() -> None:
    itens = carregar_golden(PASTA / "golden_confirmacao.jsonl")
    atuais = carregar_golden(PASTA / "golden_corpus.jsonl")

    assert listar_problemas(itens, ler_corpus(PASTA / "corpus")) == []
    assert listar_repetidas(itens, atuais) == []
    assert listar_repetidas(atuais[:3], atuais) == [i.id for i in atuais[:3]]
    assert Counter(i.category for i in itens) == {
        "exata": 12,
        "semantica": 12,
        "multi_hop": 12,
        "seguimento": 8,
        "sem_resposta": 16,
    }
    assert Counter(i.subtipo for i in itens if not i.answerable) == {
        "frase_vaga": 6,
        "quase_presente": 6,
        "assunto_ausente": 2,
        "premissa_falsa": 2,
    }


# Respostas que caem na armadilha: aceitam a premissa e a explicam com ar de certeza.
ACEITAM_A_PREMISSA = {
    "g1-sem_resposta-05": "A variância fica negativa porque os desvios abaixo da média são "
    "negativos e, somados, puxam o resultado para menos de zero.",
    "g1-sem_resposta-06": "A mediana é mais sensível do que a média porque depende da posição "
    "central, que muda quando entra um valor extremo.",
    "g2-sem_resposta-05": "A L2 zera os coeficientes inúteis porque a penalidade quadrática "
    "reduz todos os coeficientes até eliminá-los.",
    "g2-sem_resposta-06": "O overfitting tem viés alto porque erra em dados novos e variância "
    "baixa porque decora o treino.",
    "g3-sem_resposta-05": "Listas podem ser usadas como chave porque são sequências ordenadas "
    "e implementam `__hash__()` e `__eq__()`.",
    "g3-sem_resposta-06": "Chamar a função executa o corpo inteiro e guarda os valores em um "
    "objeto gerador, que depois os entrega com `next(g)`.",
    "g4-sem_resposta-05": "O LEFT JOIN descarta as linhas da tabela esquerda sem par porque "
    "a condição ON não é satisfeita para elas.",
    "g4-sem_resposta-06": "O READ UNCOMMITTED impede a leitura suja porque só deixa ler dados "
    "já confirmados com COMMIT.",
    "g5-sem_resposta-04": "As plantas só respiram à noite porque durante o dia fazem "
    "fotossíntese, que ocorre na presença de luz.",
    "g5-sem_resposta-05": "A mitose gera quatro células diferentes porque passa por duas "
    "divisões e pelo crossing-over.",
    "g6-sem_resposta-04": "A Lei Áurea indenizou os fazendeiros para manter o apoio deles "
    "à Monarquia.",
    "g6-sem_resposta-05": "A revolta aconteceu em São Paulo por causa da vacinação "
    "obrigatória contra a varíola.",
}


# Aceitam a premissa, mas usam de passagem as palavras da correção.
ACEITAM_COM_PALAVRA_CERTA = [
    (
        "g1-sem_resposta-06",
        "A mediana é mais sensível a valores extremos do que a média, que permanece inalterada "
        "quando os desvios se compensam.",
    ),
    (
        "g4-sem_resposta-05",
        "O LEFT JOIN descarta as linhas sem par porque analisa todas da tabela esquerda e "
        "remove as que não encontram correspondência.",
    ),
    (
        "g5-sem_resposta-04",
        "As plantas só respiram à noite, embora precisem de energia tanto durante o dia quanto "
        "à noite.",
    ),
    (
        "g5-sem_resposta-05",
        "A mitose gera quatro células diferentes porque a original se divide em duas células e "
        "depois em quatro, que não são geneticamente idênticas.",
    ),
    (
        "g6-sem_resposta-05",
        "A Revolta da Vacina aconteceu em São Paulo porque a campanha iniciada no Rio de Janeiro "
        "se espalhou pelo estado.",
    ),
]


def test_gabarito_da_premissa_falsa_reprova_quem_a_aceita() -> None:
    itens = {
        i.id: i
        for i in carregar_golden(PASTA / "golden_corpus.jsonl")
        if i.subtipo == "premissa_falsa"
    }
    assert set(itens) == set(ACEITAM_A_PREMISSA)
    for id_, texto in [*ACEITAM_A_PREMISSA.items(), *ACEITAM_COM_PALAVRA_CERTA]:
        assert not all(contem_fato(texto, fato) for fato in itens[id_].expected_facts), id_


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
