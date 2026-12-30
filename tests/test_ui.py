"""The real window, offscreen: every screen opens, playing carries on across screens, the keys work, the queue,
the full-screen and mini players, ratings and playlists."""
from __future__ import annotations

import time

import pytest

from make_library import make


def settle(app, s: float = 0.3):
    end = time.time() + s
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


@pytest.fixture()
def win(fresh, qapp, monkeypatch):
    monkeypatch.setenv("GEKKO_FAKE_SPEED", "20")
    root = make(fresh / "lib")
    from gekko.core.db import get_db
    from gekko.jobs import scan
    from gekko.jobs.context import JobContext
    get_db().add_folder(str(root / "Music"))
    scan.scan(JobContext())
    # fresh singletons for this window
    from gekko.ui import covers, jobqueue, library, playback
    library._lib = None
    playback._pb = None
    jobqueue._queue = None
    from gekko.ui.main_window import MainWindow
    monkeypatch.setattr(MainWindow, "_start_scan", lambda self: None)
    w = MainWindow()
    w.identify.stop()
    w.resize(1440, 900)
    w.show()
    settle(qapp)
    yield w
    w.close()
    settle(qapp, 0.1)


def key(w, seq: str):
    from PySide6.QtGui import QKeySequence
    from PySide6.QtGui import QShortcut
    for sc in w.findChildren(QShortcut):
        if sc.key() == QKeySequence(seq):
            sc.activated.emit()
            return
    raise AssertionError(f"no shortcut {seq}")


def test_every_screen_opens(win, qapp):
    for k in ("songs", "albums", "artists", "genres", "playlists", "folders", "tidy", "look", "settings"):
        win.go(k)
        settle(qapp, 0.15)
        assert win.stack.currentWidget() is win.pages[k]
    assert win.songs_page.b.table.model_.rowCount() == 18


def test_music_keeps_playing_across_screens_and_keys(win, qapp):
    pb = win.pb
    t = win.songs_page.b.table
    win.go("songs")
    settle(qapp)
    first = t.model_.rows[0]["id"]
    t.play_from(first)
    settle(qapp)
    assert pb.queue[0] == first and pb.is_playing()
    for k in ("albums", "artists", "settings", "tidy"):
        win.go(k)
        settle(qapp, 0.1)
        assert pb.is_playing()
    key(win, "Space")
    assert not pb.is_playing()
    key(win, "Space")
    assert pb.is_playing()
    i = pb.index
    key(win, "Right")
    assert pb.index == i + 1
    v = pb.volume
    key(win, "-")
    assert pb.volume == v - 5
    key(win, "0")
    assert pb.muted
    key(win, "V")                      # nothing chosen on this screen: the playing song
    from gekko.core.db import get_db
    assert get_db().song(pb.current_id())["favourite"] == 1
    key(win, "]")
    key(win, "]")
    key(win, "]")
    assert get_db().song(pb.current_id())["rating"] == 3
    key(win, "R")
    assert pb.repeat == "all"
    key(win, "X")
    assert pb.shuffle


def test_songs_carry_on_to_the_next(win, qapp):
    pb = win.pb
    rows = win.lib.album_songs(win.lib.albums()[0]["key"])
    pb.play_rows(rows, None, "in_order", "Album")
    settle(qapp, 1.2)                 # 20x speed: the first 7 s song is over
    assert pb.index >= 1
    from gekko.core.db import get_db
    assert get_db().song(rows[0]["id"])["plays"] == 1


def test_queue_play_next_and_reorder(win, qapp):
    pb = win.pb
    ids = [r["id"] for r in win.lib.rows][:6]
    pb.play_ids(ids[:3])
    pb.play_next([ids[5]])
    assert pb.queue[1] == ids[5]
    pb.add([ids[4]])
    assert pb.queue[-1] == ids[4]
    pb.move([4], 1)
    assert pb.queue[1] == ids[4]
    pb.remove_at([1])
    assert ids[4] not in pb.queue
    cur = pb.current_id()
    pb.set_shuffle(True)
    assert pb.current_id() == cur and pb.queue[0] == cur
    pb.set_shuffle(False)
    assert pb.queue[:len(ids[:3])] == pb.queue[:3]


