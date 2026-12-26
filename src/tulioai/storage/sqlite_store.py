"""Armazenamento SQLite único com busca vetorial e lexical."""

import json
import math
import os
import re
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Literal, Self, cast
from uuid import uuid4

import sqlite_vec
import structlog

from tulioai.core.entities import Chunk, Documento, Fonte, Mensagem, ModoResposta, Sessao
from tulioai.core.rules import RegrasDeDominio
from tulioai.ingestion import Nota

logger = structlog.get_logger(__name__)

VERSAO_ESQUEMA = 1
_LIMITE_K_VEC = 4096
_MAX_FLOAT32 = 3.4028234663852886e38
_MAX_FRONTMATTER_BYTES = 262_144
_PALAVRA_RE = re.compile(r"[^\W_]+")
_MODOS_VALIDOS = ("consulta", "socratico", "revisao")
_PAPEIS_VALIDOS = ("user", "assistant")

_DDL_HISTORICO = (
    "CREATE TABLE IF NOT EXISTS sessoes ("
    "id TEXT PRIMARY KEY, titulo TEXT NOT NULL, modo TEXT NOT NULL, "
    "created_at TEXT NOT NULL, updated_at TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS mensagens ("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "sessao_id TEXT NOT NULL REFERENCES sessoes(id) ON DELETE CASCADE, "
    "role TEXT NOT NULL, content TEXT NOT NULL, "
    "fontes TEXT NOT NULL, created_at TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS idx_mensagens_sessao_id ON mensagens(sessao_id)",
)

_DDL_INDICE = (
    "CREATE TABLE IF NOT EXISTS meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS notas ("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, caminho TEXT NOT NULL UNIQUE, "
    "titulo TEXT NOT NULL, sha256 TEXT NOT NULL, assinatura TEXT NOT NULL, "
    "frontmatter TEXT NOT NULL, tags TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS chunks ("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "nota_id INTEGER NOT NULL REFERENCES notas(id) ON DELETE CASCADE, "
    "indice INTEGER NOT NULL, secao TEXT NOT NULL, texto TEXT NOT NULL, "
    "texto_contextual TEXT NOT NULL, metadados TEXT NOT NULL, UNIQUE(nota_id, indice))",
    "CREATE TABLE IF NOT EXISTS vetores ("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "chunk_id INTEGER NOT NULL REFERENCES chunks(id) ON DELETE CASCADE)",
    "CREATE INDEX IF NOT EXISTS idx_vetores_chunk_id ON vetores(chunk_id)",
    "CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5("
    "texto_contextual, content='chunks', content_rowid='id', "
    "tokenize='unicode61 remove_diacritics 2')",
    "CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN "
    "INSERT INTO chunks_fts(rowid, texto_contextual) VALUES(new.id, new.texto_contextual); END",
    "CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN "
    "INSERT INTO chunks_fts(chunks_fts, rowid, texto_contextual) "
    "VALUES('delete', old.id, old.texto_contextual); END",
    "CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN "
    "INSERT INTO chunks_fts(chunks_fts, rowid, texto_contextual) "
    "VALUES('delete', old.id, old.texto_contextual); "
    "INSERT INTO chunks_fts(rowid, texto_contextual) VALUES(new.id, new.texto_contextual); END",
    "CREATE TABLE IF NOT EXISTS links ("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "nota_id INTEGER NOT NULL REFERENCES notas(id) ON DELETE CASCADE, "
    "alvo TEXT NOT NULL, ancora TEXT, alias TEXT, embutido INTEGER NOT NULL)",
    "CREATE INDEX IF NOT EXISTS idx_links_nota_id ON links(nota_id)",
)

_DROP_INDICE = (
    "DROP TRIGGER IF EXISTS chunks_ai",
    "DROP TRIGGER IF EXISTS chunks_ad",
    "DROP TRIGGER IF EXISTS chunks_au",
    "DROP TABLE IF EXISTS chunks_fts",
    "DROP TABLE IF EXISTS chunks_vec",
    "DROP TABLE IF EXISTS vetores",
    "DROP TABLE IF EXISTS chunks",
    "DROP TABLE IF EXISTS links",
    "DROP TABLE IF EXISTS notas",
    "DROP TABLE IF EXISTS meta",
)


