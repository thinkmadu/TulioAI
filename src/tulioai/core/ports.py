"""Protocolos (interfaces estruturais) da arquitetura modular do TulioAI."""

from collections.abc import Iterator, Sequence
from typing import Protocol

from tulioai.core.entities import Documento


class EmbedderProtocol(Protocol):
    """Contrato para adaptadores de geração de embeddings."""

    def embed_query(self, texto: str) -> list[float]:
        """Gera vetor normalizado para uma consulta.

        Args:
            texto: Texto da pergunta.

        Returns:
            Vetor de ponto flutuante.
        """
        ...

    def embed_documents(self, textos: Sequence[str]) -> list[list[float]]:
        """Gera vetores normalizados para múltiplos trechos.

        Args:
            textos: Sequência de textos a codificar.

        Returns:
            Lista de vetores correspondentes.
        """
        ...


class VectorStoreProtocol(Protocol):
    """Contrato para armazenamento e busca híbrida de trechos."""

    def search_dense(self, query_vector: Sequence[float], k: int) -> list[Documento]:
        """Executa busca vetorial pelos ``k`` trechos mais próximos.

        Args:
            query_vector: Vetor da consulta.
            k: Quantidade máxima de resultados.

        Returns:
            Documentos ordenados por similaridade.
        """
        ...

    def search_lexical(self, query: str, k: int) -> list[Documento]:
        """Executa busca lexical (BM25/FTS5) pelos ``k`` melhores trechos.

        Args:
            query: Texto da consulta.
            k: Quantidade máxima de resultados.

        Returns:
            Documentos ordenados por relevância lexical.
        """
        ...


class RerankerProtocol(Protocol):
    """Contrato para reordenação semântica de candidatos."""

    def rerank(
        self,
        pergunta: str,
        documentos: Sequence[Documento],
        top_k: int,
    ) -> list[Documento]:
        """Reordena candidatos e devolve até ``top_k`` documentos.

        Args:
            pergunta: Pergunta do usuário.
            documentos: Candidatos recuperados.
            top_k: Número de trechos a manter.

        Returns:
            Lista reordenada de documentos.
        """
        ...


class LLMClientProtocol(Protocol):
    """Contrato para clientes de geração de texto."""

    def gerar(
        self,
        sistema: str,
        usuario: str,
        *,
        think: bool = False,
    ) -> str:
        """Gera resposta completa em chamada síncrona.

        Args:
            sistema: Instrução de sistema.
            usuario: Mensagem do usuário contendo contexto delimitado.
            think: Habilita modo de raciocínio quando suportado pelo modelo.

        Returns:
            Texto gerado pelo modelo.
        """
        ...

    def gerar_stream(
        self,
        sistema: str,
        usuario: str,
        *,
        think: bool = False,
    ) -> Iterator[str]:
        """Gera resposta em fluxo incremental de fragmentos de texto.

        Args:
            sistema: Instrução de sistema.
            usuario: Mensagem do usuário contendo contexto delimitado.
            think: Habilita modo de raciocínio quando suportado pelo modelo.

        Yields:
            Fragmentos de texto na ordem de geração.
        """
        ...


class RetrieverProtocol(Protocol):
    """Protocolo simplificado para adaptadores de recuperação."""

    def recuperar(self, pergunta: str, k: int) -> list[Documento]:
        """Recupera até ``k`` documentos relevantes para a pergunta.

        Args:
            pergunta: Texto da pergunta.
            k: Número máximo de documentos.

        Returns:
            Documentos relevantes.
        """
        ...


class GeneratorProtocol(Protocol):
    """Protocolo simplificado para adaptadores de geração."""

    def gerar(self, pergunta: str, contexto: Sequence[Documento]) -> str:
        """Gera resposta com base na pergunta e no contexto fornecido.

        Args:
            pergunta: Texto da pergunta.
            contexto: Documentos recuperados.

        Returns:
            Texto da resposta gerada.
        """
        ...