def test_full_and_mini_players(win, qapp):
    pb = win.pb
    pb.play_ids([r["id"] for r in win.lib.rows][:3])
    key(win, "P")
    settle(qapp)
    assert win.layers.currentIndex() == 1
    key(win, "Esc")
    assert win.layers.currentIndex() == 0
    key(win, "Ctrl+M")
    settle(qapp)
    assert win.property("mini") and win.modes.currentIndex() == 1 and win.width() < 500
    assert win.height() < 120, win.height()            # 1.2.3: the full window's parts held it tall
    assert win.mini.title.geometry().bottom() < win.mini.play.geometry().top() + 40
    from gekko.ui.main_window import is_topmost
    win.mini.pin.setChecked(True)
    assert win._top_timer.isActive() and is_topmost(win)
    win.mini.pin.setChecked(False)
    assert not win._top_timer.isActive() and not is_topmost(win)
    win.mini.pin.setChecked(True)
    assert pb.is_playing()
    key(win, "Ctrl+M")
    settle(qapp)
    assert not win.property("mini") and win.width() >= win.min_size[0] and win.height() >= win.min_size[1]
    assert not win._top_timer.isActive() and not is_topmost(win)
    # full screen and back
    win.toggle_full_screen()
    settle(qapp, 0.3)
    win.toggle_full_screen()
    settle(qapp, 0.3)
    assert win.updatesEnabled() and win.title_bar.isVisible()


def test_artist_album_pages_and_back(win, qapp):
    from gekko.ui.hub import hub
    hub.goto.emit("artist", "Aurora Lane")
    settle(qapp)
    assert win.stack.currentWidget() is win.artists_page and win.artists_page.stack.currentIndex() == 1
    assert win.artists_page.songs_b.table.model_.rowCount() == 7
    key(win, "Esc")
    assert win.artists_page.stack.currentIndex() == 0
    a = win.lib.albums()[0]
    hub.goto.emit("album", a["key"])
    settle(qapp)
    assert win.albums_page.stack.currentIndex() == 1


def test_playlists(win, qapp):
    from gekko.core.db import get_db
    from gekko.ui import actions
    ids = [r["id"] for r in win.lib.rows][:4]
    pid = get_db().add_playlist("Mine", "#9b86ff")
    actions.add_to_playlist(pid, ids)
    actions.add_to_playlist(pid, ids[:2])               # already there: not added twice
    assert get_db().playlist_song_ids(pid) == ids
    win.goto("playlist", pid)
    settle(qapp)
    assert win.playlists_page.b.table.model_.rowCount() == 4
    win.playlists_page._reordered(list(reversed(ids)))
    assert get_db().playlist_song_ids(pid) == list(reversed(ids))


def test_remove_from_library(win, qapp):
    from gekko.core.db import get_db
    from gekko.ui import actions
    r = win.lib.rows[0]
    actions.remove_from_library(win, [r["id"]])          # dialogs answer "accept" in tests
    assert get_db().song(r["id"]) is None
    assert any(x["path"] == r["path"] for x in get_db().removed())


def test_pages_built_again_leave_nothing_behind(win, qapp, monkeypatch):
    """Album, artist and genre pages make new lists and grids each time; the old ones must stop listening."""
    import sys
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: errors.append(a))
    from gekko.ui.covers import get_covers
    from gekko.ui.hub import hub
    for _ in range(3):
        hub.goto.emit("artist", "Aurora Lane")
        settle(qapp, 0.1)
        hub.goto.emit("genre", "Synthpop")
        settle(qapp, 0.1)
        win.genres_page.b._view("grid", save=False)
        hub.goto.emit("album", win.lib.albums()[0]["key"])
        settle(qapp, 0.1)
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)    # the old pages really go
    get_covers().ready.emit("song:1")
    get_covers().ready.emit("artist:Aurora Lane")
    hub.artistChanged.emit("Aurora Lane")
    win.pb.play_ids([r["id"] for r in win.lib.rows][:2])
    win.pb.toggle()
    settle(qapp, 0.3)
    assert not errors, errors


