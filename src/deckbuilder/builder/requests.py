"""O que a ideia pediu, tema por tema, com a meta de cartas e a regra de quem conta.

Mecânica pedida junto de uma tribo ("vampiros com trample") só conta quando chega à tribo:
carta que dá a mecânica ao time ou à tribo, equipamento ou aura que dá, ou membro da tribo que já
tem a mecânica. Um elfo com trample não ajuda um deck de vampiros com trample."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from deckbuilder.builder.candidates import Candidate
from deckbuilder.enrich.extractor import EQUIP, GRANT, HAS, TEAM
from deckbuilder.enrich.ontology import ANY_TRIBE, KEYWORD, TAG, TRIBAL

TRIBAL_KIND = "tribal"
KEYWORD_KIND = "keyword"
SOURCES_KIND = "keyword_sources"
THEME_KIND = "theme"
DEFAULT_TARGETS = {TRIBAL_KIND: 25, KEYWORD_KIND: 8, SOURCES_KIND: 3, THEME_KIND: 15}
SOURCES = "#fontes"  # sufixo do pedido de fontes: keyword:Trample#fontes

# Categorias de uma carta que serve a uma mecânica pedida, na ordem do relatório.
GIVES_TEAM = "dá ao time"
GIVES_TRIBE = "dá à tribo"
GIVES_EQUIP = "equipamento ou aura"
MEMBER = "da tribo e já tem"
HAS_IT = "tem a mecânica"
PAYOFF = "ganha com a mecânica"
CATEGORIES = (GIVES_TEAM, GIVES_TRIBE, GIVES_EQUIP, MEMBER, HAS_IT, PAYOFF)


@dataclass(frozen=True)
class Request:
    theme: str
    kind: str
    target: int
    subject: str | None = None  # tribo que a mecânica precisa alcançar

    @property
    def keyword(self) -> str:
        return self.theme.removeprefix(KEYWORD).removesuffix(SOURCES)


def in_theme(card: Candidate, theme: str) -> bool:
    """Fornece ou consome o tema; um tema `tag:` vale pela Oracle Tag da carta."""
    if theme.startswith(TAG):
        return theme.removeprefix(TAG) in card.card.tags
    return theme in card.themes.provides | card.themes.consumes


def kind_of(theme: str) -> str:
    if theme.startswith(TRIBAL):
        return TRIBAL_KIND
    if theme.startswith(KEYWORD):
        return KEYWORD_KIND
    return THEME_KIND


def build_requests(themes: Sequence[str], targets: Mapping[str, int]) -> list[Request]:
    """Uma mecânica pedida com uma tribo (que não seja a genérica) passa a mirar essa tribo."""
    tribes = [t.removeprefix(TRIBAL) for t in themes if t.startswith(TRIBAL) and t != ANY_TRIBE]
    subject = tribes[0] if tribes else None
    found = []
    for theme in dict.fromkeys(themes):
        kind = kind_of(theme)
        target = targets.get(kind, DEFAULT_TARGETS[kind])
        found.append(Request(theme, kind, target, subject if kind == KEYWORD_KIND else None))
        if kind == KEYWORD_KIND and subject:
            # Com tribo, a mecânica precisa de quem a dê à tribo, não só de membros que já têm.
            sources = targets.get(SOURCES_KIND, DEFAULT_TARGETS[SOURCES_KIND])
            found.append(Request(f"{theme}{SOURCES}", SOURCES_KIND, sources, subject))
    return found


def category(card: Candidate, request: Request) -> str | None:
    """Como a carta serve ao pedido, ou `None` se não serve."""
    provides, consumes = card.themes.provides, card.themes.consumes
    if request.kind == TRIBAL_KIND:
        if request.theme == ANY_TRIBE:
            tribal = [t for t in provides | consumes if t.startswith(TRIBAL)]
            return "tribal" if tribal else None
        return "tribal" if request.theme in provides | consumes else None
    if request.kind == THEME_KIND:
        return "tema" if in_theme(card, request.theme) else None
    keyword = request.keyword
    if request.kind == SOURCES_KIND:
        found = category(card, Request(f"{KEYWORD}{keyword}", KEYWORD_KIND, 0, request.subject))
        return found if found in (GIVES_TEAM, GIVES_TRIBE, GIVES_EQUIP) else None
    if f"{GRANT}{keyword}:{TEAM}" in provides:
        return GIVES_TEAM
    if request.subject and f"{GRANT}{keyword}:{request.subject}" in provides:
        return GIVES_TRIBE
    if f"{GRANT}{keyword}:{EQUIP}" in provides:
        return GIVES_EQUIP
    if f"{HAS}{keyword}" in provides:
        if request.subject is None:
            return HAS_IT
        if f"{TRIBAL}{request.subject}" in provides and "Creature" in card.card.types:
            return MEMBER
        return None
    if request.subject is None and request.theme in consumes:
        return PAYOFF
    return None


# Quanto a carta vale para a meta: dar a mecânica ao time ou à tribo alcança todas as criaturas
# de uma vez; equipamento ou aura, uma por vez; o membro que já tem, só ele mesmo.
CATEGORY_VALUE = {GIVES_TEAM: 1.5, GIVES_TRIBE: 1.5, GIVES_EQUIP: 1.0, MEMBER: 0.6}


def value(card: Candidate, request: Request) -> float:
    found = category(card, request)
    return 0.0 if found is None else CATEGORY_VALUE.get(found, 1.0)


def serves(card: Candidate, request: Request) -> bool:
    return category(card, request) is not None
