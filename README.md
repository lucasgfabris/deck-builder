# deck-builder

Monta decks de Magic: The Gathering no formato Commander a partir de uma ideia em linguagem natural.
A saída é uma lista pronta para importar na LigaMagic. Tudo roda local, sem LLM nem serviço pago.

Plano de implementação: `d:\tech-plans\deck-builder\construtor\plano-de-implementacao.md`.

## Requisitos

- [uv](https://docs.astral.sh/uv/), que também baixa o Python 3.12+ se faltar. No Windows:
  `winget install --id=astral-sh.uv -e` (ou
  `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`); no
  Linux e no macOS: `curl -LsSf https://astral.sh/uv/install.sh | sh`. Feche e abra o terminal
  depois de instalar.
- Docker com Compose, para o Postgres.

## Primeira vez

```sh
cp .env.example .env
uv sync
docker compose up -d --wait
uv run alembic upgrade head
uv run deckbuilder ingest
uv run deckbuilder enrich
uv run deck "Krenko goblins"
```

O `ingest` baixa as cartas e os combos e leva alguns minutos na primeira vez.

Recebeu um `deckbuilder.dump` de alguém? Siga [docs/banco-pronto.md](docs/banco-pronto.md) e pule o `ingest`.

### Sem uv

Dá para usar só o pip, que vem com o Python 3.12+:

```powershell
python -m venv .venv
.venv\Scripts\activate          # Linux e macOS: source .venv/bin/activate
pip install -e .
pip install --group dev          # pytest, ruff e mypy; pede pip 25.1+
alembic upgrade head
deckbuilder ingest
deckbuilder enrich
deck "Krenko goblins"
```

Os passos de `.env` e Docker são os mesmos. Com o ambiente ativado os comandos rodam sem
`uv run`; é preciso ativá-lo em cada terminal novo. O pip não lê o `uv.lock` e instala as
versões mais novas que o `pyproject.toml` aceita.

## Comandos

Ordem depois de baixar dados novos: `ingest`, `enrich`. Depois, quantos `deck` quiser.

| Comando | O que faz | Etapa |
|---|---|---|
| `uv run deckbuilder ingest` | Baixa os dados novos do Scryfall e do Commander Spellbook e carrega as cartas e os combos. Rodar uma vez por dia. | 1, 6 |
| `uv run deckbuilder validate <lista> --commander "<nome>"` | Valida uma lista pelas regras do Commander e mostra o menor bracket em que ela cabe. Repita `--commander` para um par; `--companion "<nome>"` e `--bracket N` são opcionais. Regras de banlist e bracket em `config/rulesets/`. | 3 |
| `uv run deckbuilder enrich` | Extrai funções e temas das cartas pela ontologia e pelas Oracle Tags. Rodar depois de cada `ingest`. | 4 |
| `uv run deck "<ideia>"` | Monta o deck e mostra a lista no terminal, no formato da LigaMagic. No fim pergunta se quer salvar na Área de Trabalho (pasta `deck-<comandante>` com `deck.txt` e `deck.md`, que explica o que foi entendido e por que cada carta entrou). A ideia pode citar comandante, cores ("Mardu", "preto e verde"), temas, tribos, mecânicas (trample/atropelar, flying/voar, lifelink...), funções, cartas e bracket, em português ou inglês. O vocabulário cobre as estratégias comuns de Commander (roubo, stax, storm, goad, clones, wheels, energia, voltron... 63 temas e 14 mecânicas, com verbos conjugados: "goblins que provocam"), e palavra em inglês que não está na lista mas é nome de uma Oracle Tag do Scryfall ("dinosaurs with enrage") vira tema na hora. Cada tema pedido tem uma meta de cartas; mecânica pedida com tribo ("vampiros com trample") só conta o que chega à tribo: carta que dá a mecânica ao time ou à tribo, equipamento ou aura, ou membro da tribo que já tem. O `deck.md` mostra o pedido e o que entrou, e o terminal avisa se uma meta não fechou. Opções: `--explicar` mostra os motivos no terminal; `--salvar` salva sem perguntar; `--out <pasta>` grava em outra pasta; `--commander`, `--theme`, `--colors`, `--bracket`, `--include` e `--exclude` têm precedência sobre o texto. Para copiar só a lista: `uv run deck "<ideia>" \| clip`. É o mesmo que `uv run deckbuilder build`. Sem LLM nem serviço pago. Cotas e pesos em `config/archetypes/`. | 7 |

## Qualidade

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest                 # sem serviços externos
uv run pytest -m external     # Scryfall, Scrollrack, Spellbook
```

## Avaliação

```sh
uv run python eval/run.py --scrollrack   # monta as ideias de eval/prompts_golden.yaml e mede
uv run python eval/keywords.py holdout   # acerto da classificação de mecânicas contra rótulos
```

## Dados

Os dados de cartas vêm do [Scryfall](https://scryfall.com) e os combos do
[Commander Spellbook](https://commanderspellbook.com). Os snapshots baixados ficam em `data/`, fora do git.