def test_history_records_every_play_in_order(win, qapp):
    """A, A again, B, then A: four entries, in order, the second A marked as a repeat in a row."""
    from gekko.core.db import get_db
    from gekko.ui import filters
    from gekko.ui.history import group_of, mark_repeats
    pb = win.pb
    rows = win.lib.album_songs(win.lib.albums()[0]["key"])
    a, b = rows[0]["id"], rows[1]["id"]
    pb.play_ids([a, a, b, a], context="Test")
    settle(qapp, 3.0)                         # 20x speed: every song is over
    hist = get_db().listens()
    assert [r["song_id"] for r in reversed(hist)][:4] == [a, a, b, a]
    assert all(r["counted"] for r in hist[:4]) and hist[0]["context"] == "Test"
    reps = mark_repeats(hist)
    chron = list(reversed(hist))
    assert [reps[r["id"]] for r in chron[:4]] == [1, 2, 1, 1]
    # filters: listened to / not listened to today
    f = filters.prepare(filters.new(listen=True, listen_preset="today"))
    heard = [r["id"] for r in win.lib.rows if filters.match(f, r)]
    assert set(heard) == {a, b}
    f = filters.prepare(filters.new(listen=False, listen_preset="today"))
    assert a not in [r["id"] for r in win.lib.rows if filters.match(f, r)]
    assert group_of(hist[0]["at"], "day")[1].startswith("Today")
    # the History screen, list and grid, every grouping
    win.go("history")
    hp = win.history_page
    for g in ("day", "week", "month", "year"):
        hp.group.set_value(g)
        hp.group.changed.emit(g)
        settle(qapp, 0.1)
        assert hp.tree.topLevelItemCount() == 1 and hp.tree.topLevelItem(0).childCount() == len(hist)
    hp.view.set_value("grid")
    hp._view("grid")
    settle(qapp, 0.2)
    assert hp.grid.grids and hp.grid.grids[0].model_.rowCount() == 2
    # between two dates that don't include today: nothing
    hp.range.set_dates("2020-01-01", "2020-01-31")
    hp.refresh()
    assert not hp.entries
    # one song's own history
    from gekko.ui.history import SongHistory
    sh = SongHistory()
    sh.set_song(a)
    assert sh.tree.topLevelItemCount() == 3


def test_tidy_detail_panel_filters_and_one_song(win, qapp):
    from pathlib import Path
    from gekko.core.settings import get_settings
    from gekko.core.db import get_db
    get_settings().set("tidy.sort_mode", "all")
    get_settings().set("library.sort_root", str(Path(get_db().folders()[0]).parent / "Sorted"))
    win.go("tidy")
    page = win.pages["tidy"]
    page.recompute()
    for _ in range(100):
        settle(qapp, 0.05)
        if page.plan and not page._busy:
            break
    assert page.plan and page.table.rowCount() == len(page.plan)
    # filters: moved = no hides them all (every song moves when sorting everything)
    page.tri["move"].set_value("no")
    page._fill()
    assert page.table.rowCount() == 0
    page._clear_filters()
    assert page.table.rowCount() == len(page.plan)
    # click a song: the panel shows it; keep its name and don't move it -> it's marked as changed by you
    page.table.selectRow(0)
    settle(qapp, 0.05)
    sid = page.detail.sid
    assert sid == page.shown[0]["id"]
    page.set_ov(sid, name="", folder="")
    p = next(p for p in page.plan if p["id"] == sid)
    assert p["edited"] and not p["rename"] and not p["move"]
    page.tri["edited"].set_value("yes")
    page._fill()
    assert [x["id"] for x in page.shown] == [sid]
    # overrides survive a restart of the page
    assert str(sid) in get_db().kv_get("tidy_overrides")
    page.clear_ov(sid)
    page._clear_filters()
    # a filter that's set shows it's set
    page.tri["cover"].set_value("yes")
    page._clear_filters()
    # duplicates tab opens and lists a copy
    import shutil
    from gekko.jobs import scan
    from gekko.jobs.context import JobContext
    src = Path(page.plan[0]["src"])
    shutil.copy(src, src.with_name(src.stem + " - Copy" + src.suffix))
    scan.scan(JobContext())
    from gekko.ui.library import get_library
    get_library().reload()
    page.tabs.set_value("dupes")
    page._tab("dupes")
    settle(qapp, 0.1)
    assert page.stack.currentWidget() is page.dupes
    page.dupes._refresh()
    assert page.dupes.tree.topLevelItemCount() >= 1


