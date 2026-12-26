"""Calibração do juiz: amostra de afirmações, rótulos humanos e regra de aprovação."""

import json
import math
import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

import numpy as np

from tulioai.services.eval_resposta import normalizar_texto
from tulioai.services.eval_rodada import Rodada

Rotulo = Literal["sustentada", "nao_sustentada", "nao_se_aplica"]

MIN_ROTULOS = 100
MIN_NAO_SUSTENTADAS = 40
MIN_REPETICOES = 20
MIN_YOUDEN = 0.60
"""Sensibilidade + especificidade − 1 mínimo. É um corte de projeto, não da literatura."""

_N_FAIXAS = 3
_FRACAO_POR_FAIXA = (0.5, 0.2, 0.3)
"""As barradas pelo juiz são poucas, mas é nelas que está a maioria das não sustentadas."""
_REAMOSTRAS = 5_000
_SEMENTE = 20261225


@dataclass(frozen=True)
class ItemAmostra:
    """Afirmação sorteada para rotulagem.

    Attributes:
        id: Código neutro, que não revela a origem nem a nota.
        pergunta: Pergunta que gerou a resposta.
        afirmacao: Texto a conferir.
        trechos: Trechos enviados ao modelo, com ``fonte``, ``secao`` e ``conteudo``.
        nota: Nota do juiz; nunca é mostrada a quem rotula.
        faixa: 0 se o juiz barrou; 1 se passou com nota abaixo de 0,95; 2 acima disso.
        origem: Pergunta de origem no conjunto.
    """

    id: str
    pergunta: str
    afirmacao: str
    trechos: tuple[dict[str, Any], ...]
    nota: float
    faixa: int
    origem: str


@dataclass(frozen=True)
class Amostra:
    """Afirmações sorteadas e o tamanho de cada faixa na rodada inteira."""

    juiz: dict[str, Any]
    populacao: tuple[int, ...]
    itens: tuple[ItemAmostra, ...]


@dataclass(frozen=True)
class RegistroRotulo:
    """Um julgamento humano."""

    id: str
    rotulo: Rotulo
    data: str
    repeticao: bool = False


@dataclass(frozen=True)
class Calibracao:
    """Desempenho do juiz contra os rótulos humanos.

    Attributes:
        juiz: Juiz e corte avaliados.
        n: Afirmações rotuladas, sem as que não se aplicam.
        n_nao_sustentadas: Quantas delas a pessoa marcou como não sustentadas.
        sensibilidade: Fração das sustentadas que o juiz reconhece.
        especificidade: Fração das não sustentadas que o juiz barra.
        erro_sensibilidade: Erro padrão da sensibilidade.
        erro_especificidade: Erro padrão da especificidade.
        youden: Sensibilidade + especificidade − 1.
        youden_inferior: Limite inferior do intervalo de 95%.
        youden_superior: Limite superior do intervalo de 95%.
        n_repeticoes: Afirmações rotuladas de novo em outro dia.
        concordancia: Fração de rótulos iguais nas repetições.
        kappa: Concordância descontado o acaso; ``None`` se não for calculável.
        aprovado: Se o juiz pode entrar no veredito.
        pendencias: O que impede a aprovação.
    """

    juiz: dict[str, Any]
    n: int
    n_nao_sustentadas: int
    sensibilidade: float
    especificidade: float
    erro_sensibilidade: float
    erro_especificidade: float
    youden: float
    youden_inferior: float
    youden_superior: float
    n_repeticoes: int
    concordancia: float | None
    kappa: float | None
    aprovado: bool
    pendencias: tuple[str, ...] = ()

    def resumo(self) -> dict[str, float | int]:
        """O necessário para corrigir a taxa observada em uma rodada."""
        return {
            "n": self.n,
            "sensibilidade": self.sensibilidade,
            "especificidade": self.especificidade,
            "erro_sensibilidade": self.erro_sensibilidade,
            "erro_especificidade": self.erro_especificidade,
        }


def _faixa(nota: float, corte: float) -> int:
    """Só a primeira faixa fica abaixo do corte: a calibração conta com isso."""
    return 0 if nota < corte else 1 + int(nota >= 0.95)


def _repartir(total: int, disponiveis: Sequence[int]) -> list[int]:
    """Divide a amostra entre as faixas e passa adiante o que uma faixa não consegue preencher."""
    cotas = [min(d, int(total * f)) for d, f in zip(disponiveis, _FRACAO_POR_FAIXA, strict=True)]
    while sum(cotas) < min(total, sum(disponiveis)):
        # A folga vai primeiro para as notas baixas, onde estão as não sustentadas.
        livre = next(i for i, d in enumerate(disponiveis) if cotas[i] < d)
        cotas[livre] += 1
    return cotas


