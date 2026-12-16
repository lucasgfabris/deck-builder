"""Aplica a ontologia às cartas → `card_feature` com `source` = `rules` (texto, keyword,
tipo) ou `tags` (Oracle Tags, com a hierarquia)."""

import re
import uuid
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from deckbuilder.enrich.ontology import KEYWORD, Ontology, Pattern, Strength

ROLE = "role"
PROVIDES = "provides"
CONSUMES = "consumes"
RULES = "rules"
TAGS = "tags"
EVIDENCE_LENGTH = 80


@dataclass(frozen=True)
class CardView:
    oracle_id: uuid.UUID
    name: str
    text: str  # texto canônico (enrich.text.canonical_text)
    types: frozenset[str] = frozenset()
    subtypes: frozenset[str] = frozenset()
    keywords: frozenset[str] = frozenset()
    tags: Mapping[uuid.UUID, Strength] = field(default_factory=dict)  # tags diretas e peso
    power: str | None = None
    supertypes: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Feature:
    feature: str
    relation: str
    source: str
    strength: Strength
    evidence: str


@dataclass(frozen=True)
class TagIndex:
    """Ancestrais de cada tag (incluindo ela) e o slug, para casar tag pai com tag filha."""

    ancestors: Mapping[uuid.UUID, frozenset[uuid.UUID]]
    slugs: Mapping[uuid.UUID, str]

    @classmethod
    def build(
        cls, edges: Iterable[tuple[uuid.UUID, uuid.UUID]], slugs: Mapping[uuid.UUID, str]
    ) -> "TagIndex":
        parents: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
        for parent, child in edges:
            parents[child].add(parent)
        ancestors: dict[uuid.UUID, frozenset[uuid.UUID]] = {}

        def walk(tag: uuid.UUID, seen: frozenset[uuid.UUID]) -> frozenset[uuid.UUID]:
            if tag in ancestors:
                return ancestors[tag]
            found = {tag}
            for parent in parents[tag] - seen:
                found |= walk(parent, seen | {tag})
            ancestors[tag] = frozenset(found)
            return ancestors[tag]

        for tag in set(slugs) | set(parents):
            walk(tag, frozenset())
        return cls(ancestors=ancestors, slugs=dict(slugs))

    def lineage(self, tag: uuid.UUID) -> frozenset[uuid.UUID]:
        return self.ancestors.get(tag, frozenset({tag}))


@dataclass(frozen=True)
class Tribes:
    """Tipos de criatura com tema `tribal:<Tipo>`, com os plurais."""

    names: Mapping[str, str]  # forma no texto (singular ou plural) → tipo
    mention: re.Pattern[str] | None
    token: re.Pattern[str] | None

    @classmethod
    def build(cls, types: Iterable[str], plurals: Mapping[str, str]) -> "Tribes":
        names: dict[str, str] = {}
        for kind in types:
            names[kind] = kind
            names[plurals.get(kind, f"{kind}s")] = kind
        if not names:
            return cls(names={}, mention=None, token=None)
        words = "|".join(re.escape(word) for word in sorted(names, key=len, reverse=True))
        mention = re.compile(rf"(?<![\w-])({words})(?![\w-])")
        token = re.compile(
            rf"\b(?i:creates?) [^.]*?(?<![\w-])({words})(?![\w-])[^.]*?\b(?i:tokens?)\b"
        )
        return cls(names=names, mention=mention, token=token)