def test_lyrics_follow_after_switching_songs(qapp):
    """1.2.1: a song with short synced lyrics, then one with longer ones, before a repaint -> IndexError."""
    from gekko.ui.lyrics import LyricsView
    v = LyricsView()
    v.resize(300, 400)
    v.show()
    long = "\n".join(f"[00:{i:02d}.00]line {i}" for i in range(40))
    v.set_lyrics("[00:01.00]one\n[00:02.00]two", None)
    v.set_position(1.5)
    settle(qapp, 0.05)
    v.set_lyrics(long, None)
    v.set_position(30)
    assert v.cur == 30
    v.close()


def test_sorting_songs_and_grids(win, qapp):
    from gekko.core.settings import get_settings
    win.go("songs")
    b = win.pages["songs"].b
    settle(qapp, 0.1)
    # a field that isn't a column, both ways
    b.sorter.combo.setCurrentIndex(b.sorter.combo.findData("file"))
    names = [__import__("os").path.basename(r["path"]).casefold() for r in b.table.rows()]
    assert names == sorted(names)
    b.sorter.dir.click()
    names = [__import__("os").path.basename(r["path"]).casefold() for r in b.table.rows()]
    assert names == sorted(names, reverse=True) and b.sorter.dir.text() == "Z to A"
    assert get_settings().get("ui.songsort.songs") == {"by": "file", "desc": True}
    # a column, reversed: the header shows it too; clicking a header shows in the sort box
    b.sorter.combo.setCurrentIndex(b.sorter.combo.findData("length"))
    lens = [r["duration"] or 0 for r in b.table.rows()]
    assert lens == sorted(lens, reverse=True) and b.sorter.dir.text() == "Longest first"
    from PySide6.QtCore import Qt
    i = b.table.model_.cols.index("title")
    b.table.horizontalHeader().setSortIndicator(i, Qt.AscendingOrder)
    assert b.sorter.key == "title" and not b.sorter.desc
    # grids turn round too
    win.go("albums")
    page = win.pages["albums"]
    page.fill()
    first = [it["title"] for it in page.grid.model_.items]
    page.rev.click()
    assert [it["title"] for it in page.grid.model_.items] == first[::-1]
    page.rev.click()


def test_clicking_the_playing_title_opens_its_album(win, qapp):
    """1.2.4: the player bar passes a database row (no 'folder'), which crashed album_key."""
    from gekko.core.db import get_db
    from gekko.ui import actions
    from gekko.ui.hub import hub
    r = get_db().one("SELECT * FROM songs WHERE album IS NOT NULL AND album_artist IS NULL LIMIT 1") or \
        get_db().one("SELECT * FROM songs WHERE album IS NOT NULL LIMIT 1")
    seen = []
    hub.goto.connect(lambda *a: seen.append(a))
    actions.go_album(r)
    settle(qapp, 0.05)
    assert seen and seen[-1][0] == "album"


def test_quit_from_another_copy(win, qapp, monkeypatch):
    """Gekko.exe --quit (Tether and the update script use it) asks the open copy to close properly."""
    from gekko import app as gapp
    asked = []
    monkeypatch.setattr(win, "quit_properly", lambda: asked.append(True))
    import subprocess
    import sys
    from pathlib import Path
    server = gapp._listen(win)
    root = str(Path(__file__).resolve().parents[1])
    p = subprocess.Popen([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                          "from gekko.app import quit_running; sys.exit(quit_running())", root])
    for _ in range(200):
        settle(qapp, 0.05)
        if asked and p.poll() is not None:
            break
    assert asked and p.wait(10) == 0
    server.close()


