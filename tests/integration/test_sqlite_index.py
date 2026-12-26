"""Testes de integração do armazenamento SQLite e da indexação incremental."""

import json
import math
import sqlite3
from collections.abc import Sequence
from pathlib import Path

import pytest
import sqlite_vec
from typer.testing import CliRunner

from tulioai import cli
from tulioai.core.entities import Chunk
from tulioai.ingestion import gerar_chunks, parsear_nota
from tulioai.services import BaseDivergenteError, indexar_base, textos_para_embedding
from tulioai.storage import IndiceIncompativelError, SqliteStore
from tulioai.storage.sqlite_store import ler_base_indexada


class EmbedderFalso:
    """Embedder determinístico para testes de integração."""

    def __init__(
        self,
        *,
        falhar_na_chamada: int | None = None,
        truncar_resposta: bool = False,
    ) -> None:
        self.textos: list[str] = []
        self.chamadas = 0
        self.falhar_na_chamada = falhar_na_chamada
        self.truncar_resposta = truncar_resposta

    def _vetor(self, texto: str) -> list[float]:
        baixo = texto.lower()
        if "alfa" in baixo:
            return [1.0, 0.0, 0.0, 0.0]
        if "beta" in baixo:
            return [0.6, 0.8, 0.0, 0.0]
        if "gama" in baixo:
            return [0.0, 0.0, 1.0, 0.0]
        if "omega" in baixo:
            return [0.0, 1.0, 0.0, 0.0]
        return [0.0, 0.0, 0.0, 1.0]

    def embed_query(self, texto: str) -> list[float]:
        return self._vetor(texto)

    def embed_documents(self, textos: Sequence[str]) -> list[list[float]]:
        self.chamadas += 1
        if self.falhar_na_chamada == self.chamadas:
            raise RuntimeError("falha simulada no embedder")
        lote = list(textos)
        self.textos.extend(lote)
        vetores = [self._vetor(t) for t in lote]
        return vetores[:-1] if self.truncar_resposta and vetores else vetores


def _conectar(db: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db)
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    return conn


def _escrever(raiz: Path, rel: str, conteudo: str) -> Path:
    destino = raiz / rel
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(conteudo, encoding="utf-8")
    return destino


def test_busca_lexical_portugues_e_operadores(tmp_path: Path) -> None:
    _escrever(tmp_path / "notas", "est.md", "# Estatística\n\nA regressão linear estima médias.")
    with SqliteStore(tmp_path / "idx.db", "mod", 4) as store:
        indexar_base(tmp_path / "notas", store, EmbedderFalso(), chunk_size=200, chunk_overlap=20)
        r1 = store.search_lexical("regressao", k=3)
        r2 = store.search_lexical("regressão", k=3)
        r3 = store.search_lexical("REGRESSÃO", k=3)
        assert len(r1) == len(r2) == len(r3) == 1
        assert (
            r1[0].metadados["chunk_id"]
            == r2[0].metadados["chunk_id"]
            == r3[0].metadados["chunk_id"]
        )
        assert "regressão linear" in r1[0].conteudo
        assert r1[0].caminho == "est.md" and r1[0].titulo == "Estatística"
        assert r1[0].score is not None and r1[0].score > 0
        assert "indice" in r1[0].metadados and "texto_contextual" in r1[0].metadados
        r_ops = store.search_lexical('"regressão" * AND (linear) -médias', k=3)
        assert len(r_ops) == 1 and r_ops[0].caminho == "est.md"
        assert store.search_lexical('"*()-', k=3) == []
        with pytest.raises(ValueError):
            store.search_lexical("regressao", k=0)


