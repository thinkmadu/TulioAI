"""Adaptadores HTTP para embeddings e geração de texto no Ollama."""

import hashlib
import ipaddress
import json
import math
from collections.abc import Iterator, Sequence
from typing import Any, Self

import httpx

_URL_PADRAO = "http://127.0.0.1:11434"
_TIMEOUT_PADRAO = httpx.Timeout(300.0, connect=10.0)
_PREFIXO_CONSULTA_GEMMA = "task: search result | query: "
_PREFIXO_DOCUMENTO_GEMMA = "title: none | text: "
_MAX_FLOAT32 = 3.4028234663852886e38


class OllamaError(RuntimeError):
    """Indica falha retornada pelo servidor Ollama ou resposta inválida."""


class OllamaIndisponivelError(OllamaError):
    """Indica falha de conexão com o servidor Ollama configurado."""


def _eh_loopback(host: str) -> bool:
    """Indica se o host aponta para o próprio computador."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def criar_cliente_ollama(base_url: str, timeout: httpx.Timeout) -> httpx.Client:
    """Cria o cliente HTTP do Ollama sem proxy quando o servidor é local.

    O httpx aplica ``HTTP_PROXY`` até a ``127.0.0.1`` se ``NO_PROXY`` não estiver
    definido, o que mandaria trechos das notas para fora da máquina.

    Args:
        base_url: URL base do servidor Ollama.
        timeout: Limites de tempo das requisições.

    Returns:
        Cliente que só lê proxy do ambiente quando o servidor é remoto.
    """
    local = _eh_loopback(httpx.URL(base_url).host)
    return httpx.Client(base_url=base_url, timeout=timeout, trust_env=not local)


def _extrair_erro_corpo(response: httpx.Response) -> str | None:
    """Extrai o campo ``error`` de uma resposta JSON de erro, se presente."""
    try:
        dados = response.json()
    except ValueError:
        return None
    if isinstance(dados, dict):
        erro = dados.get("error")
        if isinstance(erro, str) and erro.strip():
            return erro.strip()
    return None


def _verificar_status(response: httpx.Response, modelo: str, *, ler_corpo: bool = False) -> None:
    """Valida o status HTTP da resposta do Ollama e lança ``OllamaError`` em falhas.

    Args:
        response: Resposta HTTP recebida do Ollama.
        modelo: Nome do modelo consultado, usado em mensagens orientativas.
        ler_corpo: Se verdadeiro, lê o corpo do fluxo antes de inspecionar o erro.

    Raises:
        OllamaError: Se o status HTTP indicar erro (4xx ou 5xx).
    """
    if not response.is_error:
        return
    if ler_corpo:
        response.read()
    if response.status_code == 404:
        raise OllamaError(
            f"Modelo '{modelo}' não encontrado no Ollama (HTTP 404). "
            f"Baixe com: ollama pull {modelo}"
        )
    detalhe = _extrair_erro_corpo(response)
    if detalhe:
        raise OllamaError(f"Erro do Ollama (HTTP {response.status_code}): {detalhe}")
    raise OllamaError(f"Erro do Ollama (HTTP {response.status_code}).")


def _erro_conexao(base_url: httpx.URL, exc: Exception) -> OllamaIndisponivelError:
    """Constrói erro de indisponibilidade com URL e orientação de inicialização."""
    url = str(base_url).rstrip("/")
    return OllamaIndisponivelError(
        f"Não foi possível conectar ao Ollama em {url}. Inicie o servidor com: ollama serve"
    )


def _decodificar_objeto_json(texto: str) -> dict[str, Any]:
    """Decodifica uma string JSON garantindo que o resultado seja um dicionário."""
    try:
        dados = json.loads(texto)
    except json.JSONDecodeError as exc:
        raise OllamaError(f"Resposta JSON inválida do Ollama: {exc}") from exc
    if not isinstance(dados, dict):
        raise OllamaError("Resposta inesperada do Ollama: esperado objeto JSON.")
    return dados


def _pedir_chat(client: httpx.Client, payload: dict[str, Any]) -> dict[str, Any]:
    """Chama ``/api/chat`` sem streaming e devolve o JSON já conferido."""
    try:
        response = client.post("/api/chat", json=payload)
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        raise _erro_conexao(client.base_url, exc) from exc
    except httpx.HTTPError as exc:
        raise OllamaError(f"Falha HTTP ao gerar resposta no Ollama: {exc}") from exc
    _verificar_status(response, payload["model"])
    dados = _decodificar_objeto_json(response.text)
    if dados.get("error"):
        raise OllamaError(f"Erro do Ollama: {dados['error']}")
    return dados


class OllamaEmbedder:
    """Adaptador de embeddings via endpoint ``/api/embed`` do Ollama."""

    def __init__(
        self,
        modelo: str,
        dimensao: int,
        *,
        base_url: str = _URL_PADRAO,
        client: httpx.Client | None = None,
    ) -> None:
        """Inicializa o adaptador de embeddings.

        Args:
            modelo: Nome do modelo de embeddings no Ollama.
            dimensao: Dimensão esperada dos vetores retornados.
            base_url: URL base do servidor Ollama quando ``client`` não é fornecido.
            client: Cliente HTTP opcional injetado para testes ou reutilização.
        """
        self._modelo = modelo
        self._dimensao = dimensao
        self._client_proprio = client is None
        self._client = client or criar_cliente_ollama(base_url, _TIMEOUT_PADRAO)

    def __enter__(self) -> Self:
        """Retorna o próprio adaptador ao entrar no gerenciador de contexto.

        Returns:
            Instância atual de ``OllamaEmbedder``.
        """
        return self

    def __exit__(self, *_args: object) -> None:
        """Encerra o cliente HTTP interno ao sair do gerenciador de contexto."""
        self.fechar()

    def fechar(self) -> None:
        """Fecha o cliente HTTP quando criado internamente pelo adaptador."""
        if self._client_proprio:
            self._client.close()

    def _usa_prefixo_gemma(self) -> bool:
        """Verifica se o modelo requer os prefixos do cartão EmbeddingGemma."""
        return self._modelo.lower().startswith("embeddinggemma")

    def _requisitar(self, entradas: list[str]) -> list[list[float]]:
        """Envia o lote de textos ao ``/api/embed`` e valida os vetores retornados."""
        payload = {
            "model": self._modelo,
            "input": entradas,
            "dimensions": self._dimensao,
            "truncate": True,
        }
        try:
            response = self._client.post("/api/embed", json=payload)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise _erro_conexao(self._client.base_url, exc) from exc
        except httpx.HTTPError as exc:
            raise OllamaError(f"Falha HTTP ao gerar embeddings no Ollama: {exc}") from exc

        _verificar_status(response, self._modelo)
        dados = _decodificar_objeto_json(response.text)
        if dados.get("error"):
            raise OllamaError(f"Erro do Ollama: {dados['error']}")
        vetores = dados.get("embeddings")
        if not isinstance(vetores, list) or len(vetores) != len(entradas):
            raise OllamaError(
                f"Quantidade de embeddings inválida: esperado {len(entradas)}, "
                f"recebido {len(vetores) if isinstance(vetores, list) else 'inválido'}."
            )

        resultado: list[list[float]] = []
        for vetor in vetores:
            if not isinstance(vetor, list) or len(vetor) != self._dimensao:
                raise OllamaError(f"Dimensão de embedding inválida: esperado {self._dimensao}.")
            if not all(
                isinstance(v, int | float)
                and not isinstance(v, bool)
                and math.isfinite(v)
                and abs(v) <= _MAX_FLOAT32
                for v in vetor
            ):
                raise OllamaError(
                    "Vetor de embedding contém valores não numéricos, não finitos "
                    "ou fora da faixa float32."
                )
            resultado.append([float(v) for v in vetor])
        return resultado

    def embed_query(self, texto: str) -> list[float]:
        """Gera vetor de embedding para uma pergunta.

        Args:
            texto: Texto da consulta do usuário.

        Returns:
            Vetor de ponto flutuante com ``dimensao`` posições.

        Raises:
            OllamaIndisponivelError: Se o servidor Ollama não responder.
            OllamaError: Se o modelo não existir ou a resposta for inválida.
        """
        entrada = f"{_PREFIXO_CONSULTA_GEMMA}{texto}" if self._usa_prefixo_gemma() else texto
        return self._requisitar([entrada])[0]

    def embed_documents(self, textos: Sequence[str]) -> list[list[float]]:
        """Gera vetores de embedding para uma sequência de documentos.

        Args:
            textos: Textos a codificar em lote.

        Returns:
            Lista de vetores na mesma ordem de ``textos``.

        Raises:
            OllamaIndisponivelError: Se o servidor Ollama não responder.
            OllamaError: Se o modelo não existir ou a resposta for inválida.
        """
        if not textos:
            return []
        if self._usa_prefixo_gemma():
            entradas = [f"{_PREFIXO_DOCUMENTO_GEMMA}{texto}" for texto in textos]
        else:
            entradas = list(textos)
        return self._requisitar(entradas)


class OllamaLLM:
    """Adaptador de geração de texto via endpoint ``/api/chat`` do Ollama."""

    def __init__(
        self,
        modelo: str,
        *,
        temperatura: float = 0.1,
        max_tokens: int = 768,
        janela: int = 4096,
        base_url: str = _URL_PADRAO,
        client: httpx.Client | None = None,
    ) -> None:
        """Inicializa o cliente de geração de texto.

        Args:
            modelo: Nome do modelo de linguagem no Ollama.
            temperatura: Temperatura de amostragem.
            max_tokens: Limite máximo de tokens gerados por resposta.
            janela: Tamanho da janela de contexto (``num_ctx``).
            base_url: URL base do servidor Ollama quando ``client`` não é fornecido.
            client: Cliente HTTP opcional injetado para testes ou reutilização.
        """
        self._modelo = modelo
        self._temperatura = temperatura
        self._max_tokens = max_tokens
        self._janela = janela
        self._client_proprio = client is None
        self._client = client or criar_cliente_ollama(base_url, _TIMEOUT_PADRAO)

    def __enter__(self) -> Self:
        """Retorna o próprio adaptador ao entrar no gerenciador de contexto.

        Returns:
            Instância atual de ``OllamaLLM``.
        """
        return self

    def __exit__(self, *_args: object) -> None:
        """Encerra o cliente HTTP interno ao sair do gerenciador de contexto."""
        self.fechar()

    def fechar(self) -> None:
        """Fecha o cliente HTTP quando criado internamente pelo adaptador."""
        if self._client_proprio:
            self._client.close()

    def _montar_payload(
        self,
        sistema: str,
        usuario: str,
        *,
        think: bool,
        stream: bool,
    ) -> dict[str, Any]:
        """Monta o corpo da requisição para ``/api/chat``."""
        return {
            "model": self._modelo,
            "messages": [
                {"role": "system", "content": sistema},
                {"role": "user", "content": usuario},
            ],
            "think": think,
            "stream": stream,
            "options": {
                "temperature": self._temperatura,
                "num_predict": self._max_tokens,
                "num_ctx": self._janela,
            },
        }

    def gerar(self, sistema: str, usuario: str, *, think: bool = False) -> str:
        """Gera uma resposta completa sem streaming.

        Args:
            sistema: Instrução de sistema para o modelo.
            usuario: Mensagem do usuário contendo contexto delimitado.
            think: Habilita raciocínio estendido quando suportado pelo modelo.

        Returns:
            Texto completo devolvido pelo modelo.

        Raises:
            OllamaIndisponivelError: Se o servidor Ollama não responder.
            OllamaError: Se o servidor devolver erro ou resposta malformada.
        """
        payload = self._montar_payload(sistema, usuario, think=think, stream=False)
        dados = _pedir_chat(self._client, payload)
        mensagem = dados.get("message")
        if isinstance(mensagem, dict) and isinstance(mensagem.get("content"), str):
            return mensagem["content"]
        raise OllamaError("Resposta inválida do Ollama: campo 'message.content' ausente.")

    def gerar_stream(
        self,
        sistema: str,
        usuario: str,
        *,
        think: bool = False,
    ) -> Iterator[str]:
        """Gera fragmentos de texto em streaming NDJSON a partir do Ollama.

        Args:
            sistema: Instrução de sistema para o modelo.
            usuario: Mensagem do usuário contendo contexto delimitado.
            think: Habilita raciocínio estendido quando suportado pelo modelo.

        Yields:
            Fragmentos não vazios de ``message.content`` na ordem recebida.

        Raises:
            OllamaIndisponivelError: Se o servidor Ollama não responder.
            OllamaError: Se ocorrer erro HTTP, JSON inválido ou linha ``error``.
        """
        payload = self._montar_payload(sistema, usuario, think=think, stream=True)
        try:
            with self._client.stream("POST", "/api/chat", json=payload) as response:
                _verificar_status(response, self._modelo, ler_corpo=True)
                for linha in response.iter_lines():
                    if not linha.strip():
                        continue
                    evento = _decodificar_objeto_json(linha)
                    if evento.get("error"):
                        raise OllamaError(f"Erro do Ollama durante o streaming: {evento['error']}")
                    mensagem = evento.get("message")
                    if isinstance(mensagem, dict):
                        conteudo = mensagem.get("content")
                        if isinstance(conteudo, str) and conteudo:
                            yield conteudo
                    if evento.get("done") is True:
                        break
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise _erro_conexao(self._client.base_url, exc) from exc
        except httpx.HTTPError as exc:
            raise OllamaError(f"Falha HTTP durante streaming do Ollama: {exc}") from exc


MODELO_JUIZ = "qwen3.5:4b"
_INSTRUCAO_JUIZ = """\
Você confere se uma afirmação é sustentada por trechos de notas. Use só os trechos, nunca o que \
você já sabe.
Responda "sim" se tudo o que a afirmação diz está nos trechos ou decorre diretamente deles, \
mesmo com outras palavras.
Responda "não" se alguma parte falta nos trechos ou os contradiz: um número, um nome, uma causa \
ou uma negação trocada já basta."""
_PEDIDO_JUIZ = """\
Trechos:
{trechos}