def sortear_amostra(rodada: Rodada, perguntas: dict[str, str], total: int = 120) -> Amostra:
    """Sorteia afirmações por faixa de nota, em ordem que não revela a faixa.

    Args:
        rodada: Rodada já julgada por ``julgar_rodada``.
        perguntas: Texto de cada pergunta, pelo identificador.
        total: Afirmações a sortear; acima de 100, para sobrar se alguma não se aplicar.

    Raises:
        ValueError: Se a rodada não tiver sido julgada até o fim.
    """
    juiz = rodada.manifesto.get("juiz") or {}
    if not juiz.get("completo"):
        raise ValueError("A rodada ainda não foi julgada. Rode tulioai eval julgar antes.")
    trechos = rodada.resumo["trechos"]
    grupos: list[list[dict[str, Any]]] = [[] for _ in range(_N_FAIXAS)]
    vistas: set[tuple[str, str]] = set()
    for item in rodada.resumo["itens"]:
        for afirmacao in (a for r in item["respostas"] for a in r["afirmacoes"]):
            chave = (item["id"], afirmacao["texto"])
            if chave in vistas:
                continue
            vistas.add(chave)
            faixa = _faixa(afirmacao["sustentacao"], juiz["corte"])
            grupos[faixa].append(
                {
                    "pergunta": perguntas[item["id"]],
                    "afirmacao": afirmacao["texto"],
                    "trechos": tuple(trechos[c] for c in item["contexto"]),
                    "nota": afirmacao["sustentacao"],
                    "faixa": faixa,
                    "origem": item["id"],
                }
            )
    sorteio = random.Random(_SEMENTE)  # noqa: S311
    cotas = _repartir(total, [len(g) for g in grupos])
    escolhidas = [x for g, cota in zip(grupos, cotas, strict=True) for x in sorteio.sample(g, cota)]
    sorteio.shuffle(escolhidas)
    return Amostra(
        juiz={k: v for k, v in juiz.items() if k not in ("aprovado", "completo", "calibracao")},
        populacao=tuple(len(g) for g in grupos),
        itens=tuple(ItemAmostra(id=f"a{i:03d}", **x) for i, x in enumerate(escolhidas, start=1)),
    )


