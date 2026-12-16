"""Aplica a ontologia às cartas → `card_feature` com `source` = `rules` (texto, keyword,
tipo) ou `tags` (Oracle Tags, com a hierarquia)."""

import re
import uuid
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from deckbuilder.enrich.ontology import Ontology, Pattern, Strength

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
