"""tools/release_notes.py: CHANGELOG.md dan reliz tavsifi."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import release_notes as rn  # noqa: E402
from app.paths import APP_VERSION  # noqa: E402

SAMPLE = """# Tarix

Kirish matni.

## 2.0.0 — 2027-01-01

### Yangi
- Birinchi band, uzun qator
  davomi shu yerda.

## 1.9.0

### Tuzatildi
- Xato tuzatildi.
"""


def test_sections_and_unwrap():
    assert list(rn.sections(SAMPLE)) == ["2.0.0", "1.9.0"]
    n = rn.notes("2.0.0", SAMPLE)
    assert n.startswith("## MusicYukla 2.0.0") and "MusicYukla-Setup-2.0.0.exe" in n
    assert "- Birinchi band, uzun qator davomi shu yerda." in n
    assert "1.9.0" not in n.split("### Yangi")[1]
    assert rn.notes("3.0.0", SAMPLE) is None


def test_current_version_has_changelog_entry():
    """Versiya oshirilsa, CHANGELOG.md ga ham yozilishi shart (reliz tavsifi shundan olinadi)."""
    with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as f:
        assert rn.notes(APP_VERSION, f.read()), f"CHANGELOG.md da {APP_VERSION} bo'limi yo'q"


def test_cli_out_file(tmp_path):
    out = tmp_path / "n.md"
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "release_notes.py"), APP_VERSION,
                        "--out", str(out)])
    assert r.returncode == 0 and out.read_text(encoding="utf-8").startswith(f"## MusicYukla {APP_VERSION}")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "release_notes.py"), "0.0.1"],
                       capture_output=True)
    assert r.returncode == 1