def gravar_amostra(amostra: Amostra, destino: Path) -> None:
    """Grava a amostra, sem sobrescrever uma que já exista: ela pode ter rótulos."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    cabecalho = {"juiz": amostra.juiz, "populacao": amostra.populacao}
    linhas = [cabecalho, *(asdict(i) for i in amostra.itens)]
    with destino.open("x", encoding="utf-8") as arquivo:
        arquivo.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in linhas)


def carregar_amostra(origem: Path) -> Amostra:
    """Lê uma amostra gravada por ``gravar_amostra``.

    Raises:
        ValueError: Se o arquivo não for uma amostra.
    """
    try:
        cabecalho, *itens = map(json.loads, origem.read_text(encoding="utf-8").splitlines())
        return Amostra(
            juiz=cabecalho["juiz"],
            populacao=tuple(cabecalho["populacao"]),
            itens=tuple(ItemAmostra(**{**i, "trechos": tuple(i["trechos"])}) for i in itens),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"O arquivo não é uma amostra de afirmações: {origem}") from exc


def caminho_rotulos(amostra: Path) -> Path:
    """Os rótulos ficam ao lado da amostra."""
    return amostra.with_name(f"{amostra.stem}.rotulos.jsonl")


def carregar_rotulos(origem: Path) -> list[RegistroRotulo]:
    """Lê os rótulos; se a mesma afirmação foi refeita, vale o último.

    Raises:
        ValueError: Se alguma linha não for um rótulo.
    """
    if not origem.is_file():
        return []
    ultimos: dict[tuple[str, bool], RegistroRotulo] = {}
    try:
        for linha in origem.read_text(encoding="utf-8").splitlines():
            registro = RegistroRotulo(**json.loads(linha))
            ultimos[registro.id, registro.repeticao] = registro
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Arquivo de rótulos ilegível: {origem}") from exc
    return list(ultimos.values())


def gravar_rotulo(registro: RegistroRotulo, destino: Path) -> None:
    """Acrescenta um rótulo assim que ele é dado."""
    with destino.open("a", encoding="utf-8") as arquivo:
        arquivo.write(json.dumps(asdict(registro), ensure_ascii=False) + "\n")


def listar_pendentes(
    amostra: Amostra, rotulos: Sequence[RegistroRotulo], *, repetir: bool, hoje: date
) -> list[ItemAmostra]:
    """Escolhe o que falta rotular.

    Na repetição entram só afirmações rotuladas em outro dia, para a memória não ajudar.
    """
    primeiros = {r.id: r for r in rotulos if not r.repeticao}
    if not repetir:
        return [i for i in amostra.itens if i.id not in primeiros]
    repetidos = {r.id for r in rotulos if r.repeticao}
    elegiveis = [
        i
        for i in amostra.itens
        if i.id not in repetidos
        and (r := primeiros.get(i.id)) is not None
        and r.rotulo != "nao_se_aplica"
        and r.data < hoje.isoformat()
    ]
    random.Random(_SEMENTE).shuffle(elegiveis)  # noqa: S311
    return elegiveis[: max(0, MIN_REPETICOES - len(repetidos))]


def ordenar_por_semelhanca(item: ItemAmostra) -> list[dict[str, Any]]:
    """Põe primeiro os trechos com mais palavras da afirmação, sem usar a nota do juiz."""
    palavras = palavras_relevantes(item.afirmacao)
    return sorted(
        item.trechos,
        key=lambda t: len(palavras & palavras_relevantes(t["conteudo"])),
        reverse=True,
    )


def palavras_relevantes(texto: str) -> set[str]:
    """Palavras de quatro letras ou mais e números, sem acento."""
    limpo = "".join(c if c.isalnum() else " " for c in normalizar_texto(texto))
    return {p for p in limpo.split() if len(p) >= 4 or p.isdigit()}


def _kappa(pares: Sequence[tuple[str, str]]) -> float | None:
    """Kappa de Cohen, ou ``None`` se todos os rótulos forem iguais."""
    n = len(pares)
    iguais = sum(a == b for a, b in pares) / n
    primeiros, segundos = Counter(a for a, _ in pares), Counter(b for _, b in pares)
    acaso = sum(primeiros[r] * segundos[r] for r in primeiros) / n**2
    return None if acaso == 1 else (iguais - acaso) / (1 - acaso)


def _taxas(matriz: np.ndarray, pesos: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Sensibilidade e especificidade a partir de contagens ``(..., faixa, humano, juiz)``."""
    ponderada = (matriz * pesos[..., None, None]).sum(axis=-3)
    with np.errstate(invalid="ignore", divide="ignore"):
        sensibilidade = ponderada[..., 1, 1] / ponderada[..., 1, :].sum(axis=-1)
        especificidade = ponderada[..., 0, 0] / ponderada[..., 0, :].sum(axis=-1)
    return sensibilidade, especificidade


