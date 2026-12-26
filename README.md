<h1 align="center">TulioAI</h1>

<p align="center">Assistente de estudos que responde a partir das suas notas em Markdown, no seu computador.</p>

<p align="center">
  <a href="https://github.com/thinkmadu/TulioAI/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/thinkmadu/TulioAI/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://www.python.org"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3776AB?style=flat&logo=python&logoColor=white"></a>
  <a href="LICENSE"><img alt="Licença MITNC-1.0" src="https://img.shields.io/badge/licen%C3%A7a-MITNC--1.0-blue?style=flat"></a>
</p>

<p align="center">
  <strong>Português</strong> · <a href="README.en.md" title="Read in English" aria-label="Read in English">English</a>
</p>

<p align="center">
  <a href="#-preparar-o-ambiente">Preparar o ambiente</a> ·
  <a href="#-usar">Usar</a> ·
  <a href="#-configuração">Configuração</a> ·
  <a href="#-documentação">Documentação</a>
</p>

---

As notas não saem da sua máquina: os modelos rodam no [Ollama](https://ollama.com), localmente.

> [!NOTE]
> **Situação (25/12/2026): v0.2.1.** Já funcionam a indexação, a busca com reranker, a conferência de citações e o histórico, pela linha de comando ou por uma página web. A conferência verifica se a nota citada foi recuperada, não se ela sustenta a frase. Faltam os modos de estudo, os mapas de notas e o pacote Docker, que estão nas [issues abertas](https://github.com/thinkmadu/TulioAI/issues). <!-- x-release-please-version -->

## 🚀 Preparar o ambiente

Você precisa do [uv](https://docs.astral.sh/uv/getting-started/installation/), que baixa o Python 3.12 se faltar.

```bash
git clone https://github.com/thinkmadu/TulioAI.git
cd TulioAI
uv sync --extra dev --extra docs   # cria o .venv com as versões travadas
uv run pytest                      # roda os testes
```

## 📖 Usar

O TulioAI conversa com o [Ollama](https://ollama.com), que roda os modelos no seu computador. Baixe os dois modelos padrão e deixe o servidor aberto em outro terminal:

```bash
ollama pull embeddinggemma-2   # transforma os trechos das notas em vetores
ollama pull qwen3.5:4b         # escreve as respostas
ollama serve
```

Aponte `KNOWLEDGE_BASE_PATH` no `.env` para a pasta das notas (veja [Configuração](#-configuração)) e rode:

```bash
uv run tulioai index                              # indexa só as notas novas ou alteradas
uv run tulioai chat "O que é o formalismo MAD?"   # pergunta única; sem pergunta, abre uma conversa
uv run tulioai ui                                 # página web em http://localhost:8501
```

Cada banco guarda uma pasta de notas. Se você apontar para outra, ou para uma pasta vazia, o `index` para antes de apagar o que já estava indexado; para trocar de propósito, use `uv run tulioai index --trocar-base`.

Num teste com 26 notas de uma disciplina, em CPU, a primeira indexação levou 130 s e a segunda, sem mudanças, menos de 1 s:

```text
1ª execução: Adicionadas: 26 | Atualizadas: 0 | Removidas: 0 | Inalteradas: 0
2ª execução: Adicionadas: 0 | Atualizadas: 0 | Removidas: 0 | Inalteradas: 26
```

A resposta sai em fluxo e termina com as fontes numeradas (caminho da nota e seção).

> [!NOTE]
> O limiar padrão de abstenção (`MIN_RELEVANCE_SCORE=0.70`) foi calibrado com `embeddinggemma-2` sobre o baseline inicial (`N=12` e `N=40`, veja [`docs/baseline-hardware.md`](docs/baseline-hardware.md)); em 160 perguntas sobre 24 notas, 0,64 recusou bem menos perguntas que tinham resposta ([resultados](docs/avaliacao.md)). Vale reajustar no `.env` em cofres maiores ou com outro modelo de embeddings.

## 🔧 Configuração

Todas as variáveis são opcionais. Para mudar algum padrão, copie o exemplo e edite:

```bash
cp .env.example .env
```

O significado e os limites de cada campo estão em [`src/tulioai/config.py`](src/tulioai/config.py).

## 🧭 Organização

| Caminho | Conteúdo |
|---|---|
| `src/tulioai/` | configuração, domínio, leitura de notas, banco SQLite, consulta e CLI |
| `tests/` | testes unitários, de integração e perguntas de avaliação |
| `docs/` | documentação, specs e baseline de hardware |

## 📚 Documentação

A referência da API é gerada das docstrings. Para ver o site localmente:

```bash
uv run zensical serve
```

As decisões de cada etapa estão em [`docs/specs/`](docs/specs/).

## 🤝 Conferir antes de abrir um PR

```bash
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest
uv run zensical build --strict --clean
```

Os PRs vão para a branch `main`.

## 📄 Licença

[MITNC-1.0](LICENSE) (MIT + NO CLAUDE): código disponível (*source-available*), não *open source*. Dá direitos no estilo MIT a todos, menos à Anthropic e a quem age por ela.