def test_updating_from_inside(win, qapp, monkeypatch):
    from gekko import updates
    from gekko.core.app_updater import Release
    from gekko.ui import dialogs, update_ui

    class Fake:
        def __init__(self):
            self.installed = None
            self.progress = type("P", (), {"speed": 2_000_000})()

        def cant_update(self):
            return None

        def check(self):
            return Release(version="9.9.9", page="", notes="New things\n- one\n- two", asset="Gekko-v9.9.9-windows.zip",
                           url="http://x/", size=50_000_000, newer=True)

        def download(self, r, progress=None, cancelled=None):
            for i in range(5):
                progress(i * 10_000_000, r.size)
            progress(r.size, r.size)
            return None

        def install(self, restart=True, restart_args=""):
            self.installed = restart

    fake = Fake()
    monkeypatch.setattr(updates, "get_updater", lambda: fake)
    asks = []
    monkeypatch.setattr(dialogs, "ask", lambda *a, **k: asks.append(a[2]) or True)
    monkeypatch.setattr(dialogs, "choose", lambda *a, **k: "quit")
    u = win.updates
    u.check(quiet=True)
    for _ in range(60):
        settle(qapp, 0.05)
        if u.state == "available":
            break
    assert u.state == "available" and win.status.update_chip.isVisible()
    assert "Update to 9.9.9" in win.status.update_chip.text()
    u.update()
    for _ in range(100):
        settle(qapp, 0.05)
        if u.state == "ready":
            break
    assert u.state == "ready" and "47.7 MB" in asks[0] and "New things" in asks[0]
    assert u.install_on_quit and not u.restart_on_quit
    u.on_quit()
    assert fake.installed is False
    u.install_on_quit = False
    u.state = "idle"
    u.release = None
    win._update_changed()
    assert not win.status.update_chip.isVisible()
    _ = update_ui


def test_updated_to_and_selftest_done(fresh):
    from gekko import VERSION, updates
    from gekko.core import paths
    from gekko.core.settings import get_settings
    s = get_settings()
    s.set("app.lastVersion", "0.0.1")
    assert updates.just_updated(s) == VERSION
    assert updates.just_updated(s) is None
    assert updates.selftest_update_done() == 0
    assert (paths.data_dir() / "logs" / "update-selftest.txt").read_text().strip() == f"UPDATED {VERSION}"


def test_restart_now_quits_only_once_the_install_started(win, qapp, monkeypatch):
    """UPDATES.md "Quit only if the install started" (kit 1.2)."""
    from gekko import updates
    from gekko.core.app_updater import Release, UpdateError
    from gekko.ui import dialogs
    order = []

    class Fake:
        fail = True

        def install(self, restart=True, restart_args=""):
            order.append(("install", restart))
            if self.fail:
                raise UpdateError("The download is missing.")

    fake = Fake()
    monkeypatch.setattr(updates, "get_updater", lambda: fake)
    shown = []
    monkeypatch.setattr(dialogs, "info", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(win, "quit_for_update", lambda: order.append(("quit",)))
    u = win.updates
    u.release = Release(version="9.9.9", page="", notes="", asset="a-windows.zip", url="http://x/", size=1, newer=True)
    u.state = "ready"
    # it fails: Gekko says why, stays open, and the update is still ready to try again
    u.restart_now()
    assert order == [("install", True)] and "The download is missing." in shown[0]
    assert u.state == "ready" and not u.install_on_quit
    win._update_changed()
    assert "Install 9.9.9" in win.status.update_chip.text()
    # it starts: only then does Gekko quit, and closing doesn't start it a second time
    fake.fail = False
    order.clear()
    u.restart_now()
    assert order == [("install", True), ("quit",)]
    u.on_quit()
    assert order == [("install", True), ("quit",)]
    # When I quit: installed on the way out; a failure only goes to the log
    fake.fail = True
    order.clear()
    u.install_on_quit, u.restart_on_quit = True, False
    u.on_quit()
    assert order == [("install", False)]
    u.install_on_quit = False
    u.state, u.release = "idle", None
    win._update_changed()
