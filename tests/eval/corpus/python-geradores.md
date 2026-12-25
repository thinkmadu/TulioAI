# Geradores em Python

Geradores são iteradores especializados que produzem valores sob demanda por meio de avaliação preguiçosa (lazy evaluation), em vez de calcular e armazenar toda a sequência antecipadamente na memória. Esse modelo permite percorrer arquivos gigantescos, fluxos contínuos de rede e sequências matematicamente infinitas com consumo constante de RAM.

## Avaliação preguiçosa e protocolo de iteradores

Todo gerador implementa automaticamente o protocolo de iteradores de Python, fornecendo os métodos especiais `__iter__()`, que retorna o próprio objeto, e `__next__()`, que avança a execução até devolver o próximo valor. Quando não existem mais elementos a produzir, o gerador levanta a exceção `StopIteration`, sinal padrão que encerra laços `for`. Um gerador mantém estado interno descartável: depois de esgotado, novas chamadas a `next()` continuam levantando `StopIteration`, sendo necessário instanciar um novo gerador caso se deseje percorrer a sequência outra vez.

## Funções geradoras com yield

Qualquer função Python cujo corpo contenha a palavra-chave `yield` torna-se uma função geradora. Chamá-la não executa imediatamente seu código; em vez disso, a chamada retorna um objeto gerador pausado antes da primeira instrução. A cada chamada a `next(g)`, a função executa até encontrar `yield valor`, entrega esse valor ao chamador e suspende o quadro de execução preservando todas as variáveis locais e a linha exata onde parou.

```python
def fibonacci(limite):
    a, b = 0, 1
    while a <= limite:
        yield a
        a, b = b, a + b
```

No exemplo acima, `fibonacci(1000)` calcula cada termo apenas quando o consumidor solicita o próximo número, mantendo na memória somente as duas variáveis inteiras `a` e `b`.

## Expressões geradoras e consumo de memória

Para transformações simples de uma linha, Python oferece expressões geradoras escritas entre parênteses, como `(linha.strip() for linha in arquivo if linha.strip())`. Enquanto uma compreensão equivalente entre colchetes alocaria uma lista com todos os itens de uma vez em espaço `O(n)`, a expressão geradora ocupa espaço constante `O(1)` independentemente de o arquivo conter cem linhas ou cinquenta milhões de linhas. Expressões geradoras encaixam-se diretamente em funções redutoras como `sum()`, `max()`, `any()` e `all()`, além de combinarem-se em cadeias de processamento com o módulo `itertools`, como `itertools.islice()` para extrair fatias sem materializar o fluxo inteiro.

## Delegação com yield from e controle do ciclo de vida

Introduzida no Python 3.3 pela PEP 380, a instrução `yield from subiteravel` delega diretamente a produção de elementos a outro iterável ou subgerador, substituindo laços manuais `for item in subiteravel: yield item` e encaminhando exceções e valores enviados de forma transparente. Além de apenas emitir dados, geradores suportam comunicação bidirecional por meio dos métodos `.send(valor)`, que injeta um valor no ponto do `yield` pausado, `.throw(excecao)`, que dispara uma exceção dentro do gerador, e `.close()`, que encerra o gerador levantando `GeneratorExit` para permitir a execução de blocos `finally`.

## Comparação entre geradores e listas

Diferentemente das sequências descritas em [[python-listas-tuplas]], um gerador não suporta indexação `g[0]`, fatiamento direto `g[1:5]` nem consulta de tamanho com `len(g)`, porque seus elementos ainda não existem todos simultaneamente na memória. A lista vence quando os dados cabem confortavelmente na RAM e precisam ser percorridos várias vezes ou acessados aleatoriamente; o gerador vence em pipelines sequenciais de alto volume. Embora tanto geradores quanto [[python-decoradores]] explorem o comportamento dinâmico de funções em Python, geradores alteram o fluxo interno de suspensão de uma função por meio de `yield`, ao passo que decoradores envolvem uma função externa sem modificar seu interior.
