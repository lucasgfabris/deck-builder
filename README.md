# deck-builder

Monta decks de Magic: The Gathering no formato Commander a partir de uma ideia em linguagem natural.
A saída é uma lista pronta para importar na LigaMagic.

Plano de implementação: `d:\tech-plans\deck-builder\construtor\plano-de-implementacao.md`.

## Requisitos

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- Docker com Compose

## Primeira vez

```sh
cp .env.example .env
uv sync
docker compose up -d --wait
uv run alembic upgrade head
uv run pytest
```

## Comandos

| Comando | O que faz | Etapa |
|---|---|---|
| `uv run deckbuilder ingest` | Baixa os dados novos do Scryfall e do Commander Spellbook. Rodar uma vez por dia. | 1 |
| `uv run deckbuilder validate <lista> --commander "<nome>"` | Valida uma lista pelas regras do Commander e mostra o menor bracket em que ela cabe. Repita `--commander` para um par; `--companion "<nome>"` e `--bracket N` são opcionais. Regras de banlist e bracket em `config/rulesets/`. | 3 |
| `uv run deckbuilder enrich` | Extrai mecânicas, funções e tags. | 4 |
| `uv run deckbuilder review` | Revisa as divergências entre a regex e o LLM. | 4 |
| `uv run deckbuilder index` | Gera os embeddings e o índice de busca. | 5 |
| `uv run deckbuilder build "<ideia>"` | Monta o deck e grava `deck.txt` e `deck.md`. | 7 |

## Qualidade

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest                 # sem serviços externos
uv run pytest -m external     # Scryfall, Scrollrack, Spellbook
```

## Dados

Os dados de cartas vêm do [Scryfall](https://scryfall.com) e os combos do
[Commander Spellbook](https://commanderspellbook.com). Os snapshots baixados ficam em `data/`, fora do git.
