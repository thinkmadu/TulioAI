from pathlib import Path

from tulioai.bootstrap import criar_contexto


def test_criar_contexto_carrega_env_e_cria_diretorios(tmp_path: Path) -> None:
    db_file = tmp_path / "estado" / "tulioai.db"
    atlas_dir = tmp_path / "atlas"
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                f"DB_PATH={db_file}",
                f"ATLAS_OUTPUT_PATH={atlas_dir}",
                "EMBEDDING_DIM=512",
                "LLM_MODEL=gemma4:e2b",
            ]
        ),
        encoding="utf-8",
    )

    ctx = criar_contexto(env_file=env_file, criar_diretorios=True)

    assert ctx.settings.db_path == db_file
    assert ctx.settings.embedding_dim == 512
    assert ctx.settings.llm_model == "gemma4:e2b"
    assert db_file.parent.is_dir()
    assert atlas_dir.is_dir()
