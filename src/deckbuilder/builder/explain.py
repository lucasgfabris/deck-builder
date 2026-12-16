"""R31: `deck.md`, com motivos calculados e modelos de texto em português (D24)."""

from collections import Counter
from collections.abc import Sequence

from deckbuilder.builder.candidates import Candidate
from deckbuilder.builder.pipeline import BuildResult
from deckbuilder.builder.requests import SOURCES
from deckbuilder.enrich.ontology import KEYWORD, Ontology
from deckbuilder.export.grouping import DeckEntry, grouped
from deckbuilder.normalize.colors import from_mask
from deckbuilder.synergy.graph import shared_themes

COLOR_NAMES = {"W": "branco", "U": "azul", "B": "preto", "R": "vermelho", "G": "verde"}
MAX_REASONS = 3


def entries(result: BuildResult) -> list[DeckEntry]:
    def entry(card: Candidate, quantity: int = 1, commander: bool = False) -> DeckEntry:
        return DeckEntry(
            name=card.name,
            front_name=card.front_name,
            layout=card.layout,
            types=card.card.types,
            cmc=card.card.cmc,
            quantity=quantity,
            is_basic=card.card.is_basic,
            is_commander=commander,
        )

    return [
        *(entry(card, commander=True) for card in result.commanders),
        *(entry(card) for card in (*result.spells, *result.lands)),
        *(entry(result.basics[name], count) for name, count in result.basic_counts.items()),
    ]


