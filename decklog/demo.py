"""Demo payload assembly and store bootstrap.

`payload()` gathers the synthetic fixtures. `open_store()` opens (and seeds if
empty) a Relate file. `fresh_copy()` makes a disposable working copy of the
inspectable judge store so the interactive app never mutates the shipped file.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from .fixtures import base, generated, ships, sites
from .seed import ensure_seeded
from .store import Store

ROOT = Path(__file__).resolve().parent.parent
FIXTURE_MEDIA = Path(__file__).resolve().parent / "fixtures" / "media"


def payload() -> dict:
    return dict(
        workspaces=base.WORKSPACES,
        users=base.USERS,
        models=base.MODELS,
        locations=base.LOCATIONS,
        issues=ships.ISSUES + sites.ISSUES,
        visits=ships.VISITS + sites.VISITS + generated.build_visits() + generated.ISO_VISITS,
    )


def open_store(path: str | Path, read_only: bool = False) -> Store:
    store = Store(str(path), read_only=read_only)
    if not read_only:
        ensure_seeded(store, payload())
    return store


def fresh_copy(src: str | Path, dest: str | Path) -> Path:
    """Copy a seeded store file (and any Relate sidecar files) to dest."""
    src, dest = Path(src), Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    for f in src.parent.glob(src.name + "*"):
        shutil.copy2(f, dest.parent / (dest.name + f.name[len(src.name):]))
    return dest
