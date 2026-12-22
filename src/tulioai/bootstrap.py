"""Factory única de inicialização compartilhada entre CLI e interface web."""

from dataclasses import dataclass
from pathlib import Path

from tulioai.config import Settings


@dataclass(frozen=True)
class AppContext:
    """Contexto de configuração resolvido para execução da aplicação.

    Attributes:
        settings: Instância validada de configurações.
    """

    settings: Settings


def criar_contexto(
    settings: Settings | None = None,
    *,
    env_file: Path | None = None,
    criar_diretorios: bool = False,
) -> AppContext:
    """Cria o contexto da aplicação carregando configurações de fonte única.

    Args:
        settings: Configuração já instanciada, útil em testes.
        env_file: Caminho alternativo para arquivo ``.env``.
        criar_diretorios: Quando ``True``, garante o diretório pai de ``db_path``
            e o diretório ``atlas_output_path``.

    Returns:
        Contexto imutável com configurações validadas.
    """
    if settings is not None:
        cfg = settings
    elif env_file is not None:
        cfg = Settings(_env_file=env_file)  # type: ignore[call-arg]
    else:
        cfg = Settings()

    if criar_diretorios:
        cfg.db_path.parent.mkdir(parents=True, exist_ok=True)
        cfg.atlas_output_path.mkdir(parents=True, exist_ok=True)

    return AppContext(settings=cfg)
