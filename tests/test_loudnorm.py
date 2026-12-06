"""6-band: ovozni tenglash (ikki o'tishli loudnorm, -14 LUFS, TP -1 dB), faqat audio, bitreyt/teg/muqova saqlanadi."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage  # noqa: E402

from app import downloader, media  # noqa: E402
from range_server import RangeServer  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])
TOL = 1.0  # LUFS


def _tone(path, volume_db: float, seconds=20):
    """Pushti shovqin + ohang (musiqaga yaqin spektr) berilgan balandlikda."""
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", f"anoisesrc=color=pink:duration={seconds}:amplitude=0.5",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                    "-filter_complex", f"[0][1]amix=inputs=2,volume={volume_db}dB",
                    "-ac", "2", "-ar", "48000", "-c:a", "libopus", "-b:a", "160k", path], check=True)
    return path


def _lufs(path):
    return downloader.measure_loudness(path)["input_i"]


@pytest.fixture(scope="module")
def tones(tmp_path_factory):
    d = tmp_path_factory.mktemp("tones")
    return {name: _tone(str(d / f"{name}.webm"), db) for name, db in (("past", -6), ("orta", 6), ("baland", 15))}


def test_three_levels_become_minus_14(tones, tmp_path):
    from mutagen.mp3 import MP3
    before = {k: _lufs(p) for k, p in tones.items()}
    assert before["past"] < -25 and before["baland"] > -12, before   # haqiqatan har xil
    for k, src in tones.items():
        out = str(tmp_path / f"{k}.mp3")
        meas = downloader.encode_audio(src, out, "mp3", 320, normalize=True)
        after = _lufs(out)
        assert abs(after - downloader.LOUD_I) <= TOL, (k, before[k], after)
        assert abs(meas["input_i"] - before[k]) < 0.5
        tp = downloader.measure_loudness(out)["input_tp"]
        assert tp <= downloader.LOUD_TP + 0.6, (k, tp)              # true peak ~ -1 dB dan oshmaydi
        assert MP3(out).info.bitrate == 320000                      # bitreyt saqlandi


def test_disabled_keeps_loudness(tones, tmp_path):
    out = str(tmp_path / "x.mp3")
    downloader.encode_audio(tones["past"], out, "mp3", 192, normalize=False)
    assert abs(_lufs(out) - _lufs(tones["past"])) < 0.7


def _jpeg():
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    img = QImage(300, 300, QImage.Format.Format_RGB888)
    img.fill(QColor("red"))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "JPEG")
    return bytes(ba.data())


@pytest.mark.parametrize("afmt,kbps", [("m4a", 192), ("opus", 160), ("flac", 0), ("wav", 0), ("mp3", 256)])
def test_all_audio_formats_with_tags_and_cover(tones, tmp_path, afmt, kbps):
    import mutagen
    ext = downloader._AUDIO_CODECS[afmt][1]
    out = str(tmp_path / f"o{ext}")
    downloader.encode_audio(tones["orta"], out, afmt, kbps, normalize=True)
    assert abs(_lufs(out) - downloader.LOUD_I) <= TOL
    cover = _jpeg()
    downloader.write_audio_tags(out, afmt, "Yor", "Bojalar", "Albom", cover, 3, 10)
    f = mutagen.File(out)
    text = str(f.tags)
    assert "Yor" in text and "Bojalar" in text, text[:300]
    if afmt == "m4a":
        assert f.tags["covr"][0] == cover
    elif afmt == "flac":
        assert f.pictures[0].data == cover
    elif afmt == "opus":
        assert f.tags["metadata_block_picture"]
    else:
        assert f.tags.getall("APIC")[0].data == cover
    if afmt in ("m4a", "opus", "mp3"):
        br = f.info.bitrate
        assert abs(br - kbps * 1000) <= kbps * 1000 * 0.15, br       # tanlangan bitreyt atrofida


# ------------------------------------------------------------------ yuklash yo'li (yt-dlp + lokal server)
@pytest.fixture
def server(tones, tmp_path):
    import shutil
    root = tmp_path / "www"
    root.mkdir()
    shutil.copy(tones["past"], root / "song.webm")
    # video: past ovozli
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=6",
                    "-i", tones["past"], "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-shortest", str(root / "clip.mp4")], check=True)
    srv = RangeServer(str(root)).start()
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
    media.EXTRA_OPTS.update(proxy="")
    yield srv
    srv.stop()


def _media(url, kind, opts):
    m = media.Media(video_id="generic:" + kind, base="generic:" + kind, title="Qo'shiq", url=url, kind=kind,
                    extractor="generic", uploader="Bojalar")
    return media.with_opts(m, opts)


@pytest.mark.parametrize("afmt", ["mp3", "m4a"])
def test_download_audio_is_normalized(server, tmp_path, afmt):
    job = _media(server.url("song.webm"), "audio", {"mode": "audio", "afmt": afmt, "kbps": 192})
    path, _ = media.process_media(job, str(tmp_path / f"out_{afmt}"), normalize=True)
    assert path.endswith("." + afmt)
    assert abs(_lufs(path) - downloader.LOUD_I) <= TOL


def test_video_is_not_normalized(server, tmp_path):
    job = _media(server.url("clip.mp4"), "video", {"mode": "video", "height": 0, "container": "mp4"})
    path, _ = media.process_media(job, str(tmp_path / "v"), normalize=True)
    assert path.endswith(".mp4")
    assert _lufs(path) < -20     # video ovozi o'zgarmadi (manba ~ -27 LUFS)
