# deck-builder

Monta decks de Commander (Magic: The Gathering) a partir de uma ideia escrita do seu jeito, em
português ou inglês. A lista sai pronta para importar na LigaMagic. Tudo roda no seu
computador, sem conta e sem serviço pago.

```text
$ uv run deck "Krenko goblins"
1 Krenko, Mob Boss

1 Goblin Chirurgeon
1 Goblin Lackey
...
Krenko, Mob Boss: 100 cartas, bracket 3 (cabe a partir do 3). Temas: tribal de Goblin 48/25.
Salvar na Área de Trabalho? [y/N]:
```

## Instalação

### 1. Instale os programas

- **Git**: <https://git-scm.com/downloads>
- **Docker Desktop**: <https://www.docker.com/products/docker-desktop/>. Abra o Docker Desktop
  depois de instalar e espere ele dizer que está rodando.
- **uv**, que cuida do Python do projeto:
  - Windows (PowerShell): `winget install --id=astral-sh.uv -e`
  - Linux e macOS: `curl -LsSf https://astral.sh/uv/install.sh | sh`

Feche e abra o terminal depois de instalar, senão o comando `uv` não é encontrado.

### 2. Baixe o projeto e suba o banco

```sh
git clone https://github.com/lucasgfabris/deck-builder.git
cd deck-builder
cp .env.example .env          # Windows (PowerShell): copy .env.example .env
uv sync
docker compose up -d --wait
```

### 3. Carregue as cartas

Escolha **um** dos caminhos:

- **Baixar tudo** (alguns minutos na primeira vez):

  ```sh
  uv run deckbuilder ingest
  ```

- **Usar um banco pronto**: se alguém te mandou o arquivo `deckbuilder.dump`, siga
  [docs/banco-pronto.md](docs/banco-pronto.md).

Pronto. Teste com `uv run deck "Krenko goblins"`.

## Montar um deck

```sh
uv run deck "deck de vampiros com trample"
uv run deck "Comandante Worf, guerreiros atacando, bracket 2, sem Craterhoof Behemoth"
uv run deck "storm deck em Izzet"
uv run deck "deck sem criaturas, só feitiços e instantâneas"
```

A lista sai no terminal. No fim ele pergunta se quer salvar na Área de Trabalho. A resposta
cria a pasta `deck-<comandante>` com o `deck.txt` (a lista para a LigaMagic) e o `deck.md`,
que explica o que foi entendido e por que cada carta entrou.

### O que dá para pedir

| Na ideia | Exemplos |
|---|---|
| Comandante | "Comandante Worf". Sem comandante, ele escolhe o que melhor combina com o pedido. |
| Cores | "Izzet", "Mardu", "Yore", "sem verde", "WUBRG", "UR", "preto e verde", "quatro cores", "incolor" |
| Tribos | "elfos", "tribal de dragões", "tartarugas" (em português ou inglês) |
| Estratégias | tokens, aristocratas, reanimação, spellslinger, voltron, stax, storm, landfall... |
| Mecânicas | trample/atropelar, flying/voar, lifelink, deathtouch, haste... |
| Funções | ramp, compra, remoção, board wipe, tutores, counterspell, proteção |
| Cartas | `quero "Sol Ring"`, "sem Craterhoof Behemoth" |
| Tipos de carta | "sem criaturas", "poucas criaturas", "no máximo 5 artefatos" |
| Bracket | "bracket 2" (de 1 a 5; o padrão é 3) |

Se ele não reconhecer nada da ideia, avisa e não monta o deck. Se não reconhecer só uma parte,
monta com o resto e avisa o que ignorou.

### Opções

| Opção | O que faz |
|---|---|
| `--salvar` | Salva na Área de Trabalho sem perguntar. |
| `--out <pasta>` | Salva `deck.txt` e `deck.md` nesta pasta. |
| `--explicar` | Mostra no terminal por que cada carta entrou. |
| `--commander "<nome>"` | Define o comandante (repita para um par). |
| `--colors <cores>` | `WUB`, `mardu`, `C` (incolor)... |
| `--bracket <1-5>` | Define o bracket. |
| `--include "<carta>"` / `--exclude "<carta>"` | Carta que deve ou não pode entrar. |

Para copiar só a lista no Windows: `uv run deck "<ideia>" | clip`.

## Dia a dia

- **Cartas de coleção nova**: `uv run deckbuilder ingest` baixa só o que mudou.
- **Desligar o banco** (os dados ficam guardados): `docker compose stop`. Para ligar de novo:
  `docker compose up -d --wait`.
- **Depois de atualizar o projeto** (`git pull`): o primeiro deck demora cerca de 1 minuto a
  mais, porque ele atualiza o banco sozinho.

## Se der problema

| Mensagem | O que fazer |
|---|---|
| `uv` não é reconhecido | Feche e abra o terminal (ou o VS Code) depois de instalar o uv. |
| `Cannot connect to the Docker daemon` ou `error during connect` | Abra o Docker Desktop e espere ele subir. |
| `port is already allocated` ou porta `5432` em uso | Já tem um Postgres rodando. Troque `"5432:5432"` por `"5433:5432"` no `docker-compose.yml` e `localhost:5432` por `localhost:5433` no `.env`. |
| `no such service: db` | Rode os comandos de dentro da pasta `deck-builder`. |
| O deck pede para rodar o `ingest` | O banco está vazio: veja o passo 3 da instalação. |

---

Dados de cartas do [Scryfall](https://scryfall.com) e combos do
[Commander Spellbook](https://commanderspellbook.com).
