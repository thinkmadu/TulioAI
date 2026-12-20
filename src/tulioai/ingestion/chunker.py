"""Divisão de notas estruturadas em chunks com trilha e overlap controlados."""

from itertools import groupby

from tulioai.core.entities import Chunk
from tulioai.ingestion.parser import Bloco, Nota


def _pular_espacos(texto: str, pos: int) -> int:
    """Avança o índice enquanto houver caracteres de espaço."""
    tamanho = len(texto)
    while pos < tamanho and texto[pos].isspace():
        pos += 1
    return pos


def _extrair_overlap(texto: str, limite: int) -> str:
    """Extrai sufixo de até `limite` caracteres começando em início de palavra."""
    if limite <= 0 or not texto:
        return ""
    if len(texto) <= limite:
        return texto.lstrip()
    inicio = len(texto) - limite
    if texto[inicio - 1].isspace():
        return texto[inicio:].lstrip()
    for i in range(inicio, len(texto)):
        if texto[i].isspace():
            return texto[i:].lstrip()
    return ""


def _cortar_ate(texto: str, inicio: int, limite: int) -> int:
    """Retorna o índice final do recorte a partir de `inicio` respeitando `limite`."""
    fim_max = inicio + limite
    if fim_max >= len(texto):
        return len(texto)
    if texto[fim_max].isspace():
        fim = fim_max
    else:
        espaco = -1
        for i in range(fim_max - 1, inicio - 1, -1):
            if texto[i].isspace():
                espaco = i
                break
        if espaco <= inicio:
            return fim_max
        fim = espaco
    while fim > inicio and texto[fim - 1].isspace():
        fim -= 1
    return fim if fim > inicio else fim_max


def _inicio_com_overlap(
    texto: str,
    inicio_anterior: int,
    fim_anterior: int,
    pos_sem_overlap: int,
    chunk_size: int,
    chunk_overlap: int,
) -> int:
    """Calcula início de overlap que garante progresso além de `fim_anterior`."""
    candidato = max(inicio_anterior, fim_anterior - chunk_overlap)
    if candidato > inicio_anterior and not texto[candidato - 1].isspace():
        while candidato < fim_anterior and not texto[candidato].isspace():
            candidato += 1
    candidato = _pular_espacos(texto, candidato)
    while candidato < fim_anterior:
        if _cortar_ate(texto, candidato, chunk_size) > fim_anterior:
            return candidato
        while candidato < fim_anterior and not texto[candidato].isspace():
            candidato += 1
        candidato = _pular_espacos(texto, candidato)
    return pos_sem_overlap


def _fatiar_texto(
    texto: str,
    overlap_anterior: str,
    chunk_size: int,
    chunk_overlap: int,
) -> list[str]:
    """Divide um bloco de texto maior que `chunk_size` mantendo overlap seguro."""
    pedacos: list[str] = []
    pos = 0
    inicio_anterior = 0
    fim_anterior = 0
    if overlap_anterior and chunk_overlap > 0:
        primeira = len(texto.split(maxsplit=1)[0])
        prefixo = _extrair_overlap(overlap_anterior, min(chunk_overlap, chunk_size - primeira - 2))
        if prefixo:
            fim = _cortar_ate(texto, 0, chunk_size - len(prefixo) - 2)
            pedacos.append(f"{prefixo}\n\n{texto[:fim]}")
            fim_anterior = fim
            pos = _pular_espacos(texto, fim)

    tamanho = len(texto)
    while pos < tamanho:
        if pedacos and chunk_overlap > 0:
            inicio = _inicio_com_overlap(
                texto,
                inicio_anterior,
                fim_anterior,
                pos,
                chunk_size,
                chunk_overlap,
            )
        else:
            inicio = pos
        fim = _cortar_ate(texto, inicio, chunk_size)
        pedacos.append(texto[inicio:fim])
        inicio_anterior = inicio
        fim_anterior = fim
        pos = _pular_espacos(texto, fim)
    return pedacos


