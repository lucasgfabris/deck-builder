"""Mede as funções extraídas contra as amostras rotuladas em eval/labels/ e grava o relatório.

Uso: uv run python eval/roles.py [--out eval/reports/<data>-funcoes.md]
"""

import argparse
from datetime import date
from pathlib import Path

from deckbuilder.config import get_settings
from deckbuilder.db.session import get_sessionmaker
from deckbuilder.enrich.evaluation import load_labels, report
from deckbuilder.enrich.ontology import load_ontology

ROOT = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / f"{date.today()}-funcoes.md")
    args = parser.parse_args()
    roles = list(load_ontology(get_settings().ontology_dir).roles)
    parts = [
        f"# Avaliação das funções, {date.today():%Y-%m-%d}",
        "",
        "P = precisão, R = recall. Conta a função com peso `median` ou mais (R22).",
        "`sample_200` serviu para ajustar os padrões; `holdout_60` foi rotulada antes de rodar o",
        "extrator nela e é a medida sem viés.",
        "",
    ]
    with get_sessionmaker()() as session:
        for name in ("holdout_60", "sample_200"):
            labels = load_labels(ROOT / "labels" / f"{name}.yaml")
            parts.append(report(session, labels, roles, f"`{name}`"))
    text = "\n".join(parts)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
