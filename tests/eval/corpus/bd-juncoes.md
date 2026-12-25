# Junções (JOIN) em SQL

Uma junção (`JOIN`) é a operação da linguagem SQL que combina linhas de duas ou mais tabelas em um único conjunto de resultados a partir de uma condição lógica de correspondência. Na prática cotidiana, a condição liga uma chave estrangeira (`FOREIGN KEY`) de uma tabela à chave primária (`PRIMARY KEY`) de outra, reconstruindo informações distribuídas em entidades separadas.

## INNER JOIN e junções externas

Os quatro tipos principais de junção condicional diferem quanto ao tratamento das linhas que não encontram par na outra tabela.

| Tipo de junção | Linhas mantidas no resultado | Comportamento sem correspondência |
| --- | --- | --- |
| `INNER JOIN` | Apenas pares que satisfazem a condição `ON` | Descarta linhas sem par de ambos os lados |
| `LEFT OUTER JOIN` | Todas da tabela esquerda e pares da direita | Preenche colunas da direita com `NULL` |
| `RIGHT OUTER JOIN` | Todas da tabela direita e pares da esquerda | Preenche colunas da esquerda com `NULL` |
| `FULL OUTER JOIN` | Todas de ambas as tabelas | Preenche o lado ausente com `NULL` |

A palavra `OUTER` é opcional na maioria dos dialetos SQL. Um erro muito comum ao usar `LEFT JOIN` consiste em filtrar uma coluna da tabela direita dentro da cláusula `WHERE` em vez de colocá-la na cláusula `ON`:

```sql
SELECT c.nome, p.id_pedido
FROM clientes c
LEFT JOIN pedidos p
  ON p.id_cliente = c.id AND p.status = 'pago';
```

Se a condição `p.status = 'pago'` estivesse em `WHERE`, todas as linhas de clientes sem pedidos (nas quais `p.status` é `NULL`) seriam eliminadas, transformando silenciosamente o `LEFT JOIN` em um `INNER JOIN`.

## CROSS JOIN e SELF JOIN

O `CROSS JOIN` executa o produto cartesiano puro entre duas tabelas, dispensando cláusula `ON`. Se a tabela A possui `m` linhas e a tabela B possui `n` linhas, o resultado contém exatamente `m * n` linhas, sendo útil para gerar grades combinatórias como todos os dias do mês cruzados com todos os produtos, mas perigoso por acidente em tabelas grandes. Já o `SELF JOIN` não é uma palavra-chave separada, mas a técnica de unir uma tabela consigo mesma usando apelidos distintos. Essa técnica modela hierarquias autorreferenciadas, como uma tabela `funcionarios` em que cada linha guarda `id_gerente` apontando para o `id` de outro registro da própria tabela.

## Algoritmos físicos de execução de junções

Escrever `INNER JOIN` em SQL declara o resultado desejado, cabendo ao otimizador de consultas escolher o algoritmo físico mais barato para executá-lo. O Nested Loop Join percorre cada linha da tabela externa buscando correspondências na tabela interna, funcionando muito bem quando a entrada externa é pequena e a coluna de junção interna está indexada. O Hash Join constrói em memória uma tabela de dispersão com a relação menor e sonda a relação maior, executando junções de igualdade em tempo médio `O(m + n)` sem exigir índices prévios. O Merge Join exige ambas as entradas ordenadas pela chave de junção e percorre as duas sequencialmente em uma única passagem linear, sendo vantajoso quando os dados já chegam ordenados por um índice B-Tree.

## Relação com normalização, índices e transações

As junções existem em bancos relacionais justamente como contrapartida da [[bd-normalizacao]]: decompor tabelas elimina redundância no armazenamento e delega ao `JOIN` a tarefa de recompor visões integradas durante as consultas. Para que essas recomposições permaneçam rápidas conforme as tabelas crescem, o uso adequado de [[bd-indices]] sobre chaves estrangeiras evita varreduras repetidas. Diferentemente de [[bd-transacoes]], que controlam atomicidade e isolamento entre múltiplos comandos concorrentes, uma junção atua apenas na álgebra relacional interna de uma instrução SQL.
