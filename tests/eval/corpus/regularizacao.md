# Regularização de modelos

A regularização é um conjunto de técnicas que restringem a complexidade efetiva de um modelo durante o treinamento para melhorar sua capacidade de generalização em dados novos. Na formulação mais clássica, adiciona-se um termo de penalidade à função de custo original, trocando um pequeno aumento no viés por uma redução relevante na variância das estimativas.

## Objetivo e modificação da função de custo

Em um problema supervisionado padrão, o treinamento busca os parâmetros `w` que minimizam a perda empírica `L(y, y_hat)` nos dados de treino. A regularização altera esse objetivo para `J(w) = L(y, y_hat) + lambda * Omega(w)`, em que `Omega(w)` mede o tamanho dos pesos e o hiperparâmetro `lambda >= 0` controla a intensidade da penalidade. Quando `lambda = 0`, a função volta ao ajuste sem restrição; quando `lambda` assume valores muito elevados, os pesos são empurrados fortemente na direção de zero, simplificando demais o modelo e podendo provocar subajuste. A regularização limita o espaço efetivo de hipóteses sem exigir necessariamente a remoção manual prévia de variáveis.

## Regularização L2 e encolhimento proporcional

A regularização L2 penaliza a soma dos quadrados dos pesos, utilizando `Omega(w) = soma(w_j^2)`. Em regressão linear, essa formulação recebe o nome de regressão Ridge, proposta por Arthur Hoerl e Robert Kennard em 1970, enquanto em redes neurais costuma ser chamada de weight decay. A penalidade quadrática reduz todos os coeficientes de forma suave e proporcional, encolhendo pesos de atributos correlacionados de maneira estável sem zerá-los exatamente. Além de ser diferenciável em todos os pontos, a regressão Ridge possui solução analítica fechada dada por `w = (X^T X + lambda * I)^(-1) X^T y`, na qual somar `lambda * I` garante que a matriz seja invertível mesmo quando há colinearidade perfeita ou mais atributos do que observações.

## Regularização L1 e seleção de atributos

A regularização L1 penaliza a soma dos módulos dos pesos, com `Omega(w) = soma(|w_j|)`. Na regressão linear, esse método ficou conhecido como Lasso (Least Absolute Shrinkage and Selection Operator), introduzido por Robert Tibshirani em 1996. Do ponto de vista geométrico, a restrição `soma(|w_j|) <= t` forma um losango em duas dimensões com vértices sobre os eixos coordenados, o que faz as curvas de nível da função de custo tocarem frequentemente esses vértices e zerarem coeficientes exatos. Por gerar modelos esparsos, a regularização L1 realiza seleção automática de atributos, descartando variáveis pouco informativas. Quando existem grupos de variáveis altamente correlacionadas, a combinação Elastic Net aplica ambas as penalidades juntas, `lambda_1 * soma(|w_j|) + lambda_2 * soma(w_j^2)`, equilibrando esparsidade e estabilidade.

## Escalonamento de dados e regularização em redes neurais

Antes de aplicar L1 ou L2, é indispensável padronizar ou escalar os atributos numéricos para a mesma ordem de grandeza, como média 0 e desvio padrão 1. Sem esse cuidado, uma variável medida em milímetros teria coeficientes naturalmente menores que outra medida em quilômetros e sofreria penalização desigual apenas pela escolha da unidade. O termo de intercepto ou viés `w_0` normalmente fica fora da penalidade para não enviesar o nível médio das previsões. Em redes neurais profundas, além de L2, utilizam-se técnicas estruturais como o dropout, proposto por Nitish Srivastava e colaboradores em 2014, que desativa aleatoriamente neurônios com probabilidade `p` a cada passo de treino, impedindo coadaptação excessiva entre unidades.

## Diferença entre regularização e validação cruzada

Regularização e [[validacao-cruzada]] cumprem papéis complementares no combate ao [[overfitting]], mas operam em etapas distintas do fluxo de modelagem. A regularização altera diretamente o critério de otimização ou o comportamento da arquitetura durante o ajuste dos pesos para conter a variância do modelo. Já a validação cruzada não restringe os pesos nem muda a função de custo: ela avalia o desempenho fora da amostra para diferentes candidatos de `lambda`, permitindo escolher o grau de penalização que produz o menor erro de generalização.
