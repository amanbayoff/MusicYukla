"""Reliz uchun yangilanish fayllari (GitHub Actions, selftest'dan keyin).

  python tools/make_update.py manifest dist/YuklaPro 1.3.0
      -> dist/YuklaPro/manifest.json (build.bat: PyInstaller'dan keyin, Inno Setup'dan oldin)
  python tools/make_update.py release --dist dist --version 1.3.0 --old old_dir
      -> dist/update.json va dist/YuklaPro-patch-from-<eski>.zip
         (old_dir: oldingi relizlarning update.json fayllari, istalgan nom bilan)
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.selfupdate import (MANIFEST, build_manifest, make_patch, sha256_file,  # noqa: E402
                            ver_tuple, write_manifest)

APP = "YuklaPro"
# Bundan eski versiyalar patch'ni dastur ichida, o'zi ishlab turganda qo'llaydi va bu Windows'da ishlamaydi
# (band base_library.zip - WinError 32). Ularga patch berilmaydi: to'liq installer yuklanadi, u dastur yopilgach ishlaydi.
MIN_PATCH_FROM = "1.4.3"


def _asset(path: str) -> dict:
    return {"name": os.path.basename(path), "size": os.path.getsize(path), "sha256": sha256_file(path)}


def release(dist: str, version: str, old_dir: str | None, max_old: int = 5) -> dict:
    root = os.path.join(dist, APP)
    with open(os.path.join(root, MANIFEST), encoding="utf-8") as f:
        shipped = json.load(f)
    actual = build_manifest(root, version)
    if shipped.get("version") != version or shipped["files"] != actual["files"]:
        raise SystemExit("manifest.json papkadagi fayllarga mos emas (yig'ishdan keyin nimadir o'zgargan)")
    info = {"version": version, "files": actual["files"], "patches": {}}
    for key, name in (("setup", f"{APP}-Setup-{version}.exe"), ("portable", f"{APP}-Portable.exe")):
        path = os.path.join(dist, name)
        if os.path.isfile(path):
            info[key] = _asset(path)
    olds = []
    for path in glob.glob(os.path.join(old_dir, "*.json")) if old_dir else []:
        try:
            with open(path, encoding="utf-8") as f:
                old = json.load(f)
            if ver_tuple(old["version"]) < ver_tuple(version) and isinstance(old.get("files"), dict):
                olds.append(old)
        except (OSError, ValueError, KeyError):
            print(f"o'tkazildi: {path}")
    olds.sort(key=lambda o: ver_tuple(o["version"]), reverse=True)
    exes = {p for p in actual["files"] if "/" not in p and p.lower().endswith(".exe")}
    for old in olds[:max_old]:
        if ver_tuple(old["version"]) < ver_tuple(MIN_PATCH_FROM):
            print(f"patch {old['version']} -> {version}: eski yangilagich, faqat to'liq installer")
            continue
        if not exes <= set(old["files"]):
            # dastur nomi o'zgargan (masalan MusicYukla -> YuklaPro): yorliqlar va ro'yxatni faqat installer yangilaydi
            print(f"patch {old['version']} -> {version}: exe nomi boshqa, faqat to'liq installer")
            continue
        out = os.path.join(dist, f"{APP}-patch-from-{old['version']}.zip")
        files = make_patch(root, old["files"], actual["files"], out)
        info["patches"][old["version"]] = {**_asset(out), "files": files}
        print(f"patch {old['version']} -> {version}: {len(files)} fayl, {os.path.getsize(out) / 1e6:.1f} MB")
    with open(os.path.join(dist, "update.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False)
    return info


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("manifest")
    m.add_argument("root")
    m.add_argument("version")
    r = sub.add_parser("release")
    r.add_argument("--dist", default="dist")
    r.add_argument("--version", required=True)
    r.add_argument("--old")
    a = ap.parse_args(argv)
    if a.cmd == "manifest":
        man = write_manifest(a.root, a.version)
        print(f"manifest.json: {len(man['files'])} fayl")
    else:
        release(a.dist, a.version, a.old)
    return 0


if __name__ == "__main__":
    sys.exit(main())
