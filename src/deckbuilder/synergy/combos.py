"""Combos do Commander Spellbook (D14): carga do `variants.json.gz` e consulta.

Só entram as variantes que usam cartas nomeadas. As que pedem um modelo ("qualquer criatura
com ...") não dizem quais cartas fecham o combo."""

import gzip
import uuid
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import orjson
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.db.base import table_of
from deckbuilder.db.models import Card, Combo, ComboCard, IngestionRun, RunStatus
from deckbuilder.ingest.spellbook import DATASET, SOURCE
from deckbuilder.normalize.loader import batched


@dataclass(frozen=True)
class ComboInfo:
    id: str
    cards: frozenset[uuid.UUID]
    produces: tuple[str, ...] = ()


def parse_variant(variant: Mapping[str, Any]) -> tuple[dict[str, Any], dict[uuid.UUID, int]] | None:
    """(linha de `combo`, cartas com quantidade), ou `None` se a variante não serve."""
    if (
        variant.get("status") != "OK"
        or not variant.get("legalities", {}).get("commander")
        or variant.get("requires")
    ):
        return None
    cards: dict[uuid.UUID, int] = {}
    for use in variant.get("uses", ()):
        oracle_id = use["card"].get("oracleId")
        if not oracle_id:
            return None
        cards[uuid.UUID(oracle_id)] = use.get("quantity", 1)
    if not cards:
        return None
    row = {
        "id": variant["id"],
        "card_count": sum(cards.values()),
        "produces": [item["feature"]["name"] for item in variant.get("produces", ())],
        "popularity": variant.get("popularity"),
    }
    return row, cards


def load_combos(session_factory: sessionmaker[Session], path: Path) -> int:
    """Substitui `combo` e `combo_card`. Combo com carta que não está na base fica de fora."""
    with gzip.open(path, "rb") as fh:
        variants = orjson.loads(fh.read())["variants"]
    with session_factory.begin() as session:
        known = set(session.scalars(select(Card.oracle_id)))
        combos: list[dict[str, Any]] = []
        uses: list[dict[str, Any]] = []
        for variant in variants:
            parsed = parse_variant(variant)
            if parsed is None or not parsed[1].keys() <= known:
                continue
            row, cards = parsed
            combos.append(row)
            uses += [
                {"combo_id": row["id"], "oracle_id": oracle_id, "quantity": quantity}
                for oracle_id, quantity in cards.items()
            ]
        session.execute(delete(Combo))
        for chunk in batched(combos):
            session.execute(insert(table_of(Combo)), chunk)
        for chunk in batched(uses):
            session.execute(insert(table_of(ComboCard)), chunk)
    return len(combos)


def sync_combos(session_factory: sessionmaker[Session], force: bool = False) -> int | None:
    """Carrega o snapshot mais recente do Spellbook se ele for novo (ou com `force`, depois de
    uma recarga das cartas). `None` quando não há o que fazer."""
    with session_factory() as session:
        run = session.scalars(
            select(IngestionRun)
            .where(
                IngestionRun.source == SOURCE,
                IngestionRun.dataset == DATASET,
                IngestionRun.status == RunStatus.SUCCESS,
                IngestionRun.path.is_not(None),
            )
            .order_by(IngestionRun.updated_at.desc(), IngestionRun.id.desc())
            .limit(1)
        ).first()
        empty = session.scalar(select(func.count()).select_from(Combo)) == 0
    if run is None or not (force or empty or run.loaded_at is None):
        return None
    path = Path(run.path or "")
    if not path.is_file():
        return None
    count = load_combos(session_factory, path)
    with session_factory.begin() as session:
        session.execute(
            update(IngestionRun)
            .where(IngestionRun.id == run.id)
            .values(loaded_at=datetime.now(UTC))
        )
    return count


def combos_with(session: Session, oracle_ids: Collection[uuid.UUID]) -> list[ComboInfo] | None:
    """Combos cujas cartas estão todas em `oracle_ids`. `None` se não há combos carregados."""
    if session.scalar(select(Combo.id).limit(1)) is None:
        return None
    ids = list(oracle_ids)
    candidates = select(ComboCard.combo_id).where(ComboCard.oracle_id.in_(ids)).distinct()
    complete = (
        select(ComboCard.combo_id)
        .where(ComboCard.combo_id.in_(candidates))
        .group_by(ComboCard.combo_id)
        .having(func.bool_and(ComboCard.oracle_id.in_(ids)))
    )
    cards: dict[str, set[uuid.UUID]] = {}
    produces: dict[str, tuple[str, ...]] = {}
    for combo_id, oracle_id, names in session.execute(
        select(ComboCard.combo_id, ComboCard.oracle_id, Combo.produces)
        .join(Combo, Combo.id == ComboCard.combo_id)
        .where(ComboCard.combo_id.in_(complete))
        .order_by(ComboCard.combo_id)
    ):
        cards.setdefault(combo_id, set()).add(oracle_id)
        produces[combo_id] = tuple(names)
    return [ComboInfo(key, frozenset(value), produces[key]) for key, value in cards.items()]


def two_card_combo_names(combos: Iterable[ComboInfo], names: Mapping[uuid.UUID, str]) -> list[str]:
    pairs = {
        " + ".join(sorted(names[oracle_id] for oracle_id in combo.cards))
        for combo in combos
        if len(combo.cards) == 2
    }
    return sorted(pairs)


def two_card_combos(session: Session) -> list[ComboInfo]:
    """Todos os combos de duas cartas distintas (R17), para o construtor respeitar o bracket."""
    cards: dict[str, set[uuid.UUID]] = {}
    produces: dict[str, tuple[str, ...]] = {}
    for combo_id, oracle_id, names in session.execute(
        select(ComboCard.combo_id, ComboCard.oracle_id, Combo.produces)
        .join(Combo, Combo.id == ComboCard.combo_id)
        .where(Combo.card_count == 2)
        .order_by(ComboCard.combo_id, ComboCard.oracle_id)
    ):
        cards.setdefault(combo_id, set()).add(oracle_id)
        produces[combo_id] = tuple(names)
    return [
        ComboInfo(key, frozenset(value), produces[key])
        for key, value in cards.items()
        if len(value) == 2
    ]
