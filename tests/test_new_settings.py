"""1.2.0 sozlamalari: tezlik chegarasi, fayl bor bo'lsa, hammasi yuklangach (uxlatish/o'chirish)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from app import downloader, power  # noqa: E402
from app.config import Settings  # noqa: E402
from app.models import ST_DONE, ST_ERR, ST_NET, ST_PAUSE, ST_RUN, ST_SKIP, ST_WAIT, Track  # noqa: E402


@pytest.fixture(autouse=True)
def _restore_globals():
    old = downloader.RATE_LIMIT, downloader.ON_EXISTS
    yield
    downloader.RATE_LIMIT, downloader.ON_EXISTS = old


# ------------------------------------------------------------------ tezlik
def test_rate_limit_split_between_parallel():
    downloader.set_rate_limit(2048, 4)
    assert downloader.RATE_LIMIT == 2048 * 1024 // 4
    assert downloader.ytdlp_base_opts()["ratelimit"] == 2048 * 1024 // 4
    downloader.set_rate_limit(1024, 0)  # noto'g'ri parallel -> 1
    assert downloader.RATE_LIMIT == 1024 * 1024


def test_rate_limit_off():
    downloader.set_rate_limit(0, 3)
    assert downloader.RATE_LIMIT == 0
    assert "ratelimit" not in downloader.ytdlp_base_opts()


# ------------------------------------------------------------------ fayl bor bo'lsa
def test_resolve_existing_modes(tmp_path):
    f = tmp_path / "a.mp3"
    new = str(tmp_path / "b.mp3")
    assert downloader.resolve_existing(new, False, "skip") == (new, False)  # fayl yo'q
    f.write_bytes(b"x")
    p = str(f)
    downloader.ON_EXISTS = "auto"
    assert downloader.resolve_existing(p, False, "skip") == (p, True)
    assert downloader.resolve_existing(p, False, "rename") == (str(tmp_path / "a (2).mp3"), False)
    downloader.ON_EXISTS = "skip"
    assert downloader.resolve_existing(p, False, "rename") == (p, True)
    downloader.ON_EXISTS = "overwrite"
    assert downloader.resolve_existing(p, False, "skip") == (p, False)
    downloader.ON_EXISTS = "rename"
    assert downloader.resolve_existing(p, False, "skip") == (str(tmp_path / "a (2).mp3"), False)
    assert downloader.resolve_existing(p, True, "skip") == (p, False)  # force: har doim ustiga


def _fake_track_run(monkeypatch, tmp_path):
    """process_track ning yuklash/kodlash qismlarini soxta qiladi: yakuniy faylga 'NEW' yoziladi."""
    def fetch(video_id, workdir, cancel=None, progress=None):
        p = os.path.join(workdir, video_id + ".webm")
        open(p, "wb").write(b"src")
        return p, {}

    def to_mp3(src, dst, kbps, cancel=None, normalize=False):
        open(dst, "wb").write(b"NEW" * 5000)

    monkeypatch.setattr(downloader, "fetch_audio", fetch)
    monkeypatch.setattr(downloader, "to_mp3", to_mp3)
    monkeypatch.setattr(downloader, "fetch_cover", lambda urls: None)
    monkeypatch.setattr(downloader, "write_tags", lambda *a, **k: None)
    tr = Track(video_id="vid1", title="Qo'shiq", artists=["Artist"])
    name = downloader.make_filename("Artist", tr.file_title, None)
    old = tmp_path / name
    old.write_bytes(b"OLD" * 5000)
    return tr, str(old)


@pytest.mark.parametrize("mode,expect_fresh,expect_old,expect_copy", [
    ("auto", False, b"OLD", False),
    ("skip", False, b"OLD", False),
    ("overwrite", True, b"NEW", False),
    ("rename", True, b"OLD", True),
])
def test_process_track_on_exists(monkeypatch, tmp_path, mode, expect_fresh, expect_old, expect_copy):
    tr, old = _fake_track_run(monkeypatch, tmp_path)
    downloader.ON_EXISTS = mode
    path, fresh = downloader.process_track(tr, str(tmp_path))
    assert fresh is expect_fresh
    assert open(old, "rb").read(3) == expect_old
    base, ext = os.path.splitext(old)
    assert os.path.isfile(base + " (2)" + ext) is expect_copy
    if expect_copy:
        assert path == base + " (2)" + ext


# ------------------------------------------------------------------ hammasi yuklangach
class _It:
    def __init__(self, st):
        self.status = st


class _B:
    def __init__(self, *sts):
        self.items = [_It(s) for s in sts]


def test_queue_idle():
    assert power.queue_idle([])
    assert power.queue_idle([_B(ST_DONE, ST_ERR, ST_SKIP)])
    for st in (ST_WAIT, ST_RUN, ST_NET, ST_PAUSE):
        assert not power.queue_idle([_B(ST_DONE), _B(ST_DONE, st)]), st


def test_power_run_uses_runner():
    calls = []
    assert power.run("sleep", runner=lambda a: calls.append(a) or True)
    assert power.run("shutdown", runner=lambda a: calls.append(a) or True)
    assert not power.run("none", runner=lambda a: calls.append(a) or True)
    assert not power.run("reboot", runner=lambda a: calls.append(a) or True)
    assert calls == ["sleep", "shutdown"]


# ------------------------------------------------------------------ sozlamalar fayli
def test_settings_validation(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"rate_limit_kbs": 777, "on_exists": "xyz", "after_all": "shutdown"}),
                    encoding="utf-8")
    s = Settings(str(path))
    assert s.get("rate_limit_kbs") == 0
    assert s.get("on_exists") == "auto"
    assert s.get("after_all") == "none"  # o'chirish tanlovi keyingi ochilishga o'tmaydi
    path.write_text(json.dumps({"rate_limit_kbs": 2048, "on_exists": "rename"}), encoding="utf-8")
    s = Settings(str(path))
    assert s.get("rate_limit_kbs") == 2048 and s.get("on_exists") == "rename"
