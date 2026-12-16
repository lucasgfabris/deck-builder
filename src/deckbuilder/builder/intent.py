"""R20: ideia em texto livre → `DeckSpec`, sem LLM (D24).

Lê, nesta ordem, nomes de carta, bracket, cores, e temas e funções pelos nomes da ontologia.
Sem nenhum tema reconhecido, usa os mais próximos pela busca semântica."""

import math
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from deckbuilder.builder.spec import DeckSpec, ThemeWeight
from deckbuilder.db.models import Card, CardFace
from deckbuilder.enrich.ontology import Ontology
from deckbuilder.enrich.service import pool_filter
from deckbuilder.index.embedder import Embedder
from deckbuilder.normalize.colors import COLOR_BITS, to_mask

GUILDS = {
    "azorius": "WU", "dimir": "UB", "rakdos": "BR", "gruul": "RG", "selesnya": "GW",
    "orzhov": "WB", "izzet": "UR", "golgari": "BG", "boros": "RW", "simic": "GU",
    "bant": "GWU", "esper": "WUB", "grixis": "UBR", "jund": "BRG", "naya": "RGW",
    "abzan": "WBG", "jeskai": "URW", "sultai": "BGU", "mardu": "RWB", "temur": "GUR",
    "cinco cores": "WUBRG", "5 cores": "WUBRG", "five color": "WUBRG", "five-color": "WUBRG",
}  # fmt: skip
COLOR_WORDS = {
    "branco": "W", "branca": "W", "white": "W", "azul": "U", "blue": "U",
    "preto": "B", "preta": "B", "negro": "B", "black": "B",
    "vermelho": "R", "vermelha": "R", "red": "R", "verde": "G", "green": "G",
}  # fmt: skip
# Palavras que, antes de um nome de carta ou tema, dizem para deixá-lo de fora.
_NEGATION = re.compile(
    r"\b(?:sem|nada de|nao quero|exclua|excluir|tire|no|without)\s+(?:(?:o|a|os|as)\s+)?[\"“]?$"
)
# Em português "no" é "em + o"; só vale como negação inglesa quando colado ao termo.
_BRACKET = re.compile(r"\b(?:bracket|nivel)\s*(\d)\b")
_QUOTED = re.compile(r"[\"“]([^\"”]+)[\"”]")
_TOKEN = re.compile(r"[\w'+/-]+|,")
MAX_NAME_WORDS = 8


def fold(text: str) -> str:
    """Minúsculas e sem acentos, para casar "proteção" com "protecao"."""
    decomposed = unicodedata.normalize("NFKD", text.lower().replace("\u2019", "'"))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


@dataclass(frozen=True)
class NameEntry:
    name: str
    legendary: bool
    commander: bool
    popularity: int


class NameBook:
    """Nomes de carta do pool, pelo nome inteiro, pelo da face da frente e pelo nome curto."""

    def __init__(self, entries: Sequence[tuple[NameEntry, str | None]]) -> None:
        self.by_name: dict[str, NameEntry] = {}
        self.by_short: dict[str, NameEntry] = {}
        ordered = sorted(entries, key=lambda item: (item[0].popularity, item[0].name))
        for entry, front in ordered:
            for name in (entry.name, front):
                if name:
                    self.by_name.setdefault(fold(name), entry)
            if entry.commander and entry.legendary:
                short = re.split(r",| the | of ", front or entry.name)[0]
                self.by_short.setdefault(fold(short), entry)

    @classmethod
    def load(cls, session: Session) -> "NameBook":
        fronts = {
            oracle_id: name
            for oracle_id, name in session.execute(
                select(CardFace.oracle_id, CardFace.name).where(CardFace.face_index == 0)
            )
        }
        rows = session.execute(
            select(
                Card.oracle_id,
                Card.name,
                Card.is_legendary,
                Card.can_be_commander,
                Card.edhrec_rank,
            ).where(*pool_filter())
        )
        return cls(
            [
                (NameEntry(name, legendary, commander, rank or 10**9), fronts.get(oracle_id))
                for oracle_id, name, legendary, commander, rank in rows
            ]
        )


@dataclass(frozen=True)
class Mention:
    entry: NameEntry
    negated: bool
    as_commander: bool


def find_names(idea: str, book: NameBook, reserved: set[str]) -> tuple[list[Mention], str]:
    """Cartas citadas e o texto que sobra. Nome de uma palavra só vale entre aspas ou depois de
    "comandante"; `reserved` são termos da ontologia, que nunca viram carta."""
    folded = fold(idea)
    mentions: list[Mention] = []
    taken: list[tuple[int, int]] = []

    def add(entry: NameEntry, start: int, end: int) -> None:
        before = folded[max(0, start - 30) : start]
        mentions.append(
            Mention(
                entry,
                negated=bool(_NEGATION.search(before)),
                as_commander=bool(re.search(r"\b(?:comandante|commander)\b[^,.]{0,12}$", before)),
            )
        )
        taken.append((start, end))

    def free(start: int, end: int) -> bool:
        return all(end <= left or start >= right for left, right in taken)

    for match in _QUOTED.finditer(folded):
        name = match[1].strip()
        entry = book.by_name.get(name) or book.by_short.get(name)
        if entry:
            add(entry, match.start(), match.end())

    tokens = list(_TOKEN.finditer(folded))
    for size in range(MAX_NAME_WORDS, 1, -1):
        for first in range(len(tokens) - size + 1):
            start, end = tokens[first].start(), tokens[first + size - 1].end()
            name = folded[start:end].strip(" ,")
            entry = book.by_name.get(name)
            if entry and " " in name and name not in reserved and free(start, end):
                add(entry, start, end)

    for match in re.finditer(r"\b(?:comandante|commander)\s+(?:(?:o|a|e)\s+)?([\w'-]+)", folded):
        name = match[1]
        entry = book.by_short.get(name) or book.by_name.get(name)
        if entry and entry.commander and name not in reserved and free(*match.span(1)):
            add(entry, *match.span(1))

    rest = folded
    for start, end in sorted(taken, reverse=True):
        rest = rest[:start] + " " + rest[end:]
    return mentions, rest