def test_busca_vetorial_ranking_e_multivetor(tmp_path: Path) -> None:
    bloco = "\n".join(f"alfa_{i} = 'linha longa para dividir'" for i in range(4))
    _escrever(tmp_path / "notas", "grande.md", f"# Grande\n\n```python\n{bloco}\n```\n")
    _escrever(tmp_path / "notas", "curta.md", "# Curta\n\nResumo sobre beta.\n")
    _escrever(tmp_path / "notas", "empate.md", "# Empate\n\nOutro texto sobre beta.\n")
    with SqliteStore(tmp_path / "idx.db", "mod", 4) as store:
        indexar_base(tmp_path / "notas", store, EmbedderFalso(), chunk_size=55, chunk_overlap=10)
        res = store.search_dense([1.0, 0.0, 0.0, 0.0], k=3)
        assert [d.caminho for d in res] == ["grande.md", "curta.md", "empate.md"]
        assert res[0].score == pytest.approx(1.0, abs=1e-5)
        assert res[1].score == pytest.approx(0.6, abs=1e-5)
        assert res[1].metadados["chunk_id"] < res[2].metadados["chunk_id"]
        with pytest.raises(ValueError):
            store.search_dense([1.0, 0.0, 0.0, 0.0], k=0)
    # Com k=3, a primeira consulta só traz vetores de grande.md e obriga a ampliar k.
    with _conectar(tmp_path / "idx.db") as conn:
        n_chunks, n_vetores = conn.execute(
            "SELECT count(DISTINCT c.id), count(v.id) FROM chunks c "
            "JOIN notas n ON n.id = c.nota_id JOIN vetores v ON v.chunk_id = c.id "
            "WHERE n.caminho = 'grande.md'"
        ).fetchone()
    assert n_chunks == 1
    assert n_vetores >= 3


