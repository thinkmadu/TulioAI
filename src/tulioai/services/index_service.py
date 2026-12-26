"""Serviço de indexação incremental da base de notas."""

import hashlib
from collections.abc import Sequence, Set
from dataclasses import dataclass
from pathlib import Path

import structlog

from tulioai.core.entities import Chunk
from tulioai.core.ports import EmbedderProtocol
from tulioai.ingestion import (
    CaminhoInseguroError,
    gerar_chunks,
    listar_notas,
    parsear_nota,
    resolver_na_base,
)
from tulioai.storage.sqlite_store import SqliteStore

logger = structlog.get_logger(__name__)

VERSAO_INGESTAO = 1
_MAX_NOTA_BYTES = 10 * 1024 * 1024


class BaseDivergenteError(ValueError):
    """Indica que indexar a pasta informada apagaria notas de outra base."""


@dataclass(frozen=True)
class FalhaIndexacao:
    """Registra um erro de leitura ou segurança ocorrido em uma nota.

    Attributes:
        caminho: Caminho relativo da nota que falhou.
        erro: Descrição textual do erro capturado.
    """

    caminho: str
    erro: str


@dataclass(frozen=True)
class ResultadoIndexacao:
    """Resumo quantitativo de uma execução de indexação incremental.

    Attributes:
        adicionadas: Quantidade de notas novas indexadas.
        atualizadas: Quantidade de notas existentes reindexadas.
        removidas: Quantidade de notas excluídas do índice.
        inalteradas: Quantidade de notas mantidas sem reprocessamento.
        falhas: Falhas não fatais de leitura por nota.
    """

    adicionadas: int
    atualizadas: int
    removidas: int
    inalteradas: int
    falhas: tuple[FalhaIndexacao, ...]


def montar_assinatura(chunk_size: int, chunk_overlap: int) -> str:
    """Identifica os parâmetros de ingestão; nota com outra assinatura é reindexada."""
    return f"{VERSAO_INGESTAO}:{chunk_size}:{chunk_overlap}"


def textos_para_embedding(chunk: Chunk, chunk_size: int) -> list[str]:
    """Gera os textos enviados ao embedder para um chunk.

    Chunks marcados com ``excede_limite`` são particionados em fatias de até
    ``chunk_size`` caracteres do conteúdo, cortadas em fim de linha quando
    possível, mantendo o cabeçalho de contexto em cada parte.

    Args:
        chunk: Chunk derivado da nota.
        chunk_size: Limite máximo de caracteres de conteúdo por fatia.

    Returns:
        Lista com um ou mais textos contextualizados prontos para embedding.

    Raises:
        ValueError: Se ``chunk_size`` não for inteiro positivo.
    """
    if isinstance(chunk_size, bool) or chunk_size < 1:
        raise ValueError("chunk_size deve ser um inteiro positivo.")
    if not chunk.metadados.get("excede_limite", False) or len(chunk.texto) <= chunk_size:
        return [chunk.texto_contextual]
    cabecalho = chunk.texto_contextual.removesuffix(chunk.texto)
    texto = chunk.texto
    partes: list[str] = []
    inicio = 0
    tamanho = len(texto)
    while inicio < tamanho:
        if tamanho - inicio <= chunk_size:
            partes.append(f"{cabecalho}{texto[inicio:]}")
            break
        ultimo_nl = texto.rfind("\n", inicio, inicio + chunk_size)
        fim = ultimo_nl + 1 if ultimo_nl >= inicio else inicio + chunk_size
        partes.append(f"{cabecalho}{texto[inicio:fim]}")
        inicio = fim
    return partes


def _gerar_vetores_em_lotes(
    embedder: EmbedderProtocol,
    grupos_textos: Sequence[Sequence[str]],
    tamanho_lote: int,
) -> list[list[list[float]]]:
    todos_textos = [texto for grupo in grupos_textos for texto in grupo]
    if not todos_textos:
        return []
    todos_vetores: list[list[float]] = []
    for inicio in range(0, len(todos_textos), tamanho_lote):
        lote = todos_textos[inicio : inicio + tamanho_lote]
        resposta = embedder.embed_documents(lote)
        if len(resposta) != len(lote):
            raise ValueError(
                "Quantidade de vetores retornada pelo embedder difere dos textos "
                f"enviados: esperado {len(lote)}, recebido {len(resposta)}."
            )
        todos_vetores.extend(resposta)
    agrupados: list[list[list[float]]] = []
    pos = 0
    for grupo in grupos_textos:
        fim = pos + len(grupo)
        agrupados.append(todos_vetores[pos:fim])
        pos = fim
    return agrupados


