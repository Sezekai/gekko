"""Entry point."""
from __future__ import annotations

import os
import sys
import traceback


def selftest(out: str) -> int:
    """Check the bundled tools and libraries load (used by the build)."""
    import json
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    res: dict[str, str] = {}
    # If a check ever hangs, say where (the build waits on this)
    import faulthandler
    hang = open(out + ".hang.txt", "w", encoding="utf-8")  # noqa: SIM115
    faulthandler.dump_traceback_later(120, exit=True, file=hang)

    def check(name, fn):
        res[name] = "running"
        try:
            res[name] = "ok: " + str(fn())[:200]
        except Exception as e:  # noqa: BLE001
            res[name] = f"FAIL: {e!r}"[:300]
        with open(out, "w", encoding="utf-8") as fh:  # written after every check, so a hang shows which
            json.dump(res, fh, indent=2)

    from .core.paths import bin_path
    from .media import ff

    check("ffmpeg", lambda: ff.run([ff.ffmpeg(), "-version"]).stdout.decode()[:60])
    check("ffprobe", lambda: ff.run([ff.ffprobe(), "-version"]).stdout.decode()[:60])
    check("fpcalc", lambda: ff.run([bin_path("fpcalc"), "-version"]).stdout.decode().strip())

    def _mpv():
        from .ui import player
        m = player._load_mpv()
        if m is None:
            raise RuntimeError(player._mpv_error)
        return "loaded"

    check("libmpv", _mpv)
    check("mutagen", lambda: __import__("mutagen").version_string)
    check("shazamio", lambda: (__import__("shazamio"), "imported")[1])
    check("send2trash", lambda: (__import__("send2trash"), "imported")[1])
    check("fonts", lambda: f"{len(__import__('gekko.core.appearance', fromlist=['x']).bundled_fonts())} bundled")

    def _ui():
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        from .ui import theme
        theme.apply(app)
        from .ui.main_window import MainWindow
        MainWindow._start_scan = lambda self: None
        w = MainWindow()
        w.identify.stop()
        return f"{w.pb.engine.backend} playback, {len(w.pages)} screens"

    check("ui", _ui)
    faulthandler.cancel_dump_traceback_later()
    return 1 if any(v.startswith("FAIL") for v in res.values()) else 0


def _crash_log() -> None:
    """Write native crashes (which skip Python's error handling) to logs/crash.log."""
    from .core import crashlog, paths

    try:
        crashlog.install(paths.ensure(paths.data_dir() / "logs"))
    except Exception:
        pass


SERVER = "Gekko-single-instance"


def _send(msg: bytes) -> bool:
    """Send msg to the copy of Gekko that's open. False if none is."""
    import getpass

    from PySide6.QtNetwork import QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(f"{SERVER}-{getpass.getuser()}")
    if not sock.waitForConnected(400):
        return False
    if msg == b"show" and sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)   # ASFW_ANY: let the open copy come to the front
        except Exception:
            pass
    sock.write(msg)
    sock.flush()
    sock.waitForBytesWritten(1000)
    # Wait for the open copy to say it got it: on Windows, hanging up straight away can lose the message.
    sock.waitForReadyRead(3000)
    sock.disconnectFromServer()
    return True


def _already_running() -> bool:
    """If Gekko is already open, ask it to come forward and return True (STANDARDS.md, "One window only")."""
    return _send(b"show")


def quit_running() -> int:
    """Gekko.exe --quit: ask the open copy to close properly (as Quit does). Never opens a window; with nothing
    running it just exits (UPDATES.md rule 4)."""
    from PySide6.QtCore import QCoreApplication
    app = QCoreApplication.instance() or QCoreApplication(sys.argv)  # noqa: F841
    _send(b"quit")
    return 0


def _listen(window) -> object:
    import getpass

    from PySide6.QtNetwork import QLocalServer
    name = f"{SERVER}-{getpass.getuser()}"
    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.listen(name)

    def show():
        if window.isMinimized():
            window.showNormal()
        window.show()
        window.raise_()
        window.activateWindow()

    def handle(c, got: bytearray):
        got += bytes(c.readAll())
        if b"quit" in got or b"show" in got:
            c.write(b"ok")
            c.flush()
        if b"quit" in got:
            got.clear()
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, window.quit_properly)
        elif b"show" in got:
            got.clear()
            show()

    def arrived():
        c = server.nextPendingConnection()
        if c is None:
            return
        got = bytearray()
        c.readyRead.connect(lambda: handle(c, got))
        c.disconnected.connect(c.deleteLater)
        if c.bytesAvailable():
            handle(c, got)

    server.newConnection.connect(arrived)
    return server


def main() -> int:
    # Update kit hooks (app-standards updates/UPDATES.md): none of these opens a window.
    if "--quit" in sys.argv:
        return quit_running()
    if "--selftest-update-done" in sys.argv:
        from .updates import selftest_update_done
        return selftest_update_done()
    if "--selftest-update" in sys.argv:
        from .updates import selftest_update
        return selftest_update()
    if "--selftest" in sys.argv:
        i = sys.argv.index("--selftest")
        return selftest(sys.argv[i + 1] if len(sys.argv) > i + 1 else "selftest.json")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from . import APP_NAME
    from .core import log as _log
    from .core import safemode
    from .ui import theme

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    if _already_running():
        return 0
    log = _log.setup()
    _crash_log()
    safe = safemode.start()
    if safe:
        log.warning("Started in safe mode after %d unclean exits: playback is off.", safemode.unclean_count())
        import os
        os.environ["GEKKO_NO_PLAYBACK"] = "1"
    try:
        from .jobs import storage
        storage.finish_data_move()
    except Exception as e:
        log.warning("couldn't finish moving the data folder: %s", e)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Sezekai.Gekko")
        except Exception:
            pass
    app.setStyle("Fusion")
    theme.apply(app)
    from PySide6.QtGui import QIcon

    from .core.paths import asset
    app.setWindowIcon(QIcon(str(asset("gekko.ico"))))

    def excepthook(t, v, tb):
        msg = "".join(traceback.format_exception(t, v, tb))
        log.error("Unhandled error:\n%s", msg)
        try:
            from .ui import dialogs
            dialogs.info(None, "Something went wrong", f"{v}\n\nThe log has the details (L).")
        except Exception:
            pass

    sys.excepthook = excepthook
    from .ui.main_window import MainWindow
    w = MainWindow()
    server = _listen(w)  # noqa: F841  (kept alive for the life of the app)
    w.show()
    w.updates.start()
    log.info("%s started", APP_NAME)
    code = app.exec()
    log.info("%s closed", APP_NAME)
    return code


def _quick_exit(code: int) -> None:
    """Leave without Python tearing down Qt objects one by one at exit, which can crash on Windows after the
    window has already closed cleanly. Everything is saved by then; logs are flushed first."""
    import logging
    import threading
    # flush in a helper thread so a stuck handler can't keep Gekko open
    t = threading.Thread(target=logging.shutdown, daemon=True)
    t.start()
    t.join(3)
    for stream in (sys.stdout, sys.stderr):   # both are None in the packaged app (no console)
        try:
            if stream:
                stream.flush()
        except Exception:
            pass
    os._exit(code or 0)


if __name__ == "__main__":
    _quick_exit(main())
