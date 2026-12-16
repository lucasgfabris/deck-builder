import re
from dataclasses import dataclass
from enum import StrEnum

from deckbuilder.normalize.type_line import TypeLine


class PartnerKind(StrEnum):
    PARTNER = "partner"
    PARTNER_WITH = "partner_with"
    PARTNER_GROUP = "partner_group"
    CHOOSE_BACKGROUND = "choose_background"
    BACKGROUND = "background"
    DOCTORS_COMPANION = "doctors_companion"
    DOCTOR = "doctor"


@dataclass(frozen=True)
class Partner:
    kind: PartnerKind | None = None
    value: str | None = None


_PARTNER_LINE = re.compile(
    r"^Partner(?:—(?P<group>[^\n(]+?)| with (?P<with>[^\n(]+?))?\s*(?:\(|$)", re.MULTILINE
)
_FRIENDS_FOREVER = re.compile(r"^Friends forever\s*(?:\(|$)", re.MULTILINE)
_CHOOSE_BACKGROUND = re.compile(r"^Choose a Background\s*(?:\(|$)", re.MULTILINE | re.IGNORECASE)
_DOCTORS_COMPANION = re.compile(r"^Doctor's companion\s*(?:\(|$)", re.MULTILINE)


def detect_partner(oracle_text: str, front: TypeLine) -> Partner:
    """R11: tipo de par de comandantes que a carta aceita."""
    match = _PARTNER_LINE.search(oracle_text)
    if match:
        if match["group"]:
            return Partner(PartnerKind.PARTNER_GROUP, match["group"].strip())
        if match["with"]:
            return Partner(PartnerKind.PARTNER_WITH, match["with"].strip())
        return Partner(PartnerKind.PARTNER)
    if _FRIENDS_FOREVER.search(oracle_text):
        return Partner(PartnerKind.PARTNER_GROUP, "Friends forever")
    if _CHOOSE_BACKGROUND.search(oracle_text):
        return Partner(PartnerKind.CHOOSE_BACKGROUND)
    if _DOCTORS_COMPANION.search(oracle_text):
        return Partner(PartnerKind.DOCTORS_COMPANION)
    if "Background" in front.subtypes:
        return Partner(PartnerKind.BACKGROUND)
    if "Time Lord" in front.subtypes and "Doctor" in front.subtypes:
        return Partner(PartnerKind.DOCTOR)
    return Partner()
