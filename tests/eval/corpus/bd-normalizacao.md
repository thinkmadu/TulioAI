# Normalização em bancos de dados relacionais

A normalização é o processo sistemático de decompor tabelas de um banco de dados relacional para reduzir a redundância de dados e eliminar anomalias de manipulação. Formulada originalmente por Edgar F. Codd a partir de 1970, a teoria organiza esquemas em níveis progressivos chamados formas normais.

## Anomalias de atualização e dependências funcionais

Armazenar atributos de entidades diferentes em uma única tabela plana provoca três problemas estruturais conhecidos como anomalias:

- Anomalia de inserção: impede cadastrar uma entidade independente sem dados de outra, como não conseguir registrar um novo departamento enquanto ele ainda não tiver funcionários.
- Anomalia de atualização: obriga a alterar o mesmo dado repetido em centenas de linhas, gerando inconsistência se apenas parte delas for modificada.
- Anomalia de exclusão: apagar o último registro vinculado a uma entidade elimina acidentalmente informações que deveriam permanecer salvas.

A base formal da normalização é a dependência funcional, denotada por `A -> B`, que afirma que cada valor do atributo ou conjunto `A` (determinante) identifica de modo único um único valor de `B`. Por exemplo, em uma tabela de pessoas, `cpf -> nome` indica que um mesmo CPF corresponde sempre ao mesmo nome.

## Primeira, segunda e terceira formas normais

As três primeiras formas normais resolvem a grande maioria dos defeitos encontrados em sistemas transacionais. Uma tabela está na Primeira Forma Normal (1FN) quando todos os seus atributos armazenam valores atômicos e indivisíveis, sem listas multivaloradas ou grupos repetidos em uma única célula e com cada linha identificável por uma chave primária. A Segunda Forma Normal (2FN) exige que a tabela já cumpra a 1FN e não possua dependências parciais: todo atributo não chave deve depender de cada chave candidata inteira (não apenas de parte dela), condição relevante apenas quando existe chave composta por duas ou mais colunas. A Terceira Forma Normal (3FN) exige a 2FN e elimina dependências transitivas entre atributos não chave: nenhum atributo não chave pode depender funcionalmente de outro atributo não chave. Se uma tabela de pedidos contém `(id_pedido, cep_entrega, cidade_entrega)`, há dependência transitiva `id_pedido -> cep_entrega -> cidade_entrega`, corrigida movendo `cep` e `cidade` para uma tabela própria de endereços ou CEPs.

## Forma normal de Boyce-Codd (BCNF)

Proposta por Raymond Boyce e Edgar Codd em 1974, a Forma Normal de Boyce-Codd (BCNF) reforça a 3FN para cobrir situações com múltiplas chaves candidatas sobrepostas. Uma relação encontra-se em BCNF quando, para toda dependência funcional não trivial `X -> Y`, o determinante `X` é obrigatoriamente uma superchave da tabela. Embora toda relação em BCNF esteja automaticamente em 3FN, a recíproca nem sempre vale; além disso, certas decomposições para BCNF podem sacrificar a preservação direta de uma dependência funcional entre tabelas separadas.

## Quando desnormalizar de forma controlada

Normalizar até 3FN ou BCNF favorece integridade e escritas simples, mas distribui atributos relacionados por várias tabelas, elevando o custo de leitura em consultas analíticas pesadas. Em sistemas de apoio à decisão, data warehouses (como esquemas estrela) ou relatórios de altíssimo volume de leitura, adota-se desnormalização controlada: duplica-se seletivamente uma coluna calculada ou tabela resumida para reduzir leituras em disco, assumindo a obrigação de manter as cópias sincronizadas via triggers, visões materializadas ou código da aplicação.

## Diferença entre normalização, junções e índices

Enquanto a normalização define o desenho lógico das tabelas para garantir integridade semântica, [[bd-juncoes]] representam a operação em tempo de consulta necessária para recombinar os dados que a normalização separou. Por sua vez, [[bd-indices]] atuam na camada física de acesso para acelerar essas buscas e junções sem alterar o grau de normalização do esquema.
