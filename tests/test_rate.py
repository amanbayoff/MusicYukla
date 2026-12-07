"""Yuklash tezligi / qolgan vaqt / hajm hisoblagichi va formatlash."""
from app.i18n import set_language
from app.rate import RateMeter, fmt_eta, fmt_size, fmt_speed, report_bytes


def test_meter_speed_and_eta():
    m = RateMeter()
    m.update(0, 10_000_000, now=0.0)
    assert m.speed == 0 and m.eta == -1
    m.update(1_000_000, 10_000_000, now=1.0)          # 1 MB/s
    assert abs(m.speed - 1_000_000) < 1
    assert abs(m.eta - 9.0) < 0.01
    m.update(3_000_000, 10_000_000, now=2.0)          # 2 MB/s -> silliqlangan 1.3 MB/s
    assert 1_000_000 < m.speed < 2_000_000
    m.update(10_000_000, 10_000_000, now=3.0)         # tugadi
    assert m.speed == 0 and m.eta == -1 and m.done == m.total == 10_000_000


def test_meter_restart_and_fast_samples():
    m = RateMeter()
    m.update(5_000, 100_000, now=0.0)
    m.update(6_000, 100_000, now=0.1)                 # juda tez: tezlik hisoblanmaydi
    assert m.speed == 0 and m.done == 6_000
    m.update(1_000, 100_000, now=1.0)                 # qayta urinish: baytlar kamaydi -> boshidan
    assert m.speed == 0 and m.done == 1_000
    m.update(0, 0, now=2.0)
    assert m.total == 0 and m.eta == -1


def test_report_bytes():
    got = []

    def prog(x):
        pass
    report_bytes(prog, 1, 2)                          # .bytes yo'q - jim
    prog.bytes = lambda d, t: got.append((d, t))
    report_bytes(prog, 10, None)
    assert got == [(10, 0)]


def test_formatting():
    set_language("uz")
    assert fmt_size(512) == "512 B"
    assert fmt_size(1536) == "1.5 KB"
    assert fmt_size(27.5 * 1024 * 1024) == "27.5 MB"
    assert fmt_size(250 * 1024 * 1024) == "250 MB"
    assert fmt_speed(2.4 * 1024 * 1024) == "2.4 MB/s"
    assert fmt_eta(7) == "0:07 qoldi"
    assert fmt_eta(3725) == "1:02:05 qoldi"
    set_language("ru")
    assert fmt_size(2 * 1024 ** 3) == "2.0 ГБ"
    assert fmt_eta(65) == "осталось 1:05"
    set_language("uz")
