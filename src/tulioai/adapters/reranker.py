"""Adaptador de reranking local via cross-encoder ONNX do fastembed."""

import math
from collections.abc import Iterable, Sequence
from dataclasses import replace
from typing import Protocol

from tulioai.core.entities import Documento

MODELO_RERANKER_PADRAO = "BAAI/bge-reranker-v2-m3"
_MODELOS_PROIBIDOS = (
    "jina-reranker-v3",
    "jina-reranker-v2-base-multilingual",
)


def _numero_finito(valor: object) -> float | None:
    """Converte ``int`` ou ``float`` finito (excluindo ``bool``) para ``float``."""
    if isinstance(valor, bool) or not isinstance(valor, int | float):
        return None
    convertido = float(valor)
    return convertido if math.isfinite(convertido) else None


def _chave_desempate(valor: object) -> tuple[int, int | str]:
    """Normaliza ``chunk_id`` para uma chave comparável entre tipos mistos."""
    if isinstance(valor, int) and not isinstance(valor, bool):
        return (0, valor)
    return (1, str(valor))


class CrossEncoderBackendProtocol(Protocol):
    """Contrato mínimo compatível com ``fastembed.rerank.cross_encoder.TextCrossEncoder``."""

    def rerank(
        self,
        query: str,
        documents: Iterable[str],
        batch_size: int = 32,
    ) -> Iterable[float]:
        """Pontua cada documento em relação à pergunta."""
        ...


class FastEmbedReranker:
    """Reranker ONNX leve em CPU sem dependência de PyTorch.

    O modelo só é carregado na primeira chamada de ``rerank()`` quando nenhum
    ``backend`` é injetado, evitando downloads em inicializações ou testes.
    """

    def __init__(
        self,
        modelo: str = MODELO_RERANKER_PADRAO,
        *,
        threads: int | None = None,
        providers: Sequence[str] = ("CPUExecutionProvider",),
        cuda: bool = False,
        cache_dir: str | None = None,
        batch_size: int = 32,
        backend: CrossEncoderBackendProtocol | None = None,
    ) -> None:
        """Inicializa o adaptador de reranking.

        Args:
            modelo: Identificador do modelo ONNX no fastembed.
            threads: Número de threads ONNX em CPU, ou ``None`` para padrão.
            providers: Execution providers do ONNX Runtime.
            cuda: Habilita CUDA apenas quando explicitamente autorizado pelo perfil.
            cache_dir: Diretório opcional de cache dos pesos ONNX.
            batch_size: Quantidade de pares avaliados por lote.
            backend: Implementação injetável para testes unitários sem modelo real.

        Raises:
            ValueError: Se o modelo pertencer à lista proibida por licença (CC BY-NC)
                ou se ``batch_size`` não for positivo.
        """
        modelo_lower = modelo.lower()
        if any(proibido in modelo_lower for proibido in _MODELOS_PROIBIDOS):
            raise ValueError(
                f"Modelo '{modelo}' bloqueado por licença não comercial (CC BY-NC). "
                f"Use '{MODELO_RERANKER_PADRAO}'."
            )
        if batch_size < 1:
            raise ValueError("batch_size deve ser um inteiro positivo.")
        self._modelo = modelo
        self._threads = threads
        self._providers = tuple(providers)
        self._cuda = cuda
        self._cache_dir = cache_dir
        self._batch_size = batch_size
        self._backend = backend

    def _obter_backend(self) -> CrossEncoderBackendProtocol:
        """Carrega ``TextCrossEncoder`` sob demanda na primeira inferência."""
        if self._backend is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            self._backend = TextCrossEncoder(
                model_name=self._modelo,
                cache_dir=self._cache_dir,
                threads=self._threads,
                providers=list(self._providers),
                cuda=self._cuda,
            )
        return self._backend

    def rerank(
        self,
        pergunta: str,
        documentos: Sequence[Documento],
        top_k: int,
    ) -> list[Documento]:
        """Reordena candidatos por relevância semântica e devolve até ``top_k``.

        Args:
            pergunta: Pergunta original do usuário.
            documentos: Candidatos recuperados (ex.: saída da fusão RRF).
            top_k: Limite máximo de documentos retornados.

        Returns:
            Nova lista ordenada por ``score_reranker`` decrescente, preservando
            ``score_denso`` em ``metadados`` sem mutar os objetos de entrada.

        Raises:
            RuntimeError: Se o modelo devolver quantidade incorreta de scores ou
                valores não finitos.
        """
        if top_k <= 0 or not documentos:
            return []

        backend = self._obter_backend()
        textos = [doc.conteudo for doc in documentos]
        scores_brutos = list(backend.rerank(pergunta, textos, batch_size=self._batch_size))
        if len(scores_brutos) != len(documentos):
            raise RuntimeError(
                f"Quantidade de scores do reranker inválida: esperado {len(documentos)}, "
                f"recebido {len(scores_brutos)}."
            )

        anotados: list[tuple[float, float | None, tuple[int, int | str], int, Documento]] = []
        for idx, (doc, score_raw) in enumerate(zip(documentos, scores_brutos, strict=True)):
            if isinstance(score_raw, bool):
                raise RuntimeError("Reranker devolveu score booleano inválido.")
            try:
                score_val = float(score_raw)
            except (TypeError, ValueError, OverflowError) as exc:
                raise RuntimeError(f"Reranker devolveu score inválido: {score_raw!r}") from exc
            if not math.isfinite(score_val):
                raise RuntimeError("Reranker devolveu score não finito.")
            metadados = dict(doc.metadados)
            if "score_denso" not in metadados:
                metadados["score_denso"] = doc.score
            score_denso = _numero_finito(metadados.get("score_denso"))
            metadados["score_denso"] = score_denso
            metadados["score_reranker"] = score_val
            novo_doc = replace(
                doc,
                score=score_val,
                metadados=metadados,
                chunks=list(doc.chunks),
            )
            chave_id = _chave_desempate(metadados.get("chunk_id", idx))
            anotados.append((score_val, score_denso, chave_id, idx, novo_doc))

        anotados.sort(
            key=lambda item: (
                -item[0],
                0 if item[1] is not None else 1,
                -(item[1] if item[1] is not None else 0.0),
                item[2],
                item[3],
            )
        )
        return [item[4] for item in anotados[:top_k]]
