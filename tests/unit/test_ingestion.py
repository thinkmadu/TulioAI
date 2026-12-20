"""Testes unitários do pacote de ingestão (Spec 003)."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from tulioai.config import Settings
from tulioai.ingestion import (
    CaminhoInseguroError,
    LinkInterno,
    carregar_nota,
    gerar_chunks,
    listar_notas,
    parsear_nota,
    resolver_na_base,
)


def test_ca1_bloco_codigo_quatro_crases_preservado() -> None:
    """Bloco de 4 crases com 3 crases e comentários internos fica intacto."""
    md = "# Guia\n\n````markdown\n# nao e titulo\n```python\n# comentario\nx = 1\n```\n````\n\nFim."
    nota = parsear_nota(md, "guia.md")
    assert len(nota.blocos) == 2
    assert nota.blocos[0].tipo == "codigo"
    assert "```python\n# comentario\nx = 1\n```" in nota.blocos[0].texto
    assert nota.blocos[0].trilha == ("Guia",)
    assert nota.blocos[1].trilha == ("Guia",)


def test_ca2_formula_bloco_e_formula_sem_fechamento() -> None:
    """Fórmula com linha vazia e `#` vira bloco único; sem fechamento vira texto."""
    md = "# Cálculo\n\n$$\na = 1\n\n# comentario\nb = 2\n$$\n\nDepois."
    nota = parsear_nota(md, "calc.md")
    assert [b.tipo for b in nota.blocos] == ["formula", "texto"]
    assert "# comentario" in nota.blocos[0].texto
    assert nota.blocos[1].trilha == ("Cálculo",)

    aberta = parsear_nota("$$\nx = 1\nsem fechar", "aberta.md")
    assert [b.tipo for b in aberta.blocos] == ["texto"]
    assert aberta.blocos[0].texto.startswith("$$")


def test_ca3_trilha_pula_e_volta_e_deterministica() -> None:
    """Trilha acompanha saltos de nível, ignora títulos internos e é determinística."""
    md = (
        "# A\n\n> # Citado\n\n- # Em lista\n\n"
        "### C\n\nTexto C.\n\n#### D\n\nTexto D.\n\n## B\n\nTexto B."
    )
    nota_1 = parsear_nota(md, "trilha.md")
    nota_2 = parsear_nota(md, "trilha.md")
    assert [b.trilha for b in nota_1.blocos] == [
        ("A",),
        ("A",),
        ("A", "C"),
        ("A", "C", "D"),
        ("A", "B"),
    ]
    assert gerar_chunks(nota_1, 80, 10) == gerar_chunks(nota_2, 80, 10)


def test_ca4_overlap_texto_longo_e_nao_repete_indivisivel() -> None:
    """Overlap usa sufixo não vazio dentro do limite e nunca repete código."""
    corpo = "# Seção\n\n" + " ".join(f"palavra{i}" for i in range(35))
    chunks = gerar_chunks(parsear_nota(corpo, "longa.md"), chunk_size=60, chunk_overlap=20)
    assert len(chunks) >= 4
    for idx, chunk in enumerate(chunks):
        assert chunk.indice == idx
        assert len(chunk.texto) <= 60
        assert chunk.secao == "Seção"
        assert chunk.texto_contextual == f"longa.md > Seção\n\n{chunk.texto}"
        assert chunk.metadados["excede_limite"] is False
    for anterior, atual in zip(chunks, chunks[1:], strict=False):
        prefixos = [
            anterior.texto[-n:]
            for n in range(1, min(20, len(anterior.texto)) + 1)
            if atual.texto.startswith(anterior.texto[-n:])
        ]
        assert prefixos

    com_codigo = parsear_nota("# S\n\n```py\nvalor = 123456\n```\n\nTexto após código.", "c.md")
    partes = gerar_chunks(com_codigo, chunk_size=26, chunk_overlap=10)
    assert len(partes) == 2
    assert "valor = 123456" not in partes[1].texto


def test_ca5_sem_perda_com_overlap_zero() -> None:
    """Com overlap zero, toda palavra da fonte aparece na ordem original."""
    partes = [
        "Um parágrafo com várias palavras e [guia][g].",
        '[g]: guia.md "Guia completo"',
        "- item um\n- item dois",
        "Mais texto.",
        "[h]: fim.md",
    ]
    md = "# Um\n\n" + "\n\n".join(partes[:3]) + "\n\n---\n\n## Dois\n\n" + "\n\n".join(partes[3:])
    chunks = gerar_chunks(parsear_nota(md, "ordem.md"), chunk_size=28, chunk_overlap=0)
    assert " ".join(c.texto for c in chunks).split() == " ".join(partes).split()
    assert [c.secao for c in chunks][-1] == "Um > Dois"


def test_ca6_links_e_tags_ignorando_codigo_e_formula() -> None:
    """Extrai links válidos e tags na ordem, ignorando código, fórmula e URLs externas."""
    md = (
        "---\ntitle: Mapa\ntags: [Base, ia]\n---\n"
        "Veja [[Nota]], [[Alvo#Sec|Alias]], ![[Anexo]], [[#Topo]] e "
        "[Guia](dir/minha%20nota.md#parte) e [Web](https://exemplo.com/a.md).\n\n"
        "Tags: #IA #area/tema #12345.\n\n"
        "| Col |\n| --- |\n| [[Tab#A\\|Rotulo]] |\n\n"
        "Inline `[[nao]] #nao`.\n\n"
        "```\n[[bloco]] #bloco\n```\n\n"
        "$$\n[[math]] #math\n$$\n"
    )
    nota = parsear_nota(md, "mapa.md")
    assert nota.titulo == "Mapa"
    assert nota.tags == ("Base", "ia", "area/tema")
    assert nota.links == (
        LinkInterno(alvo="Nota"),
        LinkInterno(alvo="Alvo", ancora="Sec", alias="Alias"),
        LinkInterno(alvo="Anexo", embutido=True),
        LinkInterno(alvo="", ancora="Topo"),
        LinkInterno(alvo="dir/minha nota.md", ancora="parte", alias="Guia"),
        LinkInterno(alvo="Tab", ancora="A", alias="Rotulo"),
    )


def test_ca7_caminhos_inseguros_listagem_e_bom(tmp_path: Path) -> None:
    """Recusa escapes de caminho, filtra ocultos/symlinks e lê UTF-8 com BOM."""
    base = tmp_path / "cofre"
    base.mkdir()
    fora = tmp_path / "fora.md"
    fora.write_text("# Fora", encoding="utf-8")
    (base / "nota.md").write_bytes("\ufeff# Título\n\nConteúdo.".encode())
    (base / "sub").mkdir()
    (base / "sub" / "outra.md").write_text("Texto.", encoding="utf-8")
    (base / ".obsidian").mkdir()
    (base / ".obsidian" / "cfg.md").write_text("Oculto.", encoding="utf-8")
    (base / ".oculta.md").write_text("Oculto.", encoding="utf-8")
    (base / "link_interno.md").symlink_to(base / "nota.md")
    (base / "link_externo.md").symlink_to(fora)

    for ruim in ("../fora.md", str(fora), "link_externo.md"):
        with pytest.raises(CaminhoInseguroError):
            resolver_na_base(base, ruim)
        with pytest.raises(CaminhoInseguroError):
            carregar_nota(base, ruim)

    assert listar_notas(base) == [Path("nota.md"), Path("sub/outra.md")]
    with pytest.raises(FileNotFoundError):
        listar_notas(tmp_path / "inexistente")

    nota = carregar_nota(base, "nota.md")
    assert nota.caminho == "nota.md"
    assert nota.titulo == "Título"


def test_ca8_validacao_parametros_chunker_e_settings() -> None:
    """Recusa limites inválidos tanto em gerar_chunks quanto em Settings."""
    nota = parsear_nota("Texto.", "a.md")
    for tamanho, overlap in [(0, 0), (-5, 0), (50, -1), (50, 50), (50, 60)]:
        with pytest.raises(ValueError):
            gerar_chunks(nota, tamanho, overlap)
    for tamanho, overlap in [(0, 0), (50, -1), (50, 50)]:
        with pytest.raises(ValidationError):
            Settings(chunk_size=tamanho, chunk_overlap=overlap)


def test_bordas_nota_vazia_e_frontmatter() -> None:
    """Trata nota vazia, só frontmatter, YAML inválido e frontmatter não mapa."""
    vazia = parsear_nota("", "pasta/vazia.md")
    assert vazia.titulo == "vazia"
    assert vazia.blocos == ()
    assert gerar_chunks(vazia, 100, 10) == []

    so_fm = parsear_nota("---\ntitulo: Capa\ntags: alfa, beta\n---\n", "capa.md")
    assert so_fm.titulo == "Capa"
    assert so_fm.tags == ("alfa", "beta")
    assert gerar_chunks(so_fm, 100, 10) == []

    invalido = parsear_nota("---\nchave: [quebrado\n---\nCorpo.", "inv.md")
    assert invalido.frontmatter == {}
    assert [b.texto for b in invalido.blocos] == ["Corpo."]

    nao_mapa = parsear_nota("---\n- item\n---\nCorpo.", "lista.md")
    assert nao_mapa.frontmatter == {}
    assert [b.texto for b in nao_mapa.blocos] == ["Corpo."]


def test_bordas_codigo_e_palavra_maiores_que_chunk_size() -> None:
    """Mantém código gigante intacto com flag e fatia palavra maior que o limite."""
    bloco_codigo = "```python\n" + "x = 1\n" * 10 + "```"
    nota_cod = parsear_nota(bloco_codigo, "cod.md")
    chunks_cod = gerar_chunks(nota_cod, chunk_size=25, chunk_overlap=5)
    assert len(chunks_cod) == 1
    assert chunks_cod[0].texto == bloco_codigo
    assert chunks_cod[0].metadados["excede_limite"] is True

    palavra = "a" * 55
    chunks_pal = gerar_chunks(parsear_nota(palavra, "pal.md"), chunk_size=20, chunk_overlap=5)
    assert len(chunks_pal) == 3
    assert all(len(c.texto) <= 20 for c in chunks_pal)
    assert "".join(c.texto for c in chunks_pal) == palavra
    assert all(c.metadados["excede_limite"] is False for c in chunks_pal)


def test_formula_seguida_de_texto_na_mesma_linha_nao_engole_a_nota() -> None:
    """`$$a$$ é assim` é texto e não abre uma fórmula até o próximo `$$`."""
    nota = parsear_nota("$$a$$ é assim\n\n# Um\n\nTexto.\n\n$$\nx\n$$\n\n$$y$$", "f.md")
    assert [(b.tipo, b.trilha) for b in nota.blocos] == [
        ("texto", ()),
        ("texto", ("Um",)),
        ("formula", ("Um",)),
        ("formula", ("Um",)),
    ]


def test_data_inexistente_no_frontmatter_nao_derruba_a_leitura() -> None:
    """O YAML lança ValueError, e não YAMLError, para data que não existe."""
    nota = parsear_nota("---\ndata: 2026-02-30\n---\nCorpo.", "d.md")
    assert nota.frontmatter == {}
    assert [b.texto for b in nota.blocos] == ["Corpo."]


def test_link_interno_com_marcas_de_enfase() -> None:
    """Sublinhado e asterisco no alvo não são ênfase."""
    nota = parsear_nota("[[__init__]] e ![[a *b* c#x_y_|_z_]]", "l.md")
    assert nota.links == (
        LinkInterno(alvo="__init__"),
        LinkInterno(alvo="a *b* c", ancora="x_y_", alias="_z_", embutido=True),
    )


def test_formula_com_texto_depois_do_fechamento_nao_engole_a_nota() -> None:
    """A fórmula fecha na primeira linha com `$$`, mesmo com texto depois."""
    nota = parsear_nota("$$\nx\n$$ fim\n\n# Um\n\nTexto.\n\n$$\ny\n$$", "f.md")
    assert [(b.tipo, b.trilha) for b in nota.blocos] == [
        ("formula", ()),
        ("texto", ("Um",)),
        ("formula", ("Um",)),
    ]
