# Média, mediana e moda

Média, mediana e moda resumem um conjunto de dados numéricos ou categóricos em um único valor representativo chamado medida de tendência central. Cada uma responde a uma pergunta diferente sobre onde os dados se concentram; a escolha adequada depende da escala da variável e da presença de valores extremos.

## Definição e cálculo da média aritmética

A média aritmética é a soma de todas as observações dividida pela quantidade total de elementos, expressa por `x̄ = (1 / n) * soma(x_i)` para uma amostra de tamanho `n`. Uma propriedade matemática fundamental da média é que a soma dos desvios de cada observação em relação a ela é sempre igual a zero, ou seja, `soma(x_i - x̄) = 0`. Por utilizar todos os valores numéricos do conjunto, a média funciona como o centro de massa da distribuição e serve de base para a maior parte da inferência estatística clássica. Em contrapartida, um único valor muito distante dos demais desloca o resultado de maneira intensa. No conjunto `[10, 12, 14, 15, 99]`, a soma vale 150 e a média resulta em 30, número maior do que quatro dos cinco elementos observados.

## Mediana e resistência a valores extremos

A mediana é o valor central que divide um conjunto ordenado em duas metades com igual quantidade de observações, deixando 50% dos dados em valores menores ou iguais a ela. Quando o total de elementos `n` é ímpar, a mediana ocupa a posição `(n + 1) / 2` da lista ordenada; quando `n` é par, ela corresponde à média aritmética dos elementos nas posições `n / 2` e `(n / 2) + 1`. No mesmo exemplo ordenado `[10, 12, 14, 15, 99]`, com `n = 5`, a terceira posição fornece a mediana 14, que permanece inalterada mesmo se o último valor subir de 99 para 990. Essa robustez é formalizada pelo ponto de ruptura de 50%, o máximo possível para um estimador de posição, pois quase metade dos dados precisaria ser corrompida para levar a mediana ao infinito.

## Moda e tipos de distribuição

A moda corresponde ao valor que ocorre com maior frequência em um conjunto de observações. Diferentemente da média e da mediana, a moda pode ser calculada em variáveis nominais, como cor preferida ou curso universitário, nas quais não existe ordenação nem operação de soma. Um conjunto de dados pode ser amodal, quando todos os valores apresentam a mesma frequência, unimodal, quando há apenas um pico dominante, bimodal, com dois picos, ou multimodal, com três ou mais picos. Em variáveis contínuas agrupadas em intervalos de classe, costuma-se identificar a classe modal em vez de um valor pontual isolado.

## Relação com a assimetria da distribuição

A posição relativa entre média, mediana e moda costuma indicar se uma distribuição unimodal é simétrica ou assimétrica, embora existam exceções.

| Forma da distribuição | Ordem típica das medidas | Exemplo clássico |
| --- | --- | --- |
| Simétrica unimodal | Média igual à mediana e à moda | Altura de adultos de um mesmo sexo |
| Assimétrica à direita (positiva) | Moda menor que mediana, menor que média | Renda domiciliar mensal |
| Assimétrica à esquerda (negativa) | Média menor que mediana, menor que moda | Notas em prova muito fácil com teto em 10 |

Na assimetria positiva, uma cauda longa de valores altos puxa a média para cima enquanto a mediana permanece próxima do miolo dos dados. Por esse motivo, institutos de pesquisa costumam relatar a renda mediana junto com a renda média para evitar uma leitura distorcida do padrão de vida típico.

## Diferença em relação às medidas de dispersão

As medidas de tendência central localizam o centro dos dados, mas não informam o quanto as observações se afastam desse centro, tarefa que pertence a [[variancia-desvio-padrao]]. Dois conjuntos distintos, `[4, 5, 6]` e `[0, 5, 10]`, possuem exatamente a mesma média 5 e a mesma mediana 5, embora o segundo apresente espalhamento muito maior. Além disso, quando o objetivo é estimar a média de uma população inteira a partir de uma amostra limitada, um único número pontual não expressa a margem de incerteza da estimativa, exigindo o uso de [[intervalo-de-confianca]].
