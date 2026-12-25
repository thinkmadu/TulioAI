# Dicionários e conjuntos em Python

Dicionários (`dict`) e conjuntos (`set`) são coleções nativas de Python implementadas sobre tabelas de dispersão (hash tables). Essa base estrutural permite localizar, inserir e remover elementos em tempo médio constante `O(1)`, independentemente de a coleção conter dez ou um milhão de registros.

## Dicionários e tabelas de dispersão

Um dicionário associa chaves únicas a valores arbitrários usando a sintaxe `{chave: valor}`. Internamente, o CPython calcula o valor numérico da função `hash(chave)` para determinar o índice aproximado na tabela interna de endereçamento aberto, alcançando complexidade média `O(1)` em buscas `d[k]`, inserções `d[k] = v` e remoções `del d[k]`, com pior caso teórico `O(n)` sob colisões extremas. Desde o Python 3.7, a preservação da ordem de inserção das chaves faz parte da especificação oficial da linguagem. Acessar uma chave ausente por colchetes dispara a exceção `KeyError`, ao passo que `d.get(k, padrao)` devolve o valor padrão sem interromper o programa.

## Requisitos de hashabilidade para chaves

Para atuar como chave de um dicionário ou elemento de um conjunto, um objeto precisa ser hashável: deve implementar `__hash__()` e `__eq__()` de modo consistente, garantindo que dois objetos considerados iguais (`a == b`) produzam exatamente o mesmo hash durante todo o seu tempo de vida. Tipos imutáveis nativos como `int`, `float`, `str`, `bytes`, `frozenset` e tuplas contendo apenas elementos hasháveis cumprem esse contrato. Estruturas mutáveis como `list`, `dict` e `set` definem `__hash__ = None` e levantam `TypeError: unhashable type` se forem usadas como chave, pois alterar seu conteúdo mudaria seu hash e tornaria o registro inalcançável na tabela interna.

## Conjuntos e operações da teoria dos conjuntos

Um conjunto (`set`) armazena apenas elementos únicos e hasháveis, descartando duplicatas automaticamente. Para instanciar um conjunto vazio é obrigatório chamar `set()`, pois chaves vazias `{}` criam um dicionário vazio. Conjuntos oferecem operadores algébricos nativos expressivos:

```python
a = {1, 2, 3, 4}
b = {3, 4, 5, 6}
uniao = a | b  # {1, 2, 3, 4, 5, 6}
intersecao = a & b  # {3, 4}
diferenca = a - b  # {1, 2}
dif_simetrica = a ^ b  # {1, 2, 5, 6}
```

Quando é preciso armazenar um conjunto dentro de outro conjunto ou usá-lo como chave de dicionário, a biblioteca padrão oferece `frozenset`, versão imutável e hashável do `set` que mantém as mesmas operações de leitura e comparação.

## Métodos úteis e visões dinâmicas

Em Python 3, os métodos `d.keys()`, `d.values()` e `d.items()` não copiam os dados para novas listas; eles retornam objetos de visão dinâmica que ocupam memória `O(1)` e refletem imediatamente qualquer alteração feita no dicionário original. A visão `d.keys()` suporta inclusive operações de conjunto como interseção e diferença com outros dicionários. Desde o Python 3.9, por meio da PEP 584, o operador `d1 | d2` combina dois dicionários criando um novo mapeamento no qual as chaves de `d2` sobrescrevem chaves repetidas de `d1`. Para contagens e agrupamentos recorrentes, o módulo `collections` fornece subclasses especializadas como `Counter` e `defaultdict`.

## Diferença entre dicionários, conjuntos e listas

Em comparação com [[python-listas-tuplas]], dicionários e conjuntos sacrificam a indexação numérica posicional direta e consomem mais memória por elemento para manter o fator de carga da tabela de dispersão baixo, mas transformam testes de pertinência `x in colecao` de `O(n)` para `O(1)` em média. Se o volume de dados exceder a memória disponível durante o processamento sequencial, convém combinar essas estruturas com [[python-geradores]] para ler e agregar registros em fluxo contínuo.
