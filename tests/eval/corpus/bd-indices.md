# Índices em bancos de dados relacionais

Um índice de banco de dados é uma estrutura auxiliar, em geral armazenada separadamente da tabela principal, que mapeia valores de uma ou mais colunas para a localização física das linhas correspondentes. Seu papel é acelerar consultas de leitura evitando a varredura sequencial completa da tabela (Sequential Scan) em bases com milhares ou milhões de registros.

## Estrutura B-Tree e padrões de busca suportados

A estrutura padrão de índices na maioria dos sistemas gerenciadores relacionais, incluindo PostgreSQL, MySQL (motor InnoDB) e SQLite, é a B-Tree ou sua variante B+Tree. Trata-se de uma árvore balanceada de alto fator de ramificação otimizada para páginas de disco, na qual todas as folhas permanecem na mesma profundidade e frequentemente ficam encadeadas entre si. Essa organização permite localizar, inserir e remover chaves em `O(log n)` acessos a páginas: em uma tabela com 10 milhões de linhas, uma B-Tree típica exige apenas cerca de 3 a 4 leituras de página para chegar à entrada desejada. Por manter as chaves ordenadas, o índice B-Tree atende buscas por igualdade (`=`), comparações de intervalo (`<`, `<=`, `>`, `>=`, `BETWEEN`), ordenação (`ORDER BY`) e buscas de prefixo como `LIKE 'ana%'`, mas não acelera padrões com curinga inicial como `LIKE '%ana'`.

## Tipos alternativos e índices compostos

Além da B-Tree, bancos modernos disponibilizam estruturas especializadas. Índices Hash oferecem buscas por igualdade `=` em tempo médio `O(1)`, porém não suportam intervalos nem ordenação. Índices invertidos como o GIN (Generalized Inverted Index) no PostgreSQL indexam componentes internos de valores compostos, atendendo arrays, documentos JSONB e busca textual. Em índices compostos criados sobre múltiplas colunas, como `(estado, cidade, bairro)`, aplica-se a regra do prefixo mais à esquerda: o índice acelera filtros em `estado`, em `(estado, cidade)` ou nas três colunas juntas, mas geralmente não resolve de maneira eficiente uma consulta que filtre apenas `bairro`. Quando um índice contém todas as colunas exigidas pela consulta, o banco pode executar um Index-Only Scan sem visitar a tabela principal.

## Custo de escrita, seletividade e armadilhas de uso

Índices aceleram leituras ao preço de penalizar escritas e ocupar espaço adicional em disco e memória cache. Cada instrução `INSERT`, `DELETE` ou `UPDATE` em coluna indexada precisa atualizar a tabela e também manter consistentes todos os índices afetados. A utilidade de um índice depende fortemente da seletividade da coluna, isto é, da proporção de valores distintos em relação ao total de linhas: indexar uma coluna booleana com distribuição 50% verdadeiro e 50% falso raramente supera uma varredura sequencial. Outra armadilha frequente ocorre ao aplicar funções diretamente sobre a coluna indexada no filtro, como `WHERE LOWER(email) = 'ana@exemplo.com'`, o que impede o uso de um índice comum em `email` e exige um índice funcional sobre `LOWER(email)`.

## Diagnóstico de planos com EXPLAIN

Restrições `PRIMARY KEY` e `UNIQUE` criam automaticamente índices únicos para garantir integridade sem varrer a tabela a cada inserção. Contudo, a presença de um índice não obriga o otimizador de consultas a escolhê-lo: o planejador consulta estatísticas mantidas por comandos como `ANALYZE` e estima o custo de leitura de páginas antes de decidir. O comando `EXPLAIN` (ou `EXPLAIN ANALYZE`, que executa a consulta de fato e mede tempos reais) mostra se o banco escolheu `Index Scan`, `Bitmap Index Scan` ou `Seq Scan`.

## Relação entre índices, normalização e junções

Índices pertencem ao projeto físico de desempenho e não alteram o modelo lógico nem eliminam redundâncias como faz [[bd-normalizacao]]. Por outro lado, índices atuam em parceria direta com [[bd-juncoes]], pois indexar colunas de chave estrangeira frequentemente reduz junções dispendiosas de varreduras quadráticas para buscas logarítmicas por chave correspondente.
