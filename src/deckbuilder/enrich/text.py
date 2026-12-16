"""D7: texto canônico da carta, base das regras da ontologia."""

import re
from collections.abc import Sequence

from deckbuilder.normalize.card import FACE_SEPARATOR

CARDNAME = "CARDNAME"
_REMINDER = re.compile(r"\s*\([^()]*\)")
_SPACES = re.compile(r"[ \t]+")


def remove_reminder_text(text: str) -> str:
    """Tira o texto de lembrete entre parênteses, inclusive aninhado."""
    previous = None
    while previous != text:
        previous, text = text, _REMINDER.sub("", text)
    return text


def name_variants(
    name: str, face_names: Sequence[str] = (), *, legendary: bool = False
) -> list[str]:
    """Como o texto se refere à carta: nome completo, nome das faces e o nome curto de
    lendária ("Worf" em "Worf, Defiant Commander"; "Gandalf" em "Gandalf the Grey")."""
    names = {name, *face_names}
    for full in list(names) if legendary else ():
        if ", " in full:
            names.add(full.split(", ", 1)[0])
        elif " the " in full:
            names.add(full.split(" the ", 1)[0].removesuffix(" of"))
        elif " of " in full:
            names.add(full.split(" of ", 1)[0])
    # Mais longo primeiro, para "Worf, Defiant Commander" vencer "Worf".
    return sorted((n for n in names if n and " // " not in n), key=len, reverse=True)


def canonical_text(
    text: str, name: str, face_names: Sequence[str] = (), *, legendary: bool = False
) -> str:
    """Sem lembrete, com `CARDNAME` no lugar do nome, faces separadas por `//`."""
    text = remove_reminder_text(text)
    for variant in name_variants(name, face_names, legendary=legendary):
        text = re.sub(rf"(?<![\w']){re.escape(variant)}(?!\w)", CARDNAME, text)
    lines = [_SPACES.sub(" ", line).strip() for line in text.split("\n")]
    text = "\n".join(line for line in lines if line)
    return text.replace(FACE_SEPARATOR.strip(), "//")
