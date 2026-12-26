<h1 align="center">TulioAI</h1>

<p align="center">Study assistant that answers from your Markdown notes, on your own computer.</p>

<p align="center">
  <a href="https://github.com/thinkmadu/TulioAI/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/thinkmadu/TulioAI/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://www.python.org"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3776AB?style=flat&logo=python&logoColor=white"></a>
  <a href="LICENSE"><img alt="License MITNC-1.0" src="https://img.shields.io/badge/license-MITNC--1.0-blue?style=flat"></a>
</p>

<p align="center">
  <a href="README.md" title="Ler em português" aria-label="Ler em português">Português</a> · <strong>English</strong>
</p>

<p align="center">
  <a href="#-set-up-the-environment">Set up the environment</a> ·
  <a href="#-use">Use</a> ·
  <a href="#-configuration">Configuration</a> ·
  <a href="#-documentation">Documentation</a>
</p>

---

Your notes never leave your machine: the models run locally in [Ollama](https://ollama.com).

> [!NOTE]
> **Status (2026-12-25): v0.3.0.** Indexing, search with a reranker, citation checking and conversation history already work, from the command line or from a web page. The check verifies that the cited note was retrieved, not that it supports the sentence. Study modes, note maps and the Docker package are still missing and are tracked in the [open issues](https://github.com/thinkmadu/TulioAI/issues). <!-- x-release-please-version -->

## 🚀 Set up the environment

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), which downloads Python 3.12 if it is missing.

```bash
git clone https://github.com/thinkmadu/TulioAI.git
cd TulioAI
uv sync --extra dev --extra docs   # creates .venv with the locked versions
uv run pytest                      # runs the tests
```

## 📖 Use

TulioAI talks to [Ollama](https://ollama.com), which runs the models on your computer. Pull the two default models and keep the server open in another terminal:

```bash
ollama pull embeddinggemma-2   # turns note chunks into vectors
ollama pull qwen3.5:4b         # writes the answers
ollama serve
```

Point `KNOWLEDGE_BASE_PATH` in `.env` to your notes folder (see [Configuration](#-configuration)) and run:

```bash
uv run tulioai index                              # indexes only new or changed notes
uv run tulioai chat "O que é o formalismo MAD?"   # single question; without one, opens a conversation
uv run tulioai ui                                 # web page at http://localhost:8501
```

Each database holds one notes folder. If you point to another one, or to an empty folder, `index` stops before deleting what was already indexed; to switch on purpose, use `uv run tulioai index --trocar-base`.

In a test with 26 notes from one course, on CPU, the first indexing took 130 s and the second, with no changes, less than 1 s:

```text
1ª execução: Adicionadas: 26 | Atualizadas: 0 | Removidas: 0 | Inalteradas: 0
2ª execução: Adicionadas: 0 | Atualizadas: 0 | Removidas: 0 | Inalteradas: 26
```

The answer is streamed and ends with numbered sources (note path and section).

> [!NOTE]
> The default abstention threshold (`MIN_RELEVANCE_SCORE=0.64`) was chosen with `embeddinggemma-2` on 160 questions over 24 notes ([results, in Portuguese](docs/avaliacao.md)). It lets through more questions the notes cannot answer than the previous value, 0.70, and relies on the model itself to decline. You may want to tune it in `.env` for larger vaults or another embedding model.

## 🔧 Configuration

Every variable is optional. To change a default, copy the example and edit it:

```bash
cp .env.example .env
```

The meaning and limits of each field are in [`src/tulioai/config.py`](src/tulioai/config.py).

## 🧭 Layout

| Path | Contents |
|---|---|
| `src/tulioai/` | configuration, domain, note loading, SQLite database, querying and CLI |
| `tests/` | unit and integration tests and evaluation questions |
| `docs/` | documentation, specs and hardware baseline |

## 📚 Documentation

The API reference is generated from the docstrings. To view the site locally:

```bash
uv run zensical serve
```

The decisions behind each stage are in [`docs/specs/`](docs/specs/).

## 🤝 Check before opening a PR

```bash
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest
uv run zensical build --strict --clean
```

PRs target the `main` branch.

## 📄 License

[MITNC-1.0](LICENSE) (MIT + NO CLAUDE): source-available code, not *open source*. It grants MIT-style rights to everyone except Anthropic and anyone acting on its behalf.