def calibrar(amostra: Amostra, rotulos: Sequence[RegistroRotulo]) -> Calibracao:
    """Mede o juiz contra os rótulos humanos e aplica a regra da spec 010.

    A amostra exagera as notas baixas de propósito. Cada faixa volta ao seu tamanho real por
    peso; sem isso, sensibilidade e especificidade sairiam distorcidas.

    Raises:
        ValueError: Se faltar rótulo de um dos dois tipos.
    """
    por_id = {i.id: i for i in amostra.itens}
    validos = [
        r for r in rotulos if not r.repeticao and r.rotulo != "nao_se_aplica" and r.id in por_id
    ]
    contagem = np.zeros((_N_FAIXAS, 2, 2))
    for r in validos:
        item = por_id[r.id]
        contagem[item.faixa, int(r.rotulo == "sustentada"), int(item.faixa > 0)] += 1
    nao, sim = contagem.sum(axis=(0, 2))
    if not nao or not sim:
        raise ValueError(
            "Faltam rótulos: é preciso ao menos uma afirmação sustentada e uma não sustentada."
        )
    # As que não se aplicam contam aqui: elas também existem na rodada inteira.
    vistas = Counter(por_id[r.id].faixa for r in rotulos if not r.repeticao and r.id in por_id)
    pesos = np.array([p / vistas[f] if vistas[f] else 0.0 for f, p in enumerate(amostra.populacao)])
    sens, espec = (float(x) for x in _taxas(contagem, pesos))

    # Reamostra dentro de cada faixa, com as que não se aplicam, porque a proporção delas
    # também é incerta. O meio caso fictício por rótulo evita incerteza zero em taxas de 100%.
    rng = np.random.default_rng(_SEMENTE)
    sorteios = np.zeros((_REAMOSTRAS, *contagem.shape))
    for f, n in vistas.items():
        lado = int(f > 0)
        rotuladas = contagem[f][:, lado]
        suave = np.array([*(rotuladas + 0.5), n - rotuladas.sum()])
        sorteios[:, f, :, lado] = rng.multinomial(n, suave / suave.sum(), size=_REAMOSTRAS)[:, :2]
    s, e = _taxas(sorteios, pesos)
    completos = np.isfinite(s) & np.isfinite(e)
    s, e = s[completos], e[completos]
    inferior, superior = np.quantile(s + e - 1, [0.025, 0.975])

    primeiros = {r.id: r for r in validos}
    pares = [
        (antes.rotulo, r.rotulo)
        for r in rotulos
        if r.repeticao and (antes := primeiros.get(r.id)) is not None and r.data > antes.data
    ]
    sem_rotulo = [f for f, p in enumerate(amostra.populacao) if p and not vistas[f]]
    youden = sens + espec - 1
    exigencias = (
        (len(validos) >= MIN_ROTULOS, f"{len(validos)} de {MIN_ROTULOS} afirmações rotuladas"),
        (
            nao >= MIN_NAO_SUSTENTADAS,
            f"{int(nao)} de {MIN_NAO_SUSTENTADAS} afirmações não sustentadas",
        ),
        (
            len(pares) >= MIN_REPETICOES,
            f"{len(pares)} de {MIN_REPETICOES} repetições em outro dia",
        ),
        (not sem_rotulo, "há uma faixa de notas sem nenhum rótulo"),
        (youden >= MIN_YOUDEN, "o juiz erra mais do que a regra permite"),
    )
    pendencias = tuple(texto for ok, texto in exigencias if not ok)
    return Calibracao(
        juiz=amostra.juiz,
        n=len(validos),
        n_nao_sustentadas=int(nao),
        sensibilidade=sens,
        especificidade=espec,
        erro_sensibilidade=float(s.std()),
        erro_especificidade=float(e.std()),
        youden=youden,
        youden_inferior=float(inferior),
        youden_superior=float(superior),
        n_repeticoes=len(pares),
        concordancia=sum(a == b for a, b in pares) / len(pares) if pares else None,
        kappa=_kappa(pares) if pares else None,
        aprovado=not pendencias,
        pendencias=pendencias,
    )


def carregar_calibracao(origem: Path) -> Calibracao:
    """Lê uma calibração gravada em JSON.

    Raises:
        ValueError: Se o arquivo não for uma calibração.
    """
    try:
        bruto = json.loads(origem.read_text(encoding="utf-8"))
        return Calibracao(**{**bruto, "pendencias": tuple(bruto["pendencias"])})
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"O arquivo não é uma calibração: {origem}") from exc


def corrigir_taxa(
    itens: Sequence[dict[str, Any]], corte: float, calibracao: dict[str, float]
) -> tuple[float, float, float] | None:
    """Corrige a fração de afirmações sustentadas pelos erros conhecidos do juiz.

    Usa o estimador de Rogan e Gladen. O intervalo de 95% junta a variação entre perguntas e a
    incerteza da calibração.

    Returns:
        Taxa corrigida, limite inferior e superior, ou ``None`` se não houver afirmações.
    """
    grupos = [
        [a["sustentacao"] >= corte for r in i["respostas"] for a in r["afirmacoes"]] for i in itens
    ]
    grupos = [g for g in grupos if g]
    if not grupos:
        return None
    total = sum(map(len, grupos))
    observada = sum(map(sum, grupos)) / total
    k = len(grupos)
    # Afirmações da mesma resposta se parecem: a variação é medida entre perguntas.
    variancia = sum((sum(g) - observada * len(g)) ** 2 for g in grupos) / total**2
    variancia = variancia * k / (k - 1) if k > 1 else 0.25
    sens, espec = calibracao["sensibilidade"], calibracao["especificidade"]
    youden = sens + espec - 1
    taxa = min(1.0, max(0.0, (observada + espec - 1) / youden))
    erro = (
        math.sqrt(
            variancia
            + (taxa * calibracao["erro_sensibilidade"]) ** 2
            + ((1 - taxa) * calibracao["erro_especificidade"]) ** 2
        )
        / youden
    )
    return taxa, max(0.0, taxa - 1.96 * erro), min(1.0, taxa + 1.96 * erro)
