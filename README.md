# deck-builder

Monta decks de Magic: The Gathering no formato Commander a partir de uma ideia em linguagem natural.
A saída é uma lista pronta para importar na LigaMagic. Tudo roda local, sem LLM nem serviço pago.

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

Ordem depois de baixar dados novos: `ingest`, `enrich`, `index`. Depois, quantos `build` quiser.

| Comando | O que faz | Etapa |
|---|---|---|
| `uv run deckbuilder ingest` | Baixa os dados novos do Scryfall e do Commander Spellbook e carrega as cartas e os combos. Rodar uma vez por dia. | 1, 6 |
| `uv run deckbuilder validate <lista> --commander "<nome>"` | Valida uma lista pelas regras do Commander e mostra o menor bracket em que ela cabe. Repita `--commander` para um par; `--companion "<nome>"` e `--bracket N` são opcionais. Regras de banlist e bracket em `config/rulesets/`. | 3 |
| `uv run deckbuilder enrich` | Extrai funções e temas das cartas pela ontologia e pelas Oracle Tags. Rodar depois de cada `ingest`. | 4 |
| `uv run deckbuilder index` | Gera o índice de busca e os embeddings das cartas que mudaram, com um modelo local (`intfloat/multilingual-e5-base`, baixado na primeira vez). A primeira execução leva cerca de 1 h em CPU; as seguintes, segundos. Rodar depois do `enrich`. | 5 |
| `uv run deckbuilder build "<ideia>" --out decks/<nome>` | Monta o deck e grava `deck.txt` (para colar na LigaMagic) e `deck.md` (o que foi entendido da ideia e por que cada carta entrou). A ideia pode citar comandante, cores ("Mardu", "preto e verde"), temas, funções, cartas e bracket, em português ou inglês. Opções `--commander`, `--theme`, `--colors`, `--bracket`, `--include` e `--exclude` têm precedência sobre o texto; `--no-semantic` dispensa o modelo de embeddings. Sem LLM nem serviço pago. Cotas e pesos em `config/archetypes/`. | 7 |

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