def conferir_base(
    raiz: Path,
    raiz_anterior: str | None,
    indexadas: Set[str],
    atuais: Set[str],
) -> None:
    """Recusa a indexação que apagaria notas por troca de pasta ou pasta vazia.

    Args:
        raiz: Pasta que será indexada.
        raiz_anterior: Pasta registrada na última indexação, se houver.
        indexadas: Caminhos das notas que estão no índice.
        atuais: Caminhos das notas que existem em ``raiz``.

    Raises:
        BaseDivergenteError: Se a pasta parecer outra base.
    """
    removidas = indexadas - atuais
    if not removidas:
        return
    trocou_raiz = raiz_anterior is not None and raiz_anterior != str(raiz.resolve())
    if trocou_raiz or not indexadas & atuais:
        origem = f" (última pasta indexada: {raiz_anterior})" if raiz_anterior else ""
        raise BaseDivergenteError(
            f"Indexar {raiz} removeria {len(removidas)} de {len(indexadas)} notas do "
            f"índice{origem}. Confira a pasta; se a troca é intencional, repita com "
            "--trocar-base. Para manter as duas bases, use um DB_PATH para cada uma."
        )


def indexar_base(
    raiz: Path,
    store: SqliteStore,
    embedder: EmbedderProtocol,
    *,
    chunk_size: int,
    chunk_overlap: int,
    tamanho_lote: int = 32,
    permitir_troca: bool = False,
) -> ResultadoIndexacao:
    """Sincroniza o diretório de notas Markdown com o índice SQLite.

    Args:
        raiz: Diretório raiz contendo as notas Markdown.
        store: Instância aberta do armazenamento SQLite.
        embedder: Provedor de embeddings para os trechos das notas.
        chunk_size: Tamanho máximo de caracteres por chunk.
        chunk_overlap: Sobreposição de caracteres entre chunks consecutivos.
        tamanho_lote: Quantidade máxima de textos por chamada ao embedder.
        permitir_troca: Autoriza remover as notas de outra base ou de pasta esvaziada.

    Returns:
        Resumo com contagens de notas processadas e falhas de leitura.

    Raises:
        BaseDivergenteError: Se a pasta parecer outra base e a troca não for autorizada.
        ValueError: Se os parâmetros de chunking, lote ou retorno do embedder forem inválidos.
    """
    if isinstance(chunk_size, bool) or chunk_size < 1:
        raise ValueError("chunk_size deve ser um inteiro positivo.")
    if isinstance(chunk_overlap, bool) or chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap deve estar entre 0 e chunk_size - 1.")
    if isinstance(tamanho_lote, bool) or tamanho_lote < 1:
        raise ValueError("tamanho_lote deve ser um inteiro positivo.")
    assinatura = montar_assinatura(chunk_size, chunk_overlap)
    indexadas = store.listar_indexadas()
    caminhos_rel = listar_notas(raiz)
    atuais = {rel.as_posix() for rel in caminhos_rel}
    if not permitir_troca:
        conferir_base(raiz, store.obter_raiz(), indexadas.keys(), atuais)
    store.registrar_raiz(str(raiz.resolve()))
    adicionadas = atualizadas = inalteradas = 0
    falhas: list[FalhaIndexacao] = []
    for rel in caminhos_rel:
        caminho = rel.as_posix()
        anterior = indexadas.get(caminho)
        try:
            caminho_real = resolver_na_base(raiz, rel)
            if caminho_real.stat().st_size > _MAX_NOTA_BYTES:
                raise ValueError(f"Nota excede limite máximo de {_MAX_NOTA_BYTES} bytes.")
            dados = caminho_real.read_bytes()
            sha256 = hashlib.sha256(dados).hexdigest()
            if (
                anterior is not None
                and anterior.sha256 == sha256
                and anterior.assinatura == assinatura
            ):
                inalteradas += 1
                continue
            texto = dados.decode("utf-8")
        except (OSError, UnicodeDecodeError, CaminhoInseguroError, ValueError) as exc:
            logger.warning("falha_leitura_nota", caminho=caminho, erro=type(exc).__name__)
            falhas.append(FalhaIndexacao(caminho=caminho, erro=str(exc)))
            continue
        nota = parsear_nota(texto, caminho)
        chunks = gerar_chunks(nota, chunk_size, chunk_overlap)
        grupos = [textos_para_embedding(chunk, chunk_size) for chunk in chunks]
        vetores = _gerar_vetores_em_lotes(embedder, grupos, tamanho_lote)
        try:
            store.gravar_nota(nota, chunks, vetores, sha256=sha256, assinatura=assinatura)
        except ValueError as exc:
            logger.warning("falha_gravacao_nota", caminho=caminho, erro=type(exc).__name__)
            falhas.append(FalhaIndexacao(caminho=caminho, erro=str(exc)))
            continue
        if anterior is None:
            adicionadas += 1
        else:
            atualizadas += 1
    removidas = sum(1 for cam in sorted(indexadas.keys() - atuais) if store.remover_nota(cam))
    logger.info(
        "indexacao_concluida",
        adicionadas=adicionadas,
        atualizadas=atualizadas,
        removidas=removidas,
        inalteradas=inalteradas,
        falhas=len(falhas),
    )
    return ResultadoIndexacao(
        adicionadas=adicionadas,
        atualizadas=atualizadas,
        removidas=removidas,
        inalteradas=inalteradas,
        falhas=tuple(falhas),
    )
