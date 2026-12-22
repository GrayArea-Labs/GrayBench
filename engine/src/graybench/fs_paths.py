"""Filesystem path handling for evidence that can live in deep checkouts."""

import os
import shutil
from pathlib import Path


def readable_path(path: Path) -> Path:
    """Use extended Windows paths so read-only verification exceeds legacy MAX_PATH."""
    if os.name != "nt":
        return path
    absolute = os.path.abspath(path)
    if absolute.startswith("\\\\?\\"):
        return Path(absolute)
    if absolute.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + absolute[2:])
    return Path("\\\\?\\" + absolute)


def executable_on_absolute_path(name: str) -> str | None:
    """Resolve an executable from PATH without an implicit current-directory search."""
    leaf = f"{name}.exe" if os.name == "nt" and not name.lower().endswith(".exe") else name
    for entry in os.get_exec_path():
        folder = Path(entry)
        if folder.is_absolute() and (executable := shutil.which(str(folder / leaf))):
            return executable
    return None
