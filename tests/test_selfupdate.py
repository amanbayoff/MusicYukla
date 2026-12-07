"""15-band: dastur ichidagi delta yangilanish (app/selfupdate.py, tools/make_update.py, ui/app_update.py)."""
import hashlib
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from app import selfupdate as su  # noqa: E402
from tools import make_update  # noqa: E402


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))


def _write(root, rel, data: bytes):
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def _read(root, rel):
    with open(os.path.join(root, *rel.split("/")), "rb") as f:
        return f.read()


OLD = {"YuklaPro.exe": b"exe-v1" * 100, "_internal/python312.dll": b"py" * 5000,
       "_internal/PySide6/Qt6Core.dll": b"qt" * 20000, "_internal/old_only.pyd": b"gone"}
NEW = {"YuklaPro.exe": b"exe-v2" * 100, "_internal/python312.dll": b"py" * 5000,
       "_internal/PySide6/Qt6Core.dll": b"qt" * 20000, "_internal/new/extra.dll": b"extra"}


def _build(tmp_path, name, files, version):
    root = str(tmp_path / name / "YuklaPro")
    for rel, data in files.items():
        _write(root, rel, data)
    su.write_manifest(root, version)
    return root


class _Resp:
    def __init__(self, data):
        self.data = data
        self.headers = {"content-length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, n):
        buf = io.BytesIO(self.data)
        while chunk := buf.read(n):
            yield chunk


def _release(tmp_path, old_root):
    """Yangi versiya yig'iladi, eski update.json bilan patch yasaladi (CI dagi kabi)."""
    new_root = _build(tmp_path, "dist", NEW, "9.1.0")
    dist = os.path.dirname(new_root)
    with open(os.path.join(dist, "YuklaPro-Setup-9.1.0.exe"), "wb") as f:
        f.write(b"S" * 200_000)
    olddir = tmp_path / "old"
    olddir.mkdir()
    with open(old_root + "/manifest.json", encoding="utf-8") as f:
        (olddir / "v9.0.0.json").write_text(f.read(), encoding="utf-8")
    info = make_update.release(dist, "9.1.0", str(olddir))
    files = {}
    for n in os.listdir(dist):
        p = os.path.join(dist, n)
        if os.path.isfile(p):
            with open(p, "rb") as f:
                files[n] = f.read()
    return info, files


def _fake_get(files):
    def get(url, **kw):
        return _Resp(files[url.rsplit("/", 1)[1]])
    return get


def test_manifest_skips_and_hashes(tmp_path):
    root = _build(tmp_path, "a", OLD, "9.0.0")
    _write(root, "selftest.txt", b"x")
    _write(root, "unins000.exe", b"x")
    _write(root, "_internal/a.dll" + su.OLD_SUFFIX, b"x")
    man = su.build_manifest(root, "9.0.0")
    assert set(man["files"]) == set(OLD)
    assert man["files"]["YuklaPro.exe"]["sha256"] == hashlib.sha256(OLD["YuklaPro.exe"]).hexdigest()
    assert su.load_manifest(root)["version"] == "9.0.0"


def test_release_makes_small_patch(tmp_path):
    old_root = _build(tmp_path, "inst", OLD, "9.0.0")
    info, files = _release(tmp_path, old_root)
    p = info["patches"]["9.0.0"]
    assert p["name"] == "YuklaPro-patch-from-9.0.0.zip"
    assert sorted(p["files"]) == ["YuklaPro.exe", "_internal/new/extra.dll"]  # o'zgarmaganlar yo'q
    assert p["size"] == len(files[p["name"]]) and p["size"] < 2000
    assert info["setup"]["size"] == 200_000
    assert json.loads(files["update.json"])["version"] == "9.1.0"


def test_release_rejects_stale_manifest(tmp_path):
    root = _build(tmp_path, "dist", NEW, "9.1.0")
    _write(root, "YuklaPro.exe", b"changed after manifest")
    with pytest.raises(SystemExit):
        make_update.release(os.path.dirname(root), "9.1.0", None)


def test_plan_variants(tmp_path):
    old_root = _build(tmp_path, "inst", OLD, "9.0.0")
    info, _ = _release(tmp_path, old_root)
    plan = su.make_plan(info, old_root, can_write=True)
    assert plan.mode == "delta" and plan.need == ["YuklaPro.exe", "_internal/new/extra.dll"]
    assert plan.remove == ["_internal/old_only.pyd"]
    assert plan.url.endswith("/releases/download/v9.1.0/YuklaPro-patch-from-9.0.0.zip")
    assert su.make_plan(info, old_root, can_write=False).mode == "full"      # Program Files, huquq yo'q
    assert su.make_plan(info, None).mode == "full"                           # manifest yo'q
    assert su.make_plan(info, old_root, portable=True).mode == "portable"
    no_patch = dict(info, patches={})
    assert su.make_plan(no_patch, old_root, can_write=True).mode == "full"   # bir necha versiya o'tkazilgan
    assert su.make_plan(dict(info, version="9.0.0"), old_root, can_write=True) is None
    # foydalanuvchi faylni buzgan (hajmi boshqa): patch'da yo'q -> to'liq installer
    _write(old_root, "_internal/python312.dll", b"broken")
    assert su.make_plan(info, old_root, can_write=True).mode == "full"


def test_stage_and_apply_delta(tmp_path):
    old_root = _build(tmp_path, "inst", OLD, "9.0.0")
    _write(old_root, "README.md", b"readme")  # installer qo'shgan, manifestda yo'q - tegilmaydi
    info, files = _release(tmp_path, old_root)
    plan = su.make_plan(info, old_root, can_write=True)
    seen = []
    sdir = su.stage(plan, old_root, progress=seen.append, get=_fake_get(files))
    assert seen[-1] == 100
    assert _read(old_root, "YuklaPro.exe") == OLD["YuklaPro.exe"]  # hali almashtirilmagan
    su.apply_delta(sdir, old_root)
    for rel, data in NEW.items():
        assert _read(old_root, rel) == data
    assert not os.path.exists(os.path.join(old_root, "_internal", "old_only.pyd"))
    assert su.load_manifest(old_root)["version"] == "9.1.0"
    assert su.build_manifest(old_root, "9.1.0")["files"] == info["files"]
    assert _read(old_root, "README.md") == b"readme"
    assert not os.path.exists(sdir)
    # eski fayllar keyingi ochilishda tozalanadi
    assert os.path.exists(os.path.join(old_root, "YuklaPro.exe" + su.OLD_SUFFIX))
    su.cleanup(old_root)
    left = [n for _d, _s, ns in os.walk(old_root) for n in ns if n.endswith(su.OLD_SUFFIX)]
    assert left == []
    assert su.make_plan(info, old_root, can_write=True) is None  # endi yangi versiya o'rnatilgan


def test_stage_rejects_corrupt_download(tmp_path):
    old_root = _build(tmp_path, "inst", OLD, "9.0.0")
    info, files = _release(tmp_path, old_root)
    plan = su.make_plan(info, old_root, can_write=True)
    files[plan.asset["name"]] = files[plan.asset["name"]][:-10] + b"0" * 10
    with pytest.raises(RuntimeError):
        su.stage(plan, old_root, get=_fake_get(files))
    assert _read(old_root, "YuklaPro.exe") == OLD["YuklaPro.exe"]


def test_apply_rolls_back_on_error(tmp_path, monkeypatch):
    old_root = _build(tmp_path, "inst", OLD, "9.0.0")
    info, files = _release(tmp_path, old_root)
    plan = su.make_plan(info, old_root, can_write=True)
    sdir = su.stage(plan, old_root, get=_fake_get(files))
    real_move = su.shutil.move
    calls = []

    def flaky(src, dst):
        calls.append(dst)
        if len(calls) == 2:
            raise PermissionError("band")
        return real_move(src, dst)

    monkeypatch.setattr(su.shutil, "move", flaky)
    with pytest.raises(PermissionError):
        su.apply_delta(sdir, old_root)
    assert su.build_manifest(old_root, "9.0.0")["files"] == su.load_manifest(old_root)["files"]
    for rel, data in OLD.items():
        assert _read(old_root, rel) == data
    assert not os.path.exists(os.path.join(old_root, "_internal", "new", "extra.dll"))


def test_finish_relaunches(tmp_path, monkeypatch):
    import subprocess
    old_root = _build(tmp_path, "inst", OLD, "9.0.0")
    info, files = _release(tmp_path, old_root)
    sdir = su.stage(su.make_plan(info, old_root, can_write=True), old_root, get=_fake_get(files))
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: started.append(args))
    exe = os.path.join(old_root, "YuklaPro.exe")
    assert su.finish(sdir, exe, ["--resume"]) == "ok"
    assert started == [[exe, "--resume"]]
    assert _read(old_root, "YuklaPro.exe") == NEW["YuklaPro.exe"]


