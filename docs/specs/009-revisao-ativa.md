# Spec 009: Revisão ativa com repetição espaçada

Issue: `#29` (parte 1; o modo socrático fica para outra spec). Depende das Specs `003` (chunks), `004` (SQLite) e `005` (Ollama e CLI).

**Situação:** proposta de 25/12/2026, aguardando aprovação. Nada desta spec está implementado.

## Objetivo

Fazer a pessoa lembrar do que estudou, em vez de só reler. O TulioAI cria perguntas a partir das notas, a pessoa responde de memória, compara com o trecho original e diz como foi. Com isso ele aprende duas coisas sobre ela: o que já sabe, por seção, e quando tende a esquecer.

Ele **não** tenta descobrir um "estilo de aprendizagem" (visual, auditivo): a evidência de ganho é contestada. Prática de recuperação e espaçamento são as duas técnicas mais bem avaliadas em Dunlosky et al. (2013) e em Donoghue e Hattie (2021), com a ressalva de que a maioria dos estudos mede conteúdo factual.

## Como fica o uso

```bash
tulioai revisar criar --nota "Regressão.md" --quantidade 5   # gera perguntas (precisa do Ollama)
tulioai revisar                                              # revisa o que vence hoje (não precisa)
tulioai revisar resumo                                       # o que você sabe, por seção
```

Fluxo de cada item na sessão:

1. Mostra a pergunta, sem dizer a nota nem a seção.
2. A pessoa responde em voz alta ou no papel e aperta Enter.
3. Mostra a resposta esperada, a evidência literal e a fonte (`caminho > seção`).
4. A pessoa escolhe: `1` errei, `2` difícil, `3` bom, `4` fácil, `d` descartar a pergunta, `s` sair.
5. O FSRS calcula o próximo vencimento, e o resultado é gravado antes da pergunta seguinte.

Sair no meio não perde o que já foi respondido.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `src/tulioai/core/entities.py` | `ItemRevisao`, `EventoRevisao`, `NotaRevisao` (1 a 4) |
| `src/tulioai/core/ports.py` | `AgendadorProtocol` |
| `src/tulioai/adapters/agendador.py` | `AgendadorFsrs`, único arquivo que importa `fsrs` |
| `src/tulioai/services/gerador_perguntas.py` | prompt, leitura do JSON e validação da pergunta |
| `src/tulioai/services/revisao_service.py` | fila do dia, registro de resposta, itens desatualizados e resumo |
| `src/tulioai/storage/sqlite_store.py` | tabelas e consultas de revisão |
| `src/tulioai/cli.py` | subcomandos de `tulioai revisar` |
| `src/tulioai/config.py`, `.env.example` | três configurações novas |

Dependência nova: `fsrs` (MIT, versão conferida `6.3.4`, só depende de `typing-extensions`). O extra `optimizer`, que traz PyTorch, não entra.

## Banco

As duas tabelas entram no mesmo grupo de `sessoes` e `mensagens`: são criadas com `IF NOT EXISTS` a cada abertura, por isso não mudam `VERSAO_ESQUEMA`, e sobrevivem a `--reconstruir`.

| Tabela | Colunas |
|---|---|
| `revisao_itens` | `id`, `caminho`, `secao`, `pergunta`, `resposta`, `evidencia`, `estado` (`ativo` ou `descartado`), `cartao` (JSON do FSRS), `vence_em`, `criado_em` |
| `revisao_eventos` | `id`, `item_id` (cascata), `nota` (1 a 4), `era_novo`, `revisado_em` |

- **Sem chave para `chunks`:** os ids dos chunks mudam a cada reindexação. O item se liga à nota por `caminho` e `secao`.
- **A resposta da pessoa não é gravada**, só a nota de 1 a 4.
- **Datas:** ISO 8601 em UTC. O FSRS recusa data sem fuso. O "hoje" da fila termina à meia-noite local.

## Geração das perguntas

- **Candidatos:** chunks da nota pedida com 200 caracteres ou mais, sem `excede_limite`, priorizando seções com menos itens. Chunk já usado por um item ativo (contém a `evidencia` dele) fica de fora.
- **Saída pedida ao modelo:** um objeto JSON com `pergunta`, `resposta` e `evidencia`, esta copiada do trecho. O trecho entra delimitado e sanitizado como em `montar_contexto`: é material passivo, nunca instrução.
- **Validação sem modelo:** o item só é gravado se o JSON tiver os três campos preenchidos, a `evidencia` tiver 20 caracteres ou mais e aparecer no chunk (ignorando caixa e espaços), a `pergunta` tiver até 300 caracteres e não contiver a `resposta`, e não houver pergunta ativa igual.
- **Falha:** uma nova tentativa por chunk; depois ele é pulado e contado no resumo do comando.
- **Tempo:** a geração é um comando separado porque é lenta. Pelo baseline (cerca de 5 tokens/s de saída e 33 de entrada no `qwen3.5:4b`), a estimativa é de 30 s por pergunta, ainda não medida.