class IndiceIncompativelError(RuntimeError):
    """Indica incompatibilidade de modelo, dimensão ou versão do esquema."""


@dataclass(frozen=True)
class NotaIndexada:
    """Metadados de controle de uma nota já persistida no índice.

    Attributes:
        sha256: Hash SHA-256 em hexadecimal dos bytes da nota.
        assinatura: Assinatura dos parâmetros de ingestão usados na indexação.
    """

    sha256: str
    assinatura: str


def _validar_k(k: int) -> None:
    if isinstance(k, bool) or k < 1:
        raise ValueError("k deve ser um inteiro maior ou igual a 1.")


def _validar_vetor(vetor: Sequence[float], dimensao: int) -> list[float]:
    if len(vetor) != dimensao:
        raise ValueError(f"Dimensão do vetor inválida: esperado {dimensao}, recebido {len(vetor)}.")
    valores: list[float] = []
    for valor in vetor:
        if isinstance(valor, bool) or not isinstance(valor, int | float):
            raise ValueError("O vetor deve conter apenas números reais.")
        try:
            numero = float(valor)
        except OverflowError as exc:
            raise ValueError("O vetor contém valor fora da faixa numérica.") from exc
        if not math.isfinite(numero) or abs(numero) > _MAX_FLOAT32:
            raise ValueError("O vetor contém valor não finito ou fora da faixa float32.")
        valores.append(numero)
    if all(v == 0.0 for v in valores):
        raise ValueError("Vetor nulo não é permitido na busca por cosseno.")
    return valores


def _montar_consulta_fts(query: str) -> str:
    termos = list(dict.fromkeys(_PALAVRA_RE.findall(query)))
    return " OR ".join(f'"{termo}"' for termo in termos)


def _linha_para_documento(row: sqlite3.Row, score: float) -> Documento:
    try:
        bruto = json.loads(str(row["metadados"]))
    except json.JSONDecodeError:
        bruto = {}
    metadados = bruto if isinstance(bruto, dict) else {}
    metadados["chunk_id"] = int(row["id"])
    metadados["indice"] = int(row["indice"])
    metadados["texto_contextual"] = str(row["texto_contextual"])
    return Documento(
        conteudo=str(row["texto"]),
        caminho=str(row["caminho"]),
        titulo=str(row["titulo"]),
        secao=str(row["secao"]),
        score=score,
        metadados=metadados,
    )


