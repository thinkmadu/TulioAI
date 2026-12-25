# Validação cruzada

A validação cruzada é uma técnica de reamostragem usada para estimar o desempenho de generalização de um modelo preditivo quando os dados disponíveis são limitados. Em vez de depender de uma única partição entre treino e validação, o método treina e avalia o modelo repetidamente em subconjuntos distintos da mesma base.

## Limites de uma divisão simples entre treino e teste

Separar o conjunto de dados uma única vez, como na proporção clássica de 80% para treino e 20% para teste, torna a estimativa de erro sensível ao acaso do sorteio, especialmente quando a amostra tem poucas centenas de exemplos. Uma partição favorável pode inflar artificialmente o desempenho medido, enquanto uma partição azarada pode subestimar um bom modelo. Além disso, ajustar repetidamente hiperparâmetros olhando para o mesmo conjunto de teste contamina a avaliação final e produz um otimismo irrealista. Manter um conjunto de teste separado e aplicar validação cruzada sobre o restante dos dados reduz a variância da estimativa de desempenho durante a seleção de modelos.

## Funcionamento do k-fold passo a passo

Na validação cruzada k-fold, o conjunto de dados de treino é dividido em `k` partições disjuntas de tamanho aproximadamente igual, sendo `k = 5` e `k = 10` as escolhas mais comuns na literatura. O procedimento executa `k` rodadas independentes: em cada rodada, o modelo é treinado com `k - 1` partições e avaliado na partição restante. Ao final das `k` iterações, cada observação foi usada exatamente uma vez para validação e `k - 1` vezes para treinamento; o desempenho estimado corresponde à média das `k` pontuações acompanhada de seu desvio padrão. Um caso limite é o Leave-One-Out Cross-Validation (LOOCV), no qual `k = n` e apenas uma observação fica de fora por rodada; embora tenha viés muito baixo para o erro de generalização, o LOOCV exige treinar o modelo `n` vezes e, segundo parte da literatura, pode apresentar maior variância.

## Variantes para classes desbalanceadas, grupos e séries temporais

O particionamento puramente aleatório do k-fold padrão falha quando a estrutura dos dados viola a hipótese de observações independentes e identicamente distribuídas. Três variantes cobrem os cenários mais frequentes:

- Stratified k-fold: preserva a proporção original de cada classe dentro de todas as `k` partições, evitando folds sem exemplos da classe minoritária em classificação desbalanceada.
- Group k-fold: garante que todas as observações ligadas à mesma entidade, como vários exames de um mesmo paciente, permaneçam juntas no mesmo fold, impedindo que o modelo memorize características do indivíduo.
- Validação em janela temporal (TimeSeriesSplit): respeita a ordem cronológica, treinando apenas com registros anteriores ao instante `t` para prever registros posteriores, pois misturar datas permitiria usar informação do futuro.

## Vazamento de dados e validação aninhada

O vazamento de dados (data leakage) ocorre quando informações da partição de validação entram indevidamente no treinamento, invalidando a estimativa de generalização. Um erro clássico é calcular média e desvio padrão de padronização, imputar valores ausentes ou selecionar atributos sobre a base inteira antes de dividir os folds; toda transformação supervisionada ou dependente da distribuição dos dados precisa ser ajustada exclusivamente no conjunto de treino de cada rodada, preferencialmente dentro de um pipeline. Quando o mesmo k-fold escolhe hiperparâmetros e reporta o erro final, a pontuação obtida sofre leve viés otimista. A validação cruzada aninhada resolve essa questão usando um laço interno para otimizar hiperparâmetros e um laço externo independente para estimar o desempenho real.

## Relação com overfitting e métricas de avaliação

A validação cruzada não é uma métrica nem uma penalidade de otimização, mas o protocolo de particionamento que sustenta tanto o diagnóstico de [[overfitting]] quanto a comparação justa entre modelos. Enquanto [[metricas-de-classificacao]] definem a fórmula de erro ou acerto aplicada às previsões de cada fold, a validação cruzada define quais exemplos entram no treino e quais ficam reservados para a avaliação. Por sua vez, quando a busca de hiperparâmetros testa vários valores de penalidade em [[regularizacao]], é a pontuação média nos folds de validação que orienta a seleção sem comprometer o conjunto de teste final.
