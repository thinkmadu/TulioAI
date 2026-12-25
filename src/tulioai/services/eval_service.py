"""Avaliação offline da recuperação, da abstenção e das respostas do ``RagService``."""

import json
import math
import re
import time
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast, get_args

from tulioai.core.entities import Documento, Mensagem
from tulioai.services.citacoes import remover_citacoes
from tulioai.services.rag_service import RagService

EvalCategory = Literal["exata", "semantica", "multi_hop", "seguimento", "sem_resposta"]
EvalParte = Literal["desenvolvimento", "teste"]
Fato = str | tuple[str, ...]
Desfecho = Literal[
    "correta",
    "incompleta",
    "evidencia_completa",
    "evidencia_incompleta",
    "abstencao_indevida",
    "abstencao_correta",
    "resposta_indevida",
    "sem_gabarito",
]

_CATEGORIAS_VALIDAS = get_args(EvalCategory)
_PARTES_VALIDAS = get_args(EvalParte)
_RE_NAO_ALFANUMERICO = re.compile(r"[\W_]+")
_MAX_FORMA_CURTA = 4
MAX_CARACTERES_TRECHO = 200
"""Teto do trecho de evidência: igual ao ``CHUNK_OVERLAP`` padrão, para caber num chunk."""

METRICAS_MEDIA = (
    "evidencia_completa",
    "resposta_correta",
    "evidencia_recall",
    "evidencia_mrr",
    "evidencia_perdida_no_corte",
    "precisao_contexto",
    "recall_fonte",
    "cobertura_factual",
    "abstencao_indevida",
    "resposta_indevida",
)
"""Métricas por pergunta agregadas por média simples das perguntas em que se aplicam."""


@dataclass(frozen=True)
class TrechoEsperado:
    """Trecho literal de uma nota que contém parte da resposta."""

    fonte: str
    trecho: str


@dataclass(frozen=True)
class EvalItem:
    """Pergunta de um conjunto de avaliação em formato JSONL.

    Attributes:
        id: Identificador único da pergunta.
        category: Uma das categorias de ``EvalCategory``.
        question: Texto da pergunta em português.
        answerable: ``True`` quando a resposta existe no corpus.
        expected_sources: Nomes ou caminhos de notas esperadas.
        expected_headings: Seções esperadas, mantidas para leitura humana.
        expected_facts: Fatos esperados na resposta; uma tupla lista formas equivalentes.
        evidencias: Evidências necessárias; cada uma lista trechos alternativos.
        historico: Conversa anterior à pergunta, nas perguntas de seguimento.
        pergunta_autonoma: A mesma pergunta reescrita para não depender do histórico.
        parte: Divisão do conjunto (``desenvolvimento`` ou ``teste``).
        subtipo: Detalhe livre da categoria, como ``premissa_falsa``.
    """

    id: str
    category: EvalCategory
    question: str
    answerable: bool
    expected_sources: tuple[str, ...]
    expected_headings: tuple[str, ...]
    expected_facts: tuple[Fato, ...]
    evidencias: tuple[tuple[TrechoEsperado, ...], ...] = ()
    historico: tuple[Mensagem, ...] = ()
    pergunta_autonoma: str | None = None
    parte: EvalParte | None = None
    subtipo: str | None = None


@dataclass(frozen=True)
class EvalResultadoItem:
    """Resultado de uma pergunta do conjunto.

    Attributes:
        id: Identificador da pergunta.
        category: Categoria da pergunta.
        answerable: Se a resposta existe no corpus.
        absteve: Decisão real do sistema, pelo limiar de relevância.
        melhor_score: Maior score denso, usado na curva de abstenção.
        desfecho: Rótulo único do que aconteceu com a pergunta.
        metricas: Valor de cada métrica; ``None`` quando ela não se aplica.
        tempos: Segundos por etapa; ``total`` é a espera de quem perguntou.
        fontes_recuperadas: Notas distintas dos trechos enviados ao modelo.
        chunks: Identificadores dos trechos enviados, na ordem de relevância.
        resposta: Texto gerado, ou ``None`` na medição só de busca.
    """

    id: str
    category: EvalCategory
    answerable: bool
    absteve: bool
    melhor_score: float | None
    desfecho: Desfecho
    metricas: dict[str, float | None]
    tempos: dict[str, float]
    fontes_recuperadas: tuple[str, ...]
    chunks: tuple[int, ...]
    resposta: str | None = None


