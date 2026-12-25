# Overfitting em aprendizado de máquina

O overfitting, ou sobreajuste, ocorre quando um modelo estatístico ou de aprendizado de máquina se ajusta excessivamente aos dados de treinamento, memorizando ruído aleatório e particularidades da amostra em vez de capturar o padrão geral do fenômeno. Como consequência, o modelo alcança desempenho excelente nos dados já vistos, mas erra muito ao prever observações novas.

## O que caracteriza o sobreajuste

Um modelo sofre sobreajuste quando sua capacidade de representação supera a quantidade de informação útil disponível na amostra de treino. Em regressão polinomial, um polinômio de grau `n - 1` consegue passar exatamente por `n` pontos distintos com erro quadrático médio igual a zero no conjunto de treino, mas oscila de forma violenta nos intervalos entre os pontos e falha ao extrapolar. Fenômeno semelhante aparece em árvores de decisão crescidas sem limite de profundidade, nas quais cada folha acaba isolando um único exemplo de treinamento. A assinatura clássica do sobreajuste é a distância grande entre o desempenho no treino e o desempenho em dados inéditos de validação ou teste.

## Compromisso entre viés e variância

O erro quadrático esperado de um estimador em um novo ponto decompõe-se matematicamente em três parcelas: `Erro = Viés^2 + Variância + Ruído irredutível`. O viés mede o erro sistemático decorrente de hipóteses simplificadoras demais, enquanto a variância mede o quanto as previsões do modelo mudam quando ele é treinado em amostras diferentes da mesma população. O ruído irredutível decorre de fatores não observados nos dados e estabelece um piso que nenhum modelo consegue eliminar.

| Regime | Viés | Variância | Erro de treino | Erro de validação |
| --- | --- | --- | --- | --- |
| Underfitting (subajuste) | Alto | Baixa | Alto | Alto |
| Ajuste equilibrado | Baixo | Baixa | Baixo | Baixo |
| Overfitting (sobreajuste) | Baixo | Alta | Muito baixo | Alto |

O overfitting corresponde exatamente ao regime de baixo viés e alta variância: pequenas perturbações na amostra de treino alteram drasticamente a fronteira de decisão ou os pesos aprendidos.

## Sinais diagnósticos durante o treinamento

Acompanhar curvas de aprendizado ao longo das épocas de treinamento ou do aumento da complexidade do modelo permite identificar o sobreajuste antes da implantação. No início do treino, tanto a função de perda no treino quanto a perda na validação diminuem juntas; a partir de certo ponto, a perda de treino continua caindo enquanto a perda de validação estabiliza e passa a subir. Em problemas de classificação, uma discrepância como 99% de acurácia no treino contra 68% na validação indica memorização da amostra. Outro sintoma relevante é a alta instabilidade das métricas quando o modelo é reavaliado em diferentes partições dos dados.

## Causas comuns e estratégias de mitigação

As causas mais frequentes de overfitting incluem conjuntos de treinamento pequenos em relação ao número de parâmetros, excesso de atributos irrelevantes, presença de rótulos ruidosos e treinamento prolongado por épocas demais. Para mitigar o problema, as intervenções atuam nos dados ou na capacidade do modelo:

- Coletar mais exemplos rotulados ou aplicar aumento de dados (data augmentation) compatível com o domínio.
- Reduzir o número de atributos por seleção de variáveis ou reduzir a profundidade e a largura da arquitetura.
- Empregar parada antecipada (early stopping), interrompendo o treinamento assim que o erro de validação deixar de melhorar por um número definido de épocas.
- Podar árvores de decisão ou limitar o número mínimo de amostras exigido em cada folha.

## Overfitting em comparação com regularização e validação

O overfitting é o problema de generalização em si, distinto das ferramentas usadas para preveni-lo ou medi-lo. Enquanto a [[regularizacao]] modifica diretamente o processo de otimização ao penalizar parâmetros grandes ou estruturas complexas para reduzir a variância, a [[validacao-cruzada]] atua como procedimento de avaliação que estima o desempenho fora da amostra e expõe quando o sobreajuste está acontecendo. Sem uma avaliação rigorosa fora do treino, não há como confirmar se uma mudança no modelo realmente reduziu o sobreajuste.