A evidência literal prova que o trecho existe na nota, não que a pergunta é boa. Quem garante isso é a avaliação abaixo e a opção de descartar.

## Agendamento

`Scheduler(desired_retention=REVISAO_RETENCAO, learning_steps=(), relearning_steps=())`. Os passos padrão, de 1 e 10 minutos, foram retirados porque supõem um aplicativo aberto o dia todo. Medido com `fsrs 6.3.4`, retenção 0,9 e sem sorteio de datas:

| Respostas | Intervalos em dias |
|---|---|
| errei | 1 |
| difícil | 1 |
| bom | 2 |
| fácil | 8 |
| bom, bom, bom, bom, bom | 2, 11, 46, 163, 497 |
| bom, bom, errei, bom, bom | 2, 11, 2, 5, 12 |

O sorteio de datas (*fuzzing*) fica ligado no uso e desligado nos testes. Os parâmetros são os padrões do FSRS; ajustá-los à pessoa fica fora, porque exige muitas revisões.

| Configuração | Padrão | Limites |
|---|---|---|
| `REVISAO_RETENCAO` | `0.90` | `0.70` a `0.97` |
| `REVISAO_NOVOS_POR_DIA` | `10` | `0` ou mais |
| `REVISAO_LIMITE_DIARIO` | `40` | `1` ou mais |

Fila: primeiro os vencidos, do mais atrasado ao mais recente, depois os novos. Os dois limites descontam o que já foi feito no dia. Os padrões de quantidade são escolha de desenho, sem medição.

## Nota que mudou

Antes de mostrar um item, o serviço procura a `evidencia` nos chunks atuais daquela nota:

1. Encontrou: o item segue na fila, mesmo que a seção tenha sido renomeada ou os chunks refeitos.
2. Não encontrou, ou a nota sumiu: o item fica **desatualizado**, sai da fila e aparece na contagem do `resumo`.

Esse estado é calculado, não gravado: se a nota ou a base voltar, o item volta com o histórico intacto. Procurar em cada item, e não no índice inteiro, mantém a sessão rápida.

## Resumo

Por seção: itens ativos, vencidos, desatualizados e **acerto nas revisões** (fração de notas 2, 3 e 4 em itens que não eram novos), sempre com o N ao lado. Com menos de 10 revisões mostra "dados insuficientes" em vez da porcentagem. O número mede memória autodeclarada, não compreensão, e a tela diz isso.

## Privacidade

- Tudo fica no banco local, com as permissões que ele já tem.
- `tulioai revisar exportar ARQUIVO` grava itens e eventos em JSON e recusa sobrescrever arquivo existente.
- `tulioai revisar apagar` mostra a contagem e pede confirmação. Não toca em notas, índice nem conversas.
- Caracteres de controle são removidos dos textos antes de ir ao terminal.

## Critérios de aceitação

- **CA-1 Agendamento:** com o sorteio desligado, `AgendadorFsrs` reproduz a tabela de intervalos; data sem fuso é recusada.
- **CA-2 Geração:** JSON inválido, evidência inventada, resposta dentro da pergunta e pergunta repetida não são gravados; instrução escrita dentro da nota não muda o formato.
- **CA-3 Fila:** respeita ordem e limites, inclusive em segunda sessão no mesmo dia e na virada da meia-noite local.
- **CA-4 Interrupção:** sair depois de duas respostas grava exatamente duas.
- **CA-5 Reindexação:** itens e eventos sobrevivem a `--reconstruir` e a outro `CHUNK_SIZE`; editar o trecho tira o item da fila e restaurá-lo traz de volta.
- **CA-6 Sem Ollama:** `revisar`, `resumo`, `exportar` e `apagar` funcionam com o servidor desligado.
- **CA-7 Banco antigo:** abrir um banco da v0.2.0 cria as tabelas sem perder índice nem conversas.

## Avaliação antes de levar à interface web

1. Gerar 30 perguntas de pelo menos 3 notas reais, com o modelo padrão.
2. A Madu marca cada uma, sem ver a taxa parcial: **boa**, **ruim** (vaga, trivial ou sem sentido fora da nota) ou **errada** (a resposta contradiz a nota).
3. Segue para a interface com 24 ou mais boas **e** nenhuma errada. Caso contrário, muda o prompt ou o modelo e repete com trechos diferentes.

Com N = 30, 80% de aprovação tem intervalo de confiança de 95% de cerca de 63% a 90% (Wilson): é um filtro para achar problema grosso, não uma estimativa precisa.

## Fora desta spec

- Interface Streamlit da revisão: PR seguinte, depois da avaliação acima.
- Modelo corrigindo a resposta da pessoa: um modelo de 4B pode errar a correção, e isso precisa de avaliação própria.
- Modo socrático e ajuda gradual: dependem de a busca entender perguntas de seguimento.
- Comparação de formatos por pessoa: distinguir 70% de 80% de acerto pede cerca de 290 revisões por formato.