@dataclass(frozen=True)
class EvalCategoriaResumo:
    """Médias de uma categoria de perguntas."""

    total: int
    metricas: dict[str, float | None]


@dataclass(frozen=True)
class EvalResumo:
    """Agregação global e por categoria de uma rodada de avaliação."""

    total: int
    respondiveis: int
    sem_resposta: int
    metricas: dict[str, float | None]
    tempos: dict[str, dict[str, float]]
    por_categoria: dict[str, EvalCategoriaResumo]
    itens: tuple[EvalResultadoItem, ...] = field(default=())


def normalizar_texto(texto: str) -> str:
    """Remove acentos e converte para minúsculas para comparação lexical estável."""
    decomposto = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(ch for ch in decomposto if not unicodedata.combining(ch))
    return sem_acento.casefold()


def normalizar_trecho(texto: str) -> str:
    """Reduz o texto a palavras e números, sem marcação Markdown nem quebras de linha."""
    return _RE_NAO_ALFANUMERICO.sub(" ", normalizar_texto(texto)).strip()


def _normalizar_fonte(caminho: str) -> str:
    """Normaliza separadores para POSIX e devolve string vazia para entrada em branco."""
    limpo = caminho.strip()
    return Path(limpo).as_posix() if limpo else ""


def _fonte_bate(recuperada: str, esperada: str) -> bool:
    """Verifica correspondência por caminho completo ou pelo final do caminho."""
    rec_norm = _normalizar_fonte(recuperada)
    esp_norm = _normalizar_fonte(esperada)
    if not rec_norm or not esp_norm:
        return False
    # A raiz indexada pode ficar acima ou abaixo da usada no gabarito; a pasta, quando dita, vale.
    return (
        rec_norm == esp_norm
        or f"/{rec_norm}".endswith(f"/{esp_norm}")
        or f"/{esp_norm}".endswith(f"/{rec_norm}")
    )


def _media(valores: Sequence[float | None]) -> float | None:
    """Média dos valores presentes, ou ``None`` se nenhum se aplicar."""
    presentes = [v for v in valores if v is not None]
    return sum(presentes) / len(presentes) if presentes else None


def _ler_lista_textos(bruto: dict[str, Any], campo: str, numero: int) -> tuple[str, ...]:
    """Lê uma lista de strings opcional."""
    valor = bruto.get(campo, [])
    if not isinstance(valor, list) or not all(isinstance(v, str) for v in valor):
        raise ValueError(f"Linha {numero}: campo '{campo}' deve ser lista de strings.")
    return tuple(valor)


def _ler_fatos(bruto: dict[str, Any], numero: int) -> tuple[Fato, ...]:
    """Lê os fatos esperados, em que uma lista interna representa formas equivalentes."""
    valor = bruto.get("expected_facts", [])
    if not isinstance(valor, list):
        raise ValueError(f"Linha {numero}: campo 'expected_facts' deve ser lista.")
    fatos: list[Fato] = []
    for fato in valor:
        formas = fato if isinstance(fato, list) else [fato]
        if not formas or not all(isinstance(f, str) for f in formas):
            raise ValueError(
                f"Linha {numero}: campo 'expected_facts' deve ser lista de strings "
                "ou de listas de strings."
            )
        if any(not f.strip() for f in formas):
            raise ValueError(f"Linha {numero}: campo 'expected_facts' contém string vazia.")
        fatos.append(tuple(formas) if isinstance(fato, list) else fato)
    return tuple(fatos)


def _ler_evidencias(bruto: dict[str, Any], numero: int) -> tuple[tuple[TrechoEsperado, ...], ...]:
    """Lê as evidências, cada uma como objeto único ou lista de alternativas."""
    valor = bruto.get("evidencias", [])
    if not isinstance(valor, list):
        raise ValueError(f"Linha {numero}: campo 'evidencias' deve ser lista.")
    evidencias: list[tuple[TrechoEsperado, ...]] = []
    for evidencia in valor:
        alternativas = evidencia if isinstance(evidencia, list) else [evidencia]
        trechos: list[TrechoEsperado] = []
        for alternativa in alternativas:
            fonte = alternativa.get("fonte") if isinstance(alternativa, dict) else None
            trecho = alternativa.get("trecho") if isinstance(alternativa, dict) else None
            if not isinstance(fonte, str) or not _normalizar_fonte(fonte):
                raise ValueError(f"Linha {numero}: evidência sem 'fonte'.")
            if not isinstance(trecho, str) or not normalizar_trecho(trecho):
                raise ValueError(f"Linha {numero}: evidência sem 'trecho'.")
            if len(trecho) > MAX_CARACTERES_TRECHO:
                raise ValueError(
                    f"Linha {numero}: trecho de evidência passa de {MAX_CARACTERES_TRECHO} "
                    "caracteres."
                )
            trechos.append(TrechoEsperado(fonte=fonte, trecho=trecho))
        if not trechos:
            raise ValueError(f"Linha {numero}: evidência vazia.")
        evidencias.append(tuple(trechos))
    return tuple(evidencias)