def test_finish_full_runs_installer(tmp_path, monkeypatch):
    import subprocess
    old_root = _build(tmp_path, "inst", OLD, "9.0.0")
    info, files = _release(tmp_path, old_root)
    sdir = su.stage(su.make_plan(info, old_root, can_write=False), old_root, get=_fake_get(files))
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: started.append(args))
    assert su.finish(sdir, os.path.join(old_root, "YuklaPro.exe"), ["--resume"]) == "installer"
    assert started[0][0].endswith("YuklaPro-Setup-9.1.0.exe") and "/RELAUNCH" in started[0]
    assert _read(old_root, "YuklaPro.exe") == OLD["YuklaPro.exe"]


def test_portable_swap(tmp_path):
    exe = str(tmp_path / "YuklaPro-Portable.exe")
    with open(exe, "wb") as f:
        f.write(b"old")
    sdir = tmp_path / "s"
    sdir.mkdir()
    (sdir / "new.exe").write_bytes(b"new")
    (sdir / "plan.json").write_text(json.dumps({"mode": "portable", "file": str(sdir / "new.exe")}))
    su.apply_portable(str(sdir), exe)
    assert open(exe, "rb").read() == b"new"
    su.cleanup(None, exe)
    assert not os.path.exists(exe + su.OLD_SUFFIX)


