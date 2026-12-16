"""Etapa 6: as 30 cartas mais sinérgicas com cada comandante de referência, para revisão manual.

Sinergia = soma dos pesos (raridade) dos temas que uma fornece e a outra consome (D11), mais
os combos do Commander Spellbook com o comandante. Empate decidido pela popularidade.

Uso: uv run python eval/synergy.py
"""

import sys
from datetime import date
from pathlib import Path

from deckbuilder.builder.candidates import load_candidates
from deckbuilder.db.session import get_sessionmaker
from deckbuilder.rules.cards import resolve_names
from deckbuilder.synergy.combos import two_card_combos
from deckbuilder.synergy.graph import pair_synergy, rarity, shared_themes

ROOT = Path(__file__).resolve().parent
COMMANDERS = [
    "Krenko, Mob Boss",
    "Meren of Clan Nel Toth",
    "Atraxa, Praetors' Voice",
    "Edgar Markov",
    "Talrand, Sky Summoner",
]
TOP = 30
COMBO_BONUS = 1.0


def main() -> int:
    lines = [
        f"# Sinergia com comandantes de referência, {date.today():%Y-%m-%d}",
        "",
        f'As {TOP} cartas do pool com mais sinergia com cada comandante. Coluna "Revisão" para '
        "preencher à mão: ok, fraca ou errada.",
    ]
    with get_sessionmaker()() as session:
        resolved = resolve_names(session, COMMANDERS)
        combos = two_card_combos(session)
        everything = load_candidates(session, None)
        weights = rarity(card.themes for card in everything)
        by_id = {card.oracle_id: card for card in everything}
        for name in COMMANDERS:
            commander = by_id[resolved[name]]
            pool = [
                card
                for card in load_candidates(session, commander.card.color_identity_mask)
                if card.oracle_id != commander.oracle_id and not card.is_land
            ]
            partners = {
                other
                for combo in combos
                if commander.oracle_id in combo.cards
                for other in combo.cards
                if other != commander.oracle_id
            }
            scored = sorted(
                (
                    (
                        pair_synergy(card.themes, commander.themes, weights)
                        + COMBO_BONUS * (card.oracle_id in partners),
                        card,
                    )
                    for card in pool
                ),
                key=lambda item: (-item[0], -item[1].popularity, item[1].name),
            )[:TOP]
            lines += [
                "",
                f"## {name}",
                "",
                "| # | Carta | Pontos | Por quê | Revisão |",
                "|---|---|---|---|---|",
            ]
            for position, (value, card) in enumerate(scored, start=1):
                why = ", ".join(sorted(shared_themes(card.themes, commander.themes)))
                if card.oracle_id in partners:
                    why = f"{why}, combo" if why else "combo"
                lines.append(f"| {position} | {card.name} | {value:.2f} | {why} | |")
    report = "\n".join(lines) + "\n"
    path = ROOT / "reports" / f"{date.today():%Y-%m-%d}-sinergia.md"
    path.write_text(report, encoding="utf-8", newline="\n")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
