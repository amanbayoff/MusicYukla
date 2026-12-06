"""2-band: ⏸/▶ (to'xtatish va davom ettirish), to'xtatilgan holat diskda, cheklov kutishida ham ⏸."""
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication  # noqa: E402

from app import downloader, queue_store  # noqa: E402
from app.config import Settings  # noqa: E402
from app.models import ST_CANCEL, ST_DONE, ST_PAUSE, ST_RUN, ST_WAIT, Track  # noqa: E402

_app = QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))


class _Hist:
    def is_downloaded(self, tr):
        return False

    def add(self, *a):
        pass


def _wait(cond, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        _app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


class Slow:
    """Haqiqiy yuklovchidek: chala fayl yozadi, to'xtatish signalini kuzatadi, release() dan keyin tugaydi."""

    def __init__(self):
        self.go = threading.Event()
        self.calls = {}

    def __call__(self, track, dest, *, cancel, workdir, progress, **kw):
        self.calls[track.video_id] = self.calls.get(track.video_id, 0) + 1
        os.makedirs(workdir, exist_ok=True)
        part = os.path.join(workdir, "a.webm.part")
        with open(part, "ab") as f:
            f.write(b"x" * 100)
        progress(0.4)
        while not self.go.is_set():
            if cancel.is_set():
                raise downloader.Cancelled()
            time.sleep(0.02)
        os.makedirs(dest, exist_ok=True)
        p = os.path.join(dest, track.video_id + ".mp3")
        open(p, "wb").write(b"x")
        return p, True


def _mgr(tmp_path, proc, qp=None, parallel=2):
    s = Settings(str(tmp_path / "s.json"))
    s.set("download_dir", str(tmp_path / "out"))
    s.set("parallel", parallel)
    store = queue_store.QueueStore(qp) if qp else None
    return downloader.DownloadManager(s, _Hist(), processor=proc, store=store)


def _tracks(n):
    return [Track(video_id=f"v{i}", title=f"Song {i}", artists=["A"]) for i in range(n)]


def test_pause_running_keeps_part_and_resume_continues(tmp_path):
    proc = Slow()
    qp = str(tmp_path / "q.json")
    m = _mgr(tmp_path, proc, qp, parallel=1)
    b = m.enqueue(_tracks(2), "X", False, False)
    it0 = b.items[0]
    assert _wait(lambda: it0.status == ST_RUN)
    m.pause_item(b.id, it0.uid)
    assert _wait(lambda: it0.status == ST_PAUSE)
    part = os.path.join(queue_store.item_workdir(it0.uid), "a.webm.part")
    assert os.path.isfile(part)                         # to'xtatilganda .part saqlanadi
    assert _wait(lambda: b.items[1].status == ST_RUN)   # navbatdagi boshlandi
    proc.go.set()
    assert _wait(lambda: b.items[1].status == ST_DONE and b.finished)
    assert it0.status == ST_PAUSE and not b.complete     # to'xtatilgani o'zi boshlanmadi
    m.flush()
    saved = json.load(open(qp, encoding="utf-8"))["batches"][0]["items"]
    assert [x["status"] for x in saved] == [ST_PAUSE, ST_DONE]
    m.resume_item(b.id, it0.uid)
    assert _wait(lambda: it0.status == ST_DONE and b.complete)
    assert proc.calls["v0"] == 2
    assert os.path.getsize(part) == 200                 # ikkinchi urinish o'sha .part ga davom yozdi


def test_pause_waiting_item_is_skipped_until_resumed(tmp_path):
    proc = Slow()
    m = _mgr(tmp_path, proc, parallel=1)
    b = m.enqueue(_tracks(3), "X", False, False)
    assert _wait(lambda: b.items[0].status == ST_RUN)
    m.pause_item(b.id, b.items[2].uid)                  # hali boshlanmagan
    assert b.items[2].status == ST_PAUSE
    proc.go.set()
    assert _wait(lambda: b.finished)
    assert [it.status for it in b.items] == [ST_DONE, ST_DONE, ST_PAUSE]
    assert "v2" not in proc.calls


def test_pause_all_and_resume_all(tmp_path):
    proc = Slow()
    m = _mgr(tmp_path, proc, parallel=2)
    b = m.enqueue(_tracks(4), "X", False, False)
    assert _wait(lambda: sum(it.status == ST_RUN for it in b.items) == 2)
    m.pause_all()
    assert _wait(lambda: all(it.status == ST_PAUSE for it in b.items))
    assert not m.active() and m.has_paused()
    proc.go.set()
    m.resume_all()
    assert _wait(lambda: b.complete and all(it.status == ST_DONE for it in b.items))


def test_paused_state_survives_restart(tmp_path):
    proc = Slow()
    qp = str(tmp_path / "q.json")
    m = _mgr(tmp_path, proc, qp, parallel=1)
    b = m.enqueue(_tracks(2), "X", False, False)
    assert _wait(lambda: b.items[0].status == ST_RUN)
    m.pause_item(b.id, b.items[1].uid)
    assert m.shutdown(timeout=5)
    proc.go.set()
    m2 = _mgr(tmp_path, proc, qp, parallel=1)
    m2.restore(resume=True)
    b2 = m2.batches[0]
    assert _wait(lambda: b2.items[0].status == ST_DONE and b2.finished)
    assert b2.items[1].status == ST_PAUSE               # qayta ochilganda o'zi boshlanmadi
    m2.resume_item(b2.id, b2.items[1].uid)
    assert _wait(lambda: b2.complete)


def test_pause_works_during_throttle_wait(tmp_path, monkeypatch):
    monkeypatch.setattr(downloader, "THROTTLE_WAIT", (30.0, 30.0))
    calls = []

    def proc(track, dest, **kw):
        calls.append(1)
        raise RuntimeError("ERROR: Unable to download webpage: HTTP Error 429: Too Many Requests")

    m = _mgr(tmp_path, proc, parallel=1)
    b = m.enqueue(_tracks(1), "X", False, False)
    it = b.items[0]
    assert _wait(lambda: "429" in "".join(calls and ["429"]) and it.status == ST_WAIT and it.message)
    t0 = time.time()
    m.pause_item(b.id, it.uid)
    assert _wait(lambda: it.status == ST_PAUSE, timeout=3)
    assert time.time() - t0 < 2.5 and len(calls) == 1   # 30 s kutmadi, qayta urinmadi


def test_cancel_paused_removes_partial(tmp_path):
    proc = Slow()
    m = _mgr(tmp_path, proc, parallel=1)
    b = m.enqueue(_tracks(1), "X", False, False)
    it = b.items[0]
    assert _wait(lambda: it.status == ST_RUN)
    m.pause_item(b.id, it.uid)
    assert _wait(lambda: it.status == ST_PAUSE)
    wd = queue_store.item_workdir(it.uid)
    assert os.path.isdir(wd)
    m.cancel(b.id)
    assert it.status == ST_CANCEL and not os.path.exists(wd)
