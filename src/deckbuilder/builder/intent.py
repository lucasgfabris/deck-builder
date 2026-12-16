"""R20: ideia em texto livre → `DeckSpec`, sem LLM (D24).

Lê, nesta ordem, nomes de carta, bracket, cores, e temas e funções pelos nomes da ontologia.
Sem nenhum tema reconhecido, o deck se monta em volta do comandante."""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from deckbuilder.builder.spec import DeckSpec, ThemeWeight
from deckbuilder.db.models import Card, CardFace, CardTag, Tag
from deckbuilder.enrich.ontology import ANY_TRIBE, KEYWORD, Ontology
from deckbuilder.enrich.service import pool_filter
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
MIN_TAG_CARDS = 15
TAG = "tag:"
# Tags de ciclo de coleção, de ódio e de errata não descrevem estratégia.
_TAG_NOISE = ("cycle-", "hate-", "type-errata", "keyword-errata", "breaks-", "art-", "flavor-")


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
    for name, aliases in ontology.keywords.items():
        for term in (name, *aliases):
            terms[fold(term)] = f"{KEYWORD}{name}"
    for term in ("tribal", "tribo", "tribais"):
        terms[term] = ANY_TRIBE
    for name, theme in ontology.themes.items():
        for term in (name.replace("_", " "), theme.label, *theme.aliases):
            terms[fold(term)] = name
    return terms


# Palavras que não pedem nada: ficam fora do aviso de "não reconhecido".
_FILLER = frozenset(
    [
        "deck",
        "usar",
        "usando",
        "decks",
        "com",
        "sem",
        "para",
        "pra",
        "por",
        "uma",
        "umas",
        "uns",
        "foco",
        "focado",
        "focada",
        "focando",
        "estrategia",
        "estrategias",
        "quero",
        "queria",
        "gostaria",
        "tipo",
        "muito",
        "muitos",
        "muitas",
        "mais",
        "menos",
        "algo",
        "coisa",
        "coisas",
        "cheio",
        "cheia",
        "monte",
        "montar",
        "comandante",
        "commander",
        "cartas",
        "carta",
        "cores",
        "mono",
        "with",
        "focus",
        "strategy",
        "lots",
        "some",
        "around",
        "build",
        "built",
        "tema",
        "temas",
        "mecanica",
        "mecanicas",
        "forte",
        "fortes",
        "jogar",
        "jogo",
        "mesa",
        "oponentes",
        "oponente",
        "criaturas",
        "criatura",
        "creatures",
        "creature",
        "bracket",
        "nivel",
        "contra",
        "sobre",
        "junto",
        "todo",
        "toda",
        "todos",
        "todas",
        "alguns",
        "algumas",
        "fazer",
        "ganha",
        "ganhar",
        "ganhando",
        "vencer",
        "usando",
        "baseado",
        "base",
        "estilo",
        "bastante",
        "varios",
        "varias",
        "geral",
        "principal",
        "principalmente",
        "tambem",
        "bem",
    ]
)


# Infinitivo → formas comuns: "provocar" → provoca, provocam, provocando, provocou...
_VERB_ENDINGS = {
    "ar": ("a", "am", "ando", "ou", "aram", "e", "em"),
    "er": ("e", "em", "endo", "eu", "eram"),
    "ir": ("e", "em", "indo", "iu", "iram"),
}
_MIN_STEM = 3


def with_verb_forms(terms: Mapping[str, str]) -> dict[str, str]:
    """Junta as formas conjugadas do verbo que abre cada termo; um termo que já existe ganha."""
    extra: dict[str, str] = {}
    for term, key in terms.items():
        first, _, tail = term.partition(" ")
        stem, ending = first[:-2], first[-2:]
        if ending not in _VERB_ENDINGS or len(stem) < _MIN_STEM or not stem.isalpha():
            continue
        for suffix in _VERB_ENDINGS[ending]:
            form = f"{stem}{suffix} {tail}".strip()
            extra.setdefault(form, key)
    return {**extra, **terms}


def unrecognized(text: str, terms: dict[str, str]) -> list[str]:
    """Palavras de 4 letras ou mais que não casaram com nada nem são de ligação."""
    rest = text
    for term in sorted({*terms, *GUILDS, *COLOR_WORDS}, key=len, reverse=True):
        rest = re.sub(rf"(?<![\w+]){re.escape(term)}(?!\w)", " ", rest)
    rest = _BRACKET.sub(" ", rest)
    words = re.findall(r"[a-z]{4,}", rest)
    return list(dict.fromkeys(word for word in words if word not in _FILLER))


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


def match_tags(words: Sequence[str], tag_terms: Mapping[str, str]) -> list[tuple[str, str]]:
    """Pares de palavras seguidas primeiro ("sacrifice outlet"), depois palavras soltas."""
    found: list[tuple[str, str]] = []
    used: set[int] = set()
    for size in (2, 1):
        for start in range(len(words) - size + 1):
            span = range(start, start + size)
            if used & set(span):
                continue
            term = " ".join(words[start : start + size])
            if slug := tag_terms.get(term):
                found.append((term, slug))
                used |= set(span)
    return found


def load_tag_terms(session: Session, minimum: int = MIN_TAG_CARDS) -> dict[str, str]:
    """Oracle Tags com pelo menos `minimum` cartas no pool: "sacrifice outlet" → slug."""
    rows = session.execute(
        select(Tag.slug)
        .join(CardTag, CardTag.tag_id == Tag.id)
        .join(Card, Card.oracle_id == CardTag.oracle_id)
        .where(Tag.type == "oracle", *pool_filter())
        .group_by(Tag.slug)
        .having(func.count() >= minimum)
    ).scalars()
    terms: dict[str, str] = {}
    for slug in sorted(rows):
        if slug.startswith(_TAG_NOISE):
            continue
        terms.setdefault(slug.replace("-", " "), slug)
    return terms


def parse_idea(
    idea: str,
    ontology: Ontology,
    tribes: Sequence[str],
    book: NameBook,
    default_bracket: int = 3,
    tag_terms: Mapping[str, str] | None = None,
) -> DeckSpec:
    terms = with_verb_forms(vocabulary_terms(ontology, tribes))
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
    # "tribal de elfos": a tribo citada já resolve o "tribal".
    if any(t.theme.startswith("tribal:") and t.theme != ANY_TRIBE for t in spec.themes):
        spec.themes = [t for t in spec.themes if t.theme != ANY_TRIBE]
    leftover = unrecognized(rest, terms)
    if tag_terms and leftover:
        # Rede de segurança: termo em inglês que é nome de uma Oracle Tag vira tema na hora.
        tag_hits = match_tags(leftover, tag_terms)
        for word, slug in tag_hits:
            spec.themes.append(ThemeWeight(theme=f"{TAG}{slug}"))
            spec.notes.append(f"'{word}' não é tema da ontologia; usada a tag do Scryfall {slug}.")
        used = {part for word, _ in tag_hits for part in word.split()}
        leftover = [word for word in leftover if word not in used]
    if leftover:
        spec.ignored = leftover
        spec.notes.append(f"Não reconhecido na ideia (ignorado): {', '.join(leftover)}.")

    if not spec.themes:
        spec.notes.append(
            "Nenhum tema reconhecido na ideia; o deck se monta em volta do comandante."
        )
    return spec
