"""Avaliador offline em Python puro para conjuntos golden em português."""

import json
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from tulioai.config import Settings
from tulioai.core.ports import (
    EmbedderProtocol,
    LLMClientProtocol,
    RerankerProtocol,
    VectorStoreProtocol,
)
from tulioai.services.rag_service import (
    _CARACTERES_POR_TOKEN,
    _TOKENS_RESERVADOS,
    PROMPT_SISTEMA,
    fundir_rrf,
    limitar_ao_orcamento,
    melhor_score_denso,
    montar_contexto,
)

EvalCategory = Literal["exata", "semantica", "multi_hop", "sem_resposta"]
_CATEGORIAS_VALIDAS = ("exata", "semantica", "multi_hop", "sem_resposta")


@dataclass(frozen=True)
class EvalItem:
    """Item individual de um conjunto de avaliação em formato JSONL.

    Attributes:
        id: Identificador único da pergunta.
        category: Categoria (``exata``, ``semantica``, ``multi_hop`` ou ``sem_resposta``).
        question: Texto da pergunta em português.
        answerable: ``True`` quando a resposta existe no corpus.
        expected_sources: Nomes ou caminhos de notas esperadas.
        expected_headings: Seções esperadas para apoiar checagem futura de citação.
        expected_facts: Fatos essenciais esperados na resposta gerada.
    """

    id: str
    category: EvalCategory
    question: str
    answerable: bool
    expected_sources: tuple[str, ...]
    expected_headings: tuple[str, ...]
    expected_facts: tuple[str, ...]


@dataclass(frozen=True)
class EvalResultadoItem:
    """Métricas calculadas para uma pergunta do conjunto golden."""

    id: str
    category: EvalCategory
    answerable: bool
    recall_at_5: float | None
    mrr_at_10: float | None
    abstencao_correta: bool | None
    absteve: bool
    cobertura_factual: float | None
    fontes_recuperadas: tuple[str, ...]


@dataclass(frozen=True)
class EvalCategoriaResumo:
    """Resumo imutável de métricas para uma categoria de perguntas."""

    total: int
    recall_at_5: float | None
    mrr_at_10: float | None
    abstencao_correta: float | None
    cobertura_factual: float | None


@dataclass(frozen=True)
class EvalResumo:
    """Agregação global e por categoria de uma rodada de avaliação."""

    total: int
    respondiveis: int
    sem_resposta: int
    recall_at_5: float | None
    mrr_at_10: float | None
    abstencao_correta: float | None
    cobertura_factual: float | None
    por_categoria: dict[str, EvalCategoriaResumo]
    itens: tuple[EvalResultadoItem, ...]


def _normalizar_texto(texto: str) -> str:
    """Remove acentos e converte para minúsculas para comparação lexical estável."""
    decomposto = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(ch for ch in decomposto if not unicodedata.combining(ch))
    return sem_acento.casefold()


def _normalizar_fonte(caminho: str) -> str:
    """Normaliza separadores para POSIX e devolve string vazia para entrada em branco."""
    limpo = caminho.strip()
    return Path(limpo).as_posix() if limpo else ""


def _fonte_bate(recuperada: str, esperada: str) -> bool:
    """Verifica correspondência por caminho completo ou nome base do arquivo."""
    rec_norm = _normalizar_fonte(recuperada)
    esp_norm = _normalizar_fonte(esperada)
    if not rec_norm or not esp_norm:
        return False
    return rec_norm == esp_norm or Path(rec_norm).name == Path(esp_norm).name


def _media(valores: Sequence[float]) -> float | None:
    """Calcula média aritmética simples ou ``None`` para lista vazia."""
    if not valores:
        return None
    return sum(valores) / len(valores)


