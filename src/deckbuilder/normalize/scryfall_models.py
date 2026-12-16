import uuid
from collections.abc import Sequence
from datetime import date

from pydantic import BaseModel


class ScryfallFace(BaseModel):
    name: str
    mana_cost: str = ""
    type_line: str | None = None
    oracle_text: str | None = None
    colors: list[str] | None = None
    power: str | None = None
    toughness: str | None = None
    loyalty: str | None = None
    defense: str | None = None
    oracle_id: uuid.UUID | None = None


class RelatedPart(BaseModel):
    name: str
    component: str


class ScryfallCard(BaseModel):
    id: uuid.UUID
    oracle_id: uuid.UUID | None = None
    name: str
    layout: str
    type_line: str | None = None
    mana_cost: str | None = None
    cmc: float = 0.0
    oracle_text: str | None = None
    colors: list[str] | None = None
    color_identity: list[str] = []
    color_indicator: list[str] | None = None
    keywords: list[str] = []
    produced_mana: list[str] | None = None
    power: str | None = None
    toughness: str | None = None
    loyalty: str | None = None
    defense: str | None = None
    legalities: dict[str, str] = {}
    game_changer: bool | None = None
    game_changer_category: str | None = None
    edhrec_rank: int | None = None
    card_faces: list[ScryfallFace] | None = None
    all_parts: list[RelatedPart] | None = None

    @property
    def resolved_oracle_id(self) -> uuid.UUID:
        return _resolve_oracle_id(self.oracle_id, self.card_faces, self.name)


class FaceOracleId(BaseModel):
    oracle_id: uuid.UUID | None = None


class PrintingGames(BaseModel):
    """Só o que a carga lê de cada impressão do `default_cards`."""

    name: str
    oracle_id: uuid.UUID | None = None
    card_faces: list[FaceOracleId] | None = None
    games: list[str] = []

    @property
    def resolved_oracle_id(self) -> uuid.UUID:
        return _resolve_oracle_id(self.oracle_id, self.card_faces, self.name)


def _resolve_oracle_id(
    oracle_id: uuid.UUID | None,
    faces: Sequence[ScryfallFace | FaceOracleId] | None,
    name: str,
) -> uuid.UUID:
    """`reversible_card` não tem `oracle_id` no topo: ele fica em cada face."""
    if oracle_id is not None:
        return oracle_id
    for face in faces or ():
        if face.oracle_id is not None:
            return face.oracle_id
    raise ValueError(f"carta sem oracle_id: {name}")


class ScryfallRuling(BaseModel):
    oracle_id: uuid.UUID
    source: str
    published_at: date
    comment: str


class Tagging(BaseModel):
    oracle_id: uuid.UUID | None = None
    weight: str
    annotation: str | None = None


class OracleTag(BaseModel):
    id: uuid.UUID
    slug: str
    label: str
    type: str
    description: str | None = None
    parent_ids: list[uuid.UUID] | None = None
    child_ids: list[uuid.UUID] | None = None
    aliases: list[str] | None = None
    taggings: list[Tagging] = []
