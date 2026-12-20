"""Resolução segura de caminhos e listagem determinística de notas."""

from pathlib import Path


class CaminhoInseguroError(ValueError):
    """Indica que o caminho aponta para fora do diretório base permitido."""


def resolver_na_base(raiz: Path, caminho: Path | str) -> Path:
    """Resolve um caminho garantindo que permaneça dentro do diretório base.

    Args:
        raiz: Diretório base permitido para leitura.
        caminho: Caminho relativo à raiz ou absoluto a validar.

    Returns:
        Caminho resolvido dentro da raiz.

    Raises:
        CaminhoInseguroError: Quando o caminho resolvido sai da raiz.
    """
    raiz_resolvida = raiz.resolve()
    alvo = Path(caminho)
    candidato = (alvo if alvo.is_absolute() else raiz_resolvida / alvo).resolve()
    if not candidato.is_relative_to(raiz_resolvida):
        raise CaminhoInseguroError(f"Caminho fora da base permitida: {caminho}")
    return candidato


def listar_notas(raiz: Path) -> list[Path]:
    """Lista arquivos Markdown da base em ordem determinística.

    Ignora arquivos e pastas ocultos e qualquer symlink para evitar leituras
    fora da base ou indexação duplicada.

    Args:
        raiz: Diretório base das notas.

    Returns:
        Lista ordenada de caminhos relativos à raiz para arquivos `.md`.

    Raises:
        FileNotFoundError: Quando o diretório base não existe.
    """
    if not raiz.exists():
        raise FileNotFoundError(f"Diretório base inexistente: {raiz}")
    notas: list[Path] = []
    pilha: list[Path] = [raiz]
    while pilha:
        atual = pilha.pop()
        for entrada in atual.iterdir():
            if entrada.name.startswith(".") or entrada.is_symlink():
                continue
            if entrada.is_dir():
                pilha.append(entrada)
            elif entrada.is_file() and entrada.suffix.lower() == ".md":
                notas.append(entrada.relative_to(raiz))
    notas.sort(key=lambda item: item.as_posix())
    return notas
