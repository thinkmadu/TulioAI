# TulioAI

Assistente de estudos que responde perguntas a partir das suas notas em Markdown e roda no seu computador.

!!! note "Situação do projeto"
    A versão atual, o que já funciona e o que falta estão no [README do repositório](https://github.com/thinkmadu/TulioAI#readme).

## O que há aqui

- **[Referência da API](referencia/configuracao.md)**: gerada das docstrings de `src/tulioai/`.
- **[Specs](specs/001-core-entities-and-rules.md)**: o que cada etapa precisa cumprir.
- **[Resultados da avaliação](avaliacao.md)**: o que o sistema acerta, o que erra e quanto cada peça ajuda.
- **[Baseline de hardware](baseline-hardware.md)**: máquina de referência e medições.

## Gerar a documentação localmente

```bash
uv sync --extra dev --extra docs   # instala as ferramentas
uv run zensical serve              # serve o site local e recarrega a cada edição
```
