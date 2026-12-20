from tulioai.core.entities import Fonte, Resposta
from tulioai.core.rules import RegrasDeDominio


def test_validar_pergunta() -> None:
    assert RegrasDeDominio.validar_pergunta("") is False
    assert RegrasDeDominio.validar_pergunta("  ") is False
    assert RegrasDeDominio.validar_pergunta("oi") is False
    assert RegrasDeDominio.validar_pergunta("O que é VIF?") is True


def test_filtrar_fontes_ignora_score_none() -> None:
    fontes = [
        Fonte(caminho="a.md", relevancia_score=None),
        Fonte(caminho="b.md", relevancia_score=0.4),
        Fonte(caminho="c.md", relevancia_score=0.5),
        Fonte(caminho="d.md", relevancia_score=0.8),
    ]
    filtradas = RegrasDeDominio.filtrar_fontes_relevantes(fontes, threshold=0.5)
    assert [f.caminho for f in filtradas] == ["c.md", "d.md"]


def test_ordenar_fontes_score_none_por_ultimo() -> None:
    fontes = [
        Fonte(caminho="sem.md", relevancia_score=None),
        Fonte(caminho="baixa.md", relevancia_score=0.3),
        Fonte(caminho="alta.md", relevancia_score=0.9),
    ]
    ordenadas = RegrasDeDominio.ordenar_fontes_por_relevancia(fontes)
    assert [f.caminho for f in ordenadas] == ["alta.md", "baixa.md", "sem.md"]


def test_deduplicar_fontes_mantem_maior_score_por_arquivo_e_secao() -> None:
    fontes = [
        Fonte(caminho="a.md", secao="Intro", relevancia_score=None),
        Fonte(caminho="a.md", secao="Intro", relevancia_score=0.7),
        Fonte(caminho="a.md", secao="Intro", relevancia_score=0.5),
        Fonte(caminho="a.md", secao="Resumo", relevancia_score=0.6),
    ]
    unicas = RegrasDeDominio.deduplicar_fontes(fontes)
    assert [(f.caminho, f.secao, f.relevancia_score) for f in unicas] == [
        ("a.md", "Intro", 0.7),
        ("a.md", "Resumo", 0.6),
    ]


def test_calcular_confianca_sem_scores_retorna_zero() -> None:
    assert RegrasDeDominio.calcular_confianca_resposta([]) == 0.0
    assert (
        RegrasDeDominio.calcular_confianca_resposta([Fonte(caminho="a.md", relevancia_score=None)])
        == 0.0
    )


def test_calcular_confianca_ignora_none_e_limita_intervalo() -> None:
    fontes = [
        Fonte(caminho="a.md", relevancia_score=None),
        Fonte(caminho="b.md", relevancia_score=0.4),
        Fonte(caminho="c.md", relevancia_score=0.8),
    ]
    assert abs(RegrasDeDominio.calcular_confianca_resposta(fontes) - 0.6) < 1e-9
    assert (
        RegrasDeDominio.calcular_confianca_resposta([Fonte(caminho="x.md", relevancia_score=1.4)])
        == 1.0
    )


def test_deve_indicar_incerteza_null_safe_e_aceita_fonte_unica_forte() -> None:
    sem_fonte = Resposta(texto="Ex", confianca=0.9, fontes=[])
    assert RegrasDeDominio.deve_indicar_incerteza(sem_fonte) is True

    sem_confianca = Resposta(texto="Ex", confianca=None, fontes=[Fonte(caminho="a.md")])
    assert RegrasDeDominio.deve_indicar_incerteza(sem_confianca) is True

    baixa = Resposta(texto="Ex", confianca=0.59, fontes=[Fonte(caminho="a.md")])
    assert RegrasDeDominio.deve_indicar_incerteza(baixa) is True

    unica_forte = Resposta(
        texto="Ex",
        confianca=0.75,
        fontes=[Fonte(caminho="a.md", relevancia_score=0.75)],
    )
    assert RegrasDeDominio.deve_indicar_incerteza(unica_forte) is False


def test_limitar_tamanho_resposta() -> None:
    curta = "um dois tres"
    assert RegrasDeDominio.limitar_tamanho_resposta(curta, max_tokens=10) == curta
    assert RegrasDeDominio.limitar_tamanho_resposta(curta, max_tokens=0) == ""
    longa = " ".join(f"p{i}" for i in range(20))
    truncada = RegrasDeDominio.limitar_tamanho_resposta(longa, max_tokens=8)
    assert truncada == "p0 p1 p2 p3 p4 p5..."
