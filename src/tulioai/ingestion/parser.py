"""Parser de notas Markdown baseado na árvore sintática do CommonMark."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import unquote, urlsplit

import structlog
import yaml
from markdown_it import MarkdownIt
from markdown_it.rules_block import StateBlock
from markdown_it.rules_inline import StateInline
from markdown_it.token import Token

from tulioai.ingestion.paths import resolver_na_base

TipoBloco = Literal["texto", "codigo", "tabela", "formula"]

logger = structlog.get_logger(__name__)

_RE_WIKILINK = re.compile(r"(!?)\[\[([^\[\]\n]+)\]\]")
_RE_TAG = re.compile(r"(?:^|(?<=[\s(\[{,:;]))#([\w/-]+)")


@dataclass(frozen=True)
class LinkInterno:
    """Representa um link interno extraído de uma nota.

    Attributes:
        alvo: Caminho ou nome de destino do link.
        ancora: Seção ou bloco referenciado após `#`, se houver.
        alias: Texto alternativo exibido para o link, se houver.
        embutido: Indica se o link é uma incorporação `![[...]]`.
    """

    alvo: str
    ancora: str | None = None
    alias: str | None = None
    embutido: bool = False


@dataclass(frozen=True)
class Bloco:
    """Representa um bloco de primeiro nível recortado da nota.

    Attributes:
        tipo: Categoria estrutural do bloco.
        texto: Conteúdo original recortado das linhas da fonte.
        trilha: Sequência de títulos abertos que contextualizam o bloco.
    """

    tipo: TipoBloco
    texto: str
    trilha: tuple[str, ...] = ()


@dataclass(frozen=True)
class Nota:
    """Representa uma nota Markdown estruturada após o parsing.

    Attributes:
        caminho: Caminho da nota no formato POSIX.
        titulo: Título resolvido por frontmatter, H1 ou nome do arquivo.
        frontmatter: Metadados YAML extraídos do cabeçalho.
        tags: Tags únicas sem `#`, na ordem de aparição.
        links: Links internos extraídos fora de código e fórmula.
        blocos: Blocos estruturais de primeiro nível da nota.
    """

    caminho: str
    titulo: str
    frontmatter: dict[str, Any]
    tags: tuple[str, ...]
    links: tuple[LinkInterno, ...]
    blocos: tuple[Bloco, ...]


def _regra_formula_bloco(
    state: StateBlock,
    start_line: int,
    end_line: int,
    silent: bool,
) -> bool:
    """Reconhece blocos de fórmula delimitados por linhas com `$$`."""
    if state.sCount[start_line] - state.blkIndent >= 4:
        return False
    pos = state.bMarks[start_line] + state.tShift[start_line]
    fim = state.eMarks[start_line]
    linha_inicial = state.src[pos:fim].rstrip()
    if not linha_inicial.startswith("$$"):
        return False

    proxima_linha = start_line + 1
    abertura = linha_inicial[2:]
    if "$$" in abertura:
        # `$$a$$ é assim` é texto: sem esta saída, a busca pelo fechamento
        # engoliria tudo até a próxima fórmula da nota.
        if abertura.index("$$") != len(abertura) - 2:
            return False
    else:
        fechou = False
        while proxima_linha < end_line and not fechou:
            p = state.bMarks[proxima_linha] + state.tShift[proxima_linha]
            fechou = "$$" in state.src[p : state.eMarks[proxima_linha]]
            proxima_linha += 1
        if not fechou:
            return False

    if silent:
        return True
    token = state.push("formula_block", "math", 0)
    token.block = True
    token.markup = "$$"
    token.map = [start_line, proxima_linha]
    token.content = state.getLines(start_line, proxima_linha, state.blkIndent, False)
    state.line = proxima_linha
    return True


def _regra_wikilink(state: StateInline, silent: bool) -> bool:
    """Reconhece `[[...]]` antes da ênfase, que quebraria `[[__init__]]`."""
    match = _RE_WIKILINK.match(state.src, state.pos, state.posMax)
    if match is None:
        return False
    if not silent:
        state.push("wikilink", "", 0).content = match.group(0)
    state.pos = match.end()
    return True


def _criar_parser() -> MarkdownIt:
    """Constrói o parser CommonMark com suporte a tabelas e fórmulas em bloco."""
    md = MarkdownIt("commonmark").enable("table")
    md.block.ruler.before(
        "fence",
        "formula_block",
        _regra_formula_bloco,
        {"alt": ["paragraph", "reference", "blockquote", "list"]},
    )
    md.inline.ruler.before("link", "wikilink", _regra_wikilink)
    return md


_PARSER = _criar_parser()


_MAX_YAML_BYTES = 65_536
_MAX_YAML_PROFUNDIDADE = 20


class _FrontmatterLoader(yaml.SafeLoader):
    """SafeLoader que recusa aliases YAML e limita profundidade de aninhamento."""

    def __init__(self, stream: str) -> None:
        super().__init__(stream)
        self._profundidade = 0

    def compose_node(self, parent: yaml.Node | None, index: int) -> yaml.Node | None:
        if isinstance(self.peek_event(), yaml.AliasEvent):
            raise yaml.constructor.ConstructorError(
                None, None, "Aliases YAML não são permitidos no frontmatter."
            )
        if self._profundidade >= _MAX_YAML_PROFUNDIDADE:
            raise yaml.constructor.ConstructorError(
                None, None, "Frontmatter excedeu profundidade máxima permitida."
            )
        self._profundidade += 1
        try:
            return super().compose_node(parent, index)
        finally:
            self._profundidade -= 1


def _extrair_frontmatter(texto: str, caminho: str) -> tuple[dict[str, Any], str]:
    """Separa e interpreta o frontmatter YAML quando presente no início."""
    linhas = texto.split("\n")
    if not linhas or linhas[0].rstrip() != "---":
        return {}, texto
    fim = next((i for i in range(1, len(linhas)) if linhas[i].rstrip() == "---"), None)
    if fim is None:
        return {}, texto

    yaml_bruto = "\n".join(linhas[1:fim])
    corpo = "\n".join(linhas[fim + 1 :])
    if len(yaml_bruto.encode("utf-8")) > _MAX_YAML_BYTES:
        logger.warning("frontmatter_grande_demais", caminho=caminho)
        return {}, corpo
    try:
        carregado = yaml.load(yaml_bruto, Loader=_FrontmatterLoader)  # noqa: S506
    except (yaml.YAMLError, ValueError, RecursionError) as erro:
        logger.warning("frontmatter_invalido", caminho=caminho, tipo=type(erro).__name__)
        return {}, corpo
    if carregado is None:
        return {}, corpo
    if not isinstance(carregado, dict):
        logger.warning("frontmatter_nao_mapa", caminho=caminho, tipo=type(carregado).__name__)
        return {}, corpo
    return {str(chave): valor for chave, valor in carregado.items()}, corpo


def _extrair_tags_frontmatter(
    frontmatter: dict[str, Any],
    registrar_tag: Callable[[str], None],
) -> None:
    """Registra tags declaradas na chave `tags` do frontmatter."""
    bruto = frontmatter.get("tags")
    if isinstance(bruto, str):
        for parte in re.split(r"[\s,]+", bruto):
            registrar_tag(parte)
    elif isinstance(bruto, list):
        for item in bruto:
            if isinstance(item, str):
                for parte in re.split(r"[\s,]+", item):
                    registrar_tag(parte)


def _texto_inline(token: Token) -> str:
    """Extrai o texto legível de um token inline."""
    if not token.children:
        return token.content.strip()
    partes: list[str] = []
    for filho in token.children:
        if filho.type in ("text", "code_inline", "wikilink"):
            partes.append(filho.content)
        elif filho.type in ("softbreak", "hardbreak"):
            partes.append(" ")
    return "".join(partes).strip() or token.content.strip()


def _parsear_wikilink(bruto: str, embutido: bool) -> LinkInterno | None:
    """Converte o miolo de um wikilink em `LinkInterno`."""
    normalizado = bruto.replace(r"\|", "|")
    if "|" in normalizado:
        destino, alias_bruto = normalizado.split("|", 1)
        alias = alias_bruto.strip() or None
    else:
        destino = normalizado
        alias = None
    if "#" in destino:
        alvo_bruto, ancora_bruta = destino.split("#", 1)
        alvo = alvo_bruto.strip()
        ancora = ancora_bruta.strip() or None
    else:
        alvo = destino.strip()
        ancora = None
    if not alvo and not ancora:
        return None
    return LinkInterno(alvo=alvo, ancora=ancora, alias=alias, embutido=embutido)


def _parsear_link_markdown(href: str, alias: str | None) -> LinkInterno | None:
    """Converte um link Markdown relativo para `.md` em `LinkInterno`."""
    partes = urlsplit(href.strip())
    if partes.scheme or partes.netloc or partes.path.startswith("/"):
        return None
    alvo = unquote(partes.path)
    if not alvo.lower().endswith(".md"):
        return None
    ancora = unquote(partes.fragment) if partes.fragment else None
    return LinkInterno(alvo=alvo, ancora=ancora, alias=alias or None, embutido=False)


def _extrair_inline(
    filhos: list[Token],
    registrar_tag: Callable[[str], None],
    links: list[LinkInterno],
) -> None:
    """Extrai tags e links dos filhos de um token inline fora de código."""
    total = len(filhos)
    for indice, filho in enumerate(filhos):
        if filho.type == "text":
            for match in _RE_TAG.finditer(filho.content):
                registrar_tag(match.group(1))
        elif filho.type == "wikilink":
            embutido = filho.content.startswith("!")
            link = _parsear_wikilink(filho.content.lstrip("!")[2:-2], embutido)
            if link is not None:
                links.append(link)
        elif filho.type == "link_open":
            href = filho.attrGet("href")
            if not isinstance(href, str):
                continue
            partes_alias: list[str] = []
            profundidade = 1
            j = indice + 1
            while j < total and profundidade > 0:
                atual = filhos[j]
                if atual.type == "link_open":
                    profundidade += 1
                elif atual.type == "link_close":
                    profundidade -= 1
                elif atual.type in ("text", "code_inline"):
                    partes_alias.append(atual.content)
                elif atual.type in ("softbreak", "hardbreak"):
                    partes_alias.append(" ")
                j += 1
            link = _parsear_link_markdown(href, "".join(partes_alias).strip() or None)
            if link is not None:
                links.append(link)


def _tipo_bloco(nome: str) -> TipoBloco:
    """Mapeia o tipo de token de topo para a categoria de bloco."""
    if nome in ("fence", "code_block"):
        return "codigo"
    if nome == "table_open":
        return "tabela"
    if nome == "formula_block":
        return "formula"
    return "texto"


def _resolver_titulo(frontmatter: dict[str, Any], primeiro_h1: str | None, caminho: str) -> str:
    """Resolve o título da nota na ordem frontmatter, H1 e nome do arquivo."""
    for chave in ("title", "titulo"):
        valor = frontmatter.get(chave)
        if isinstance(valor, str) and valor.strip():
            return valor.strip()
    return primeiro_h1 or Path(caminho).stem


def parsear_nota(texto: str, caminho: str) -> Nota:
    """Faz o parsing puro de uma nota Markdown em estruturas tipadas.

    Args:
        texto: Conteúdo textual completo da nota.
        caminho: Caminho da nota em formato POSIX para metadados e fallback de título.

    Returns:
        Estrutura imutável `Nota` com metadados, tags, links e blocos.
    """
    normalizado = texto.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    frontmatter, corpo = _extrair_frontmatter(normalizado, caminho)

    vistas: set[str] = set()
    tags: list[str] = []

    def registrar_tag(bruta: str) -> None:
        limpa = bruta.strip().lstrip("#").strip("/")
        if not limpa or limpa.isdigit() or not any(c.isalnum() for c in limpa):
            return
        chave = limpa.casefold()
        if chave not in vistas:
            vistas.add(chave)
            tags.append(limpa)

    _extrair_tags_frontmatter(frontmatter, registrar_tag)

    linhas = corpo.split("\n")
    tokens = _PARSER.parse(corpo)
    links: list[LinkInterno] = []
    blocos: list[Bloco] = []
    pilha_trilha: list[tuple[int, str]] = []
    primeiro_h1: str | None = None
    proxima_linha = 0

    def registrar_bloco(tipo: TipoBloco, inicio: int, fim: int) -> None:
        recorte = "\n".join(linhas[inicio:fim]).strip("\n")
        if recorte.strip():
            trilha = tuple(nome for _, nome in pilha_trilha)
            blocos.append(Bloco(tipo=tipo, texto=recorte, trilha=trilha))

    for indice, token in enumerate(tokens):
        if token.type == "inline" and token.children:
            _extrair_inline(token.children, registrar_tag, links)
            continue
        if token.level != 0 or token.nesting < 0 or token.map is None:
            continue
        inicio, fim = token.map
        # Definição de referência (`[g]: guia.md "Guia"`) não gera token.
        registrar_bloco("texto", proxima_linha, inicio)
        proxima_linha = fim
        if token.type == "heading_open":
            nivel = int(token.tag[1])
            proximo = tokens[indice + 1] if indice + 1 < len(tokens) else None
            titulo_secao = _texto_inline(proximo) if proximo and proximo.type == "inline" else ""
            if nivel == 1 and primeiro_h1 is None and titulo_secao:
                primeiro_h1 = titulo_secao
            while pilha_trilha and pilha_trilha[-1][0] >= nivel:
                pilha_trilha.pop()
            if titulo_secao:
                pilha_trilha.append((nivel, titulo_secao))
            continue
        if token.type != "hr":
            registrar_bloco(_tipo_bloco(token.type), inicio, fim)
    registrar_bloco("texto", proxima_linha, len(linhas))

    titulo = _resolver_titulo(frontmatter, primeiro_h1, caminho)
    return Nota(
        caminho=caminho,
        titulo=titulo,
        frontmatter=frontmatter,
        tags=tuple(tags),
        links=tuple(links),
        blocos=tuple(blocos),
    )


def carregar_nota(raiz: Path, caminho: Path | str) -> Nota:
    """Lê uma nota em UTF-8 dentro da base segura e retorna o resultado parseado.

    Args:
        raiz: Diretório base permitido para leitura.
        caminho: Caminho relativo à raiz ou absoluto dentro da base.

    Returns:
        Estrutura imutável `Nota` com `caminho` relativo à raiz em formato POSIX.

    Raises:
        CaminhoInseguroError: Quando o caminho aponta para fora da raiz.
        FileNotFoundError: Quando o arquivo não existe.
    """
    raiz_resolvida = raiz.resolve()
    arquivo = resolver_na_base(raiz_resolvida, caminho)
    conteudo = arquivo.read_text(encoding="utf-8-sig")
    relativo = arquivo.relative_to(raiz_resolvida).as_posix()
    return parsear_nota(conteudo, relativo)