def ler_base_indexada(db_path: Path) -> tuple[str | None, frozenset[str]]:
    """Lê a pasta de origem e os caminhos das notas sem alterar o banco.

    Não confere o modelo de embedding, para servir também a um índice que só pode
    ser reconstruído.

    Args:
        db_path: Caminho do arquivo SQLite.

    Returns:
        Pasta registrada e caminhos indexados; ``(None, frozenset())`` sem banco ou índice.
    """
    if not db_path.is_file():
        return None, frozenset()
    with closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        tabelas = {
            str(nome)
            for (nome,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if not {"meta", "notas"} <= tabelas:
            return None, frozenset()
        raiz = conn.execute("SELECT valor FROM meta WHERE chave = 'raiz'").fetchone()
        caminhos = frozenset(str(c) for (c,) in conn.execute("SELECT caminho FROM notas"))
    return (str(raiz[0]) if raiz is not None else None), caminhos


class SqliteStore:
    """Armazenamento SQLite único com suporte a sqlite-vec e FTS5."""

    def __init__(
        self,
        db_path: Path,
        embedding_model: str,
        embedding_dim: int,
        *,
        reconstruir: bool = False,
    ) -> None:
        """Abre ou inicializa o banco SQLite do índice.

        Args:
            db_path: Caminho do arquivo SQLite.
            embedding_model: Nome do modelo de embeddings associado ao índice.
            embedding_dim: Dimensão esperada dos vetores de embedding.
            reconstruir: Se verdadeiro, recria apenas as tabelas do índice.

        Raises:
            ValueError: Se o modelo for vazio ou a dimensão não for inteiro positivo.
            RuntimeError: Se o Python ou o SQLite não suportarem carregar o sqlite-vec.
            IndiceIncompativelError: Se o esquema for futuro ou os metadados divergirem.
        """
        if not embedding_model.strip():
            raise ValueError("embedding_model não pode ser vazio.")
        if (
            isinstance(embedding_dim, bool)
            or not isinstance(embedding_dim, int)
            or embedding_dim < 1
        ):
            raise ValueError("embedding_dim deve ser um inteiro positivo.")
        self._db_path = Path(db_path)
        self._embedding_model = embedding_model
        self._embedding_dim = embedding_dim
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with suppress(OSError):
            os.chmod(self._db_path.parent, 0o700)
        self._conn = sqlite3.connect(self._db_path, isolation_level=None)
        with suppress(OSError):
            os.chmod(self._db_path, 0o600)
        self._conn.row_factory = sqlite3.Row
        pronto = False
        try:
            self._configurar_conexao()
            self._inicializar_esquema(reconstruir=reconstruir)
            pronto = True
        finally:
            if not pronto:
                self._conn.close()

    def __enter__(self) -> Self:
        """Retorna a instância atual ao entrar no gerenciador de contexto.

        Returns:
            Instância aberta de ``SqliteStore``.
        """
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Fecha a conexão ao sair do gerenciador de contexto.

        Args:
            exc_type: Tipo da exceção ocorrida no bloco, se houver.
            exc_val: Instância da exceção, se houver.
            exc_tb: Traceback da exceção, se houver.
        """
        self.fechar()

    def fechar(self) -> None:
        """Encerra a conexão com o banco SQLite."""
        self._conn.close()

    @contextmanager
    def _transacao(self) -> Iterator[sqlite3.Connection]:
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            yield self._conn
        except BaseException:
            if self._conn.in_transaction:
                self._conn.execute("ROLLBACK")
            raise
        else:
            self._conn.execute("COMMIT")

    def _configurar_conexao(self) -> None:
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA busy_timeout = 5000")
        try:
            self._conn.enable_load_extension(True)
        except (AttributeError, sqlite3.OperationalError) as exc:
            raise RuntimeError("Este Python não suporta extensões carregáveis no SQLite.") from exc
        try:
            sqlite_vec.load(self._conn)
        except (sqlite3.OperationalError, OSError) as exc:
            raise RuntimeError("Falha ao carregar a extensão sqlite-vec.") from exc
        finally:
            self._conn.enable_load_extension(False)

    def _criar_tabelas_indice(self, conn: sqlite3.Connection) -> None:
        for stmt in _DDL_INDICE:
            conn.execute(stmt)
        # DIM é inteiro positivo validado no construtor, único valor interpolado em SQL.
        conn.execute(
            f"CREATE VIRTUAL TABLE IF NOT EXISTS chunks_vec "
            f"USING vec0(embedding float[{self._embedding_dim}] distance_metric=cosine)"
        )
        conn.executemany(
            "INSERT OR REPLACE INTO meta (chave, valor) VALUES (?, ?)",
            [
                ("embedding_model", self._embedding_model),
                ("embedding_dim", str(self._embedding_dim)),
            ],
        )
        conn.execute("PRAGMA user_version = 1")

    def _inicializar_esquema(self, *, reconstruir: bool) -> None:
        with self._transacao() as conn:
            row = conn.execute("PRAGMA user_version").fetchone()
            versao = int(row[0]) if row is not None else 0
            if versao > VERSAO_ESQUEMA or versao < 0:
                raise IndiceIncompativelError(
                    f"Versão do esquema ({versao}) não suportada por esta versão "
                    f"(máxima: {VERSAO_ESQUEMA})."
                )
            for stmt in _DDL_HISTORICO:
                conn.execute(stmt)
            if versao == 0 or reconstruir:
                if reconstruir:
                    for stmt in _DROP_INDICE:
                        conn.execute(stmt)
                self._criar_tabelas_indice(conn)
                logger.info(
                    "indice_inicializado",
                    reconstruido=reconstruir,
                    modelo=self._embedding_model,
                    dim=self._embedding_dim,
                )
                return
            meta = {
                str(r["chave"]): str(r["valor"])
                for r in conn.execute("SELECT chave, valor FROM meta").fetchall()
            }
            modelo_atual = meta.get("embedding_model")
            dim_atual = meta.get("embedding_dim")
            if modelo_atual != self._embedding_model or dim_atual != str(self._embedding_dim):
                raise IndiceIncompativelError(
                    f"Índice incompatível: esperado modelo '{self._embedding_model}' "
                    f"(dim={self._embedding_dim}), encontrado '{modelo_atual}' (dim={dim_atual}). "
                    "Reconstrua o índice com reconstruir=True para manter o histórico."
                )

    def _apagar_nota_por_id(self, conn: sqlite3.Connection, nota_id: int) -> None:
        # vec0 não participa de cascata; removemos os rowids antes da nota.
        vetor_rows = conn.execute(
            "SELECT v.id FROM vetores AS v "
            "JOIN chunks AS c ON c.id = v.chunk_id WHERE c.nota_id = ?",
            (nota_id,),
        ).fetchall()
        if vetor_rows:
            conn.executemany(
                "DELETE FROM chunks_vec WHERE rowid = ?",
                [(int(r["id"]),) for r in vetor_rows],
            )
        conn.execute("DELETE FROM notas WHERE id = ?", (nota_id,))

    def obter_raiz(self) -> str | None:
        """Devolve a pasta de notas registrada na última indexação.

        Returns:
            Caminho absoluto da raiz, ou ``None`` em índice novo ou anterior a esse registro.
        """
        row = self._conn.execute("SELECT valor FROM meta WHERE chave = 'raiz'").fetchone()
        return str(row["valor"]) if row is not None else None

    def registrar_raiz(self, raiz: str) -> None:
        """Registra a pasta de notas que originou o índice.

        Args:
            raiz: Caminho absoluto da raiz das notas.
        """
        with self._transacao() as conn:
            conn.execute("INSERT OR REPLACE INTO meta (chave, valor) VALUES ('raiz', ?)", (raiz,))

    def listar_indexadas(self) -> dict[str, NotaIndexada]:
        """Lista as notas presentes no índice com hash e assinatura.

        Returns:
            Dicionário mapeando caminho relativo para ``NotaIndexada``.
        """
        rows = self._conn.execute("SELECT caminho, sha256, assinatura FROM notas").fetchall()
        return {
            str(r["caminho"]): NotaIndexada(
                sha256=str(r["sha256"]), assinatura=str(r["assinatura"])
            )
            for r in rows
        }

    def gravar_nota(
        self,
        nota: Nota,
        chunks: Sequence[Chunk],
        vetores: Sequence[Sequence[Sequence[float]]],
        *,
        sha256: str,
        assinatura: str,
    ) -> None:
        """Insere ou substitui atomicamente uma nota, seus chunks, vetores e links.

        Args:
            nota: Nota parseada a persistir.
            chunks: Chunks derivados da nota.
            vetores: Sequência de grupos de vetores, um grupo não vazio por chunk.
            sha256: Hash SHA-256 dos bytes originais da nota.
            assinatura: Assinatura dos parâmetros de ingestão.

        Raises:
            ValueError: Se a contagem ou os valores dos vetores forem inválidos.
            RuntimeError: Se o SQLite não retornar identificador de linha inserida.
        """
        if len(chunks) != len(vetores):
            raise ValueError("Quantidade de grupos de vetores deve corresponder à de chunks.")
        vetores_bin: list[list[bytes]] = []
        for idx, grupo in enumerate(vetores):
            if not grupo:
                raise ValueError(f"Chunk {idx} deve possuir ao menos um vetor.")
            vetores_bin.append(
                [
                    sqlite_vec.serialize_float32(_validar_vetor(v, self._embedding_dim))
                    for v in grupo
                ]
            )
        frontmatter_json = json.dumps(nota.frontmatter, ensure_ascii=False, default=str)
        if len(frontmatter_json.encode("utf-8")) > _MAX_FRONTMATTER_BYTES:
            raise ValueError(
                f"Frontmatter serializado excede o limite de {_MAX_FRONTMATTER_BYTES} bytes."
            )
        tags_json = json.dumps(list(nota.tags), ensure_ascii=False)
        metas_json = [json.dumps(c.metadados, ensure_ascii=False, default=str) for c in chunks]
        with self._transacao() as conn:
            existente = conn.execute(
                "SELECT id FROM notas WHERE caminho = ?", (nota.caminho,)
            ).fetchone()
            if existente is not None:
                self._apagar_nota_por_id(conn, int(existente["id"]))
            cur = conn.execute(
                "INSERT INTO notas (caminho, titulo, sha256, assinatura, frontmatter, tags) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (nota.caminho, nota.titulo, sha256, assinatura, frontmatter_json, tags_json),
            )
            nota_id = cur.lastrowid
            if nota_id is None:
                raise RuntimeError("Falha ao obter o identificador da nota inserida.")
            if nota.links:
                conn.executemany(
                    "INSERT INTO links (nota_id, alvo, ancora, alias, embutido) "
                    "VALUES (?, ?, ?, ?, ?)",
                    [
                        (nota_id, ln.alvo, ln.ancora, ln.alias, int(ln.embutido))
                        for ln in nota.links
                    ],
                )
            for chunk, meta_json, grupo_bin in zip(chunks, metas_json, vetores_bin, strict=True):
                cur_c = conn.execute(
                    "INSERT INTO chunks "
                    "(nota_id, indice, secao, texto, texto_contextual, metadados) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        nota_id,
                        chunk.indice,
                        chunk.secao,
                        chunk.texto,
                        chunk.texto_contextual,
                        meta_json,
                    ),
                )
                chunk_id = cur_c.lastrowid
                if chunk_id is None:
                    raise RuntimeError("Falha ao obter o identificador do chunk inserido.")
                for v_bin in grupo_bin:
                    cur_v = conn.execute("INSERT INTO vetores (chunk_id) VALUES (?)", (chunk_id,))
                    vetor_id = cur_v.lastrowid
                    if vetor_id is None:
                        raise RuntimeError("Falha ao obter o identificador do vetor inserido.")
                    conn.execute(
                        "INSERT INTO chunks_vec (rowid, embedding) VALUES (?, ?)", (vetor_id, v_bin)
                    )

    def remover_nota(self, caminho: str) -> bool:
        """Remove uma nota e todos os registros associados pelo caminho relativo.

        Args:
            caminho: Caminho relativo da nota no cofre.

        Returns:
            ``True`` se a nota existia e foi removida; ``False`` caso contrário.
        """
        with self._transacao() as conn:
            row = conn.execute("SELECT id FROM notas WHERE caminho = ?", (caminho,)).fetchone()
            if row is None:
                return False
            self._apagar_nota_por_id(conn, int(row["id"]))
            return True

    def search_dense(self, query_vector: Sequence[float], k: int) -> list[Documento]:
        """Executa busca vetorial por cosseno deduplicando por chunk.

        Args:
            query_vector: Vetor da consulta.
            k: Quantidade máxima de chunks distintos a retornar.

        Returns:
            Lista de documentos ordenados por similaridade decrescente.

        Raises:
            ValueError: Se ``k < 1`` ou o vetor de consulta for inválido.
        """
        _validar_k(k)
        vetor_bin = sqlite_vec.serialize_float32(_validar_vetor(query_vector, self._embedding_dim))
        melhores: dict[int, float] = {}
        k_busca = min(k, _LIMITE_K_VEC)
        while True:
            vec_rows = self._conn.execute(
                "SELECT rowid, distance FROM chunks_vec "
                "WHERE embedding MATCH ? AND k = ? ORDER BY distance",
                (vetor_bin, k_busca),
            ).fetchall()
            if not vec_rows:
                return []
            dist_por_vetor = {
                int(r["rowid"]): float(r["distance"]) for r in vec_rows if r["distance"] is not None
            }
            if not dist_por_vetor:
                return []
            v_rows = self._conn.execute(
                "SELECT id, chunk_id FROM vetores WHERE id IN (SELECT value FROM json_each(?))",
                (json.dumps(list(dist_por_vetor)),),
            ).fetchall()
            melhores = {}
            for vr in v_rows:
                cid = int(vr["chunk_id"])
                dist = dist_por_vetor[int(vr["id"])]
                atual = melhores.get(cid)
                if atual is None or dist < atual:
                    melhores[cid] = dist
            if len(melhores) >= k or len(vec_rows) < k_busca or k_busca >= _LIMITE_K_VEC:
                break
            k_busca = min(k_busca * 2, _LIMITE_K_VEC)
        selecionados = sorted(melhores.items(), key=lambda par: (par[1], par[0]))[:k]
        rows = self._conn.execute(
            "SELECT c.id, c.indice, c.secao, c.texto, c.texto_contextual, c.metadados, "
            "n.caminho, n.titulo FROM chunks AS c JOIN notas AS n ON n.id = c.nota_id "
            "WHERE c.id IN (SELECT value FROM json_each(?))",
            (json.dumps([cid for cid, _ in selecionados]),),
        ).fetchall()
        por_id = {int(r["id"]): r for r in rows}
        return [
            _linha_para_documento(por_id[cid], 1.0 - dist)
            for cid, dist in selecionados
            if cid in por_id
        ]

    def search_lexical(self, query: str, k: int) -> list[Documento]:
        """Executa busca lexical via FTS5 com pontuação BM25 invertida.

        Args:
            query: Texto livre da pergunta.
            k: Quantidade máxima de chunks a retornar.

        Returns:
            Lista de documentos ordenados por relevância lexical decrescente.

        Raises:
            ValueError: Se ``k < 1``.
        """
        _validar_k(k)
        consulta_fts = _montar_consulta_fts(query)
        if not consulta_fts:
            return []
        rows = self._conn.execute(
            "SELECT c.id, c.indice, c.secao, c.texto, c.texto_contextual, c.metadados, "
            "n.caminho, n.titulo, -bm25(chunks_fts) AS score "
            "FROM chunks_fts "
            "JOIN chunks AS c ON c.id = chunks_fts.rowid "
            "JOIN notas AS n ON n.id = c.nota_id "
            "WHERE chunks_fts MATCH ? "
            "ORDER BY score DESC, c.id ASC LIMIT ?",
            (consulta_fts, k),
        ).fetchall()
        return [_linha_para_documento(r, float(r["score"])) for r in rows]

    def _agora_iso(self) -> str:
        """Retorna carimbo UTC em ISO 8601."""
        return datetime.now(UTC).isoformat()

    def criar_sessao(
        self,
        titulo: str,
        modo: ModoResposta = "consulta",
        *,
        sessao_id: str | None = None,
    ) -> Sessao:
        """Cria e persiste uma nova sessão de conversa.

        Args:
            titulo: Título legível da sessão.
            modo: Modo pedagógico padrão da sessão.
            sessao_id: Identificador opcional; gera ``uuid4().hex`` se omitido.

        Returns:
            ``Sessao`` recém-persistida.

        Raises:
            ValueError: Se ``titulo`` for vazio ou ``modo`` inválido.
        """
        titulo_limpo = titulo.strip()
        if not titulo_limpo:
            raise ValueError("titulo da sessão não pode ser vazio.")
        if modo not in _MODOS_VALIDOS:
            raise ValueError(f"modo inválido: '{modo}'.")
        identificador = sessao_id.strip() if sessao_id is not None else uuid4().hex
        if not identificador:
            raise ValueError("sessao_id não pode ser vazio.")
        agora = self._agora_iso()
        with self._transacao() as conn:
            conn.execute(
                "INSERT INTO sessoes (id, titulo, modo, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (identificador, titulo_limpo, modo, agora, agora),
            )
        return Sessao(
            id=identificador,
            titulo=titulo_limpo,
            modo=modo,
            created_at=agora,
            updated_at=agora,
        )

    def listar_sessoes(self, limite: int = 50) -> list[Sessao]:
        """Lista as sessões mais recentes por ``updated_at`` decrescente.

        Args:
            limite: Quantidade máxima de sessões retornadas.

        Returns:
            Lista de ``Sessao``.
        """
        _validar_k(limite)
        rows = self._conn.execute(
            "SELECT id, titulo, modo, created_at, updated_at FROM sessoes "
            "ORDER BY updated_at DESC, id ASC LIMIT ?",
            (limite,),
        ).fetchall()
        return [
            Sessao(
                id=str(r["id"]),
                titulo=str(r["titulo"]),
                modo=cast(ModoResposta, str(r["modo"])),
                created_at=str(r["created_at"]),
                updated_at=str(r["updated_at"]),
            )
            for r in rows
        ]

    def obter_sessao(self, sessao_id: str) -> Sessao | None:
        """Busca uma sessão pelo identificador.

        Args:
            sessao_id: Identificador da sessão.

        Returns:
            ``Sessao`` encontrada ou ``None``.
        """
        row = self._conn.execute(
            "SELECT id, titulo, modo, created_at, updated_at FROM sessoes WHERE id = ?",
            (sessao_id,),
        ).fetchone()
        if row is None:
            return None
        return Sessao(
            id=str(row["id"]),
            titulo=str(row["titulo"]),
            modo=cast(ModoResposta, str(row["modo"])),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def renomear_sessao(self, sessao_id: str, titulo: str) -> bool:
        """Atualiza o título e ``updated_at`` de uma sessão existente.

        Args:
            sessao_id: Identificador da sessão.
            titulo: Novo título não vazio.

        Returns:
            ``True`` se a sessão existia e foi renomeada.
        """
        titulo_limpo = titulo.strip()
        if not titulo_limpo:
            raise ValueError("titulo da sessão não pode ser vazio.")
        agora = self._agora_iso()
        with self._transacao() as conn:
            cur = conn.execute(
                "UPDATE sessoes SET titulo = ?, updated_at = ? WHERE id = ?",
                (titulo_limpo, agora, sessao_id),
            )
            return cur.rowcount > 0

    def remover_sessao(self, sessao_id: str) -> bool:
        """Remove uma sessão e suas mensagens em cascata.

        Args:
            sessao_id: Identificador da sessão.

        Returns:
            ``True`` se a sessão existia e foi removida.
        """
        with self._transacao() as conn:
            cur = conn.execute("DELETE FROM sessoes WHERE id = ?", (sessao_id,))
            return cur.rowcount > 0

    def _score_finito(self, valor: object) -> float | None:
        """Retorna ``float`` finito (excluindo ``bool``) ou ``None``."""
        if isinstance(valor, bool) or not isinstance(valor, int | float):
            return None
        try:
            numero = float(valor)
        except OverflowError:
            return None
        return numero if math.isfinite(numero) else None

    def obter_ou_criar_sessao(
        self,
        sessao_id: str,
        titulo: str,
        modo: ModoResposta = "consulta",
    ) -> Sessao:
        """Obtém uma sessão existente ou cria atomicamente usando ``INSERT OR IGNORE``.

        Args:
            sessao_id: Identificador desejado da sessão.
            titulo: Título inicial usado caso a sessão ainda não exista.
            modo: Modo pedagógico inicial caso a sessão seja criada.

        Returns:
            ``Sessao`` existente ou recém-criada.

        Raises:
            ValueError: Se ``sessao_id`` ou ``titulo`` forem vazios ou ``modo`` inválido.
        """
        identificador = sessao_id.strip()
        titulo_limpo = titulo.strip()
        if not identificador:
            raise ValueError("sessao_id não pode ser vazio.")
        if not titulo_limpo:
            raise ValueError("titulo da sessão não pode ser vazio.")
        if modo not in _MODOS_VALIDOS:
            raise ValueError(f"modo inválido: '{modo}'.")
        agora = self._agora_iso()
        with self._transacao() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO sessoes (id, titulo, modo, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (identificador, titulo_limpo, modo, agora, agora),
            )
            row = conn.execute(
                "SELECT id, titulo, modo, created_at, updated_at FROM sessoes WHERE id = ?",
                (identificador,),
            ).fetchone()
        if row is None:
            raise RuntimeError(f"Falha ao obter ou criar sessão '{identificador}'.")
        return Sessao(
            id=str(row["id"]),
            titulo=str(row["titulo"]),
            modo=cast(ModoResposta, str(row["modo"])),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def adicionar_mensagem(
        self,
        sessao_id: str,
        role: Literal["user", "assistant"],
        content: str,
        fontes: Sequence[Fonte] = (),
    ) -> Mensagem:
        """Persiste uma mensagem em uma sessão deduplicando suas fontes.

        Args:
            sessao_id: Identificador da sessão existente.
            role: Papel do autor (``user`` ou ``assistant``).
            content: Conteúdo textual da mensagem.
            fontes: Fontes associadas (deduplicadas antes da gravação).

        Returns:
            ``Mensagem`` persistida com carimbo ISO 8601.

        Raises:
            ValueError: Se ``role`` for inválido.
            KeyError: Se ``sessao_id`` não existir no banco.
        """
        if role not in _PAPEIS_VALIDOS:
            raise ValueError(f"role inválido: '{role}'.")
        fontes_saneadas = [
            Fonte(
                caminho=f.caminho,
                secao=f.secao,
                trecho=f.trecho,
                relevancia_score=self._score_finito(f.relevancia_score),
            )
            for f in fontes
        ]
        fontes_unicas = RegrasDeDominio.deduplicar_fontes(fontes_saneadas)
        fontes_json = json.dumps(
            [
                {
                    "caminho": f.caminho,
                    "secao": f.secao,
                    "trecho": f.trecho,
                    "relevancia_score": f.relevancia_score,
                }
                for f in fontes_unicas
            ],
            ensure_ascii=False,
            allow_nan=False,
        )
        agora = self._agora_iso()
        with self._transacao() as conn:
            existe = conn.execute("SELECT 1 FROM sessoes WHERE id = ?", (sessao_id,)).fetchone()
            if existe is None:
                raise KeyError(f"Sessão não encontrada: {sessao_id}")
            conn.execute(
                "INSERT INTO mensagens (sessao_id, role, content, fontes, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (sessao_id, role, content, fontes_json, agora),
            )
            conn.execute(
                "UPDATE sessoes SET updated_at = ? WHERE id = ?",
                (agora, sessao_id),
            )
        return Mensagem(
            role=role,
            content=content,
            fontes=fontes_unicas,
            created_at=agora,
        )

    def _deserializar_fontes(self, raw_json: str) -> list[Fonte]:
        """Converte coluna JSON de fontes em ``list[Fonte]`` validando tipos."""
        try:
            brutas = json.loads(raw_json)
        except json.JSONDecodeError:
            logger.warning("fontes_json_invalido")
            return []
        if not isinstance(brutas, list):
            return []
        fontes: list[Fonte] = []
        for item in brutas:
            if not isinstance(item, dict):
                continue
            caminho = item.get("caminho")
            if not isinstance(caminho, str) or not caminho.strip():
                continue
            secao = item.get("secao")
            trecho = item.get("trecho")
            fontes.append(
                Fonte(
                    caminho=caminho,
                    secao=secao if isinstance(secao, str) else None,
                    trecho=trecho if isinstance(trecho, str) else None,
                    relevancia_score=self._score_finito(item.get("relevancia_score")),
                )
            )
        return RegrasDeDominio.deduplicar_fontes(fontes)

    def listar_mensagens(self, sessao_id: str) -> list[Mensagem]:
        """Recupera as mensagens de uma sessão em ordem cronológica.

        Args:
            sessao_id: Identificador da sessão.

        Returns:
            Lista de ``Mensagem`` com fontes desserializadas e deduplicadas.
        """
        rows = self._conn.execute(
            "SELECT role, content, fontes, created_at FROM mensagens "
            "WHERE sessao_id = ? ORDER BY id ASC",
            (sessao_id,),
        ).fetchall()
        return [
            Mensagem(
                role=cast(Literal["user", "assistant"], str(row["role"])),
                content=str(row["content"]),
                fontes=self._deserializar_fontes(str(row["fontes"])),
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]
