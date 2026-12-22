"""Regras de negócio puras e null-safe do TulioAI."""

from collections.abc import Sequence

from tulioai.core.entities import Fonte, Resposta

MAX_PERGUNTA_CHARS = 4000


class RegrasDeDominio:
    """Regras de domínio aplicáveis a perguntas, fontes e respostas."""

    @staticmethod
    def validar_pergunta(texto: str) -> bool:
        """Valida se uma pergunta contém conteúdo mínimo e dentro do limite.

        Args:
            texto: Texto informado pelo usuário.

        Returns:
            ``True`` quando o texto limpo tem entre 3 e ``4000`` caracteres.
        """
        if not texto:
            return False
        limpo = texto.strip()
        return 3 <= len(limpo) <= MAX_PERGUNTA_CHARS

    @staticmethod
    def filtrar_fontes_relevantes(
        fontes: Sequence[Fonte],
        threshold: float = 0.5,
    ) -> list[Fonte]:
        """Filtra fontes com score numérico igual ou superior ao limiar.

        Args:
            fontes: Fontes recuperadas.
            threshold: Pontuação mínima exigida.

        Returns:
            Lista contendo apenas fontes com score numérico >= ``threshold``.
        """
        return [
            fonte
            for fonte in fontes
            if fonte.relevancia_score is not None and fonte.relevancia_score >= threshold
        ]

    @staticmethod
    def ordenar_fontes_por_relevancia(fontes: Sequence[Fonte]) -> list[Fonte]:
        """Ordena fontes por score decrescente, deixando ``None`` ao final.

        Args:
            fontes: Fontes a ordenar.

        Returns:
            Nova lista ordenada por relevância.
        """
        return sorted(
            fontes,
            key=lambda fonte: (
                fonte.relevancia_score is None,
                -(fonte.relevancia_score or 0.0),
            ),
        )

    @staticmethod
    def deduplicar_fontes(fontes: Sequence[Fonte]) -> list[Fonte]:
        """Remove fontes duplicadas pela chave ``(caminho, secao)``.

        Quando há colisão, mantém a fonte de maior score numérico, priorizando
        scores numéricos sobre ``None``.

        Args:
            fontes: Fontes possivelmente repetidas.

        Returns:
            Lista de fontes únicas preservando a ordem da primeira ocorrência.
        """
        melhores: dict[tuple[str, str | None], Fonte] = {}
        for fonte in fontes:
            chave = (fonte.caminho, fonte.secao)
            atual = melhores.get(chave)
            if atual is None:
                melhores[chave] = fonte
                continue
            score_novo = fonte.relevancia_score
            score_atual = atual.relevancia_score
            if score_novo is not None and (score_atual is None or score_novo > score_atual):
                melhores[chave] = fonte
        return list(melhores.values())

    @staticmethod
    def calcular_confianca_resposta(fontes: Sequence[Fonte]) -> float:
        """Calcula confiança agregada das fontes no intervalo ``[0.0, 1.0]``.

        Ignora fontes com ``relevancia_score=None`` e retorna ``0.0`` quando não
        há nenhum score numérico disponível.

        Args:
            fontes: Fontes usadas na resposta.

        Returns:
            Valor limitado entre ``0.0`` e ``1.0``.
        """
        scores = [fonte.relevancia_score for fonte in fontes if fonte.relevancia_score is not None]
        if not scores:
            return 0.0
        media = sum(scores) / len(scores)
        return max(0.0, min(media, 1.0))

    @staticmethod
    def deve_indicar_incerteza(resposta: Resposta, limiar: float = 0.6) -> bool:
        """Indica se a resposta deve sinalizar incerteza ou abstenção.

        Diferente da versão legada, uma única fonte válida acima do limiar já é
        suficiente para responder sem falso positivo de incerteza.

        Args:
            resposta: Resposta avaliada.
            limiar: Confiança mínima aceitável.

        Returns:
            ``True`` se não houver fontes, se a confiança for ``None`` ou se
            estiver abaixo do limiar.
        """
        if not resposta.fontes or resposta.confianca is None:
            return True
        return resposta.confianca < limiar

    @staticmethod
    def limitar_tamanho_resposta(texto: str, max_tokens: int = 512) -> str:
        """Limita aproximadamente o tamanho de uma resposta por palavras.

        Args:
            texto: Texto gerado.
            max_tokens: Orçamento aproximado de tokens (1 token ≈ 0,75 palavra).

        Returns:
            Texto original ou truncado com reticências.
        """
        if max_tokens <= 0:
            return ""
        max_palavras = max(1, int(max_tokens * 0.75))
        palavras = texto.split()
        if len(palavras) <= max_palavras:
            return texto
        return " ".join(palavras[:max_palavras]) + "..."
