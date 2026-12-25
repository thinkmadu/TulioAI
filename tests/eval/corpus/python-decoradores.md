# Decoradores em Python

Decoradores são funções ou objetos chamáveis que recebem uma função ou classe como argumento e devolvem uma versão modificada ou envolvida desse objeto, permitindo adicionar comportamento transversal sem alterar o código interno do alvo. Registro de logs, validação de permissões, medição de tempo e cache de resultados são usos recorrentes desse padrão.

## Funções de primeira classe e closures

O funcionamento dos decoradores apoia-se em duas propriedades centrais de Python: funções são objetos de primeira classe e a linguagem suporta closures. Ser objeto de primeira classe significa que uma função pode ser atribuída a uma variável, passada como argumento para outra função e devolvida como retorno. Uma closure ocorre quando uma função definida dentro de outra retém acesso às variáveis do escopo envolvente mesmo depois que a função externa já terminou de executar. No caso de um decorador, a função interna `wrapper` guarda em sua closure a referência para a função original recebida pelo decorador.

## Sintaxe com arroba e tempo de execução

Introduzida no Python 2.4 pela PEP 318, a notação `@decorador` posicionada acima de `def alvo():` equivale exatamente a executar `alvo = decorador(alvo)` logo após a definição da função. Um detalhe essencial para depuração é separar dois momentos distintos: o corpo do decorador executa no tempo de definição (geralmente quando o módulo é importado), enquanto o corpo da função `wrapper` executa a cada chamada real de `alvo()`. Para aceitar qualquer assinatura de entrada, o envoltório usa `*args` e `**kwargs`:

```python
import functools
import time


def cronometrar(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        inicio = time.perf_counter()
        resultado = func(*args, **kwargs)
        duracao = time.perf_counter() - inicio
        print(f"{func.__name__}: {duracao:.4f}s")
        return resultado

    return wrapper
```

## Preservação de metadados com functools.wraps

Quando um decorador substitui a função original por `wrapper` sem cuidados adicionais, metadados importantes como `func.__name__`, `func.__doc__`, anotações de tipo e a assinatura inspecionada por `inspect.signature()` passam a refletir os dados genéricos de `wrapper`. Aplicar `@functools.wraps(func)` sobre `wrapper` copia esses atributos da função original e define o atributo `__wrapped__`, preservando ferramentas de documentação, rastreamentos de erro, testes unitários e introspecção de bibliotecas.

## Decoradores parametrizados, empilhamento e exemplos nativos

Quando um decorador precisa receber argumentos próprios, como `@repetir(3)`, constrói-se uma fábrica em três níveis: a função externa recebe o parâmetro `3` e devolve o decorador propriamente dito, que por sua vez recebe `func` e devolve `wrapper`. Ao empilhar vários decoradores sobre a mesma função, a aplicação ocorre de baixo para cima: escrever `@dec_a` acima de `@dec_b` sobre `def f()` equivale a `f = dec_a(dec_b(f))`. A biblioteca padrão e o núcleo da linguagem fornecem decoradores amplamente usados, incluindo `@property`, `@classmethod`, `@staticmethod`, `@functools.lru_cache` e `@dataclasses.dataclass`. Classes que implementam o método `__call__` também podem atuar como decoradores mantendo estado em atributos de instância.

## Diferença entre decoradores e geradores

Embora decoradores e [[python-geradores]] modifiquem a maneira como funções se comportam em Python, eles resolvem problemas ortogonais. Um gerador altera o ciclo de execução interno de uma função pausando e retomando seu estado com `yield`, ao passo que um decorador intercepta a entrada e a saída de chamadas ao redor da função original sem interferir na lógica interna dela. Em decoradores de memoização como `@functools.lru_cache`, os argumentos das chamadas anteriores são armazenados como chaves em estruturas baseadas em hash semelhantes às descritas em [[python-dicionarios-conjuntos]], exigindo por isso que os argumentos sejam hasháveis.
