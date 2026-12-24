"""Gekko's side of the update kit (app-standards updates/UPDATES.md): the updater set up for Gekko, the
"Updated to X" and "the update failed" reports, and the CI test hooks. No Qt here."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from . import APP_NAME, VERSION
from .core import log as _log
from .core.app_updater import Config, Updater

REPO = "Sezekai/gekko"
log = _log.get("update")
_updater: Updater | None = None


def current_version() -> str:
    """This copy's version. The CI test makes an old copy with GEKKO_PRETEND_VERSION."""
    return os.environ.get("GEKKO_PRETEND_VERSION") or VERSION


def get_updater() -> Updater:
    global _updater
    if _updater is None:
        _updater = Updater(Config(app_name=APP_NAME, repo=REPO, current=current_version(), log=log.info,
                                  api=os.environ.get("GEKKO_UPDATE_API", "")))
    return _updater


def last_result() -> tuple[bool, str] | None:
    """What apply-update.ps1 said about the last update started from here (read only; tidying comes later)."""
    u = get_updater()
    if not u.frozen():
        return None
    res = u.work / "result.json"
    try:
        j = json.loads(res.read_text(encoding="utf-8-sig"))
        return bool(j.get("ok")), str(j.get("message", ""))
    except (OSError, ValueError):
        return None


def just_updated(settings) -> str | None:
    """The version this copy was updated to, once, when it's newer than the last one that ran."""
    from .core.app_updater import newer
    last = settings.get("app.lastVersion")
    settings.set("app.lastVersion", VERSION)
    return VERSION if last and newer(VERSION, last) else None


def notes_preview(notes: str, lines: int = 8) -> str:
    keep = [ln.rstrip() for ln in notes.splitlines() if ln.strip()][:lines]
    return "\n".join(keep)


def mb(n: float) -> str:
    return f"{n / 1048576:.1f} MB"


# ---- CI test hooks (UPDATES.md rule 6) -------------------------------------------------------------------
def _selftest_log(msg: str) -> None:
    from .core import paths
    d = paths.ensure(paths.data_dir() / "logs")
    with open(d / "update-selftest-run.log", "a", encoding="utf-8") as fh:
        fh.write(f"{time.strftime('%H:%M:%S')}  {msg}\n")


def selftest_update() -> int:
    """Pretend to be an old copy: find the release, download, check, install, restart with
    --selftest-update-done. Exit 2: no newer version found; 3: download failed; 4: install failed."""
    os.environ.setdefault("GEKKO_PRETEND_VERSION", "0.0.1")
    u = Updater(Config(app_name=APP_NAME, repo=REPO, current=current_version(), log=_selftest_log,
                       api=os.environ.get("GEKKO_UPDATE_API", "")))
    try:
        r = u.check()
    except Exception as e:  # noqa: BLE001
        _selftest_log(f"update check failed: {e}")
        return 2
    if not r.newer:
        _selftest_log(f"no newer version ({r.version})")
        return 2
    try:
        u.download(r, progress=lambda a, b: None)
    except Exception as e:  # noqa: BLE001
        _selftest_log(f"update download failed: {e}")
        return 3
    try:
        u.install(restart=True, restart_args="--selftest-update-done")
    except Exception as e:  # noqa: BLE001
        _selftest_log(f"update install failed: {e}")
        return 4
    return 0


def selftest_update_done() -> int:
    from .core import paths
    d = paths.ensure(paths.data_dir() / "logs")
    Path(d / "update-selftest.txt").write_text(f"UPDATED {VERSION}\n", encoding="utf-8")
    return 0
