"""Updates from inside Gekko (app-standards updates/UPDATES.md).

Checks a few seconds after start-up and twice a day. A new version shows as a chip in the status bar and in
Settings > About; Update asks first (version, size, what's new), downloads as a job in the queue (bar, %, MB,
speed, time elapsed and left, Stop), then "Restart now" or "When I quit". The swap itself is done by the new
release's apply-update.ps1 after Gekko has closed normally."""
from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

from .. import updates
from ..core import log as _log
from ..core.app_updater import Cancelled, Release
from ..core.settings import get_settings
from . import dialogs, workers
from .hub import hub
from .jobqueue import get_queue

log = _log.get("update")
TWICE_A_DAY = 12 * 3600 * 1000


class UpdateManager(QObject):
    changed = Signal()          # state moved on (for Settings > About and the status-bar chip)

    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.release: Release | None = None
        self.state = "idle"     # idle | checking | none | available | downloading | ready | error | cant
        self.message = ""
        self.checked_at = 0.0
        self.install_on_quit = False
        self.restart_on_quit = False
        self._asked_at_start = False
        self.timer = QTimer(self, interval=TWICE_A_DAY, timeout=lambda: self.check(quiet=True))

    # ---- start-up --------------------------------------------------------------------------------------------
    def start(self) -> None:
        s = get_settings()
        v = updates.just_updated(s)
        res = updates.last_result()
        if res is not None and not res[0]:
            QTimer.singleShot(1500, lambda: dialogs.info(self.win, "The update didn't go in",
                                                         res[1] + "\n\nGekko is still on the version before."))
        elif v:
            QTimer.singleShot(1200, lambda: hub.toast.emit(f"Updated to {v}", "ok"))
        why = updates.get_updater().cant_update()
        if why:
            self.state, self.message = "cant", why
        QTimer.singleShot(60_000, self._tidy)
        QTimer.singleShot(6_000, lambda: self.check(quiet=True, at_start=True))
        self.timer.start()

    def _tidy(self) -> None:
        def work():
            return updates.get_updater().finish_on_start()
        workers.run_bg(work, done=lambda _r: None, failed=lambda m: log.warning("couldn't tidy old versions: %s", m))

    # ---- checking --------------------------------------------------------------------------------------------
    def check(self, quiet: bool = False, at_start: bool = False) -> None:
        if self.state in ("checking", "downloading", "ready"):
            return
        self.state, self.message = "checking", "Checking…"
        self.changed.emit()

        def done(r: Release):
            self.checked_at = time.time()
            self.release = r
            if r.newer:
                self.state = "available"
                self.message = f"Gekko {r.version} is out ({updates.mb(r.size)})."
                if at_start and not self._asked_at_start:
                    self._asked_at_start = True
                    hub.toast.emit(f"Gekko {r.version} is out. Update is in the status bar and Settings.", "info")
            else:
                self.state = "none"
                self.message = f"Gekko {updates.current_version()} is the newest version."
                if not quiet:
                    hub.toast.emit(self.message, "ok")
            why = updates.get_updater().cant_update()
            if why and r.newer:
                self.message += " " + why
            self.changed.emit()

        def failed(msg: str):
            self.state = "error"
            self.message = f"Couldn't check for updates: {msg}"
            log.warning(self.message)
            if not quiet:
                hub.toast.emit(self.message, "warn")
            self.changed.emit()

        workers.run_bg(updates.get_updater().check, done=done, failed=failed)

    # ---- downloading -----------------------------------------------------------------------------------------
    def update(self) -> None:
        """Update to the version found: ask, download as a job, then offer to restart."""
        r = self.release
        if self.state == "ready":
            self._offer_restart()
            return
        if r is None or not r.newer or self.state == "downloading":
            return
        why = updates.get_updater().cant_update()
        if why:
            dialogs.info(self.win, "Gekko can't update itself here", why)
            return
        notes = updates.notes_preview(r.notes) or "(no notes)"
        if not dialogs.ask(self.win, f"Update to Gekko {r.version}?",
                           f"You have {updates.current_version()}. The download is {updates.mb(r.size)}.\n\n"
                           f"What's new:\n{notes}\n\nYour settings, library and playlists aren't touched.",
                           f"Download {updates.mb(r.size)}", "Not now"):
            return
        self.state, self.message = "downloading", f"Downloading Gekko {r.version}…"
        self.changed.emit()
        u = updates.get_updater()

        def work(ctx):
            def progress(got: int, total: int):
                p = u.progress
                speed = f" · {updates.mb(p.speed)}/s" if p.speed else ""
                ctx.progress(got / total if total else 0.0, f"{updates.mb(got)} of {updates.mb(total)}{speed}")
            try:
                u.download(r, progress=progress, cancelled=ctx.cancel.is_set)
            except Cancelled:
                raise InterruptedError("cancelled") from None
            return r.version

        def done(_v):
            self.state, self.message = "ready", f"Gekko {r.version} is downloaded and checked."
            self.changed.emit()
            self._offer_restart()

        def failed(msg: str):
            self.state, self.message = "error", msg
            self.changed.emit()
            dialogs.info(self.win, "The update didn't download", msg)

        def stopped():
            self.state, self.message = "available", f"Gekko {r.version} is out ({updates.mb(r.size)})."
            self.changed.emit()

        get_queue().add(f"Downloading Gekko {r.version}", work, on_done=done, on_failed=failed, on_stopped=stopped,
                        done_text=lambda v: f"Gekko {v} is ready to install")

    def _offer_restart(self) -> None:
        r = self.release
        pick = dialogs.choose(self.win, f"Gekko {r.version} is ready",
                              "Gekko closes, the new version goes in place of the old one, and it opens again. "
                              "Your settings and library stay as they are.",
                              [("now", "Restart now"), ("quit", "When I quit")], cancel="Not now")
        if pick == "now":
            self.restart_now()
        elif pick == "quit":
            self.install_on_quit, self.restart_on_quit = True, False
            self.message = f"Gekko {r.version} goes in when you close Gekko."
            self.changed.emit()

    def restart_now(self) -> None:
        """Start the install first; only once it has started, stop the jobs and quit (UPDATES.md, "Quit only if
        the install started"). If it can't start, say why and keep Gekko, its jobs and the update as they are."""
        r = self.release
        try:
            updates.get_updater().install(restart=True)
        except Exception as e:  # noqa: BLE001
            log.error("couldn't start the update: %s", e)
            self.state = "ready"
            self.message = f"Gekko {r.version} is downloaded, but the install didn't start: {e}"
            self.changed.emit()
            dialogs.info(self.win, "The update didn't start",
                         f"{e}\n\nGekko keeps running as it was. Gekko {r.version} is still downloaded: press "
                         f"Install {r.version} in the status bar or Settings > About to try again.")
            return
        self.install_on_quit = False         # it's already on its way; the window mustn't start it twice
        self.win.quit_for_update()

    # ---- closing ---------------------------------------------------------------------------------------------
    def on_quit(self) -> None:
        """Called by the window once it's really closing (jobs stopped, everything saved): "When I quit"."""
        if not self.install_on_quit:
            return
        try:
            updates.get_updater().install(restart=self.restart_on_quit)
        except Exception as e:  # noqa: BLE001
            log.error("couldn't install the update on the way out: %s", e)
