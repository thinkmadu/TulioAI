# Correlação estatística

A correlação mede a direção e a intensidade da associação entre duas variáveis quantitativas ou ordinais. Seu cálculo produz um índice adimensional que varia de -1 a +1, facilitando comparações entre pares de variáveis medidos em escalas completamente diferentes.

## Coeficiente de correlação de Pearson

O coeficiente de correlação linear de Pearson, denotado por `r` na amostra, quantifica o grau de alinhamento de duas variáveis `X` e `Y` em torno de uma reta. Sua fórmula divide a covariância amostral pelo produto dos desvios padrão individuais: `r = cov(X, Y) / (s_X * s_Y)`, ou equivalentemente `soma((x_i - x̄)(y_i - ȳ)) / sqrt(soma((x_i - x̄)^2) * soma((y_i - ȳ)^2))`. Valores próximos de +1 indicam forte associação linear crescente, valores próximos de -1 indicam forte associação linear decrescente e `r = 0` indica ausência de associação linear. O coeficiente de Pearson permanece inalterado sob transformações lineares positivas, como converter temperaturas de graus Celsius para Fahrenheit. Um erro frequente é assumir que `r = 0` implica independência entre as variáveis: na relação determinística `y = x^2` avaliada em valores de `x` simétricos em torno de zero, a associação curva é perfeita e ainda assim `r` resulta em zero.

## Correlação de postos de Spearman

O coeficiente de Spearman, simbolizado por `rho` ou `r_s`, avalia qualquer relação monotônica entre duas variáveis, seja ela linear ou curva. Para obtê-lo, substituem-se os valores originais de `X` e `Y` por seus postos ordenados de `1` a `n` e aplica-se a fórmula de Pearson sobre esses postos. Quando não há empates nos dados, o cálculo simplifica para `r_s = 1 - (6 * soma(d_i^2)) / (n * (n^2 - 1))`, em que `d_i` é a diferença entre os postos do par `i`. Por depender apenas da ordem relativa das observações, o coeficiente de Spearman tolera variáveis em escala ordinal e resiste muito melhor a valores extremos do que o coeficiente de Pearson.

## Interpretação da magnitude e do quarteto de Anscombe

O quadrado do coeficiente de Pearson, `r^2`, corresponde na regressão linear simples à fração da variância total de `Y` explicada linearmente por `X`. Por exemplo, um valor `r = 0,80` significa que `r^2 = 0,64`, ou seja, 64% da variação de `Y` acompanha a reta ajustada sobre `X`. No entanto, resumir uma relação bivariada apenas pelo coeficiente numérico pode ocultar padrões críticos nos dados. Em 1973, o estatístico Francis Anscombe publicou o quarteto de Anscombe: quatro conjuntos distintos de `n = 11` pares `(x, y)` que compartilham praticamente a mesma média, a mesma variância e o mesmo coeficiente de Pearson `r` próximo de 0,816, apesar de um deles ser linear, outro ser uma parábola exata e dois serem distorcidos por um único ponto extremo. Inspecionar o diagrama de dispersão antes de interpretar `r` evita conclusões enganosas.

## Correlação não implica causalidade

Uma correlação elevada entre `X` e `Y` não demonstra que `X` causa `Y`, pois três mecanismos alternativos podem gerar o mesmo padrão estatístico. O primeiro é a presença de uma variável de confusão que influencia ambas ao mesmo tempo: vendas de sorvete e registros de afogamento sobem juntos no verão porque a temperatura elevada estimula tanto o consumo de sorvete quanto o banho em praias e piscinas. O segundo mecanismo é a causalidade reversa, quando `Y` provoca `X` em vez do contrário. O terceiro é a correlação espúria produzida por coincidência ou por tendências temporais compartilhadas em séries que crescem ao longo dos anos.

## Diferença entre covariância, variância e correlação

Enquanto [[variancia-desvio-padrao]] descrevem a dispersão de uma única variável isolada, a covariância e a correlação analisam como duas variáveis variam em conjunto. A covariância `cov(X, Y)` carrega o produto das unidades de `X` e `Y`, o que torna impossível julgar a força da relação apenas pelo seu valor numérico bruto; a correlação de Pearson resolve esse limite ao padronizar a covariância pelo produto `s_X * s_Y`. Quando a correlação é estimada em uma amostra pequena, costuma-se reportar também um [[intervalo-de-confianca]] para expressar a faixa plausível do coeficiente populacional.
