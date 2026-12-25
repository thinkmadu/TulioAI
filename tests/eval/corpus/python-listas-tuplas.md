# Listas e tuplas em Python

Listas (`list`) e tuplas (`tuple`) são estruturas de sequência ordenadas e indexadas por inteiros a partir de zero em Python. Ambas aceitam elementos heterogêneos e repetidos, mas divergem em um ponto estrutural decisivo: listas são mutáveis após a criação, enquanto tuplas são imutáveis.

## Características das listas e operações principais

Na implementação padrão CPython, uma lista é armazenada internamente como um vetor dinâmico contíguo de referências para objetos. Essa organização garante acesso por índice `lista[i]` em tempo constante `O(1)` e inserção ao final com `append(x)` em tempo amortizado `O(1)`, assim como remoção do último item com `pop()`. Por outro lado, inserir ou remover no início ou no meio da lista, como em `insert(0, x)` ou `pop(0)`, exige deslocar os elementos seguintes e tem custo linear `O(n)`. O teste de pertinência `x in lista` também percorre os itens sequencialmente em `O(n)`. O fatiamento `lista[inicio:fim:passo]` gera uma nova lista contendo uma cópia rasa do trecho selecionado, mantendo a original intacta.

## Tuplas, imutabilidade e sintaxe de um elemento

Tuplas representam registros ordenados cujo tamanho e cujas referências internas não podem ser alterados depois de construídos. Embora costumem ser escritas entre parênteses, como `(10, 20)`, é a vírgula que define a tupla na gramática de Python. Por esse motivo, uma tupla com um único elemento exige vírgula final, `(42,)`, já que `(42)` avalia apenas como o inteiro `42`. Tuplas facilitam desempacotamento direto em atribuições, como `x, y = (3, 4)`, e suportam captura de múltiplos itens com asterisco, como `primeiro, *resto = (1, 2, 3, 4)`. A imutabilidade da tupla protege as referências que ela guarda, mas não torna imutáveis objetos mutáveis colocados dentro dela: em `t = ([1, 2], 3)`, não se pode reatribuir `t[0]`, porém `t[0].append(9)` modifica a lista interna sem erro.

## Armadilhas de cópia rasa e argumentos padrão mutáveis

Como listas são mutáveis, atribuir `b = a` não duplica os dados, mas cria dois nomes apontando para o mesmo objeto na memória. Usar `a.copy()` ou `a[:]` cria uma cópia rasa: o container externo é novo, mas eventuais listas aninhadas continuam compartilhadas entre origem e cópia, exigindo `copy.deepcopy(a)` para isolamento completo. Outra armadilha clássica ocorre em definições de função com lista como valor padrão:

```python
def adicionar(item, destino=None):
    if destino is None:
        destino = []
    destino.append(item)
    return destino
```

Se a assinatura fosse `def adicionar(item, destino=[]):`, o Python criaria a lista vazia uma única vez no momento da definição da função, acumulando itens inesperadamente entre chamadas sucessivas.

## Compreensão de listas e uso de memória

A compreensão de listas, como `[x * x for x in range(10) if x % 2 == 0]`, oferece sintaxe concisa e geralmente executa mais rápido em CPython do que construir a mesma lista com laço `for` e chamadas repetidas a `append()`. Em termos de memória, tuplas costumam consumir menos bytes do que listas com a mesma quantidade de elementos, pois listas alocam capacidade extra reservada para suportar crescimentos futuros sem realocar a cada inserção. Além disso, uma tupla composta apenas por elementos hasháveis também é hashável, podendo atuar como chave de dicionário ou elemento de conjunto, algo proibido para listas.

## Comparação com dicionários, conjuntos e geradores

Enquanto listas e tuplas priorizam acesso por posição inteira e preservação de elementos duplicados, [[python-dicionarios-conjuntos]] usam tabelas de dispersão para oferecer busca por chave ou pertinência em tempo médio `O(1)`. Já em cenários com milhões de registros processados sequencialmente, construir uma lista completa na RAM desperdiça memória; nesses casos, [[python-geradores]] substituem a materialização antecipada pela produção de um item por vez sob demanda.
