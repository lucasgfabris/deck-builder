import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import orjson

from deckbuilder.normalize.colors import to_mask
from deckbuilder.normalize.deck_limit import deck_limit
from deckbuilder.normalize.partner import detect_partner
from deckbuilder.normalize.scryfall_models import ScryfallCard, ScryfallFace
from deckbuilder.normalize.type_line import TypeLine, parse_type_line

FACE_SEPARATOR = "\n//\n"
NON_DECK_TYPES = frozenset({"Stickers"})
COMMANDER_VEHICLE_SUBTYPES = frozenset({"Vehicle", "Spacecraft"})
_COMMANDER_TEXT = re.compile(r"can be your commander", re.IGNORECASE)
_CREATURE_OFF_BATTLEFIELD = re.compile(
    r"isn't on the battlefield, it's an? [^.]*\bcreature\b", re.IGNORECASE
)


@dataclass(frozen=True)
class CardRecord:
    card: dict[str, Any]
    faces: list[dict[str, Any]]
    keywords: list[str]
    types: list[dict[str, Any]]


def faces_of(card: ScryfallCard) -> list[ScryfallFace]:
    """Sempre ao menos uma face: carta de uma face vira a face 0 com os campos do topo."""
    if card.card_faces:
        return card.card_faces
    return [
        ScryfallFace(
            name=card.name,
            mana_cost=card.mana_cost or "",
            type_line=card.type_line,
            oracle_text=card.oracle_text,
            colors=card.colors,
            power=card.power,
            toughness=card.toughness,
            loyalty=card.loyalty,
            defense=card.defense,
        )
    ]


def normalize_card(card: ScryfallCard, raw: dict[str, Any], loaded_at: datetime) -> CardRecord:
    """R8: texto de todas as faces; tipo, custo e elegibilidade pela face da frente."""
    oracle_id = card.resolved_oracle_id
    faces = faces_of(card)
    face_type_lines = [face.type_line or card.type_line or "" for face in faces]
    front = parse_type_line(face_type_lines[0])
    text = FACE_SEPARATOR.join(face.oracle_text or "" for face in faces)
    colors = card.colors
    if colors is None:
        colors = sorted({color for face in faces for color in face.colors or ()})

    partner = detect_partner(text, front)
    is_legendary = "Legendary" in front.supertypes
    is_deck_card = not _is_meld_result(card) and not NON_DECK_TYPES & set(front.types)
    can_be_commander = is_deck_card and _can_be_commander(front, faces[0], text)

    row = {
        "oracle_id": oracle_id,
        "name": card.name,
        "layout": card.layout,
        "type_line": card.type_line or " // ".join(face_type_lines),
        "mana_cost": (
            card.mana_cost
            if card.mana_cost is not None
            else " // ".join(face.mana_cost for face in faces)
        ),
        "cmc": card.cmc,
        "oracle_text_full": text,
        "color_identity_mask": to_mask(card.color_identity),
        "colors_mask": to_mask(colors),
        "produced_mana_mask": to_mask(card.produced_mana),
        "is_legendary": is_legendary,
        "is_creature": "Creature" in front.types,
        "is_basic": "Basic" in front.supertypes,
        "is_deck_card": is_deck_card,
        "can_be_commander": can_be_commander,
        "partner_kind": partner.kind.value if partner.kind else None,
        "partner_value": partner.value,
        "partner_with_oracle_id": None,
        "deck_limit": deck_limit(text),
        "commander_legality": card.legalities.get("commander", "not_legal"),
        "game_changer": bool(card.game_changer),
        "game_changer_category": card.game_changer_category,
        "edhrec_rank": card.edhrec_rank,
        "content_hash": content_hash(card, faces, text),
        "raw": raw,
        "loaded_at": loaded_at,
    }
    face_rows = [
        {
            "oracle_id": oracle_id,
            "face_index": index,
            "name": face.name,
            "mana_cost": face.mana_cost,
            "type_line": face_type_lines[index],
            "oracle_text": face.oracle_text or "",
            "colors_mask": to_mask(face.colors),
            "power": face.power,
            "toughness": face.toughness,
            "loyalty": face.loyalty,
            "defense": face.defense,
        }
        for index, face in enumerate(faces)
    ]
    type_rows = [
        {"oracle_id": oracle_id, "face_index": index, "kind": kind, "value": value}
        for index, line in enumerate(face_type_lines)
        for kind, values in _type_parts(line)
        for value in dict.fromkeys(values)
    ]
    return CardRecord(
        card=row,
        faces=face_rows,
        keywords=sorted(set(card.keywords)),
        types=type_rows,
    )


def _can_be_commander(front: TypeLine, front_face: ScryfallFace, text: str) -> bool:
    """R10: criatura lendária; Vehicle ou Spacecraft lendário com P/T; lendária que é
    criatura fora do campo (Grist); ou texto "can be your commander"."""
    if _COMMANDER_TEXT.search(text):
        return True
    if "Legendary" not in front.supertypes:
        return False
    if "Creature" in front.types:
        return True
    if COMMANDER_VEHICLE_SUBTYPES & set(front.subtypes) and front_face.power is not None:
        return True
    return bool(_CREATURE_OFF_BATTLEFIELD.search(front_face.oracle_text or ""))


def _is_meld_result(card: ScryfallCard) -> bool:
    return any(
        part.component == "meld_result" and part.name == card.name for part in card.all_parts or ()
    )


def content_hash(card: ScryfallCard, faces: list[ScryfallFace], text: str) -> str:
    """R6: só campos de jogo. Legalidade, preço e popularidade ficam de fora."""
    payload = {
        "name": card.name,
        "layout": card.layout,
        "mana_cost": card.mana_cost,
        "cmc": card.cmc,
        "type_line": card.type_line,
        "oracle_text": text,
        "colors": card.colors,
        "color_identity": card.color_identity,
        "color_indicator": card.color_indicator,
        "keywords": sorted(card.keywords),
        "produced_mana": card.produced_mana,
        "power": card.power,
        "toughness": card.toughness,
        "loyalty": card.loyalty,
        "defense": card.defense,
        "faces": [face.model_dump(mode="json", exclude={"oracle_id"}) for face in faces],
    }
    return hashlib.sha256(orjson.dumps(payload, option=orjson.OPT_SORT_KEYS)).hexdigest()


def _type_parts(line: str) -> list[tuple[str, tuple[str, ...]]]:
    parsed = parse_type_line(line)
    return [("super", parsed.supertypes), ("type", parsed.types), ("sub", parsed.subtypes)]