def _ler_historico(bruto: dict[str, Any], numero: int) -> tuple[Mensagem, ...]:
    """Lê a conversa anterior no formato ``{"role", "content"}``."""
    valor = bruto.get("historico", [])
    if not isinstance(valor, list):
        raise ValueError(f"Linha {numero}: campo 'historico' deve ser lista.")
    mensagens: list[Mensagem] = []
    for msg in valor:
        role = msg.get("role") if isinstance(msg, dict) else None
        content = msg.get("content") if isinstance(msg, dict) else None
        if role not in ("user", "assistant") or not isinstance(content, str) or not content.strip():
            raise ValueError(f"Linha {numero}: mensagem inválida em 'historico'.")
        mensagens.append(Mensagem(role=role, content=content))
    return tuple(mensagens)


def _ler_item(bruto: dict[str, Any], numero: int) -> EvalItem:
    """Valida uma linha do JSONL e devolve o ``EvalItem`` correspondente."""
    item_id = bruto.get("id")
    category = bruto.get("category")
    question = bruto.get("question")
    answerable = bruto.get("answerable")
    parte = bruto.get("parte")
    subtipo = bruto.get("subtipo")
    autonoma = bruto.get("pergunta_autonoma")

    if not isinstance(item_id, str) or not item_id.strip():
        raise ValueError(f"Linha {numero}: campo 'id' obrigatório.")
    if category not in _CATEGORIAS_VALIDAS:
        raise ValueError(f"Linha {numero}: categoria inválida '{category}'.")
    if not isinstance(question, str) or not question.strip():
        raise ValueError(f"Linha {numero}: campo 'question' obrigatório.")
    if not isinstance(answerable, bool):
        raise ValueError(f"Linha {numero}: campo 'answerable' deve ser booleano.")
    if (category == "sem_resposta") != (not answerable):
        raise ValueError(
            f"Linha {numero}: 'category' ({category}) incompatível com 'answerable' ({answerable})."
        )
    if parte is not None and parte not in _PARTES_VALIDAS:
        raise ValueError(f"Linha {numero}: parte inválida '{parte}'.")
    for nome, texto in (("subtipo", subtipo), ("pergunta_autonoma", autonoma)):
        if texto is not None and (not isinstance(texto, str) or not texto.strip()):
            raise ValueError(f"Linha {numero}: campo '{nome}' deve ser texto não vazio.")

    fontes = _ler_lista_textos(bruto, "expected_sources", numero)
    if any(not f.strip() for f in fontes):
        raise ValueError(f"Linha {numero}: campo 'expected_sources' contém string vazia.")
    evidencias = _ler_evidencias(bruto, numero)
    if evidencias and not answerable:
        raise ValueError(f"Linha {numero}: pergunta sem resposta não pode ter 'evidencias'.")
    historico = _ler_historico(bruto, numero)
    if category == "seguimento" and (not historico or autonoma is None):
        raise ValueError(f"Linha {numero}: 'seguimento' exige 'historico' e 'pergunta_autonoma'.")

    return EvalItem(
        id=item_id,
        category=cast(EvalCategory, category),
        question=question,
        answerable=answerable,
        expected_sources=fontes,
        expected_headings=_ler_lista_textos(bruto, "expected_headings", numero),
        expected_facts=_ler_fatos(bruto, numero),
        evidencias=evidencias,
        historico=historico,
        pergunta_autonoma=autonoma,
        parte=cast(EvalParte | None, parte),
        subtipo=subtipo,
    )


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
            item = _ler_item(bruto, numero)
            if item.id in ids_vistos:
                raise ValueError(f"Linha {numero}: id duplicado '{item.id}'.")
            ids_vistos.add(item.id)
            itens.append(item)
    return itens


def _arquivos_unicos(caminhos: Sequence[str]) -> list[str]:
    """Deduplica caminhos não vazios mantendo a ordem da primeira ocorrência."""
    return list(dict.fromkeys(norm for cam in caminhos if (norm := _normalizar_fonte(cam))))


