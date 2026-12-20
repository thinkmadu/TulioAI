# TulioAI

Assistente de estudos que responde perguntas a partir das suas notas em Markdown e roda no seu computador.

!!! warning "Em reconstrução para a v0.2.0"
    Já existem a configuração, as entidades, as regras de domínio e os contratos. Leitura de notas, busca, geração de respostas e interfaces novas ainda não foram implementadas.

## O que há aqui

- **[Referência da API](referencia/configuracao.md)**: gerada das docstrings de `src/tulioai/`.
- **[Specs](specs/001-core-entities-and-rules.md)**: o que cada etapa precisa cumprir.
- **[Baseline de hardware](baseline-hardware.md)**: máquina de referência e medições.

## Gerar a documentação localmente

```bash
uv sync --extra dev --extra docs   # instala as ferramentas
uv run zensical serve              # serve o site local e recarrega a cada edição
```
