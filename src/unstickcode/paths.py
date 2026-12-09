"""Well-known filesystem locations used by UnStickCode.

All modules must resolve user data, bundled resources and downloadable model
assets through these helpers so the app behaves the same from source and from
the packaged Windows build (PyInstaller sets ``sys.frozen``).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_NAME

_PACKAGE_DIR = Path(__file__).resolve().parent


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def package_dir() -> Path:
    """Directory of the ``unstickcode`` package (works when frozen too)."""
    return _PACKAGE_DIR


def app_dir() -> Path:
    """Folder that contains the executable (frozen) or the repository root (source)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return _PACKAGE_DIR.parent.parent


def user_data_dir() -> Path:
    """Writable per-user folder for the progress database, settings and downloads."""
    override = os.environ.get("UNSTICKCODE_DATA_DIR")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_NAME
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def db_path() -> Path:
    return user_data_dir() / "progress.sqlite3"


def projects_dir() -> Path:
    """Default folder offered for new student projects."""
    docs = Path.home() / "Documents"
    root = (docs if docs.exists() else Path.home()) / f"{APP_NAME} Projects"
    return root


def model_search_dirs() -> list[Path]:
    """Folders searched (in order) for speech / model assets.

    1. ``<app_dir>/models`` – shipped next to the executable by the installer.
    2. ``<user_data_dir>/models`` – downloaded on first use.
    """
    dirs = [app_dir() / "models", user_data_dir() / "models"]
    extra = os.environ.get("UNSTICKCODE_MODELS_DIR")
    if extra:
        dirs.insert(0, Path(extra))
    return dirs


def find_model_path(*relative: str) -> Path | None:
    """Return the first existing ``<models dir>/<relative...>`` path, if any."""
    for base in model_search_dirs():
        candidate = base.joinpath(*relative)
        if candidate.exists():
            return candidate
    return None


def downloads_dir() -> Path:
    path = user_data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path
