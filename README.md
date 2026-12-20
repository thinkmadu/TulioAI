# TulioAI

Assistente de estudos que responde perguntas a partir das suas notas em Markdown e roda no seu computador, sem enviar as notas para um serviço externo.

[![CI](https://github.com/thinkmadu/TulioAI/actions/workflows/ci.yml/badge.svg)](https://github.com/thinkmadu/TulioAI/actions/workflows/ci.yml)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green.svg)](LICENSE)

> [!WARNING]
> **Em reconstrução para a v0.2.0: ainda não dá para usar o assistente nesta versão.** Já existem a configuração, as entidades, as regras de domínio e os contratos. Faltam a leitura de notas, a busca, a geração de respostas e as interfaces. O andamento está nas [issues da v0.2.0](https://github.com/thinkmadu/TulioAI/issues).

## Preparar o ambiente

Você precisa do [uv](https://docs.astral.sh/uv/getting-started/installation/), que baixa o Python 3.12 se faltar.

```bash
git clone --branch develop https://github.com/thinkmadu/TulioAI.git
cd TulioAI
uv sync --extra dev --extra docs   # cria o .venv com as versões travadas
uv run pytest                      # roda os testes
```

## Configuração

Todas as variáveis são opcionais. Para mudar algum padrão, copie o exemplo e edite:

```bash
cp .env.example .env
```

O significado e os limites de cada campo estão em [`src/tulioai/config.py`](src/tulioai/config.py).

## Organização

| Caminho | Conteúdo |
|---|---|
| `src/tulioai/` | código novo: configuração, inicialização e domínio |
| `tests/` | testes unitários, de integração e perguntas de avaliação |
| `docs/` | documentação, specs e baseline de hardware |
| `core/`, `services/`, `infrastructure/` e os `.py` da raiz | versão anterior, com FAISS e LangChain; sai conforme a nova a substitui |

As dependências da versão anterior já foram removidas do projeto, então a interface Streamlit e a busca antigas não rodam neste ambiente.

## Documentação

A referência da API é gerada das docstrings. Para ver o site localmente:

```bash
uv run zensical serve
```

As decisões de cada etapa estão em [`docs/specs/`](docs/specs/).

## Conferir antes de abrir um PR

```bash
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest
uv run zensical build --strict --clean
```

Os PRs vão para a branch `develop`.

## Licença

[MIT](LICENSE)
