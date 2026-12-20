"""Entidades de domínio do TulioAI."""

from dataclasses import dataclass, field
from typing import Any, Literal

ModoResposta = Literal["consulta", "socratico", "revisao"]


@dataclass
class Pergunta:
    """Representa uma pergunta feita pelo usuário.

    Attributes:
        texto: Texto bruto da pergunta.
        modo: Modo pedagógico selecionado para responder.
    """

    texto: str
    modo: ModoResposta = "consulta"


@dataclass
class Chunk:
    """Representa um trecho segmentado de um arquivo Markdown.

    Attributes:
        texto: Conteúdo original do trecho.
        texto_contextual: Trecho prefixado com caminho e hierarquia de títulos.
        caminho: Caminho relativo do arquivo de origem.
        secao: Trilha de cabeçalhos onde o trecho aparece.
        indice: Posição sequencial do chunk dentro do documento.
        metadados: Metadados adicionais extraídos do documento.
    """

    texto: str
    texto_contextual: str
    caminho: str
    secao: str = ""
    indice: int = 0
    metadados: dict[str, Any] = field(default_factory=dict)


@dataclass
class Documento:
    """Representa um documento ou trecho recuperado da base de conhecimento.

    Attributes:
        conteudo: Texto do documento ou chunk.
        caminho: Caminho relativo do arquivo de origem.
        titulo: Título principal do documento.
        secao: Trilha de cabeçalhos associada ao conteúdo.
        score: Pontuação de relevância atribuída pelo recuperador ou reranker.
        metadados: Metadados estruturais e pontuações intermediárias.
        chunks: Lista opcional de trechos derivados do documento.
    """

    conteudo: str
    caminho: str | None = None
    titulo: str | None = None
    secao: str | None = None
    score: float | None = None
    metadados: dict[str, Any] = field(default_factory=dict)
    chunks: list[str] = field(default_factory=list)


@dataclass
class Fonte:
    """Representa uma fonte citada em uma resposta.

    Attributes:
        caminho: Caminho relativo do arquivo Markdown de origem.
        secao: Seção ou trilha de cabeçalhos referenciada.
        trecho: Trecho de apoio recuperado.
        relevancia_score: Pontuação numérica de relevância, se disponível.
    """

    caminho: str
    secao: str | None = None
    trecho: str | None = None
    relevancia_score: float | None = None


@dataclass
class Resposta:
    """Representa uma resposta produzida pelo sistema RAG.

    Attributes:
        texto: Texto gerado ou mensagem de abstenção.
        fontes: Fontes utilizadas e deduplicadas.
        confianca: Confiança agregada no intervalo [0.0, 1.0].
        absteve: Indica se o sistema optou por não responder por falta de evidência.
    """

    texto: str
    fontes: list[Fonte] = field(default_factory=list)
    confianca: float | None = None
    absteve: bool = False


@dataclass
class Mensagem:
    """Representa uma mensagem armazenada no histórico de uma sessão.

    Attributes:
        role: Papel do autor da mensagem.
        content: Texto da mensagem.
        fontes: Fontes associadas a respostas do assistente.
        created_at: Carimbo de data e hora em formato ISO 8601.
    """

    role: Literal["user", "assistant"]
    content: str
    fontes: list[Fonte] = field(default_factory=list)
    created_at: str | None = None


@dataclass
class Sessao:
    """Representa uma sessão persistida de estudo.

    Attributes:
        id: Identificador único da sessão.
        titulo: Título exibido na interface.
        modo: Modo pedagógico padrão da sessão.
        created_at: Data de criação em ISO 8601.
        updated_at: Data da última interação em ISO 8601.
    """

    id: str
    titulo: str
    modo: ModoResposta = "consulta"
    created_at: str | None = None
    updated_at: str | None = None
