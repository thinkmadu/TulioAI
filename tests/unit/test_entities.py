from tulioai.core.entities import (
    Chunk,
    Documento,
    Fonte,
    Mensagem,
    Pergunta,
    Resposta,
    Sessao,
)


def test_pergunta_default_consulta() -> None:
    pergunta = Pergunta(texto="O que é Python?")
    assert pergunta.texto == "O que é Python?"
    assert pergunta.modo == "consulta"


def test_fonte_suporta_secao_trecho_e_score_none() -> None:
    fonte = Fonte(caminho="nota.md")
    assert fonte.secao is None
    assert fonte.trecho is None
    assert fonte.relevancia_score is None


def test_chunk_documento_resposta_mensagem_e_sessao() -> None:
    chunk = Chunk(texto="a", texto_contextual="nota > Seção\na", caminho="nota.md")
    doc = Documento(conteudo="a", caminho="nota.md", secao="Seção", score=0.8)
    fonte = Fonte(caminho="nota.md", secao="Seção", trecho="a", relevancia_score=0.8)
    resp = Resposta(texto="ok", fontes=[fonte], confianca=0.8)
    msg = Mensagem(role="assistant", content="ok", fontes=[fonte])
    sessao = Sessao(id="s1", titulo="Estudo", modo="socratico")

    assert chunk.indice == 0
    assert doc.chunks == []
    assert resp.absteve is False
    assert msg.fontes == [fonte]
    assert sessao.modo == "socratico"