def _contem_evidencia(doc: Documento, alternativas: Sequence[TrechoEsperado]) -> bool:
    """Informa se o trecho recuperado contém alguma das formas da evidência."""
    texto = f" {normalizar_trecho(doc.conteudo)} "
    return any(
        _fonte_bate(doc.caminho or "", alt.fonte) and f" {normalizar_trecho(alt.trecho)} " in texto
        for alt in alternativas
    )


def _fracao_evidencias(
    docs: Sequence[Documento], evidencias: Sequence[Sequence[TrechoEsperado]]
) -> float:
    """Fração das evidências presentes em ao menos um dos trechos."""
    achadas = sum(1 for ev in evidencias if any(_contem_evidencia(doc, ev) for doc in docs))
    return achadas / len(evidencias)


def _medir_busca(
    item: EvalItem, ranqueados: Sequence[Documento], selecionados: Sequence[Documento]
) -> dict[str, float | None]:
    """Calcula as métricas de recuperação de uma pergunta respondível."""
    metricas: dict[str, float | None] = {}
    esperadas = _arquivos_unicos(item.expected_sources)
    if esperadas:
        obtidas = _arquivos_unicos([doc.caminho or "" for doc in selecionados])
        acertos = sum(1 for esp in esperadas if any(_fonte_bate(rec, esp) for rec in obtidas))
        metricas["recall_fonte"] = acertos / len(esperadas)
    if not item.evidencias:
        return metricas

    recall = _fracao_evidencias(selecionados, item.evidencias)
    uteis = [any(_contem_evidencia(doc, ev) for ev in item.evidencias) for doc in ranqueados]
    uteis_enviados = sum(
        1 for doc in selecionados if any(_contem_evidencia(doc, ev) for ev in item.evidencias)
    )
    metricas["evidencia_recall"] = recall
    metricas["evidencia_completa"] = float(recall == 1.0)
    metricas["evidencia_mrr"] = 1.0 / (uteis.index(True) + 1) if any(uteis) else 0.0
    metricas["evidencia_perdida_no_corte"] = (
        _fracao_evidencias(ranqueados, item.evidencias) - recall
    )
    metricas["precisao_contexto"] = uteis_enviados / len(selecionados) if selecionados else 0.0
    return metricas


def contem_fato(texto: str, fato: Fato) -> bool:
    """Diz se alguma forma do fato aparece no texto, sem casar no meio de outra palavra.

    Forma terminada em número precisa casar o número inteiro ("1" não casa em "1961" nem em
    "1,5"). Forma com mais de quatro letras aceita sufixo ("ordenad" casa em "ordenadas").
    """
    alvo = _preparar_para_fato(texto)
    return any(
        re.search(_montar_padrao(_preparar_para_fato(forma)), alvo)
        for forma in ((fato,) if isinstance(fato, str) else fato)
    )


def _preparar_para_fato(texto: str) -> str:
    """Normaliza o texto e tira crases, negrito e espaços repetidos."""
    return " ".join(normalizar_texto(texto).replace("`", "").replace("**", "").split())


def _montar_padrao(forma: str) -> str:
    """Monta a expressão que respeita os limites da palavra ou do número."""
    inicio = r"(?<!\w)(?<!\d[.,])" if forma[0].isalnum() else ""
    fim = ""
    if forma[-1].isdigit():
        fim = r"(?!\w|[.,]\d)"
    elif forma[-1].isalpha() and len(forma) <= _MAX_FORMA_CURTA:
        fim = r"(?!\w)"
    return inicio + re.escape(forma) + fim


def _calcular_cobertura_factual(texto: str, fatos: Sequence[Fato]) -> float | None:
    """Mede a fração de fatos esperados presentes no texto, em qualquer de suas formas."""
    if not fatos:
        return None
    sem_citacoes = remover_citacoes(texto)
    return sum(contem_fato(sem_citacoes, fato) for fato in fatos) / len(fatos)


def calcular_auroc(positivos: Sequence[float], negativos: Sequence[float]) -> float | None:
    """Probabilidade de um score positivo superar um negativo, com empate valendo meio."""
    if not positivos or not negativos:
        return None
    pontos = sum((p > n) + 0.5 * (p == n) for p in positivos for n in negativos)
    return pontos / (len(positivos) * len(negativos))


def _score_ou_minimo(resultado: EvalResultadoItem) -> float:
    """Sem candidato denso o sistema sempre se abstém: equivale ao menor score possível."""
    return -math.inf if resultado.melhor_score is None else resultado.melhor_score


