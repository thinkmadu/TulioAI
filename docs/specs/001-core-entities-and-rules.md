# Spec 001: Entidades e regras de domínio (`None`-safety e abstenção)

## Objetivo

Definir as entidades de domínio e regras puras de `tulioai.core` independentes de frameworks, eliminando falhas com `None`, fontes duplicadas e falsos positivos de incerteza herdados do código legado.

## Fora de escopo

- Parse de Markdown, busca híbrida, reranking ou chamadas a LLMs (Specs `003` a `006`).
- Persistência em banco SQLite ou interface web (Specs `004` e `007`).

## Contratos das entidades (`src/tulioai/core/entities.py`)

- `ModoResposta = Literal["consulta", "socratico", "revisao"]`
- `Pergunta(texto: str, modo: ModoResposta = "consulta")`
- `Chunk(texto: str, texto_contextual: str, caminho: str, secao: str = "", indice: int = 0, metadados: dict[str, Any] = field(default_factory=dict))`
- `Documento(conteudo: str, caminho: str | None = None, titulo: str | None = None, secao: str | None = None, score: float | None = None, metadados: dict[str, Any] = field(default_factory=dict), chunks: list[str] = field(default_factory=list))`
- `Fonte(caminho: str, secao: str | None = None, trecho: str | None = None, relevancia_score: float | None = None)`
- `Resposta(texto: str, fontes: list[Fonte] = field(default_factory=list), confianca: float | None = None, absteve: bool = False)`
- `Mensagem(role: Literal["user", "assistant"], content: str, fontes: list[Fonte] = field(default_factory=list), created_at: str | None = None)`
- `Sessao(id: str, titulo: str, modo: ModoResposta = "consulta", created_at: str | None = None, updated_at: str | None = None)`

## Critérios de aceitação

- **CA-1 (`filtrar_fontes_relevantes`):** Dado uma lista com fontes de score numérico e `None`, quando filtrada com `threshold`, então fontes com `relevancia_score=None` são ignoradas e apenas fontes com `relevancia_score >= threshold` permanecem.
- **CA-2 (`ordenar_fontes_por_relevancia`):** Dado uma lista com scores numéricos e `None`, quando ordenada, então fontes numéricas aparecem em ordem decrescente e fontes com `None` vão ao final.
- **CA-3 (`deduplicar_fontes`):** Dado múltiplas fontes para a mesma chave `(caminho, secao)`, quando deduplicadas, então permanece apenas a entrada de maior score (com score numérico prevalecendo sobre `None`).
- **CA-4 (`calcular_confianca_resposta`):** Dado uma lista de fontes, quando não houver nenhum score numérico, então retorna `0.0`; quando houver scores numéricos misturados com `None`, então calcula a média apenas dos scores numéricos limitada ao intervalo `[0.0, 1.0]`.
- **CA-5 (`deve_indicar_incerteza`):** Dado uma `Resposta` e `limiar=0.6`, quando `fontes` estiver vazia, `confianca is None` ou `confianca < limiar`, então retorna `True`; quando houver ao menos 1 fonte válida e `confianca >= limiar`, então retorna `False`.
- **CA-6 (Qualidade dos testes):** Nenhum teste captura `Exception` retornando `False`; todas as verificações usam `assert`.