def parse_colors(text: str) -> int | None:
    folded = fold(text)
    if re.search(r"\b(?:incolor|colorless)\b", folded):
        return 0
    letters: set[str] = set()
    for name, colors in GUILDS.items():
        if re.search(rf"\b{name}\b", folded):
            letters.update(colors)
    for word, color in COLOR_WORDS.items():
        if re.search(rf"\b{word}\b", folded):
            letters.add(color)
    return to_mask(letters) if letters else None


def parse_color_option(value: str) -> int:
    """`--colors WUB`, `--colors mardu` ou `--colors C` (incolor)."""
    letters = value.upper()
    if letters and all(letter in COLOR_BITS for letter in letters):
        return to_mask(letters) & 0b11111
    mask = parse_colors(value)
    if mask is None:
        raise ValueError(f"cores não reconhecidas: {value}")
    return mask


def vocabulary_terms(ontology: Ontology, tribes: Sequence[str]) -> dict[str, str]:
    """Termo (sem acento) → tema, função (`role:<nome>`) ou tribo (`tribal:<Tipo>`)."""
    terms: dict[str, str] = {}
    for name, role in ontology.roles.items():
        for term in (name.replace("_", " "), role.label, *role.aliases):
            terms[fold(term)] = f"role:{name}"
    for tribe in tribes:
        plural = ontology.tribal.plurals.get(tribe, f"{tribe}s")
        for term in (tribe, plural, *ontology.tribal.aliases.get(tribe, ())):
            terms[fold(term)] = f"tribal:{tribe}"
    for name, theme in ontology.themes.items():
        for term in (name.replace("_", " "), theme.label, *theme.aliases):
            terms[fold(term)] = name
    return terms


def match_terms(text: str, terms: dict[str, str]) -> tuple[list[str], list[str]]:
    """(achados na ordem do texto, negados). O termo mais longo ganha o trecho."""
    found: list[tuple[int, str, bool]] = []
    taken: list[tuple[int, int]] = []
    for term in sorted(terms, key=lambda item: (-len(item), item)):
        for match in re.finditer(rf"(?<![\w+]){re.escape(term)}(?!\w)", text):
            start, end = match.span()
            if all(end <= left or start >= right for left, right in taken):
                taken.append((start, end))
                negated = bool(_NEGATION.search(text[max(0, start - 20) : start]))
                found.append((start, terms[term], negated))
    ordered = sorted(found)
    wanted = list(dict.fromkeys(key for _, key, negated in ordered if not negated))
    unwanted = list(dict.fromkeys(key for _, key, negated in ordered if negated))
    return wanted, unwanted


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def nearest_themes(
    text: str, ontology: Ontology, embedder: Embedder, limit: int = 2
) -> list[tuple[str, float]]:
    """Temas cuja descrição fica mais perto da ideia."""
    names = sorted(ontology.themes)
    documents = embedder.embed_documents(
        [
            f"{ontology.themes[name].label}: {ontology.themes[name].description} "
            f"{', '.join(ontology.themes[name].aliases)}"
            for name in names
        ]
    )
    query = embedder.embed_query(text)
    scored = [(name, _cosine(query, vector)) for name, vector in zip(names, documents, strict=True)]
    return sorted(scored, key=lambda item: (-item[1], item[0]))[:limit]


def parse_idea(
    idea: str,
    ontology: Ontology,
    tribes: Sequence[str],
    book: NameBook,
    embedder: Embedder | None = None,
    default_bracket: int = 3,
) -> DeckSpec:
    terms = vocabulary_terms(ontology, tribes)
    mentions, rest = find_names(idea, book, set(terms) | set(GUILDS) | set(COLOR_WORDS))
    spec = DeckSpec(idea=idea, bracket=default_bracket, colors=parse_colors(rest))

    for mention in mentions:
        entry = mention.entry
        is_commander = entry.commander and (mention.as_commander or entry.legendary)
        if mention.negated:
            spec.exclude.append(entry.name)
        elif is_commander and len(spec.commanders) < 2:
            spec.commanders.append(entry.name)
        else:
            spec.include.append(entry.name)

    if found := _BRACKET.search(rest):
        spec.bracket = int(found[1])

    wanted, unwanted = match_terms(rest, terms)
    spec.themes = [ThemeWeight(theme=key) for key in wanted if not key.startswith("role:")]
    spec.roles = [key.removeprefix("role:") for key in wanted if key.startswith("role:")]
    if unwanted:
        spec.notes.append(f"Pedido para evitar: {', '.join(unwanted)}.")

    if not spec.themes and embedder and rest.strip(" ,."):
        near = nearest_themes(idea, ontology, embedder)
        spec.themes = [ThemeWeight(theme=name, weight=0.6) for name, _ in near]
        if near:
            labels = ", ".join(ontology.themes[name].label for name, _ in near)
            spec.notes.append(
                f"Nenhum tema citado pelo nome; escolhidos os mais próximos da ideia: {labels}."
            )
    return spec
