"""UI-2 vidjet testlari (tests/widgets_ui2.py) alohida jarayonda: boshqa test fayllari QCoreApplication yaratadi."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_widgets_ui2_in_subprocess(tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QTWEBENGINE_DISABLE_SANDBOX="1", APPDATA=str(tmp_path),
               LOCALAPPDATA=str(tmp_path))
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--noconftest",
                        os.path.join(ROOT, "tests", "widgets_ui2.py")], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert " passed" in r.stdout


def test_scale_compute_and_clamp():
    import sys
    sys.path.insert(0, ROOT)
    from ui import scale
    assert scale.compute(1280, 800) == 1.0
    assert scale.compute(800, 550) == scale.MIN_SCALE            # eng kichik masshtabdan pastga tushmaydi
    assert scale.compute(5000, 3000) == scale.MAX_SCALE
    assert scale.compute(1920, 1080) == 1.35                      # balandlik bo'yicha (kichigi)
    assert scale.compute(1300, 810) == 1.0                        # qadam bilan: mayda o'zgarishda qayta chizilmaydi
    old = scale.factor()
    try:
        assert scale.set_factor(1.5) and scale.px(10) == 15 and not scale.set_factor(1.5)
    finally:
        scale.set_factor(old)


def test_trending_more_endless_no_duplicates(monkeypatch):
    import sys
    sys.path.insert(0, ROOT)
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from app.ytm import MORE_N, YTM
    from fake_ytm import FakeYTMusic
    monkeypatch.setattr(FakeYTMusic, "delay", 0)
    y = YTM(factory=FakeYTMusic)
    for country in ("KZ", "UZ"):
        shown = list(y.trending(country)["tracks"])
        for _ in range(12):                      # ko'p marta bosish - tugamaydi
            got = y.trending_more(country, shown)["tracks"]
            assert len(got) == MORE_N
            shown += got
            ids = [tr.video_id for tr in shown]
            assert len(ids) == len(set(ids))
            assert len({tr.key for tr in shown}) == len(shown)


def test_trending_more_errors_then_recovers():
    import sys
    sys.path.insert(0, ROOT)
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from app.ytm import YTM
    from fake_ytm import FakeYTMusic
    import pytest

    class Broken(FakeYTMusic):
        delay = 0
        fail = RuntimeError("net down")

    y = YTM(factory=Broken)
    with pytest.raises(RuntimeError):
        y.trending_more("UZ", [])
    Broken.fail = None
    shown = y.trending("UZ")["tracks"]
    assert y.trending_more("UZ", shown)["tracks"]


def test_trending_more_reset_and_threads(monkeypatch):
    """Ro'yxat qayta yuklansa "Ko'proq" boshidan; ikki oqim bir vaqtda bossa ham dublikat/xato yo'q."""
    import sys
    import threading
    sys.path.insert(0, ROOT)
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from app.ytm import YTM
    from fake_ytm import FakeYTMusic
    monkeypatch.setattr(FakeYTMusic, "delay", 0)
    y = YTM(factory=FakeYTMusic)
    shown = list(y.trending("UZ")["tracks"])
    y.trending_more("UZ", shown)
    assert y._more["UZ"]["step"] > 0
    y.reset_more("UZ")
    assert "UZ" not in y._more
    res, errs = [], []

    def worker():
        try:
            res.append(y.trending_more("UZ", shown)["tracks"])
        except Exception as e:  # noqa: BLE001
            errs.append(e)

    ths = [threading.Thread(target=worker) for _ in range(4)]
    for th in ths:
        th.start()
    for th in ths:
        th.join(60)
    assert not errs and len(res) == 4 and all(res)
    ids = [tr.video_id for r in res for tr in r]
    assert len(ids) == len(set(ids))       # umumiy pool: oqimlar bir-biriga bir xil qo'shiq bermaydi
