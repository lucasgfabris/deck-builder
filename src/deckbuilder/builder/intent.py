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
    # 4 cores: pelos Nephilim, com ou sem o resto do nome.
    "yore": "WUBR", "yore-tiller": "WUBR", "yore tiller": "WUBR",
    "glint": "UBRG", "glint-eye": "UBRG", "glint eye": "UBRG",
    "dune": "WBRG", "dune-brood": "WBRG", "dune brood": "WBRG",
    "ink": "WURG", "ink-treader": "WURG", "ink treader": "WURG",
    "witch": "WUBG", "witch-maw": "WUBG", "witch maw": "WUBG",
    "cinco cores": "WUBRG", "5 cores": "WUBRG", "five color": "WUBRG", "five-color": "WUBRG",
    "five colors": "WUBRG", "5 colors": "WUBRG", "5-color": "WUBRG", "5c": "WUBRG",
    "wubrg": "WUBRG", "rainbow": "WUBRG", "todas as cores": "WUBRG", "all colors": "WUBRG",
}  # fmt: skip
COLOR_WORDS = {
    "branco": "W", "branca": "W", "white": "W", "azul": "U", "blue": "U",
    "preto": "B", "preta": "B", "negro": "B", "black": "B",
    "vermelho": "R", "vermelha": "R", "red": "R", "verde": "G", "green": "G",
}  # fmt: skip
_COLOR_WORD = "|".join(sorted(COLOR_WORDS, key=len, reverse=True))
# "sem verde", "Esper sem azul", "without blue": a cor fica de fora. "No" só em inglês.
_NO_COLOR = re.compile(
    r"\b(?:sem|exceto|menos|fora|tirando|nao (?:usa|usar|use|joga|jogar|tem|quero)|without|"
    r"except|no(?= (?:white|blue|black|red|green)\b))\s+(?:(?:o|a|a cor|o)\s+)?"
    rf"(?P<colors>(?:{_COLOR_WORD})(?:\s*(?:,|e|nem|ou|and|or|nor)\s*(?:{_COLOR_WORD}))*)(?!\w)"
)
_NUMBERS = {"uma": 1, "um": 1, "duas": 2, "dois": 2, "tres": 3, "quatro": 4, "cinco": 5}
_NUMBERS |= {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_COUNT = re.compile(
    r"(?<![\w-])(?:(?P<n>[1-5]|uma|um|duas|dois|tres|quatro|cinco|one|two|three|four|five)"
    r"(?:\s*-?\s*(?:cores|cor|colors?|colored)|c)|(?P<mono>monocolor(?:ido|ed)?|mono-?color(?:ed)?))"
    r"(?![\w-])"
)
# Siglas no texto original, em maiúsculas: "UR", "W/U/B", "WUBR".
_ABBREVIATION = re.compile(r"(?<![\w/])([WUBRG](?:/?[WUBRG]){1,4})(?![\w/])")
# Palavras que, antes de um nome de carta ou tema, dizem para deixá-lo de fora.
_NEGATION = re.compile(
    r"\b(?:sem|nada de|nao quero|nao (?:usa|usar|use|joga|jogar|coloca|colocar)|exclua|excluir|"
    r"tire|evite|evitar|no|without|(?:don't|do not) (?:use|play|run|want))"
    r"\s+(?:(?:o|a|os|as)\s+)?[\"“]?$"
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

# Tipos de carta que o pedido pode limitar ("sem criaturas", "poucos artefatos").
CARD_TYPES = {
    "Creature": ("criaturas", "criatura", "creatures", "creature"),
    "Artifact": ("artefatos", "artefato", "artifacts", "artifact"),
    "Enchantment": ("encantamentos", "encantamento", "enchantments", "enchantment"),
    "Planeswalker": ("planeswalkers", "planeswalker"),
    "Instant": (
        "magicas instantaneas", "magica instantanea", "instantaneas", "instantanea", "instants",
        "instant",
    ),
    "Sorcery": ("feiticos", "feitico", "sorceries", "sorcery"),
    "Battle": ("batalhas", "batalha", "battles", "battle"),
}  # fmt: skip
TYPE_LABELS = {
    "Creature": "criaturas",
    "Artifact": "artefatos",
    "Enchantment": "encantamentos",
    "Planeswalker": "planeswalkers",
    "Instant": "mágicas instantâneas",
    "Sorcery": "feitiços",
    "Battle": "batalhas",
}
FEW = 10  # "poucas criaturas"
_TYPE_WORD = {fold_word: kind for kind, words in CARD_TYPES.items() for fold_word in words}
_TYPE_ALT = "|".join(sorted(map(re.escape, _TYPE_WORD), key=len, reverse=True))
_TYPE = rf"(?:(?:cartas?|cards?|spells?) (?:de |do tipo )?)?(?:{_TYPE_ALT})"
_ARTICLE = r"(?:(?:o|a|os|as|nenhum|nenhuma|any|uma|um)\s+)?"
# Em português "no" é "em + o" ("foco no artefato"): só vale antes de tipo em inglês.
_ENGLISH_TYPE = (
    "creatures?|artifacts?|enchantments?|planeswalkers?|instants?|sorcery|sorceries|battles?"
)
_NONE = re.compile(
    rf"\b(?:sem|nenhum|nenhuma|zero|nada de|no(?= (?:{_ENGLISH_TYPE})\b)|without|"
    r"nao (?:usa|usar|use|usando|tem|ter|tenha|quero|joga|jogar|coloca|colocar|bota|botar)|"
    r"(?:don't|do not|doesn't|does not) (?:use|play|run|have|want))"
    rf"\s+{_ARTICLE}(?P<type>{_TYPE})(?!\w)"
)
_LESS = re.compile(rf"\b(?P<type>{_TYPE_ALT})(?:less|-less)\b")  # "creatureless"
_FEW_RE = re.compile(rf"\b(?:poucas|poucos|pouca|pouco|few|low)\s+(?P<type>{_TYPE})(?!\w)")
_AT_MOST = re.compile(
    r"\b(?:no maximo|ate|maximo de|max|at most|up to|no more than)\s+(?P<n>\d{1,2})\s+"
    rf"(?P<type>{_TYPE})(?!\w)"
)
_ONLY = re.compile(
    rf"\b(?:so|apenas|somente|only)\s+(?:(?:com|de|with)\s+)?(?P<types>(?:{_TYPE_ALT})"
    rf"(?:\s*(?:,|e|ou|and|or)\s*(?:{_TYPE_ALT}))*)(?!\w)"
)
# Tipos que "só X" deixa de fora: os de mágica. Terreno nunca entra na conta.
SPELL_TYPES = (
    "Creature", "Artifact", "Enchantment", "Planeswalker", "Instant", "Sorcery", "Battle",
)  # fmt: skip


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


def _kinds(text: str) -> list[str]:
    """Tipos citados no trecho, na ordem: "cartas de criatura" → ["Creature"]."""
    return [_TYPE_WORD[found] for found in re.findall(rf"(?<!\w)(?:{_TYPE_ALT})(?!\w)", text)]


def parse_type_limits(text: str) -> tuple[dict[str, int], str]:
    """Limites por tipo de carta e o texto sem os trechos lidos. "Só X e Y" não apaga o trecho:
    "só feitiços e instantâneas" também pede o tema de mágicas instantâneas."""
    limits: dict[str, int] = {}

    def limit(kind: str, value: int) -> None:
        limits[kind] = min(limits.get(kind, value), value)

    rest = text
    for pattern, value in ((_NONE, 0), (_LESS, 0), (_FEW_RE, FEW), (_AT_MOST, None)):
        for match in pattern.finditer(text):
            amount = int(match["n"]) if value is None else value
            for kind in _kinds(match["type"]):
                limit(kind, amount)
            rest = rest.replace(match[0], " ")
    for match in _ONLY.finditer(rest):
        allowed = set(_kinds(match["types"]))
        for kind in SPELL_TYPES:
            if kind not in allowed:
                limit(kind, 0)
    return limits, rest


def type_limit_note(limits: Mapping[str, int]) -> str:
    parts = [
        f"sem {TYPE_LABELS[kind]}" if value == 0 else f"no máximo {value} {TYPE_LABELS[kind]}"
        for kind, value in sorted(limits.items(), key=lambda item: SPELL_TYPES.index(item[0]))
    ]
    return f"Tipos de carta: {', '.join(parts)} (o comandante não conta)."


@dataclass(frozen=True)
class ColorRequest:
    """Cores pedidas: a identidade exata, quantas cores e quais ficam de fora."""

    mask: int | None = None
    count: int | None = None
    excluded: int = 0


def read_colors(text: str, raw: str = "") -> ColorRequest:
    """`text` é a ideia sem acento; `raw`, o texto original, para as siglas em maiúsculas.

    "Sem verde" sozinho é o deck de quatro cores sem verde (Yore); junto de cores ("Esper sem
    azul"), tira a cor delas; "sem azul nem verde" só proíbe as duas."""
    folded = fold(text)
    out: set[str] = set()
    for match in _NO_COLOR.finditer(folded):
        out.update(COLOR_WORDS[word] for word in re.findall(_COLOR_WORD, match["colors"]))
        folded = folded.replace(match[0], " ")
    count = None
    for match in _COUNT.finditer(folded):
        count = 1 if match["mono"] else int(_NUMBERS.get(match["n"], match["n"] or 0))
    letters: set[str] = set()
    for name, colors in GUILDS.items():
        if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", folded):
            letters.update(colors)
    for word, color in COLOR_WORDS.items():
        if re.search(rf"\b{word}\b", folded):
            letters.add(color)
    for match in _ABBREVIATION.finditer(raw):
        found = match[1].replace("/", "")
        if len(set(found)) == len(found):
            letters.update(found)
    excluded = to_mask(out) if out else 0
    if not letters and re.search(r"\b(?:incolor|colorless)\b", folded):
        return ColorRequest(mask=0)
    if letters - out:
        return ColorRequest(mask=to_mask(letters - out), excluded=excluded)
    rest = [color for color in "WUBRG" if color not in out]
    # Uma cor de fora é o nome do deck de quatro cores; mais de uma só proíbe as cores.
    if count == 5 or (out and count == len(rest)) or (len(out) == 1 and count is None):
        return ColorRequest(mask=to_mask(rest), excluded=excluded)
    return ColorRequest(count=count, excluded=excluded)


def parse_colors(text: str, raw: str = "") -> int | None:
    return read_colors(text, raw).mask


_COLOR_NAMES = {"W": "branco", "U": "azul", "B": "preto", "R": "vermelho", "G": "verde"}


def color_note(colors: ColorRequest) -> str | None:
    """O que foi lido das cores quando não é só uma combinação dita pelo nome."""
    names = [_COLOR_NAMES[c] for c in "WUBRG" if colors.excluded & COLOR_BITS[c]]
    if colors.mask is None and colors.count:
        plural = "cor" if colors.count == 1 else "cores"
        without = f", sem {' nem '.join(names)}" if names else ""
        return f"Cores: {colors.count} {plural}{without}; o comandante decide quais."
    if names and colors.mask is None:
        return f"Cores: sem {' nem '.join(names)}; o comandante decide as outras."
    if names:
        kept = [_COLOR_NAMES[c] for c in "WUBRG" if (colors.mask or 0) & COLOR_BITS[c]]
        return f"Cores: sem {' nem '.join(names)}, então {', '.join(kept)}."
    return None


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
        "duas",
        "dois",
        "tres",
        "quatro",
        "cinco",
        "three",
        "four",
        "five",
        "color",
        "colors",
        "colored",
        "exceto",
        "tirando",
        "fora",
        "except",
        "without",
        "incolor",
        "colorless",
        "monocolor",
        "monocolorido",
        "monocolored",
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
    return list(
        dict.fromkeys(
            word
            for word in words
            if word not in _FILLER and not re.fullmatch(r"[wubrg]{2,5}", word)  # siglas: "WUBR"
        )
    )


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
    type_limits, rest = parse_type_limits(rest)
    colors = read_colors(rest, idea)
    spec = DeckSpec(
        idea=idea,
        bracket=default_bracket,
        colors=colors.mask,
        color_count=colors.count if colors.mask is None else None,
        excluded_colors=colors.excluded,
        type_limits=type_limits,
    )
    if note := color_note(colors):
        spec.notes.append(note)
    if type_limits:
        spec.notes.append(type_limit_note(type_limits))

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