def _dividir_secao(
    blocos: list[Bloco],
    chunk_size: int,
    chunk_overlap: int,
) -> list[tuple[str, bool]]:
    """Agrupa e divide blocos consecutivos pertencentes à mesma trilha."""
    emitidos: list[tuple[str, bool]] = []
    partes: list[str] = []
    textos_finais: list[str] = []
    tam_atual = 0
    cauda_overlap = ""

    def fechar_atual() -> None:
        nonlocal tam_atual, cauda_overlap
        if not partes:
            return
        emitidos.append(("\n\n".join(partes), False))
        cauda_overlap = "\n\n".join(textos_finais)
        partes.clear()
        textos_finais.clear()
        tam_atual = 0

    for bloco in blocos:
        divisivel = bloco.tipo == "texto"
        conteudo = bloco.texto.strip() if divisivel else bloco.texto
        if not conteudo:
            continue
        if len(conteudo) <= chunk_size:
            if partes and tam_atual + 2 + len(conteudo) <= chunk_size:
                partes.append(conteudo)
                tam_atual += 2 + len(conteudo)
                if divisivel:
                    textos_finais.append(conteudo)
                else:
                    textos_finais.clear()
            else:
                fechar_atual()
                espaco = min(chunk_overlap, chunk_size - len(conteudo) - 2)
                prefixo = _extrair_overlap(cauda_overlap, espaco)
                if prefixo:
                    partes[:] = [prefixo, conteudo]
                    tam_atual = len(prefixo) + 2 + len(conteudo)
                    textos_finais[:] = [prefixo, conteudo] if divisivel else []
                else:
                    partes[:] = [conteudo]
                    tam_atual = len(conteudo)
                    textos_finais[:] = [conteudo] if divisivel else []
        elif not divisivel:
            fechar_atual()
            emitidos.append((conteudo, True))
            cauda_overlap = ""
        else:
            fechar_atual()
            pedacos = _fatiar_texto(conteudo, cauda_overlap, chunk_size, chunk_overlap)
            emitidos.extend((pedaco, False) for pedaco in pedacos[:-1])
            ultimo = pedacos[-1]
            partes[:] = [ultimo]
            textos_finais[:] = [ultimo]
            tam_atual = len(ultimo)
            cauda_overlap = ""

    fechar_atual()
    return emitidos


def gerar_chunks(nota: Nota, chunk_size: int, chunk_overlap: int) -> list[Chunk]:
    """Divide uma nota parseada em chunks determinísticos com contexto.

    Args:
        nota: Nota estruturada produzida pelo parser.
        chunk_size: Limite máximo de caracteres por chunk divisível.
        chunk_overlap: Sobreposição máxima em caracteres dentro da mesma trilha.

    Returns:
        Lista ordenada de objetos `Chunk` prontos para indexação.

    Raises:
        ValueError: Quando `chunk_size` ou `chunk_overlap` formam par inválido.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size deve ser maior que zero.")
    if chunk_overlap < 0:
        raise ValueError("chunk_overlap não pode ser negativo.")
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap deve ser menor que chunk_size.")

    chunks: list[Chunk] = []
    for trilha, grupo in groupby(nota.blocos, key=lambda bloco: bloco.trilha):
        secao = " > ".join(trilha)
        cabecalho = f"{nota.caminho} > {secao}" if secao else nota.caminho
        for texto, excede_limite in _dividir_secao(list(grupo), chunk_size, chunk_overlap):
            chunks.append(
                Chunk(
                    texto=texto,
                    texto_contextual=f"{cabecalho}\n\n{texto}",
                    caminho=nota.caminho,
                    secao=secao,
                    indice=len(chunks),
                    metadados={
                        "titulo": nota.titulo,
                        "tags": list(nota.tags),
                        "excede_limite": excede_limite,
                    },
                )
            )
    return chunks