def carregar_golden(caminho: Path) -> list[EvalItem]:
    """Carrega e valida um arquivo JSONL de avaliação.

    Args:
        caminho: Caminho para o arquivo ``.jsonl``.

    Returns:
        Lista de ``EvalItem`` na ordem do arquivo.

    Raises:
        FileNotFoundError: Se o arquivo não existir.
        ValueError: Se alguma linha não for JSON válido ou violar o schema.
    """
    if not caminho.is_file():
        raise FileNotFoundError(f"Conjunto golden não encontrado: {caminho}")

    itens: list[EvalItem] = []
    ids_vistos: set[str] = set()
    with caminho.open(encoding="utf-8") as arquivo:
        for numero, linha in enumerate(arquivo, start=1):
            if not linha.strip():
                continue
            try:
                bruto = json.loads(linha)
            except json.JSONDecodeError as exc:
                raise ValueError(f"JSON inválido na linha {numero} de {caminho}: {exc}") from exc
            if not isinstance(bruto, dict):
                raise ValueError(f"Linha {numero} de {caminho} deve ser um objeto JSON.")

            item_id = bruto.get("id")
            category = bruto.get("category")
            question = bruto.get("question")
            answerable = bruto.get("answerable")
            expected_sources = bruto.get("expected_sources", [])
            expected_headings = bruto.get("expected_headings", [])
            expected_facts = bruto.get("expected_facts", [])

            if not isinstance(item_id, str) or not item_id.strip():
                raise ValueError(f"Linha {numero}: campo 'id' obrigatório.")
            if item_id in ids_vistos:
                raise ValueError(f"Linha {numero}: id duplicado '{item_id}'.")
            if category not in _CATEGORIAS_VALIDAS:
                raise ValueError(f"Linha {numero}: categoria inválida '{category}'.")
            if not isinstance(question, str) or not question.strip():
                raise ValueError(f"Linha {numero}: campo 'question' obrigatório.")
            if not isinstance(answerable, bool):
                raise ValueError(f"Linha {numero}: campo 'answerable' deve ser booleano.")
            if (category == "sem_resposta") != (not answerable):
                raise ValueError(
                    f"Linha {numero}: 'category' ({category}) incompatível com "
                    f"'answerable' ({answerable})."
                )
            for nome, campo in (
                ("expected_sources", expected_sources),
                ("expected_headings", expected_headings),
                ("expected_facts", expected_facts),
            ):
                if not isinstance(campo, list) or not all(isinstance(v, str) for v in campo):
                    raise ValueError(f"Linha {numero}: campo '{nome}' deve ser lista de strings.")
            for nome, campo in (
                ("expected_sources", expected_sources),
                ("expected_facts", expected_facts),
            ):
                if any(not v.strip() for v in campo):
                    raise ValueError(f"Linha {numero}: campo '{nome}' contém string vazia.")

            ids_vistos.add(item_id)
            itens.append(
                EvalItem(
                    id=item_id,
                    category=category,
                    question=question,
                    answerable=answerable,
                    expected_sources=tuple(expected_sources),
                    expected_headings=tuple(expected_headings),
                    expected_facts=tuple(expected_facts),
                )
            )
    return itens


def _arquivos_unicos(caminhos: Sequence[str]) -> list[str]:
    """Deduplica caminhos não vazios mantendo a ordem da primeira ocorrência."""
    vistos: set[str] = set()
    unicos: list[str] = []
    for cam in caminhos:
        norm = _normalizar_fonte(cam)
        if not norm or norm in vistos:
            continue
        vistos.add(norm)
        unicos.append(norm)
    return unicos


def _calcular_recall_e_mrr(
    arquivos: Sequence[str],
    esperadas: Sequence[str],
) -> tuple[float | None, float | None]:
    """Calcula ``Recall@5`` e ``MRR@10`` sobre arquivos únicos e fontes esperadas distintas."""
    esperadas_unicas = _arquivos_unicos(esperadas)
    if not esperadas_unicas:
        return None, None

    top5 = arquivos[:5]
    acertos = sum(1 for esp in esperadas_unicas if any(_fonte_bate(rec, esp) for rec in top5))
    recall_at_5 = acertos / len(esperadas_unicas)

    mrr_at_10 = 0.0
    for pos, rec in enumerate(arquivos[:10], start=1):
        if any(_fonte_bate(rec, esp) for esp in esperadas_unicas):
            mrr_at_10 = 1.0 / pos
            break
    return recall_at_5, mrr_at_10


def _calcular_cobertura_factual(texto: str, fatos: Sequence[str]) -> float | None:
    """Mede a fração de fatos esperados presentes no texto normalizado."""
    if not fatos:
        return None
    alvo = _normalizar_texto(texto)
    encontrados = sum(1 for fato in fatos if _normalizar_texto(fato) in alvo)
    return encontrados / len(fatos)


