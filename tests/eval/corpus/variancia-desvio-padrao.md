# Variância e desvio padrão

Variância e desvio padrão quantificam o grau de espalhamento das observações em torno da média de um conjunto de dados numéricos. Quanto menores esses valores, mais concentradas perto do centro estão as medições; quanto maiores, maior é a heterogeneidade entre os elementos observados.

## Conceito e fórmula da variância

A variância mede a média dos desvios ao quadrado de cada observação em relação à média do conjunto. Elevar cada desvio `(x_i - mu)` ao quadrado impede que desvios positivos e negativos se cancelem e atribui peso crescente a pontos distantes do centro. Para uma população finita completa de tamanho `N` com média `mu`, a variância populacional é dada por `sigma^2 = (1 / N) * soma((x_i - mu)^2)`. Como toda parcela somada é não negativa, a variância é sempre maior ou igual a zero, valendo exatamente zero apenas quando todas as observações são idênticas. O principal inconveniente interpretativo da variância é sua unidade de medida, que fica elevada ao quadrado, como metros quadrados para comprimentos ou reais ao quadrado para preços.

## Correção de Bessel na variância amostral

A variância amostral utiliza `n - 1` no denominador em vez de `n`, seguindo a expressão `s^2 = (1 / (n - 1)) * soma((x_i - x̄)^2)`. Essa modificação, conhecida como correção de Bessel, compensa o viés sistemático que surge quando a média desconhecida `mu` da população é substituída pela média amostral `x̄`. Como `x̄` é calculada a partir da própria amostra, a soma dos desvios quadráticos em torno de `x̄` tende a ser menor do que em torno de `mu`, fazendo a divisão por `n` subestimar a variância real. Em termos de graus de liberdade, conhecer `x̄` e `n - 1` observações determina automaticamente a última observação, deixando `n - 1` desvios livres para variar. Com o divisor `n - 1`, o estimador `s^2` torna-se não viesado para `sigma^2`.

## Desvio padrão e interpretação na mesma unidade

O desvio padrão é a raiz quadrada positiva da variância, escrito como `sigma = sqrt(sigma^2)` na população e `s = sqrt(s^2)` na amostra. Extrair a raiz devolve a medida à unidade original da variável, permitindo comparar a dispersão diretamente com os dados medidos. Em uma distribuição aproximadamente normal, a regra empírica estabelece que cerca de 68% das observações situam-se a até 1 desvio padrão da média, cerca de 95% a até 2 desvios padrão e cerca de 99,7% a até 3 desvios padrão. Para qualquer distribuição com variância finita, mesmo muito assimétrica, a desigualdade de Chebyshev garante que ao menos `1 - 1 / k^2` dos dados ficam dentro de `k` desvios padrão da média para todo `k > 1`, o que assegura no mínimo 75% dos valores no intervalo de 2 desvios padrão.

## Coeficiente de variação e sensibilidade a extremos

O coeficiente de variação expressa o desvio padrão como proporção da média, definido por `CV = s / x̄` para variáveis em escala de razão com valores estritamente positivos. Por ser adimensional, o coeficiente de variação permite comparar a dispersão relativa entre variáveis de unidades ou ordens de grandeza diferentes, como massa corporal em quilogramas e altura em centímetros. Tanto a variância quanto o desvio padrão são altamente sensíveis a valores extremos porque os desvios são elevados ao quadrado antes da soma. Quando existem anomalias severas ou forte assimetria, medidas baseadas em quantis, como a amplitude interquartil, oferecem um resumo mais estável da dispersão.

## Comparação com medidas de tendência central

Enquanto [[media-mediana-moda]] indicam onde a distribuição está posicionada no eixo numérico, variância e desvio padrão descrevem a largura dessa distribuição ao redor da média. Somar uma constante `c` a todas as observações desloca a média em `c`, mas deixa a variância e o desvio padrão completamente inalterados; já multiplicar todas as observações por `c` multiplica o desvio padrão por `|c|` e a variância por `c^2`. Na estatística inferencial, o desvio padrão amostral `s` também entra no cálculo do erro padrão `s / sqrt(n)`, determinando a largura de um [[intervalo-de-confianca]] para a média populacional.
