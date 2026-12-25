# Métricas de classificação

Métricas de classificação quantificam a qualidade das previsões de um modelo que atribui exemplos a categorias discretas. Escolher a métrica correta depende do equilíbrio entre as classes e do custo prático de cada tipo de erro no domínio analisado.

## Matriz de confusão como base das métricas

Na classificação binária, todas as previsões comparadas aos rótulos verdadeiros resumem-se em uma matriz de confusão 2 por 2 com quatro contagens fundamentais.

| Rótulo real | Previsto como positivo | Previsto como negativo |
| --- | --- | --- |
| Positivo | Verdadeiro Positivo (VP) | Falso Negativo (FN, erro tipo II) |
| Negativo | Falso Positivo (FP, erro tipo I) | Verdadeiro Negativo (VN) |

A soma `N = VP + FP + VN + FN` equivale ao total de exemplos avaliados. Um Falso Positivo dispara um alarme indevido, como marcar um e-mail legítimo como spam, enquanto um Falso Negativo deixa passar um evento real, como não detectar uma doença grave em exame de triagem. A maioria das métricas clássicas combina essas quatro células de maneiras diferentes para refletir qual erro pesa mais.

## Acurácia e o paradoxo das classes desbalanceadas

A acurácia mede a fração global de acertos do modelo, calculada por `Acuracia = (VP + VN) / (VP + FP + VN + FN)`. Ela é direta e informativa quando as classes têm frequências semelhantes e os custos de FP e FN são parecidos. Entretanto, em bases desbalanceadas, a acurácia esconde modelos completamente inúteis. Em um conjunto de detecção de fraudes bancárias no qual 99% das transações são legítimas e apenas 1% são fraudulentas, um classificador trivial que sempre responde negativo atinge 99% de acurácia sem identificar uma única fraude. Em cenários assim, avaliar apenas a acurácia induz a escolhas operacionais perigosas.

## Precisão, revocação e F1-score

Precisão e revocação separam o desempenho sobre a classe positiva em duas perguntas complementares. A precisão, definida por `Precisao = VP / (VP + FP)`, indica qual fração dos exemplos previstos como positivos realmente pertence à classe positiva. A revocação, também chamada de sensibilidade ou taxa de verdadeiros positivos (TPR), é dada por `Revocacao = VP / (VP + FN)` e mede qual fração dos positivos reais o modelo conseguiu capturar. Como aumentar a revocação geralmente reduz a precisão e vice-versa, o F1-score combina ambas pela média harmônica: `F1 = 2 * (Precisao * Revocacao) / (Precisao + Revocacao)`. A média harmônica penaliza fortemente o desequilíbrio entre os dois termos: um modelo com precisão 1,00 e revocação 0,10 obtém média aritmética 0,55, mas F1-score de aproximadamente 0,182. Em problemas multiclasse, essas métricas agregam-se por média macro, que dá peso igual a cada classe, ou média micro, que soma as contagens globalmente.

## Curvas ROC, AUC e escolha do limiar

Modelos probabilísticos produzem escores contínuos entre 0 e 1 que são convertidos em rótulos binários mediante um limiar de decisão `t`, frequentemente fixado em 0,5 por padrão. A curva ROC (Receiver Operating Characteristic) traça a taxa de verdadeiros positivos no eixo vertical contra a taxa de falsos positivos `FPR = FP / (FP + VN)` no eixo horizontal ao variar `t` por todos os valores possíveis. A área sob a curva, AUC-ROC, varia de 0 a 1: um classificador aleatório obtém 0,5, um separador perfeito atinge 1,0 e o valor coincide com a probabilidade de o modelo atribuir escore maior a um positivo aleatório do que a um negativo aleatório. Quando a classe positiva é muito rara, a curva Precisão-Revocação (PR-AUC) costuma ser preferível porque não depende de VN, que domina o denominador da FPR.

## Diferença entre métricas de avaliação e validação cruzada

As métricas de classificação determinam qual função matemática pontua as previsões obtidas em uma amostra, diferindo da [[validacao-cruzada]], que define o protocolo de divisão dos dados para estimar essa pontuação fora do conjunto de treino. Calcular F1-score ou AUC-ROC dentro de cada fold permite comparar algoritmos de modo confiável e detectar sinais de [[overfitting]] quando a métrica no treino supera em larga margem a média medida nas partições de validação.