def avaliar_conjunto(
    itens: Sequence[EvalItem],
    store: VectorStoreProtocol,
    embedder: EmbedderProtocol,
    settings: Settings,
    *,
    reranker: RerankerProtocol | None = None,
    llm: LLMClientProtocol | None = None,
) -> EvalResumo:
    """Executa avaliação offline sobre o conjunto golden e agrega métricas.

    Faz uma única etapa de recuperação e reranking por pergunta, reaproveitando
    os candidatos tanto nas métricas de ranking quanto na geração com ``llm``.
    Quando ``llm`` é ``None``, deixa ``cobertura_factual`` como ``None``.

    Args:
        itens: Perguntas validadas carregadas de um arquivo JSONL.
        store: Repositório com busca densa e lexical.
        embedder: Provedor de embeddings da consulta.
        settings: Configurações de recuperação e limiar de abstenção.
        reranker: Reranker opcional para reordenação dos candidatos RRF.
        llm: Cliente LLM opcional para medir cobertura factual das respostas.

    Returns:
        ``EvalResumo`` com métricas globais, por categoria e por pergunta.
    """
    usar_reranker = reranker is not None and settings.reranker_enabled
    tokens_livres = settings.context_window - settings.max_new_tokens - _TOKENS_RESERVADOS
    if llm is not None and tokens_livres <= 0:
        raise ValueError(
            "Janela de contexto insuficiente: ajuste CONTEXT_WINDOW acima de "
            f"MAX_NEW_TOKENS + {_TOKENS_RESERVADOS}."
        )

    resultados: list[EvalResultadoItem] = []
    for item in itens:
        vetor = embedder.embed_query(item.question)
        k_busca = max(settings.top_k_retrieval, 10)
        denso = store.search_dense(vetor, k_busca)
        lexical = store.search_lexical(item.question, k_busca)

        melhor_denso = melhor_score_denso(denso)
        absteve = not denso or melhor_denso is None or melhor_denso < settings.min_relevance_score

        if absteve:
            ranqueados = []
            arquivos: list[str] = []
        else:
            fundidos = fundir_rrf([denso, lexical], limite=k_busca)
            if usar_reranker and reranker is not None:
                ranqueados = reranker.rerank(item.question, fundidos, top_k=len(fundidos))
            else:
                ranqueados = fundidos
            # Deduplica por arquivo antes de cortar em 10 para evitar que notas multi-chunk
            # escondam documentos distintos relevantes dentro do top 10.
            arquivos = _arquivos_unicos([doc.caminho or "" for doc in ranqueados])[:10]

        cobertura: float | None = None
        if llm is not None:
            if absteve:
                if item.answerable and item.expected_facts:
                    cobertura = 0.0
            else:
                selecionados = limitar_ao_orcamento(
                    ranqueados[: settings.top_k_rerank],
                    int(tokens_livres * _CARACTERES_POR_TOKEN),
                )
                contexto = montar_contexto(item.question, selecionados)
                texto_resp = llm.gerar(PROMPT_SISTEMA, contexto, think=False)
                if item.answerable:
                    cobertura = _calcular_cobertura_factual(texto_resp, item.expected_facts)

        if item.answerable:
            recall_5, mrr_10 = _calcular_recall_e_mrr(arquivos, item.expected_sources)
            abstencao_ok = None
        else:
            recall_5, mrr_10 = None, None
            abstencao_ok = absteve

        resultados.append(
            EvalResultadoItem(
                id=item.id,
                category=item.category,
                answerable=item.answerable,
                recall_at_5=recall_5,
                mrr_at_10=mrr_10,
                abstencao_correta=abstencao_ok,
                absteve=absteve,
                cobertura_factual=cobertura,
                fontes_recuperadas=tuple(arquivos),
            )
        )

    por_categoria: dict[str, EvalCategoriaResumo] = {}
    for categoria in _CATEGORIAS_VALIDAS:
        grupo = [r for r in resultados if r.category == categoria]
        if not grupo:
            continue
        por_categoria[categoria] = EvalCategoriaResumo(
            total=len(grupo),
            recall_at_5=_media([r.recall_at_5 for r in grupo if r.recall_at_5 is not None]),
            mrr_at_10=_media([r.mrr_at_10 for r in grupo if r.mrr_at_10 is not None]),
            abstencao_correta=_media(
                [float(r.abstencao_correta) for r in grupo if r.abstencao_correta is not None]
            ),
            cobertura_factual=_media(
                [r.cobertura_factual for r in grupo if r.cobertura_factual is not None]
            ),
        )

    return EvalResumo(
        total=len(resultados),
        respondiveis=sum(1 for r in resultados if r.answerable),
        sem_resposta=sum(1 for r in resultados if not r.answerable),
        recall_at_5=_media([r.recall_at_5 for r in resultados if r.recall_at_5 is not None]),
        mrr_at_10=_media([r.mrr_at_10 for r in resultados if r.mrr_at_10 is not None]),
        abstencao_correta=_media(
            [float(r.abstencao_correta) for r in resultados if r.abstencao_correta is not None]
        ),
        cobertura_factual=_media(
            [r.cobertura_factual for r in resultados if r.cobertura_factual is not None]
        ),
        por_categoria=por_categoria,
        itens=tuple(resultados),
    )


def _fmt_metrica(valor: float | None) -> str:
    """Formata métrica no intervalo [0, 1] ou ``n/a`` quando ausente."""
    return "n/a" if valor is None else f"{valor:.3f}"


def formatar_relatorio_eval(resumo: EvalResumo) -> str:
    """Gera resumo textual compacto dos resultados da avaliação."""
    linhas = [
        (
            f"Total: {resumo.total} "
            f"(respondíveis: {resumo.respondiveis}, sem resposta: {resumo.sem_resposta})"
        ),
        f"Recall@5: {_fmt_metrica(resumo.recall_at_5)} | "
        f"MRR@10: {_fmt_metrica(resumo.mrr_at_10)} | "
        f"Abstenção correta: {_fmt_metrica(resumo.abstencao_correta)} | "
        f"Cobertura factual: {_fmt_metrica(resumo.cobertura_factual)}",
    ]
    for categoria, dados in resumo.por_categoria.items():
        linhas.append(
            f"  - {categoria} (N={dados.total}): "
            f"R@5={_fmt_metrica(dados.recall_at_5)} | "
            f"MRR@10={_fmt_metrica(dados.mrr_at_10)} | "
            f"Abst={_fmt_metrica(dados.abstencao_correta)} | "
            f"Cob={_fmt_metrica(dados.cobertura_factual)}"
        )
    return "\n".join(linhas)