class Explainer:
    def __init__(self, result: BuildResult, ontology: Ontology) -> None:
        self.result = result
        self.ontology = ontology
        self.combo_names: dict[str, list[str]] = {}
        names = {card.oracle_id: card.name for card in self._cards()}
        for combo in result.combos:
            members = sorted(names[oracle_id] for oracle_id in combo.cards if oracle_id in names)
            for oracle_id in combo.cards:
                partners = [name for name in members if name != names.get(oracle_id)]
                self.combo_names.setdefault(names.get(oracle_id, ""), []).append(
                    " + ".join(partners)
                )

    def _cards(self) -> list[Candidate]:
        return [*self.result.commanders, *self.result.spells, *self.result.lands]

    def theme_label(self, theme: str) -> str:
        return self.ontology.theme_label(theme)

    def role_label(self, role: str) -> str:
        found = self.ontology.roles.get(role)
        return found.label if found else role

    def reasons(self, card: Candidate) -> str:
        result = self.result
        parts: list[str] = []
        if card.name in result.spec.include:
            parts.append("pedida na ideia")
        roles = [role for role in sorted(card.roles) if role in result.quotas]
        if roles:
            parts.append(", ".join(self.role_label(role) for role in roles))
        themes = sorted(
            (
                theme
                for theme in result.themes
                if theme in card.themes.provides | card.themes.consumes
            ),
            key=lambda theme: (-result.themes[theme], theme),
        )
        scoped = {
            item.theme: item
            for item in result.coverage
            if item.theme.startswith(KEYWORD) and SOURCES not in item.theme
        }
        for theme in [t for t in themes if t in scoped]:
            themes.remove(theme)
        for theme, item in scoped.items():
            group = next((g for g, names in item.groups.items() if card.name in names), None)
            if group:
                parts.append(f"{self.theme_label(theme)}: {group}")
        if themes:
            parts.append("tema " + ", ".join(self.theme_label(t) for t in themes[:MAX_REASONS]))
        for commander in result.commanders:
            if commander.oracle_id == card.oracle_id:
                continue
            shared = shared_themes(card.themes, commander.themes) - set(themes)
            if shared:
                labels = ", ".join(self.theme_label(t) for t in sorted(shared)[:2])
                parts.append(f"sinergia com {commander.front_name} ({labels})")
        if combos := self.combo_names.get(card.name):
            parts.append("combo com " + "; ".join(sorted(combos)[:2]))
        if card.is_land and not parts:
            colors = from_mask(card.produced_mana_mask & result.identity)
            if len(colors) >= 2:
                parts.append(f"gera {'/'.join(colors)}")
            elif "Search your library for" in card.card.oracle_text:
                parts.append("busca terreno")
        if not parts and card.popularity >= 0.7:
            parts.append("staple popular no formato")
        return "; ".join(parts) or "completa a lista"

    def colors(self) -> str:
        names = [
            COLOR_NAMES[color] for color in from_mask(self.result.identity) if color in COLOR_NAMES
        ]
        return ", ".join(names) if names else "incolor"

    def curve(self) -> list[str]:
        counts = Counter(min(int(card.card.cmc), 7) for card in self.result.spells)
        average = sum(card.card.cmc for card in self.result.spells) / max(
            len(self.result.spells), 1
        )
        rows = ["| MV | Cartas |", "|---|---|"]
        rows += [
            f"| {'7+' if mv == 7 else mv} | {'█' * counts[mv]} {counts[mv]} |" for mv in range(8)
        ]
        return [f"Valor de mana médio sem terrenos: {average:.2f}.".replace(".", ",", 1), "", *rows]

    def render(self) -> str:
        result = self.result
        spec = result.spec
        commander_names = " e ".join(card.front_name for card in result.commanders)
        lines = [f"# {commander_names}", ""]
        if spec.idea:
            lines += [f"> {spec.idea}", ""]
        themes = ", ".join(self.theme_label(item.theme) for item in spec.themes)
        roles = ", ".join(self.role_label(role) for role in spec.roles)
        lines += [
            f"Deck de {result.size} cartas, cores: {self.colors()}. "
            f"Arquétipo de cotas: `{result.archetype}`. "
            f"Bracket pedido: {spec.bracket}; o deck cabe a partir do {result.minimum_bracket}.",
            "",
            "## O que foi entendido",
            "",
            f"- Comandante: {', '.join(spec.commanders) or 'escolhido pelo construtor'}",
            f"- Temas: {themes or 'os do comandante'}",
            f"- Funções reforçadas: {roles or 'nenhuma'}",
            f"- Cartas pedidas: {', '.join(spec.include) or 'nenhuma'}",
            f"- Cartas excluídas: {', '.join(spec.exclude) or 'nenhuma'}",
        ]
        lines += [f"- {note}" for note in spec.notes]
        if result.alternatives:
            lines += ["", "Outros comandantes que serviriam:", ""]
            lines += [f"- {card.name}" for card in result.alternatives]
        if result.coverage:
            lines += [
                "",
                "## Pedido e o que entrou",
                "",
                "| Tema pedido | No deck | Meta |",
                "|---|---|---|",
            ]
            for cov in result.coverage:
                mark = "" if cov.met else " ⚠"
                label = self.theme_label(cov.theme)
                lines.append(f"| {label} | {cov.count}{mark} | {cov.target} |")
            for cov in result.coverage:
                if not cov.theme.startswith(KEYWORD) or SOURCES in cov.theme:
                    continue
                lines += ["", f"{self.theme_label(cov.theme).capitalize()}:", ""]
                lines += [
                    f"- {group} ({len(names)}): {', '.join(names)}"
                    for group, names in cov.groups.items()
                ] or ["- nenhuma carta"]
        if result.warnings:
            lines += ["", "## Avisos", ""] + [f"- {warning}" for warning in result.warnings]

        lines += ["", "## Funções", "", "| Função | No deck | Meta |", "|---|---|---|"]
        for role, quota in result.quotas.items():
            have = result.role_counts.get(role, 0)
            lines.append(f"| {self.role_label(role)} | {have} | {quota} |")
        lines += ["", "## Curva", "", *self.curve()]

        report = result.bracket_report
        lines += [
            "",
            "## Bracket",
            "",
            f"- Game Changers: {', '.join(report.game_changers) or 'nenhum'}",
            f"- Turnos extras: {', '.join(report.extra_turns) or 'nenhum'}",
            f"- Combos de duas cartas: {', '.join(report.two_card_combos or []) or 'nenhum'}",
        ]
        if result.combos:
            lines += ["", "## Combos", "", "Do Commander Spellbook (commanderspellbook.com):", ""]
            names = {card.oracle_id: card.name for card in self._cards()}
            for combo in sorted(result.combos, key=lambda c: (len(c.cards), c.id)):
                members = " + ".join(sorted(names[i] for i in combo.cards))
                effect = ", ".join(combo.produces[:2])
                lines.append(f"- {members}: {effect}")

        by_id = {card.oracle_id: card for card in self._cards()}
        lines += ["", "## Lista", ""]
        for group, items in grouped(entries(result)).items():
            lines += [f"### {group} ({sum(item.quantity for item in items)})", ""]
            for item in items:
                card = next((c for c in by_id.values() if c.name == item.name), None)
                why = "" if card is None or item.is_basic else f" — {self.reasons(card)}"
                lines.append(f"- {item.quantity} {item.export_name}{why}")
            lines.append("")

        versions = ", ".join(
            f"{name} {when:%Y-%m-%d %H:%M}" for name, when in result.data_versions.items() if when
        )
        lines += ["## Versões", "", f"- Ruleset {result.ruleset_version}", f"- Dados: {versions}"]
        return "\n".join(lines) + "\n"


def render_markdown(result: BuildResult, ontology: Ontology) -> str:
    return Explainer(result, ontology).render()


def summary_line(result: BuildResult) -> Sequence[str]:
    return [
        f"comandante: {', '.join(card.name for card in result.commanders)}",
        f"cartas: {result.size}, terrenos: {len(result.lands) + sum(result.basic_counts.values())}",
        f"bracket mínimo: {result.minimum_bracket}",
    ]
