# Usar o banco pronto

Este guia é para quem recebeu o arquivo `deckbuilder.dump`. Ele tem todas as cartas, os combos
e as tags já carregados, então você pula o download do Scryfall e do Commander Spellbook. São
uns 15 minutos de instalação e depois é só pedir decks.

## 1. Instalar o que falta

- **Git**: <https://git-scm.com/downloads>
- **Docker Desktop**: <https://www.docker.com/products/docker-desktop/>. Depois de instalar,
  abra o Docker Desktop e espere ele dizer que está rodando.
- **uv**, que gerencia o Python do projeto (e baixa o Python se faltar). No PowerShell:

  ```powershell
  winget install --id=astral-sh.uv -e
  ```

  Feche e abra o terminal depois de instalar, senão o comando `uv` não é encontrado.

## 2. Baixar o projeto

```powershell
git clone https://github.com/lucasgfabris/deck-builder.git
cd deck-builder
copy .env.example .env
uv sync
```

## 3. Subir o banco

```powershell
docker compose up -d --wait
```

Isso cria o Postgres vazio num container. Na primeira vez ele baixa a imagem, o que demora um
pouco.

## 4. Colocar o banco pronto lá dentro

Copie o `deckbuilder.dump` para a pasta `deck-builder` e rode, de dentro dela:

```powershell
docker compose cp deckbuilder.dump db:/tmp/deckbuilder.dump
docker compose exec db pg_restore -U deckbuilder -d deckbuilder --clean --if-exists --no-owner /tmp/deckbuilder.dump
docker compose exec db rm /tmp/deckbuilder.dump
```

O `pg_restore` leva um ou dois minutos e não mostra nada quando dá certo.

## 5. Deixar o banco igual ao código

```powershell
uv run alembic upgrade head
uv run deckbuilder enrich
```

O primeiro comando atualiza a estrutura do banco se o código for mais novo que o arquivo. O
segundo recalcula os temas das cartas com a versão do código que você baixou (leva uns 40
segundos). Rode os dois sempre que fizer `git pull`.

## 6. Montar um deck

```powershell
uv run deck "Krenko goblins"
uv run deck "deck de vampiros com trample"
uv run deck "tribal de shapeshifter com foco em copiar as criaturas"
```

A lista sai no terminal, no formato da LigaMagic. No fim ele pergunta se quer salvar na Área
de Trabalho. Tem mais exemplos e opções no `README.md`.

## Depois

- **Desligar o banco** (os dados ficam guardados): `docker compose stop`. Para ligar de novo:
  `docker compose up -d --wait`.
- **Cartas de coleção nova**: o arquivo é uma foto do dia em que foi gerado. Para atualizar,
  rode `uv run deckbuilder ingest` e depois `uv run deckbuilder enrich`. O `ingest` baixa os
  dados do Scryfall e leva alguns minutos.

## Se der problema

| Mensagem | O que fazer |
|---|---|
| `uv : O termo 'uv' não é reconhecido` | Feche e abra o terminal (ou o VS Code) depois de instalar o uv. |
| `Cannot connect to the Docker daemon` ou `error during connect` | Abra o Docker Desktop e espere ele subir. |
| `port is already allocated` ou `5432` em uso | Já tem um Postgres rodando no seu PC. Pare o outro ou troque `"5432:5432"` por `"5433:5432"` no `docker-compose.yml` e `localhost:5432` por `localhost:5433` no `.env`. |
| `no such service: db` | Você não está dentro da pasta `deck-builder`. |
| `relation "card" does not exist` ao rodar `deck` | O passo 4 não rodou ou falhou. Repita o passo 4. |

## Para quem gera o arquivo

Com o banco atualizado (`ingest` e `enrich` rodados), de dentro da pasta do projeto:

```powershell
docker compose exec db pg_dump -U deckbuilder -d deckbuilder -Fc -f /tmp/deckbuilder.dump
docker compose cp db:/tmp/deckbuilder.dump .
docker compose exec db rm /tmp/deckbuilder.dump
```

O arquivo fica com uns 50 MB e o Git ignora arquivos `.dump`: mande por Drive, WhatsApp ou
pendrive. Ele só tem dados públicos (cartas, combos e tags),
nada do `.env`. No Git Bash, rode `export MSYS_NO_PATHCONV=1` antes, senão o `/tmp` vira um
caminho do Windows.