def test_main_finish_update_exits(tmp_path, monkeypatch):
    import main
    calls = []
    monkeypatch.setattr(su, "finish", lambda s, e, a: calls.append((s, a)) or "OSError: x")
    codes = []
    main.finish_update("staged", ["--resume"], exit_=codes.append)
    assert calls == [("staged", ["--resume"])] and codes == [0]
    with open(os.path.join(os.environ["APPDATA"], "YuklaPro", "error.log"), encoding="utf-8") as f:
        assert "OSError: x" in f.read()


def test_controller_flow(tmp_path):
    from PySide6.QtCore import QCoreApplication
    from app.config import Settings
    from ui.app_update import AVAILABLE, LATEST, READY, AppUpdate
    app = QCoreApplication.instance() or QCoreApplication([])
    old_root = _build(tmp_path, "inst", OLD, "9.0.0")
    info, files = _release(tmp_path, old_root)
    settings = Settings(str(tmp_path / "s.json"))

    def stage(plan, root, progress=None):
        return su.stage(plan, root, progress, get=_fake_get(files))

    au = AppUpdate(settings, supported=True, fetch=lambda: info, stage=stage,
                   plan_args=lambda: (old_root, False))
    assert au.due()

    def wait(state):
        end = time.time() + 10
        while time.time() < end and au.state != state:
            app.processEvents()
            time.sleep(0.01)
        assert au.state == state, au.text()

    au.check(silent=True)
    wait(AVAILABLE)
    assert "9.1.0" in au.text() and not au.due()
    au.download()
    wait(READY)
    assert os.path.isfile(os.path.join(au.staged, "plan.json"))
    au2 = AppUpdate(settings, supported=True, fetch=lambda: dict(info, version="9.0.0"),
                    plan_args=lambda: (old_root, False))
    au2.check()
    wait_state = au2
    end = time.time() + 10
    while time.time() < end and wait_state.state != LATEST:
        app.processEvents()
        time.sleep(0.01)
    assert au2.state == LATEST
    assert not AppUpdate(settings, supported=False).due()


def test_fetch_info_falls_back_to_old_repo_name(monkeypatch):
    import requests
    urls = []

    class R:
        def __init__(self, url):
            self.url = url

        def raise_for_status(self):
            if "YuklaPro" in self.url:
                raise requests.HTTPError("404")

        def json(self):
            return {"version": "9.9.9", "files": {}, "setup": {"name": "S.exe", "size": 1, "sha256": "0"}}

    monkeypatch.setattr(requests, "get", lambda url, timeout=0: urls.append(url) or R(url))
    info = su.fetch_info()
    assert len(urls) == 2 and "MusicYukla" in info["_releases"]
    plan = su.make_plan(info, None)
    assert plan.url == "https://github.com/amanbayoff/MusicYukla/releases/download/v9.9.9/S.exe"