def _match(
    pattern: Pattern, card: CardView, ontology: Ontology, index: TagIndex
) -> tuple[Strength, str] | None:
    if pattern.type and pattern.type not in card.types:
        return None
    if pattern.not_type and pattern.not_type in card.types:
        return None
    if pattern.subtype and pattern.subtype not in card.subtypes:
        return None
    if pattern.supertype and pattern.supertype not in card.supertypes:
        return None
    if pattern.max_power is not None or pattern.min_power is not None:
        if "Creature" not in card.types or not (card.power or "").isdigit():
            return None
        power = int(card.power or 0)
        if pattern.max_power is not None and power > pattern.max_power:
            return None
        if pattern.min_power is not None and power < pattern.min_power:
            return None
    if pattern.keyword and pattern.keyword.casefold() not in {k.casefold() for k in card.keywords}:
        return None
    if pattern.not_text_re and pattern.not_text_re.search(card.text):
        return None
    evidence: list[str] = []
    strength = Strength.of(pattern.strength)
    if pattern.tag:
        wanted = ontology.tag_id(pattern.tag)
        excluded = {ontology.tag_id(slug) for slug in pattern.exclude_tags}
        hits = [
            (weight, tag)
            for tag, weight in card.tags.items()
            if wanted in (lineage := index.lineage(tag)) and not excluded & lineage
        ]
        if not hits:
            return None
        weight, tag = max(hits, key=lambda hit: (hit[0], index.slugs.get(hit[1], "")))
        strength = weight
        evidence.append(f"tag:{index.slugs.get(tag, tag)}")
    if pattern.text_re:
        found = pattern.text_re.search(card.text)
        if not found:
            return None
        evidence.append(found.group(0).strip()[:EVIDENCE_LENGTH])
    if pattern.keyword:
        evidence.append(f"keyword:{pattern.keyword}")
    if pattern.type:
        evidence.append(f"tipo:{pattern.type}")
    if pattern.subtype:
        evidence.append(f"subtipo:{pattern.subtype}")
    if pattern.supertype:
        evidence.append(f"supertipo:{pattern.supertype}")
    if pattern.max_power is not None or pattern.min_power is not None:
        evidence.append(f"poder:{card.power}")
    return strength, " | ".join(evidence)


def _add(found: dict[tuple[str, str, str], Feature], feature: Feature) -> None:
    key = (feature.feature, feature.relation, feature.source)
    current = found.get(key)
    if current is None or feature.strength > current.strength:
        found[key] = feature


def extract(card: CardView, ontology: Ontology, index: TagIndex, tribes: Tribes) -> list[Feature]:
    found: dict[tuple[str, str, str], Feature] = {}
    groups = [(name, ROLE, role.patterns) for name, role in ontology.roles.items()]
    for name, theme in ontology.themes.items():
        groups += [(name, PROVIDES, theme.provides), (name, CONSUMES, theme.consumes)]
    for name, relation, patterns in groups:
        for pattern in patterns:
            result = _match(pattern, card, ontology, index)
            if result:
                strength, evidence = result
                source = TAGS if pattern.tag else RULES
                _add(found, Feature(name, relation, source, strength, evidence))
    for feature in _tribal(card, tribes):
        _add(found, feature)
    for feature in keyword_features(card, ontology.keywords, tribes):
        _add(found, feature)
    return sorted(found.values(), key=lambda f: (f.relation, f.feature, f.source))


def _tribal(card: CardView, tribes: Tribes) -> list[Feature]:
    if tribes.mention is None or tribes.token is None:
        return []
    features: list[Feature] = []
    if "Creature" in card.types:
        for kind in sorted(card.subtypes & set(tribes.names.values())):
            features.append(
                Feature(f"tribal:{kind}", PROVIDES, RULES, Strength.MEDIAN, f"subtipo:{kind}")
            )
    token_spans: list[tuple[int, int]] = []
    for found in tribes.token.finditer(card.text):
        kind = tribes.names[found.group(1)]
        token_spans.append(found.span())
        features.append(
            Feature(f"tribal:{kind}", PROVIDES, RULES, Strength.MEDIAN, found.group(0)[:80])
        )
    for found in tribes.mention.finditer(card.text):
        if any(start <= found.start() < end for start, end in token_spans):
            continue
        kind = tribes.names[found.group(1)]
        evidence = card.text[max(0, found.start() - 30) : found.end() + 30].replace("\n", " ")
        features.append(
            Feature(f"tribal:{kind}", CONSUMES, RULES, Strength.MEDIAN, evidence.strip())
        )
    return features