def test_indexacao_incremental_e_limpeza_orfaos(tmp_path: Path) -> None:
    notas, db = tmp_path / "notas", tmp_path / "idx.db"
    _escrever(notas, "a.md", "# A\n\nConteudo antigo alfa com [[link-a]].\n")
    _escrever(notas, "b.md", "# B\n\nConteudo removido beta com [[link-b]].\n")
    emb = EmbedderFalso()
    with SqliteStore(db, "mod", 4) as store:
        r1 = indexar_base(notas, store, emb, chunk_size=200, chunk_overlap=20)
        assert (r1.adicionadas, r1.atualizadas, r1.removidas, r1.inalteradas) == (2, 0, 0, 0)
        emb.textos.clear()
        r2 = indexar_base(notas, store, emb, chunk_size=200, chunk_overlap=20)
        assert (r2.adicionadas, r2.atualizadas, r2.removidas, r2.inalteradas) == (0, 0, 0, 2)
        assert emb.textos == []
        _escrever(notas, "a.md", "# A\n\nConteudo novo omega com [[link-novo]].\n")
        (notas / "b.md").unlink()
        _escrever(notas, "c.md", "# C\n\nTexto gama.\n")
        r3 = indexar_base(notas, store, emb, chunk_size=200, chunk_overlap=20)
        assert (r3.adicionadas, r3.atualizadas, r3.removidas, r3.inalteradas) == (1, 1, 1, 0)
        assert all("removido" not in t and "antigo" not in t for t in emb.textos)
        assert any("novo omega" in t for t in emb.textos) and any("gama" in t for t in emb.textos)
        assert store.search_lexical("antigo", k=5) == []
        assert store.search_lexical("removido", k=5) == []
        assert [d.caminho for d in store.search_dense([0.0, 1.0, 0.0, 0.0], k=1)] == ["a.md"]
        assert [d.caminho for d in store.search_lexical("gama", k=5)] == ["c.md"]
    conn = _conectar(db)
    try:
        assert (
            conn.execute(
                "SELECT count(*) FROM chunks WHERE nota_id NOT IN (SELECT id FROM notas)"
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM vetores WHERE chunk_id NOT IN (SELECT id FROM chunks)"
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM links WHERE nota_id NOT IN (SELECT id FROM notas)"
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM chunks_vec WHERE rowid NOT IN (SELECT id FROM vetores)"
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM vetores WHERE id NOT IN (SELECT rowid FROM chunks_vec)"
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute("SELECT count(*) FROM chunks_fts_docsize").fetchone()[0]
            == conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
        )
        conn.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('integrity-check')")
    finally:
        conn.close()


def test_mudanca_parametros_reprocessa_todas(tmp_path: Path) -> None:
    notas = tmp_path / "notas"
    _escrever(notas, "a.md", "# A\n\nTexto alfa.\n")
    _escrever(notas, "b.md", "# B\n\nTexto beta.\n")
    emb = EmbedderFalso()
    with SqliteStore(tmp_path / "idx.db", "mod", 4) as store:
        indexar_base(notas, store, emb, chunk_size=200, chunk_overlap=20)
        emb.textos.clear()
        r1 = indexar_base(notas, store, emb, chunk_size=150, chunk_overlap=20)
        assert (r1.atualizadas, r1.inalteradas) == (2, 0) and len(emb.textos) == 2
        emb.textos.clear()
        r2 = indexar_base(notas, store, emb, chunk_size=150, chunk_overlap=30)
        assert (r2.atualizadas, r2.inalteradas) == (2, 0) and len(emb.textos) == 2


def test_modelo_incompativel_reconstrucao_e_versao_futura(tmp_path: Path) -> None:
    notas, db = tmp_path / "notas", tmp_path / "idx.db"
    _escrever(notas, "a.md", "# A\n\nTexto alfa.\n")
    with SqliteStore(db, "mod-a", 4) as store:
        indexar_base(notas, store, EmbedderFalso(), chunk_size=200, chunk_overlap=20)
    conn = _conectar(db)
    with conn:
        conn.execute(
            "INSERT INTO sessoes VALUES('s1', 'Sessão', 'consulta', '2026-01-01', '2026-01-01')"
        )
        conn.execute(
            "INSERT INTO mensagens(sessao_id, role, content, fontes, created_at) "
            "VALUES('s1', 'user', 'olá', '[]', '2026-01-01')"
        )
    conn.close()
    with pytest.raises(IndiceIncompativelError) as exc_mod:
        SqliteStore(db, "mod-b", 4)
    assert "reconstruir" in str(exc_mod.value).lower() and "apag" not in str(exc_mod.value).lower()
    with pytest.raises(IndiceIncompativelError):
        SqliteStore(db, "mod-a", 8)
    with SqliteStore(db, "mod-b", 8, reconstruir=True) as store:
        assert store.listar_indexadas() == {} and store.search_lexical("alfa", k=5) == []
    conn = _conectar(db)
    try:
        assert conn.execute("SELECT titulo FROM sessoes WHERE id = 's1'").fetchone() == ("Sessão",)
        assert conn.execute("SELECT content FROM mensagens WHERE sessao_id = 's1'").fetchone() == (
            "olá",
        )
        conn.execute("PRAGMA user_version = 99")
    finally:
        conn.close()
    for rec in (False, True):
        with pytest.raises(IndiceIncompativelError):
            SqliteStore(db, "mod-b", 8, reconstruir=rec)


def test_atomicidade_e_falha_utf8(tmp_path: Path) -> None:
    notas, db = tmp_path / "notas", tmp_path / "idx.db"
    _escrever(notas, "boa.md", "# Boa\n\nConteudo original alfa.\n")
    (notas / "ruim.md").write_bytes(b"\xff\xfe\x00invalido")
    with SqliteStore(db, "mod", 4) as store:
        r1 = indexar_base(notas, store, EmbedderFalso(), chunk_size=200, chunk_overlap=20)
        assert r1.adicionadas == 1 and len(r1.falhas) == 1 and r1.falhas[0].caminho == "ruim.md"
        nota = parsear_nota("# Boa\n\nVersao quebrada omega.", "boa.md")
        duplicados = [
            Chunk("quebrada 1", "boa.md\n\nquebrada 1", "boa.md", indice=0),
            Chunk("quebrada 2", "boa.md\n\nquebrada 2", "boa.md", indice=0),
        ]
        with pytest.raises(sqlite3.IntegrityError):
            store.gravar_nota(
                nota,
                duplicados,
                [[[0.0, 1.0, 0.0, 0.0]], [[0.0, 1.0, 0.0, 0.0]]],
                sha256="x",
                assinatura="1:200:20",
            )
        assert [d.conteudo for d in store.search_lexical("original", k=5)] == [
            "Conteudo original alfa."
        ]
        assert [d.caminho for d in store.search_dense([1.0, 0.0, 0.0, 0.0], k=1)] == ["boa.md"]
        (notas / "boa.md").write_bytes(b"\xff\xfe")
        r2 = indexar_base(notas, store, EmbedderFalso(), chunk_size=200, chunk_overlap=20)
        assert {f.caminho for f in r2.falhas} == {"boa.md", "ruim.md"}
        assert len(store.search_lexical("original", k=5)) == 1


def test_nota_sem_chunks_blocos_longos_vetores_invalidos_e_retomada(tmp_path: Path) -> None:
    notas, db = tmp_path / "notas", tmp_path / "idx.db"
    _escrever(notas, "01_meta.md", "---\ntitulo: Diario\ndata: 2026-05-10\n---\n")
    emb = EmbedderFalso()
    with SqliteStore(db, "mod", 4) as store:
        r1 = indexar_base(notas, store, emb, chunk_size=200, chunk_overlap=20)
        assert r1.adicionadas == 1 and emb.textos == []
        r2 = indexar_base(notas, store, emb, chunk_size=200, chunk_overlap=20)
        assert r2.inalteradas == 1
        nota_v = parsear_nota("# V\n\nTexto.", "v.md")
        chunk_v = Chunk("Texto.", "v.md\n\nTexto.", "v.md", indice=0)
        for invalido in (
            [1.0, 0.0],
            [math.nan, 1.0, 0.0, 0.0],
            [math.inf, 0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, 0.0],
        ):
            with pytest.raises(ValueError):
                store.gravar_nota(
                    nota_v, [chunk_v], [[invalido]], sha256="h", assinatura="1:200:20"
                )
            with pytest.raises(ValueError):
                store.search_dense(invalido, k=1)
    conn = _conectar(db)
    try:
        fm = json.loads(
            conn.execute("SELECT frontmatter FROM notas WHERE caminho = '01_meta.md'").fetchone()[0]
        )
        assert fm["data"] == "2026-05-10"
    finally:
        conn.close()
    codigo = "\n".join(f"linha_{i} = 'conteudo'" for i in range(6))
    nota_cod = parsear_nota(f"# C\n\n```python\n{codigo}\n```\n", "c.md")
    chunk_cod = gerar_chunks(nota_cod, 50, 10)[0]
    cab = chunk_cod.texto_contextual.removesuffix(chunk_cod.texto)
    partes = textos_para_embedding(chunk_cod, 50)
    assert len(partes) > 1 and all(
        p.startswith(cab) and len(p.removeprefix(cab)) <= 50 for p in partes
    )
    assert "".join(p.removeprefix(cab) for p in partes) == chunk_cod.texto
    linha_unica = Chunk(
        "x" * 130, "u.md\n\n" + "x" * 130, "u.md", metadados={"excede_limite": True}
    )
    partes_u = textos_para_embedding(linha_unica, 50)
    assert [len(p.removeprefix("u.md\n\n")) for p in partes_u] == [50, 50, 30]
    assert "".join(p.removeprefix("u.md\n\n") for p in partes_u) == "x" * 130
    notas_r = tmp_path / "retomada"
    _escrever(notas_r, "01.md", "# Um\n\nTexto alfa.\n")
    _escrever(notas_r, "02.md", "# Dois\n\nTexto gama.\n")
    with SqliteStore(tmp_path / "ret.db", "mod", 4) as store:
        with pytest.raises(ValueError):
            indexar_base(
                notas_r,
                store,
                EmbedderFalso(truncar_resposta=True),
                chunk_size=200,
                chunk_overlap=20,
            )
        with pytest.raises(RuntimeError):
            indexar_base(
                notas_r, store, EmbedderFalso(falhar_na_chamada=2), chunk_size=200, chunk_overlap=20
            )
        assert [d.caminho for d in store.search_lexical("alfa", k=5)] == ["01.md"]
        emb_ok = EmbedderFalso()
        r_ok = indexar_base(notas_r, store, emb_ok, chunk_size=200, chunk_overlap=20)
        assert (r_ok.adicionadas, r_ok.inalteradas) == (1, 1)
        assert len(emb_ok.textos) == 1 and "gama" in emb_ok.textos[0]
        assert [d.caminho for d in store.search_lexical("gama", k=5)] == ["02.md"]


def _criar_base(raiz: Path, *nomes: str) -> Path:
    raiz.mkdir(parents=True, exist_ok=True)
    for nome in nomes:
        (raiz / nome).write_text(f"# {nome}\n\nalfa em {nome}", encoding="utf-8")
    return raiz


def test_indexar_outra_base_ou_pasta_vazia_preserva_indice(tmp_path: Path) -> None:
    """Trocar de pasta ou apontar para pasta vazia não apaga o índice sem autorização."""
    base_a = _criar_base(tmp_path / "a", "n1.md", "comum.md")
    # "comum.md" repete o nome: só a raiz registrada distingue as duas bases.
    base_b = _criar_base(tmp_path / "b", "comum.md", "outra.md")
    emb = EmbedderFalso()
    with SqliteStore(tmp_path / "t.db", "emb-teste", 4) as store:
        indexar_base(base_a, store, emb, chunk_size=200, chunk_overlap=20)
        antes = store.listar_indexadas()

        with pytest.raises(BaseDivergenteError, match="--trocar-base"):
            indexar_base(base_b, store, emb, chunk_size=200, chunk_overlap=20)
        assert store.listar_indexadas() == antes

        for nota in base_a.iterdir():
            nota.unlink()
        with pytest.raises(BaseDivergenteError, match="--trocar-base"):
            indexar_base(base_a, store, emb, chunk_size=200, chunk_overlap=20)
        assert store.listar_indexadas() == antes

        r = indexar_base(base_b, store, emb, chunk_size=200, chunk_overlap=20, permitir_troca=True)
        assert (r.adicionadas, r.inalteradas, r.removidas) == (1, 1, 1)
        assert set(store.listar_indexadas()) == {"comum.md", "outra.md"}


def test_indexar_base_movida_ou_nota_apagada_segue_sem_aviso(tmp_path: Path) -> None:
    """Mover a pasta inteira e apagar uma nota continuam funcionando sem opção extra."""
    base = _criar_base(tmp_path / "a", "n1.md", "n2.md")
    with SqliteStore(tmp_path / "t.db", "emb-teste", 4) as store:
        indexar_base(base, store, EmbedderFalso(), chunk_size=200, chunk_overlap=20)
        movida = base.rename(tmp_path / "movida")
        r = indexar_base(movida, store, EmbedderFalso(), chunk_size=200, chunk_overlap=20)
        assert (r.inalteradas, r.removidas) == (2, 0)

        (movida / "n1.md").unlink()
        r = indexar_base(movida, store, EmbedderFalso(), chunk_size=200, chunk_overlap=20)
        assert (r.inalteradas, r.removidas) == (1, 1)


class _EmbedderDaCli:
    """Substitui o ``OllamaEmbedder`` na CLI, com vetores constantes."""

    def __init__(self, _modelo: str, dimensao: int, **_kwargs: object) -> None:
        self._dimensao = dimensao

    def __enter__(self) -> "_EmbedderDaCli":
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def embed_documents(self, textos: Sequence[str]) -> list[list[float]]:
        return [[1.0] * self._dimensao for _ in textos]


def test_cli_reconstruir_com_pasta_errada_preserva_indice(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A conferência da pasta vem antes de apagar as tabelas, mesmo com outro modelo."""
    banco = tmp_path / "t.db"
    monkeypatch.setenv("DB_PATH", str(banco))
    monkeypatch.setenv("ATLAS_OUTPUT_PATH", str(tmp_path / "atlas"))
    monkeypatch.setattr(cli, "OllamaEmbedder", _EmbedderDaCli)
    base_a = _criar_base(tmp_path / "a", "n1.md", "comum.md")
    base_b = _criar_base(tmp_path / "b", "comum.md", "outra.md")
    runner = CliRunner()

    # Sem banco, reconstruir apenas cria o índice.
    primeira = runner.invoke(cli.app, ["index", "--reconstruir", "--base", str(base_a)])
    assert primeira.exit_code == 0, primeira.output
    antes = ler_base_indexada(banco)
    assert antes == (str(base_a.resolve()), {"n1.md", "comum.md"})

    monkeypatch.setenv("EMBEDDING_MODEL", "outro-modelo")
    errada = runner.invoke(cli.app, ["index", "--reconstruir", "--base", str(base_b)])
    assert errada.exit_code == 1
    assert "--trocar-base" in errada.output
    assert ler_base_indexada(banco) == antes

    mesma = runner.invoke(cli.app, ["index", "--reconstruir", "--base", str(base_a)])
    assert mesma.exit_code == 0, mesma.output
    troca = runner.invoke(
        cli.app, ["index", "--reconstruir", "--trocar-base", "--base", str(base_b)]
    )
    assert troca.exit_code == 0, troca.output
    assert ler_base_indexada(banco) == (str(base_b.resolve()), {"comum.md", "outra.md"})


def test_ler_base_indexada_sem_tabelas(tmp_path: Path) -> None:
    """Banco vazio ou inexistente não tem base, e a leitura não cria arquivo."""
    assert ler_base_indexada(tmp_path / "nada.db") == (None, frozenset())
    assert not (tmp_path / "nada.db").exists()
    sqlite3.connect(tmp_path / "vazio.db").close()
    (tmp_path / "vazio.db").touch()
    assert ler_base_indexada(tmp_path / "vazio.db") == (None, frozenset())


def test_cli_registra_em_stderr(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Os eventos do structlog não podem se misturar ao resultado em stdout."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("ATLAS_OUTPUT_PATH", str(tmp_path / "atlas"))
    monkeypatch.setattr(cli, "OllamaEmbedder", _EmbedderDaCli)
    base = _criar_base(tmp_path / "a", "n1.md")
    resultado = CliRunner().invoke(cli.app, ["index", "--base", str(base)])
    assert resultado.exit_code == 0, resultado.output
    assert "indice_inicializado" in resultado.stderr
    assert "indice_inicializado" not in resultado.stdout
