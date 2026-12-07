"""17-band: MusicYukla -> YuklaPro (eski papkalar ko'chiriladi, nom o'zgargan relizda patch yo'q)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import paths, selfupdate  # noqa: E402
from tools import make_update  # noqa: E402


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))


def test_migrate_moves_dirs_and_rewrites_paths(tmp_path):
    old_roam = tmp_path / "roaming" / "MusicYukla"
    old_local = tmp_path / "local" / "MusicYukla"
    (old_local / "partial" / "abc").mkdir(parents=True)
    (old_local / "partial" / "abc" / "x.part").write_bytes(b"12345")
    old_roam.mkdir(parents=True)
    staging = str(old_local / "partial" / "abc")
    (old_roam / "queue.json").write_text(json.dumps(
        {"version": 1, "batches": [{"staging": staging, "items": [{"path": "D:/Music/a.mp3"}]}]}), encoding="utf-8")
    (old_roam / "settings.json").write_text(json.dumps({"language": "ru"}), encoding="utf-8")
    moved = paths.migrate_legacy()
    assert len(moved) == 2 and not old_roam.exists() and not old_local.exists()
    new_roam = tmp_path / "roaming" / "YuklaPro"
    q = json.loads((new_roam / "queue.json").read_text(encoding="utf-8"))
    assert q["batches"][0]["staging"] == str(tmp_path / "local" / "YuklaPro" / "partial" / "abc")
    assert q["batches"][0]["items"][0]["path"] == "D:/Music/a.mp3"
    assert (tmp_path / "local" / "YuklaPro" / "partial" / "abc" / "x.part").read_bytes() == b"12345"
    assert json.loads((new_roam / "settings.json").read_text(encoding="utf-8"))["language"] == "ru"
    assert paths.migrate_legacy() == []  # ikkinchi marta hech narsa qilmaydi


def test_migrate_keeps_existing_new_dir(tmp_path):
    (tmp_path / "roaming" / "MusicYukla").mkdir(parents=True)
    (tmp_path / "roaming" / "YuklaPro").mkdir(parents=True)
    assert paths.migrate_legacy() == []
    assert (tmp_path / "roaming" / "MusicYukla").exists()


def test_no_patch_when_exe_renamed(tmp_path):
    root = tmp_path / "dist" / "YuklaPro"
    root.mkdir(parents=True)
    (root / "YuklaPro.exe").write_bytes(b"new")
    (root / "lib.dll").write_bytes(b"same")
    selfupdate.write_manifest(str(root), "9.2.0")
    old = tmp_path / "old"
    old.mkdir()
    (old / "a.json").write_text(json.dumps({"version": "9.1.0", "files": {
        "MusicYukla.exe": {"sha256": "1", "size": 1},
        "lib.dll": {"sha256": selfupdate.sha256_file(str(root / "lib.dll")), "size": 4}}}))
    (old / "b.json").write_text(json.dumps({"version": "9.1.5", "files": {
        "YuklaPro.exe": {"sha256": "1", "size": 1}}}))
    info = make_update.release(str(tmp_path / "dist"), "9.2.0", str(old))
    assert list(info["patches"]) == ["9.1.5"]
    # eski (MusicYukla) o'rnatma: patch yo'q -> to'liq installer
    inst = tmp_path / "inst"
    inst.mkdir()
    (inst / "MusicYukla.exe").write_bytes(b"x")
    selfupdate.write_manifest(str(inst), "9.1.0")
    info["setup"] = {"name": "YuklaPro-Setup-9.2.0.exe", "size": 10, "sha256": "0"}
    assert selfupdate.make_plan(info, str(inst), can_write=True).mode == "full"


def test_icons_exist():
    for name in ("icon.png", "icon_small.png", "icon.ico"):
        assert os.path.isfile(paths.asset(name)), name