# Mecânicas (keyword:<Nome>). Os marcadores dizem a quem a carta dá a mecânica, para o
# construtor saber se ela serve à tribo pedida: grant:<Nome>:team (criaturas que você controla),
# grant:<Nome>:<Tipo> (só a tribo), grant:<Nome>:equip (equipamento ou aura) e has:<Nome>.
GRANT = "grant:"
HAS = "has:"
TEAM = "team"
EQUIP = "equip"
_SENTENCE = re.compile(r"(?<=[.;])\s+|\n")
_NOT_KEYWORD_LINE = re.compile(
    r"\b(?:you|target|when|whenever|has|have|gets?|gains?|if|until|creatures?|each|all|"
    r"as long as|this)\b",
    re.IGNORECASE,
)
_DENIES = re.compile(
    r"\b(?:lose|loses|without|except by|can't have|doesn't have|don't have|"
    r"(?:your )?opponents? controls?|can't block|can block only)\b",
    re.IGNORECASE,
)
_GRANT_VERB = re.compile(r"\b(?:has|have|gains?|is)\b", re.IGNORECASE)
_TEMPORARY = re.compile(r"until end of turn|this turn|\btarget\b", re.IGNORECASE)
_EQUIP = re.compile(r"\b(?:equipped|enchanted|fortified) creature\b", re.IGNORECASE)
_SELF = re.compile(r"\bCARDNAME\b|^(?:it|this creature)\b", re.IGNORECASE)
_QUOTED = re.compile(r'"[^"]*"')
_SYMMETRIC = re.compile(r"\b(?:all|each) creatures?\b(?! you control)", re.IGNORECASE)


def _keyword_re(name: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w-]){re.escape(name)}(?![\w-])", re.IGNORECASE)


def _payoff(sentence: str, name: str, names: Iterable[str]) -> bool:
    """`creatures you control with flying get +1/+1`, `each creature with flying you control`.
    Entre `with` e a mecânica só pode haver outras mecânicas ("with flying or reach")."""
    k = re.escape(name)
    others = "|".join(re.escape(other) for other in names)
    listed = rf"(?:(?:{others}),? (?:and |or )?)*" if others else ""
    return bool(
        re.search(rf"\byou control with {listed}{k}\b", sentence, re.IGNORECASE)
        or re.search(rf"\bwith {listed}{k}(?: and [\w ]+)? you control\b", sentence, re.I)
    )


_TYPE_WORD = re.compile(r"\b([A-Z][a-z]+)\b")
_NOT_TYPES = frozenset(
    {
        "Other",
        "Creature",
        "Creatures",
        "Each",
        "All",
        "Tapped",
        "Untapped",
        "Attacking",
        "Blocking",
        "Nontoken",
        "Token",
        "Tokens",
        "Legendary",
        "Artifact",
        "Artifacts",
        "Enchantment",
        "Enchantments",
        "Red",
        "White",
        "Blue",
        "Black",
        "Green",
        "Colorless",
        "Multicolored",
        "Permanents",
        "Lands",
        "As",
        "During",
        "If",
        "Face",
        "Modified",
    }
)


def _singular(word: str) -> str:
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("ves"):
        return word[:-3] + "f"
    if word.endswith(("xes", "ches", "shes", "sses")):
        return word[:-2]
    return word.removesuffix("s")


def _tribe_of(subject: str, tribes: Tribes) -> str | None:
    """Tipo de criatura citado no sujeito ("Other Vampires you control"): uma tribo conhecida
    ou, se não for, a palavra com maiúscula, para não contar como "o time todo"."""
    if "chosen type" in subject.lower():
        return None
    if tribes.mention and (found := tribes.mention.search(subject)):
        return tribes.names[found.group(1)]
    for word in _TYPE_WORD.findall(subject):
        if word not in _NOT_TYPES:
            return _singular(word)
    return None