Afirmação: {afirmacao}

Os trechos sustentam a afirmação inteira? Responda só com sim ou não."""


class OllamaJuiz:
    """Estima se trechos de notas sustentam uma afirmação, pela chance de o modelo dizer "sim"."""

    def __init__(
        self,
        modelo: str = MODELO_JUIZ,
        *,
        janela: int = 8192,
        base_url: str = _URL_PADRAO,
        client: httpx.Client | None = None,
    ) -> None:
        """Inicializa o juiz.

        Args:
            modelo: Nome do modelo no Ollama.
            janela: Tamanho da janela de contexto (``num_ctx``).
            base_url: URL base do servidor Ollama quando ``client`` não é fornecido.
            client: Cliente HTTP opcional injetado para testes ou reutilização.
        """
        self._modelo = modelo
        self._janela = janela
        self._client = client or criar_cliente_ollama(base_url, _TIMEOUT_PADRAO)
        self._digest: str | None = None

    @property
    def identidade(self) -> dict[str, str]:
        """Modelo, digest dos pesos e hash da instrução: juízes diferentes não se comparam.

        Raises:
            OllamaIndisponivelError: Se o servidor Ollama não responder.
            OllamaError: Se o modelo não estiver baixado.
        """
        digest = self._digest = self._digest or self._consultar_digest()
        instrucao = hashlib.sha256(f"{_INSTRUCAO_JUIZ}{_PEDIDO_JUIZ}".encode()).hexdigest()
        return {"modelo": self._modelo, "digest": digest, "instrucao": instrucao[:16]}

    def _consultar_digest(self) -> str:
        try:
            response = self._client.get("/api/tags")
        except httpx.HTTPError as exc:
            raise _erro_conexao(self._client.base_url, exc) from exc
        _verificar_status(response, self._modelo)
        modelos = _decodificar_objeto_json(response.text).get("models") or []
        digest = next((m["digest"] for m in modelos if m.get("name") == self._modelo), None)
        if digest is None:
            raise OllamaError(
                f"O juiz usa o modelo '{self._modelo}', que não está no Ollama. "
                f"Baixe com: ollama pull {self._modelo}"
            )
        return str(digest)

    def pontuar(self, trechos: Sequence[str], afirmacao: str) -> float:
        """Devolve de 0 a 1 quanto os trechos, lidos juntos, sustentam a afirmação.

        Raises:
            OllamaIndisponivelError: Se o servidor Ollama não responder.
            OllamaError: Se o servidor falhar ou não informar probabilidades.
        """
        pedido = _PEDIDO_JUIZ.format(trechos="\n\n".join(trechos), afirmacao=afirmacao)
        dados = _pedir_chat(
            self._client,
            {
                "model": self._modelo,
                "messages": [
                    {"role": "system", "content": _INSTRUCAO_JUIZ},
                    {"role": "user", "content": pedido},
                ],
                "think": False,
                "stream": False,
                "logprobs": True,
                "top_logprobs": 10,
                "options": {"temperature": 0, "num_predict": 1, "num_ctx": self._janela},
            },
        )
        try:
            candidatos = dados["logprobs"][0]["top_logprobs"]
            chances = [(c["token"].strip().lower(), math.exp(c["logprob"])) for c in candidatos]
        except (KeyError, IndexError, TypeError) as exc:
            raise OllamaError(
                "O Ollama não informou as probabilidades que o juiz usa. Atualize o Ollama."
            ) from exc
        sim = sum(p for palavra, p in chances if palavra == "sim")
        nao = sum(p for palavra, p in chances if palavra in ("não", "nao", "n"))
        return sim / (sim + nao) if sim else 0.0
