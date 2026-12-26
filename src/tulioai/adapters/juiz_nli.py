"""Juiz local de sustentação: inferência textual em ONNX, sem PyTorch."""

from collections.abc import Callable, Sequence
from typing import Any

import numpy as np

MODELO_JUIZ = "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7"
REVISAO_JUIZ = "b5113eb38ab63efdd7f280f8c144ea8b13f978ce"
ARQUIVO_JUIZ = "onnx/model.onnx"
"""Pesos completos (1,1 GB): a versão quantizada separou bem pior sustentada de não sustentada."""

_MAX_TOKENS = 512
_INDICE_SUSTENTA = 0
Inferencia = Callable[[Sequence[tuple[str, str]]], np.ndarray]


class JuizNli:
    """Estima se uma premissa sustenta uma afirmação.

    O modelo só é baixado e carregado na primeira chamada de ``pontuar``.
    """

    def __init__(
        self,
        *,
        threads: int | None = None,
        tamanho_lote: int = 16,
        inferencia: Inferencia | None = None,
    ) -> None:
        """Prepara o juiz.

        Args:
            threads: Threads do ONNX em CPU, ou ``None`` para o padrão.
            tamanho_lote: Pares avaliados de uma vez.
            inferencia: Função de pares para *logits*, injetável em testes.

        Raises:
            ValueError: Se ``tamanho_lote`` não for positivo.
        """
        if tamanho_lote < 1:
            raise ValueError("tamanho_lote deve ser um inteiro positivo.")
        self._threads = threads
        self._tamanho_lote = tamanho_lote
        self._inferencia = inferencia

    @property
    def identidade(self) -> dict[str, str]:
        """Modelo, revisão e arquivo: juízes diferentes não se comparam."""
        return {"modelo": MODELO_JUIZ, "revisao": REVISAO_JUIZ, "arquivo": ARQUIVO_JUIZ}

    def pontuar(self, premissas: Sequence[str], afirmacao: str) -> list[float]:
        """Devolve, para cada premissa, a probabilidade de ela sustentar a afirmação."""
        if not premissas:
            return []
        if self._inferencia is None:
            self._inferencia = _carregar_modelo(self._threads)
        # Tamanhos parecidos no mesmo lote desperdiçam menos preenchimento.
        ordem = sorted(range(len(premissas)), key=lambda i: len(premissas[i]))
        notas = [0.0] * len(premissas)
        for inicio in range(0, len(ordem), self._tamanho_lote):
            lote = ordem[inicio : inicio + self._tamanho_lote]
            logits = self._inferencia([(premissas[i], afirmacao) for i in lote])
            exp = np.exp(logits - logits.max(axis=1, keepdims=True))
            sustenta = exp[:, _INDICE_SUSTENTA] / exp.sum(axis=1)
            for i, nota in zip(lote, sustenta, strict=True):
                notas[i] = float(nota)
        return notas


def _carregar_modelo(threads: int | None) -> Inferencia:
    """Baixa os pesos na revisão fixada e devolve a função de inferência."""
    import onnxruntime
    from huggingface_hub import hf_hub_download
    from tokenizers import Tokenizer

    opcoes: Any = onnxruntime.SessionOptions()
    if threads is not None:
        opcoes.intra_op_num_threads = threads
    sessao = onnxruntime.InferenceSession(
        hf_hub_download(MODELO_JUIZ, ARQUIVO_JUIZ, revision=REVISAO_JUIZ),
        opcoes,
        providers=["CPUExecutionProvider"],
    )
    tokenizador = Tokenizer.from_file(
        hf_hub_download(MODELO_JUIZ, "tokenizer.json", revision=REVISAO_JUIZ)
    )
    tokenizador.enable_truncation(_MAX_TOKENS, strategy="longest_first")
    tokenizador.enable_padding()

    def inferir(pares: Sequence[tuple[str, str]]) -> np.ndarray:
        codificados = tokenizador.encode_batch(list(pares))
        entradas = {
            "input_ids": np.array([c.ids for c in codificados], dtype=np.int64),
            "attention_mask": np.array([c.attention_mask for c in codificados], dtype=np.int64),
        }
        return np.asarray(sessao.run(None, entradas)[0])

    return inferir