def classify_keyword(
    text: str, name: str, tribes: Tribes, names: Iterable[str] = ()
) -> list[tuple[str, Strength, str]]:
    """O que a carta faz com a mecânica: (tipo, força, evidência). Tipos: `has`, `team`,
    `tribe:<Tipo>`, `equip`, `temporary`, `symmetric`, `payoff`."""
    keyword = _keyword_re(name)
    counter = re.compile(rf"(?<![\w-]){re.escape(name)} counters?\b", re.IGNORECASE)
    found: list[tuple[str, Strength, str]] = []
    for line in text.split("\n"):
        if keyword.search(line) and not _NOT_KEYWORD_LINE.search(line) and len(line) <= 80:
            found.append(("has", Strength.MEDIAN, line[:EVIDENCE_LENGTH]))
            continue
        for sentence in _SENTENCE.split(line):
            hit = keyword.search(sentence)
            if not hit:
                continue
            evidence = sentence.strip()[:EVIDENCE_LENGTH]
            if sentence[: hit.start()].count('"') % 2:
                continue  # dentro de uma habilidade entre aspas, que é dada inteira
            if counter.search(sentence):
                # "enters with a flying counter", "a flying counter on each creature you control"
                if re.search(r"\btarget\b", sentence, re.I):
                    found.append(("temporary", Strength.WEAK, evidence))
                elif re.search(r"\b(?:each|creatures?)\b[^.]*\byou control\b", sentence, re.I):
                    found.append(("team", Strength.STRONG, evidence))
                else:
                    found.append(("has", Strength.MEDIAN, evidence))
                continue
            if _payoff(sentence, name, names):
                found.append(("payoff", Strength.MEDIAN, evidence))
                continue
            before = sentence[: hit.start()]
            if _DENIES.search(sentence) or re.search(r"\bwith(?:out)?\s*$", before, re.I):
                continue
            verbs = list(_GRANT_VERB.finditer(before))
            if not verbs:
                continue
            # Só a última oração: em "As long as you control X, CARDNAME has flying" o sujeito é
            # CARDNAME, não "you control".
            full = before[: verbs[-1].start()]
            subject = re.split(r",\s*", full)[-1]
            if re.match(r"\s*(?:as long as|if|when|whenever)\b", subject, re.I):
                continue  # "As long as enchanted creature has vigilance, ..." só cita
            if _TEMPORARY.search(_QUOTED.sub("", sentence)):
                found.append(("temporary", Strength.WEAK, evidence))
            elif _EQUIP.search(full):
                found.append(("equip", Strength.MEDIAN, evidence))
            elif "you control" in subject.lower() or "chosen type" in subject.lower():
                tribe = _tribe_of(subject, tribes)
                if tribe:
                    found.append((f"tribe:{tribe}", Strength.STRONG, evidence))
                else:
                    found.append(("team", Strength.STRONG, evidence))
            elif _SELF.search(subject.strip()):
                found.append(("has", Strength.MEDIAN, evidence))
            elif _SYMMETRIC.search(subject):
                found.append(("symmetric", Strength.WEAK, evidence))
    return found


def keyword_features(
    card: CardView, keywords: Mapping[str, Iterable[str]], tribes: Tribes
) -> list[Feature]:
    features: list[Feature] = []
    for name in keywords:
        theme = f"{KEYWORD}{name}"
        for kind, strength, evidence in classify_keyword(card.text, name, tribes, keywords):
            if kind == "payoff":
                features.append(Feature(theme, CONSUMES, RULES, strength, evidence))
                continue
            features.append(Feature(theme, PROVIDES, RULES, strength, evidence))
            marker = {
                "has": f"{HAS}{name}",
                "team": f"{GRANT}{name}:{TEAM}",
                "equip": f"{GRANT}{name}:{EQUIP}",
            }.get(kind)
            if kind.startswith("tribe:"):
                marker = f"{GRANT}{name}:{kind.removeprefix('tribe:')}"
            if marker:
                features.append(Feature(marker, PROVIDES, RULES, strength, evidence))
    return features
