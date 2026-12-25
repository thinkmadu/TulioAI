# Transações em bancos de dados

Uma transação é uma sequência de uma ou mais operações de leitura e escrita executadas como uma única unidade lógica de trabalho no banco de dados. Iniciada normalmente por `BEGIN` e encerrada por `COMMIT` (confirmação definitiva) ou `ROLLBACK` (desfazimento integral), a transação garante que falhas de hardware, erros de aplicação ou acessos simultâneos não deixem os dados em estado corrompido.

## Propriedades ACID

O exemplo clássico de transação é uma transferência bancária que debita 100 reais da conta A e credita 100 reais na conta B: nenhuma dessas duas etapas pode persistir isoladamente. Para assegurar esse comportamento, bancos relacionais adotam o conjunto de garantias ACID:

- Atomicidade: todas as instruções da transação são efetivadas juntas ou nenhuma delas produz efeito visível caso ocorra falha ou `ROLLBACK`.
- Consistência: toda transação válida leva o banco de um estado consistente para outro estado consistente, respeitando chaves, tipos, `CHECK` e invariantes definidos.
- Isolamento: execuções concorrentes de múltiplas transações não expõem estados intermediários inconsistentes umas às outras.
- Durabilidade: depois que o banco confirma `COMMIT`, as alterações sobrevivem a quedas de energia ou travamentos do servidor, normalmente gravando primeiro o registro das mudanças em um log sequencial em disco conhecido como Write-Ahead Logging (WAL).

## Fenômenos de concorrência

Quando várias transações operam ao mesmo tempo sobre as mesmas tabelas, relaxar o isolamento pode provocar três anomalias clássicas descritas no padrão SQL-92. A leitura suja (dirty read) acontece quando a transação T2 lê um valor alterado por T1 antes de T1 confirmar `COMMIT`, podendo usar um dado que será desfeito caso T1 execute `ROLLBACK`. A leitura não repetível (non-repeatable read) ocorre quando T1 lê uma linha duas vezes e obtém valores diferentes porque T2 modificou e confirmou aquela linha no intervalo. A leitura fantasma (phantom read) surge quando T1 repete uma consulta com filtro de intervalo e encontra novas linhas inseridas e confirmadas por T2 entre as duas leituras.

## Níveis de isolamento do padrão SQL

O padrão SQL-92 define quatro níveis de isolamento que equilibram rigor de consistência e desempenho concorrente.

| Nível de isolamento | Leitura suja | Leitura não repetível | Leitura fantasma |
| --- | --- | --- | --- |
| `READ UNCOMMITTED` | Possível | Possível | Possível |
| `READ COMMITTED` | Evitada | Possível | Possível |
| `REPEATABLE READ` | Evitada | Evitada | Possível no padrão |
| `SERIALIZABLE` | Evitada | Evitada | Evitada |

No PostgreSQL e no Oracle, o nível padrão é `READ COMMITTED`, enquanto no MySQL com motor InnoDB o padrão é `REPEATABLE READ`. O nível `SERIALIZABLE` garante resultado equivalente a alguma execução estritamente sequencial das transações, ao custo de maior chance de conflito e retentativa pela aplicação.

## Bloqueios, MVCC e deadlocks

Para implementar isolamento, os bancos combinam bloqueios (locks compartilhados para leitura e exclusivos para escrita) com Controle de Concorrência Multiversão (MVCC). No MVCC, usado amplamente pelo PostgreSQL e pelo InnoDB, atualizações mantêm versões anteriores das linhas para que consultas leiam um instantâneo consistente sem bloquear escritas e escritas não bloqueiem leituras. Quando duas transações adquirem bloqueios exclusivos em ordem inversa, T1 segurando o recurso X e esperando Y enquanto T2 segura Y e espera X, forma-se um deadlock. O gerenciador detecta o ciclo no grafo de espera e aborta automaticamente uma das transações com erro para liberar o restante do sistema.

## Diferença entre transações e operações de consulta

Transações delimitam fronteiras de atomicidade, concorrência e recuperação contra falhas, independentemente de as instruções internas serem simples atualizações ou consultas complexas com [[bd-juncoes]]. Da mesma maneira, embora [[bd-indices]] reduzam o tempo em que uma transação mantém bloqueios ao localizar linhas rapidamente, índices otimizam a velocidade de acesso e não substituem os mecanismos de isolamento nem o controle de `COMMIT` e `ROLLBACK`.
