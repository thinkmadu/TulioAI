# TulioAI

Assistente de estudos que responde perguntas a partir das suas notas em Markdown e roda no seu computador, sem enviar as notas para um serviço externo.

[![CI](https://github.com/thinkmadu/TulioAI/actions/workflows/ci.yml/badge.svg)](https://github.com/thinkmadu/TulioAI/actions/workflows/ci.yml)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green.svg)](LICENSE)

> [!WARNING]
> **Em reconstrução para a v0.2.0.** Já dá para indexar as notas e perguntar pela linha de comando ou por uma página web simples. Faltam o reranker, a validação de citações, o histórico de conversas e a interface completa. O andamento está nas [issues da v0.2.0](https://github.com/thinkmadu/TulioAI/issues).

## Preparar o ambiente

Você precisa do [uv](https://docs.astral.sh/uv/getting-started/installation/), que baixa o Python 3.12 se faltar.

```bash
git clone --branch develop https://github.com/thinkmadu/TulioAI.git
cd TulioAI
uv sync --extra dev --extra docs   # cria o .venv com as versões travadas
uv run pytest                      # roda os testes
```

## Usar

O TulioAI conversa com o [Ollama](https://ollama.com), que roda os modelos no seu computador. Baixe os dois modelos padrão e deixe o servidor aberto em outro terminal:

```bash
ollama pull embeddinggemma-2   # transforma os trechos das notas em vetores
ollama pull qwen3.5:4b         # escreve as respostas
ollama serve
```

Aponte `KNOWLEDGE_BASE_PATH` no `.env` para a pasta das notas (veja [Configuração](#configuração)) e rode:

```bash
uv run tulioai index                              # indexa só as notas novas ou alteradas
uv run tulioai chat "O que é o formalismo MAD?"   # pergunta única; sem pergunta, abre uma conversa
uv run tulioai ui                                 # página web em http://localhost:8501
```

Num teste com 26 notas de uma disciplina, em CPU, a primeira indexação levou 130 s e a segunda, sem mudanças, menos de 1 s:

```text
1ª execução: Adicionadas: 26 | Atualizadas: 0 | Removidas: 0 | Inalteradas: 0
2ª execução: Adicionadas: 0 | Atualizadas: 0 | Removidas: 0 | Inalteradas: 26
```

A resposta sai em fluxo e termina com as fontes numeradas (caminho da nota e seção).

> [!NOTE]
> A abstenção ainda não está calibrada: com o `embeddinggemma-2`, até perguntas fora do assunto passam do limiar padrão, e quem recusa é o modelo, ao ler as notas. A calibração está na [issue #25](https://github.com/thinkmadu/TulioAI/issues/25).

## Configuração

Todas as variáveis são opcionais. Para mudar algum padrão, copie o exemplo e edite:

```bash
cp .env.example .env
```

O significado e os limites de cada campo estão em [`src/tulioai/config.py`](src/tulioai/config.py).

## Organização

| Caminho | Conteúdo |
|---|---|
| `src/tulioai/` | configuração, domínio, leitura de notas, banco SQLite, consulta e CLI |
| `tests/` | testes unitários, de integração e perguntas de avaliação |
| `docs/` | documentação, specs e baseline de hardware |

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
