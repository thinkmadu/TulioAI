# Intervalo de confiança

Um intervalo de confiança é uma faixa de valores calculada a partir de uma amostra aleatória para estimar um parâmetro desconhecido da população, como a média `mu` ou uma proporção `p`. Em vez de fornecer apenas uma estimativa pontual, o intervalo quantifica a precisão da estimação associada a um nível de confiança previamente escolhido.

## Definição frequentista e interpretação correta

Na abordagem frequentista, o parâmetro populacional `mu` é uma constante fixa e desconhecida, enquanto os limites inferior `L` e superior `U` do intervalo são variáveis aleatórias que mudam de amostra para amostra. Um intervalo de confiança de 95% significa que, se o mesmo procedimento de amostragem e cálculo fosse repetido muitas vezes de forma independente, cerca de 95% dos intervalos construídos conteriam o verdadeiro valor de `mu`. Depois que uma amostra específica foi coletada e produziu, por exemplo, o intervalo `[48,2; 51,8]`, esse intervalo fixo contém `mu` ou não contém `mu`; é tecnicamente incorreto afirmar que existe 95% de probabilidade de `mu` estar dentro daquele intervalo específico, pois o nível de confiança qualifica o método de construção, não um parâmetro que já é fixo.

## Fórmula para a média com normal e t de Student

A construção do intervalo de confiança para a média populacional segue a forma geral `x̄ +/- valor_critico * erro_padrao`. Quando o desvio padrão populacional `sigma` é conhecido e a distribuição da média amostral é normal, utiliza-se o quantil `z` da distribuição normal padrão: `x̄ +/- z_(alfa/2) * (sigma / sqrt(n))`. Para 95% de confiança (`alfa = 0,05`), o valor crítico é `z = 1,96`; para 99% de confiança (`alfa = 0,01`), o valor crítico é `z = 2,576`. Na prática, `sigma` raramente é conhecido e precisa ser estimado pelo desvio padrão amostral `s`, o que introduz incerteza adicional e exige a distribuição t de Student, apresentada por William Sealy Gosset em 1908. A fórmula passa a ser `x̄ +/- t_(alfa/2, n - 1) * (s / sqrt(n))`, com `n - 1` graus de liberdade. Pelo Teorema Central do Limite, mesmo quando a população original não é normal, a distribuição de `x̄` aproxima-se da normal à medida que `n` cresce, tornando a aproximação confiável em amostras moderadas sem assimetria extrema.

## Fatores que controlam a margem de erro

A margem de erro `E` corresponde à metade da largura total do intervalo e depende diretamente de três componentes:

- Nível de confiança: aumentar a confiança de 95% para 99% eleva o valor crítico e alarga o intervalo, trocando precisão por menor risco de erro.
- Variabilidade dos dados: amostras com maior dispersão produzem erro padrão maior e intervalos mais largos.
- Tamanho da amostra: como `n` aparece sob uma raiz quadrada no denominador, a margem de erro diminui na proporção de `1 / sqrt(n)`; portanto, reduzir a margem de erro pela metade exige multiplicar o tamanho da amostra por 4.

## Relação com testes de hipóteses

Existe uma equivalência direta entre intervalos de confiança bilaterais e testes de hipóteses bilaterais construídos com o mesmo nível de significância `alfa`. Um intervalo de confiança de 95% reúne todos os valores candidatos `mu_0` que não seriam rejeitados por um teste bilateral ao nível `alfa = 0,05`. Se o valor nulo `mu_0` cair fora do intervalo, o teste correspondente rejeita a hipótese nula com `p < 0,05`. Além da decisão binária de rejeitar ou não rejeitar, o intervalo revela a ordem de grandeza do efeito estimado e mostra se a amostra tem precisão suficiente para fins práticos.

## Diferença entre intervalo de confiança e desvio padrão

O intervalo de confiança é frequentemente confundido com a dispersão descrita em [[variancia-desvio-padrao]], mas os dois conceitos medem quantidades distintas. O desvio padrão amostral `s` mede o espalhamento das observações individuais em torno de `x̄` e converge para o valor constante `sigma` quando o tamanho da amostra aumenta. Já o erro padrão `s / sqrt(n)` e a largura do intervalo de confiança medem a incerteza sobre a estimativa da média discutida em [[media-mediana-moda]], diminuindo progressivamente rumo a zero à medida que `n` cresce.
