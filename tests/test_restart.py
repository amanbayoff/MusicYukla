"""4-band: yt-dlp yangilangach "Qayta ishga tushirish" - navbat saqlanadi, chalalar to'xtatiladi, keyin davom etadi."""
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication  # noqa: E402

import main  # noqa: E402
from app import downloader, queue_store  # noqa: E402
from app.config import Settings  # noqa: E402
from app.models import ST_DONE, ST_PAUSE, ST_RUN, ST_WAIT, Track  # noqa: E402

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
    def __init__(self):
        self.go = threading.Event()
        self.parts = {}

    def __call__(self, track, dest, *, cancel, workdir, progress, **kw):
        os.makedirs(workdir, exist_ok=True)
        part = os.path.join(workdir, "a.part")
        with open(part, "ab") as f:
            f.write(b"x" * 10)
        self.parts[track.video_id] = part
        progress(0.5)
        while not self.go.is_set():
            if cancel.is_set():
                raise downloader.Cancelled()
            time.sleep(0.02)
        os.makedirs(dest, exist_ok=True)
        p = os.path.join(dest, track.video_id + ".mp3")
        open(p, "wb").write(b"x")
        return p, True


def _mgr(tmp_path, proc, qp, auto_resume=True):
    s = Settings(str(tmp_path / "s.json"))
    s.set("download_dir", str(tmp_path / "out"))
    s.set("parallel", 2)
    s.set("auto_resume", auto_resume)
    return s, downloader.DownloadManager(s, _Hist(), processor=proc, store=queue_store.QueueStore(qp))


def test_restart_command_adds_resume_flag():
    prog, args = main.restart_command(["C:/app/MusicYukla.exe", "--minimized", "--resume"], True, "C:/app/MusicYukla.exe")
    assert prog == "C:/app/MusicYukla.exe" and args == ["--resume"]
    prog, args = main.restart_command(["main.py", "--x"], False, "python.exe")
    assert prog == "python.exe" and args[0].endswith("main.py") and args[1:] == ["--x", "--resume"]


def test_should_resume():
    class S(dict):
        def get(self, k):
            return dict.get(self, k)
    assert main.should_resume(S(auto_resume=True), ["a"])
    assert not main.should_resume(S(auto_resume=False), ["a"])
    assert main.should_resume(S(auto_resume=False), ["a", "--resume"])  # qayta ishga tushirishdan keyin har doim


def test_restart_keeps_queue_and_resumes_in_new_process(tmp_path):
    proc = Slow()
    qp = str(tmp_path / "q.json")
    # foydalanuvchi avtomatik davom etishni o'chirgan bo'lsa ham, qayta ishga tushirish davom ettiradi
    s, m = _mgr(tmp_path, proc, qp, auto_resume=False)
    b = m.enqueue([Track(video_id=f"v{i}", title=f"S{i}", artists=["A"]) for i in range(3)], "X", False, False)
    assert _wait(lambda: sum(it.status == ST_RUN for it in b.items) == 2)
    m.pause_item(b.id, b.items[2].uid)                      # foydalanuvchi o'zi to'xtatgan
    started = []
    ok = main.perform_restart(m, lambda prog, args: started.append((prog, args)) or True, "app.exe", ["--resume"])
    assert ok and started
    # yangi jarayon boshlanishidan OLDIN: ishlayotganlar to'xtagan va "kutmoqda" bo'lib saqlangan
    saved = json.load(open(qp, encoding="utf-8"))["batches"][0]["items"]
    assert [x["status"] for x in saved] == [ST_WAIT, ST_WAIT, ST_PAUSE]
    assert all(os.path.getsize(proc.parts[f"v{i}"]) == 10 for i in range(2))   # .part saqlandi
    assert not any(it.owned for it in b.items)

    proc.go.set()
    s2, m2 = _mgr(tmp_path, proc, qp, auto_resume=False)
    m2.restore(resume=main.should_resume(s2, ["app.exe", "--resume"]))
    b2 = m2.batches[0]
    assert _wait(lambda: b2.items[0].status == ST_DONE and b2.items[1].status == ST_DONE)
    assert b2.items[2].status == ST_PAUSE                   # to'xtatilgani to'xtatilgan qoldi
    assert os.path.getsize(proc.parts["v0"]) == 20           # o'sha .part ga davom yozildi


def test_failed_restart_keeps_downloading(tmp_path):
    proc = Slow()
    s, m = _mgr(tmp_path, proc, str(tmp_path / "q.json"))
    b = m.enqueue([Track(video_id="v0", title="S", artists=["A"])], "X", False, False)
    assert _wait(lambda: b.items[0].status == ST_RUN)
    assert not main.perform_restart(m, lambda prog, args: False, "app.exe", [])
    proc.go.set()
    assert _wait(lambda: b.items[0].status == ST_DONE)      # shu jarayonda davom etdi