def _percentil(valores: Sequence[float], fracao: float) -> float:
    """Percentil pelo método do posto mais próximo."""
    ordenados = sorted(valores)
    return ordenados[max(0, math.ceil(fracao * len(ordenados)) - 1)]


def decisao_certa(itens: Sequence[EvalResultadoItem]) -> float | None:
    """Média entre o acerto nas respondíveis e o acerto nas perguntas sem resposta."""
    responder = _media([float(not r.absteve) for r in itens if r.answerable])
    abster = _media([float(r.absteve) for r in itens if not r.answerable])
    if responder is None or abster is None:
        return None
    return (responder + abster) / 2


def _agregar_metricas(itens: Sequence[EvalResultadoItem]) -> dict[str, float | None]:
    """Agrega as métricas por pergunta e as que só existem no conjunto."""
    metricas = {nome: _media([r.metricas.get(nome) for r in itens]) for nome in METRICAS_MEDIA}
    metricas["decisao_certa"] = decisao_certa(itens)
    metricas["auroc_abstencao"] = calcular_auroc(
        [_score_ou_minimo(r) for r in itens if r.answerable],
        [_score_ou_minimo(r) for r in itens if not r.answerable],
    )
    return metricas


def _agregar_tempos(itens: Sequence[EvalResultadoItem]) -> dict[str, dict[str, float]]:
    """Resume cada etapa por mediana e percentil 95, em segundos."""
    etapas = dict.fromkeys(etapa for r in itens for etapa in r.tempos)
    resumo: dict[str, dict[str, float]] = {}
    for etapa in etapas:
        valores = [r.tempos[etapa] for r in itens if etapa in r.tempos]
        resumo[etapa] = {
            "n": len(valores),
            "p50": _percentil(valores, 0.50),
            "p95": _percentil(valores, 0.95),
        }
    return resumo


def resumir(resultados: Sequence[EvalResultadoItem]) -> EvalResumo:
    """Agrega resultados individuais em um ``EvalResumo``."""
    por_categoria: dict[str, EvalCategoriaResumo] = {}
    for categoria in _CATEGORIAS_VALIDAS:
        grupo = [r for r in resultados if r.category == categoria]
        if grupo:
            por_categoria[categoria] = EvalCategoriaResumo(
                total=len(grupo), metricas=_agregar_metricas(grupo)
            )
    return EvalResumo(
        total=len(resultados),
        respondiveis=sum(1 for r in resultados if r.answerable),
        sem_resposta=sum(1 for r in resultados if not r.answerable),
        metricas=_agregar_metricas(resultados),
        tempos=_agregar_tempos(resultados),
        por_categoria=por_categoria,
        itens=tuple(resultados),
    )


def _classificar(answerable: bool, absteve: bool, metricas: dict[str, float | None]) -> Desfecho:
    """Resume a pergunta em um desfecho: pela resposta, se houve geração, ou pela busca."""
    if not answerable:
        return "abstencao_correta" if absteve else "resposta_indevida"
    if absteve:
        return "abstencao_indevida"
    if (correta := metricas.get("resposta_correta")) is not None:
        return "correta" if correta == 1.0 else "incompleta"
    if (completa := metricas.get("evidencia_completa")) is not None:
        return "evidencia_completa" if completa == 1.0 else "evidencia_incompleta"
    return "sem_gabarito"


