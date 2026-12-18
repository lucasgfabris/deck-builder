# deck-builder

Monta decks de Magic: The Gathering no formato Commander a partir de uma ideia escrita do seu
jeito, em português ou inglês. A lista sai pronta para importar na LigaMagic.

Tudo roda no seu computador: sem LLM, sem conta e sem serviço pago.

```text
$ uv run deck "Krenko goblins"
1 Krenko, Mob Boss

1 Goblin Chirurgeon
1 Goblin Lackey
1 Goblin Sledder
...
Krenko, Mob Boss: 100 cartas, bracket 3 (cabe a partir do 3). Temas: tribal de Goblin 48/25.
Salvar na Área de Trabalho? [y/N]:
```

## Instalação

Você precisa de:

- **Docker Desktop** (ou Docker com Compose), para o banco Postgres.
- **[uv](https://docs.astral.sh/uv/)**, que instala as dependências e baixa o Python 3.12+ se
  faltar:
  - Windows: `winget install --id=astral-sh.uv -e`
  - Linux e macOS: `curl -LsSf https://astral.sh/uv/install.sh | sh`

  Feche e abra o terminal depois de instalar. Sem uv, veja [Sem uv](#sem-uv).

Depois, escolha um dos dois caminhos.

### Com o banco pronto de alguém

Se alguém te mandou um arquivo `deckbuilder.dump`, siga o passo a passo em
**[docs/banco-pronto.md](docs/banco-pronto.md)**. Ele pula o download de todos os dados e
leva uns 15 minutos.

O mesmo guia mostra, no fim, como gerar o arquivo para mandar a outra pessoa.

### Do zero

```sh
cp .env.example .env              # PowerShell: copy .env.example .env
uv sync
docker compose up -d --wait
uv run deckbuilder ingest         # baixa cartas e combos: alguns minutos na primeira vez
uv run deck "Krenko goblins"
```

## Montar um deck

```sh
uv run deck "deck de vampiros com trample"
uv run deck "Comandante Worf, guerreiros atacando, bracket 2, sem Craterhoof Behemoth"
uv run deck "tribal de shapeshifter com foco em copiar as criaturas"
uv run deck "storm deck em Izzet"
```

A lista sai no terminal. No fim ele pergunta se quer salvar na Área de Trabalho: cria a pasta
`deck-<comandante>` com o `deck.txt` (a lista) e o `deck.md`, que explica o que foi entendido
da ideia e por que cada carta entrou.

### O que dá para pedir

| Na ideia | Exemplos |
|---|---|
| Comandante | "Comandante Worf", "Krenko goblins". Sem comandante, ele escolhe o que melhor atende ao pedido. |
| Cores | "Mardu", "Izzet", "preto e verde", "incolor" |
| Tribos | "elfos", "ursos", "tartarugas", "tribal de dragões": as 138 tribos do Commander, pelo nome oficial em português ou em inglês. "Tribal" sozinho usa a tribo do comandante. |
| Estratégias | 63 temas comuns de Commander: tokens, aristocratas, reanimação, spellslinger, voltron, roubo, stax, storm, goad, clones, wheels, energia, landfall... |
| Mecânicas | 14 habilidades: trample/atropelar, flying/voar, lifelink, deathtouch, haste... |
| Funções | ramp, compra, remoção, board wipe, tutores, counterspell, proteção, recursão |
| Cartas | `quero "Sol Ring"`, "sem Craterhoof Behemoth" |
| Tipos de carta | "sem criaturas", "não usa artefatos", "poucas criaturas", "no máximo 5 criaturas", "só feitiços e instantâneas", "creatureless". O comandante não conta. |
| Bracket | "bracket 2" (de 1 a 5; o padrão é 3) |

Verbos conjugados também valem ("goblins que **provocam**", "vampiros **atropelando**").
Palavra em inglês que não está no vocabulário, mas é nome de uma
[Oracle Tag](https://tagger.scryfall.com) do Scryfall, vira tema na hora ("dinosaurs with
enrage"). Se nada na ideia existir no Commander ("deck de patos"), ele diz que não reconheceu
e não monta deck; se só uma parte não existir, monta com o resto e avisa no terminal o que
ignorou.

Cada tema pedido tem uma meta de cartas no deck, e o terminal avisa quando uma meta não fecha.
Mecânica pedida junto com tribo ("vampiros com trample") só conta o que chega à tribo: carta
que dá a mecânica ao time ou à tribo, equipamento ou aura, ou membro da tribo que já tem a
mecânica.

### Opções

| Opção | O que faz |
|---|---|
| `--explicar` | Mostra no terminal o que foi entendido e por que cada carta entrou. |
| `--salvar` | Salva na Área de Trabalho sem perguntar. |
| `--out <pasta>` | Grava `deck.txt` e `deck.md` nesta pasta. |
| `--commander "<nome>"` | Comandante; repita para um par. |
| `--theme <tema>` | Tema, como `tokens`, `tribal:Elf` ou `keyword:Trample`. |
| `--colors <cores>` | `WUB`, `mardu`, `C` (incolor)... |
| `--bracket <1-5>` | Bracket do deck. |
| `--include "<carta>"`, `--exclude "<carta>"` | Carta que deve ou não pode entrar. |

As opções têm precedência sobre o texto da ideia. Para copiar só a lista no Windows:
`uv run deck "<ideia>" | clip`.

## Manter os dados em dia

São só dois comandos:

| Comando | Quando |
|---|---|
| `uv run deck "<ideia>"` | Sempre que quiser um deck. |
| `uv run deckbuilder ingest` | Quando sair coleção nova, ou uma vez por dia se quiser. Baixa só o que mudou no Scryfall e no Commander Spellbook e já recalcula as funções e os temas das cartas. `--reload` recarrega o banco com os arquivos já baixados em `data/`, sem baixar nada. |

O resto é automático: se o banco estiver numa versão antiga ou as regras da ontologia tiverem
mudado (depois de um `git pull`, por exemplo), o `deck` atualiza o banco e recalcula os temas
antes de montar. Isso leva cerca de 1 minuto e só acontece uma vez.

## Como funciona

1. **Dados**: o `ingest` baixa os dados do Scryfall (cartas, regras, Oracle Tags) e do
   Commander Spellbook (combos) e carrega no Postgres.
2. **Funções e temas**: cada carta é marcada com as funções (ramp, remoção...) e os temas que
   ela fornece ou aproveita, por regras de texto e pelas Oracle Tags. As regras ficam em
   `config/ontology/`. Roda no fim do `ingest` e sempre que as regras mudam.
3. **Deck**: o `deck` lê a ideia pelo vocabulário da ontologia, escolhe o comandante, preenche
   as cotas de função e as metas de tema e confere o deck pelas regras de Commander (banlist,
   identidade de cor, bracket) antes de mostrar.

O resultado é determinístico: a mesma ideia com os mesmos dados dá o mesmo deck.

| Pasta | O que tem |
|---|---|
| `config/ontology/` | Funções (`roles.yaml`), temas, mecânicas e tribos (`themes.yaml`), com os nomes em português e inglês. |
| `config/archetypes/` | Cotas de função, pesos e metas por arquétipo. |
| `config/rulesets/` | Banlist e limites de bracket. |

## Sem uv

Dá para usar só o pip, que vem com o Python 3.12+:

```powershell
python -m venv .venv
.venv\Scripts\activate          # Linux e macOS: source .venv/bin/activate
pip install -e .
pip install --group dev          # pytest, ruff e mypy; pede pip 25.1+
deckbuilder ingest
deck "Krenko goblins"
```

Os passos do `.env` e do Docker são os mesmos. Com o ambiente ativado, os comandos rodam sem
`uv run`, mas é preciso ativá-lo em cada terminal novo. O pip não lê o `uv.lock` e instala as
versões mais novas que o `pyproject.toml` aceita.

## Desenvolvimento

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest                 # sem serviços externos
uv run pytest -m external     # Scryfall, Scrollrack, Spellbook
```

Avaliação dos decks:

```sh
uv run python eval/run.py --scrollrack   # monta as ideias de eval/prompts_golden.yaml e mede
uv run python eval/keywords.py holdout   # acerto da classificação de mecânicas contra rótulos
```

O relatório sai em `eval/reports/`.

## Dados

As cartas e as Oracle Tags vêm do [Scryfall](https://scryfall.com) e os combos do
[Commander Spellbook](https://commanderspellbook.com). Os arquivos baixados ficam em `data/`,
fora do git.
