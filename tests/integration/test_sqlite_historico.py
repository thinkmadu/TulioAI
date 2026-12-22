"""Testes de integração da persistência de sessões e mensagens no SQLite."""

from pathlib import Path

import pytest

from tulioai.core.entities import Fonte
from tulioai.storage.sqlite_store import SqliteStore


def test_crud_sessoes_mensagens_dedup_fontes_e_cascade(tmp_path: Path) -> None:
    """CA-3: CRUD completo, deduplicação de fontes, KeyError e remoção em cascata."""
    banco = tmp_path / "tulioai.db"
    with SqliteStore(banco, "embeddinggemma-2", 4) as store:
        s1 = store.criar_sessao("Redes de computadores", sessao_id="s1")
        store.criar_sessao("Banco de dados", modo="revisao", sessao_id="s2")
        assert s1.id == "s1"
        assert store.obter_sessao("s2") is not None
        assert store.obter_sessao("inexistente") is None

        store.adicionar_mensagem("s2", "user", "O que é índice B-tree?")
        store.adicionar_mensagem(
            "s1",
            "user",
            "O que é TCP?",
        )
        store.adicionar_mensagem(
            "s1",
            "assistant",
            "Protocolo orientado à conexão.",
            fontes=[
                Fonte(caminho="tcp.md", secao="Intro", trecho="menor", relevancia_score=0.5),
                Fonte(caminho="tcp.md", secao="Intro", trecho="maior", relevancia_score=0.9),
                Fonte(caminho="udp.md", secao="Resumo", trecho="u", relevancia_score=float("nan")),
            ],
        )

        # Sessão s1 foi atualizada por último, então aparece antes de s2.
        sessoes = store.listar_sessoes()
        assert [s.id for s in sessoes] == ["s1", "s2"]

        msgs = store.listar_mensagens("s1")
        assert len(msgs) == 2
        assert [m.role for m in msgs] == ["user", "assistant"]
        assert len(msgs[1].fontes) == 2
        assert msgs[1].fontes[0].relevancia_score == pytest.approx(0.9)
        assert msgs[1].fontes[1].relevancia_score is None

        # JSON corrompido ou não-lista na coluna fontes não derruba listar_mensagens.
        store._conn.execute(
            "INSERT INTO mensagens (sessao_id, role, content, fontes, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            ("s2", "assistant", "corrompida", "{nao-e-lista", "2026-01-01T00:00:00+00:00"),
        )
        assert store.listar_mensagens("s2")[1].fontes == []

        # obter_ou_criar_sessao é idempotente e preserva título existente.
        assert store.obter_ou_criar_sessao("s2", "Outro título").titulo == "Banco de dados"

        assert store.renomear_sessao("s1", "Redes TCP/IP") is True
        atualizada = store.obter_sessao("s1")
        assert atualizada is not None and atualizada.titulo == "Redes TCP/IP"
        assert store.renomear_sessao("nao-existe", "X") is False

        with pytest.raises(KeyError, match="nao-existe"):
            store.adicionar_mensagem("nao-existe", "user", "Oi?")

        with pytest.raises(ValueError, match="titulo"):
            store.criar_sessao("   ")

        assert store.remover_sessao("s1") is True
        assert store.remover_sessao("s1") is False
        assert store.listar_mensagens("s1") == []

    # Reconstruir o índice vetorial preserva sessões e mensagens existentes (s2).
    with SqliteStore(banco, "outro-modelo", 4, reconstruir=True) as store_rec:
        restantes = store_rec.listar_sessoes()
        assert [s.id for s in restantes] == ["s2"]
        assert len(store_rec.listar_mensagens("s2")) == 2
