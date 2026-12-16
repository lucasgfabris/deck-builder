"""Pasta da Área de Trabalho do usuário, onde o `deck` salva a lista quando pedido."""

import os
import re
import sys
from pathlib import Path

from deckbuilder.builder.intent import fold


def desktop_dir() -> Path:
    """No Windows lê o caminho do registro, porque o OneDrive pode ter movido a pasta."""
    if sys.platform == "win32":
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                value, _ = winreg.QueryValueEx(key, "Desktop")
            return Path(os.path.expandvars(str(value)))
        except OSError:
            pass
    return Path.home() / "Desktop"


def deck_folder(base: Path, commanders: list[str]) -> Path:
    """`<base>/deck-<comandante>`, com sufixo numérico para não sobrescrever um deck anterior."""
    slug = "-".join(
        re.sub(r"[^a-z0-9]+", "-", fold(name.split(" // ")[0].split(",")[0])).strip("-")
        for name in commanders
    )
    folder = base / f"deck-{slug or 'commander'}"
    number = 2
    while folder.exists():
        folder = base / f"deck-{slug or 'commander'}-{number}"
        number += 1
    return folder