def _avaliar_item(
    item: EvalItem, rag: RagService, *, com_llm: bool, pergunta_autonoma: bool
) -> EvalResultadoItem:
    """Executa uma pergunta no ``RagService`` e mede o resultado."""
    pergunta = item.question
    historico: Sequence[Mensagem] = item.historico
    if pergunta_autonoma and item.pergunta_autonoma:
        pergunta, historico = item.pergunta_autonoma, ()

    # Só as respondíveis seguem abaixo do limiar: nas demais não há evidência a procurar.
    recuperacao = rag.recuperar(pergunta, historico=historico, ignorar_limiar=item.answerable)
    absteve = recuperacao.absteve
    tempos = dict(recuperacao.tempos)
    metricas: dict[str, float | None] = {}
    if item.answerable:
        metricas.update(_medir_busca(item, recuperacao.ranqueados, recuperacao.selecionados))
        metricas["abstencao_indevida"] = float(absteve)
    else:
        metricas["resposta_indevida"] = float(not absteve)

    texto: str | None = None
    if com_llm:
        inicio = time.perf_counter()
        texto = rag.gerar_resposta(pergunta, recuperacao, historico=historico).texto
        if not absteve:
            tempos["geracao"] = time.perf_counter() - inicio
        if item.answerable:
            cobertura = _calcular_cobertura_factual("" if absteve else texto, item.expected_facts)
            metricas["cobertura_factual"] = cobertura
            if cobertura is not None:
                metricas["resposta_correta"] = float(cobertura == 1.0)

    # Numa abstenção real, o sistema para antes de reordenar: a pessoa não espera por isso.
    esperados = ("embedding", "busca") if absteve else tuple(tempos)
    tempos["total"] = sum(tempos.get(etapa, 0.0) for etapa in esperados)

    return EvalResultadoItem(
        id=item.id,
        category=item.category,
        answerable=item.answerable,
        absteve=absteve,
        melhor_score=recuperacao.melhor_score,
        desfecho=_classificar(item.answerable, absteve, metricas),
        metricas=metricas,
        tempos=tempos,
        fontes_recuperadas=tuple(
            _arquivos_unicos([doc.caminho or "" for doc in recuperacao.selecionados])
        ),
        chunks=tuple(int(doc.metadados["chunk_id"]) for doc in recuperacao.selecionados),
        resposta=texto,
    )


def avaliar_conjunto(
    itens: Sequence[EvalItem],
    rag: RagService,
    *,
    com_llm: bool = False,
    pergunta_autonoma: bool = False,
    ao_concluir: Callable[[int, int], None] | None = None,
) -> EvalResumo:
    """Executa o conjunto no ``RagService`` e agrega as métricas.

    A busca e a decisão de abstenção são medidas em separado: numa pergunta
    respondível barrada pelo limiar, as métricas de evidência mostram o que a busca
    teria entregado, e ``abstencao_indevida`` registra o erro da decisão.

    Args:
        itens: Perguntas validadas por ``carregar_golden``.
        rag: Serviço de consulta, o mesmo usado pela CLI e pela interface web.
        com_llm: Gera respostas e mede a cobertura dos fatos esperados.
        pergunta_autonoma: Troca cada pergunta de seguimento pela versão reescrita.
        ao_concluir: Chamado após cada pergunta com ``(concluídas, total)``.

    Returns:
        ``EvalResumo`` com métricas globais, por categoria e por pergunta.
    """
    resultados: list[EvalResultadoItem] = []
    for item in itens:
        resultados.append(
            _avaliar_item(item, rag, com_llm=com_llm, pergunta_autonoma=pergunta_autonoma)
        )
        if ao_concluir is not None:
            ao_concluir(len(resultados), len(itens))
    return resumir(resultados)


ROTULOS = {
    "evidencia_completa": "Evidência completa",
    "resposta_correta": "Resposta correta",
    "decisao_certa": "Decisão certa",
    "evidencia_recall": "Recall de evidência",
    "evidencia_mrr": "MRR de evidência",
    "evidencia_perdida_no_corte": "Evidência perdida no corte",
    "precisao_contexto": "Precisão do contexto",
    "recall_fonte": "Recall de nota",
    "cobertura_factual": "Cobertura factual",
    "abstencao_indevida": "Abstenção indevida",
    "resposta_indevida": "Resposta indevida",
    "auroc_abstencao": "AUROC da abstenção",
}


def _linha_metricas(metricas: dict[str, float | None]) -> str:
    """Formata as métricas presentes, na ordem de ``ROTULOS``."""
    partes = [
        f"{rotulo}: {valor:.3f}"
        for nome, rotulo in ROTULOS.items()
        if (valor := metricas.get(nome)) is not None
    ]
    return " | ".join(partes) or "sem métricas aplicáveis"


def formatar_relatorio_eval(resumo: EvalResumo) -> str:
    """Gera resumo textual compacto dos resultados da avaliação."""
    linhas = [
        (
            f"Total: {resumo.total} "
            f"(respondíveis: {resumo.respondiveis}, sem resposta: {resumo.sem_resposta})"
        ),
        _linha_metricas(resumo.metricas),
    ]
    linhas.extend(
        f"  - {categoria} (N={dados.total}): {_linha_metricas(dados.metricas)}"
        for categoria, dados in resumo.por_categoria.items()
    )
    linhas.extend(
        f"  - tempo de {etapa}: p50 {t['p50']:.2f} s, p95 {t['p95']:.2f} s"
        for etapa, t in resumo.tempos.items()
    )
    return "\n".join(linhas)
