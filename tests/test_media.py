"""Havoladan yuklash: haqiqiy yt-dlp + ffmpeg, lokal HTTP server orqali (internetsiz)."""
import functools
import http.server
import os
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage  # noqa: E402

from app import media  # noqa: E402
from app.media import Media, dedupe_videos, find_urls, with_opts  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root = tmp_path_factory.mktemp("www")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=25:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=500:duration=2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(root / "clip.mp4")], check=True)
    img = QImage(400, 300, QImage.Format.Format_RGB888)
    img.fill(QColor("blue"))
    img.save(str(root / "photo.jpg"), "JPEG")
    (root / "pin.html").write_text(
        '<html><head><meta property="og:title" content="Chiroyli rasm">'
        '<meta property="og:image" content="http://127.0.0.1:{port}/photo.jpg"></head><body>hi</body></html>')
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    (root / "pin.html").write_text((root / "pin.html").read_text().replace("{port}", str(port)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
    media.EXTRA_OPTS.update(proxy="")
    yield f"http://127.0.0.1:{port}"
    httpd.shutdown()


def _probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,bit_rate",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout
    return out


def test_find_urls():
    txt = "qara https://youtu.be/abc va https://www.tiktok.com/@a/video/1). yana https://youtu.be/abc"
    assert find_urls(txt) == ["https://youtu.be/abc", "https://www.tiktok.com/@a/video/1"]


def test_analyze_and_download_video(server, tmp_path):
    res = media.analyze(server + "/clip.mp4")
    assert len(res["items"]) == 1
    m = res["items"][0]
    assert m.kind == "video"
    job = with_opts(m, {"mode": "video", "height": 480, "container": "mp4"})
    assert job.video_id.endswith("|v480mp4") and job.base == m.base
    path, _ = media.process_media(job, str(tmp_path), cancel=threading.Event())
    assert path.endswith(".mp4") and os.path.getsize(path) > 1000
    pr = _probe(path)
    assert "video" in pr and "audio" in pr


def test_download_audio_mp3_and_m4a(server, tmp_path):
    m = media.analyze(server + "/clip.mp4")["items"][0]
    p1, _ = media.process_media(with_opts(m, {"mode": "audio", "afmt": "mp3", "kbps": 320}), str(tmp_path), number=3)
    assert os.path.basename(p1).startswith("03 - ") and p1.endswith(".mp3")
    from mutagen.mp3 import MP3
    assert MP3(p1).info.bitrate == 320000
    p2, _ = media.process_media(with_opts(m, {"mode": "audio", "afmt": "m4a", "kbps": 192}), str(tmp_path))
    assert p2.endswith(".m4a") and "audio" in _probe(p2)
    p3, _ = media.process_media(with_opts(m, {"mode": "original"}), str(tmp_path))
    assert p3.endswith(".mp4")


def test_image_fallback(server, tmp_path):
    res = media.analyze(server + "/pin.html")
    m = res["items"][0]
    assert m.kind == "image" and m.title == "Chiroyli rasm"
    path, _ = media.process_media(with_opts(m, {"mode": "video"}), str(tmp_path))
    assert path.endswith(".jpg") and QImage(path).width() == 400


def test_dedupe_videos():
    def M(i, title, ch, views, dur=200):
        return Media(video_id=f"youtube:{i}", base=f"youtube:{i}", title=title, artists=[ch], uploader=ch,
                     view_count=views, duration_s=dur)
    items = [M(1, "Bojalar - Yor (Official Video)", "UzMusic", 1_000_000),
             M(2, "Yor", "Bojalar", 5_000_000),
             M(3, "Bojalar - Yor (klip)", "Mega TV", 5_000_000, 260),
             M(4, "Божалар - Ёр", "Kanal", 10),
             M(5, "Bojalar - Yor (Remix)", "DJ", 900),
             M(6, "Yor", "Boshqa Artist", 50),
             M(2, "Yor", "Bojalar", 5_000_000)]
    out, removed = dedupe_videos(items)
    ids = [m.base for m in out]
    assert ids == ["youtube:3", "youtube:5", "youtube:6"], ids  # teng ko'rishda uzunrog'i
    assert removed == 3


def test_fmt():
    from app.i18n import set_language
    set_language("uz")
    assert media.fmt_count(3_300_000) == "3,3 mln" and media.fmt_count(22_000_000) == "22 mln"
    assert media.fmt_count(45_000) == "45 ming" and media.fmt_duration(3763) == "1:02:43"
    assert media.time_ago(int(time.time()) - 400 * 86400) == "1 yil oldin"


def test_mp4_prefers_h264_for_combined_only_sites():
    fmt, merge = media._video_format(0, "mp4")
    assert merge == "mp4"
    parts = fmt.split("/")
    # TikTok: birlashgan oqimlar orasida H.264 umumiy "b" dan oldin tanlanadi
    assert parts.index("b[vcodec~='^(avc|h264)']") < parts.index("b")


def test_generic_site_logo_is_not_an_image():
    for url in ("https://s.pinimg.com/images/facebook_share_image.png",
                "https://static.cdninstagram.com/rsrc.php/v3/yt/r/abc.png"):
        assert media._GENERIC_IMG.search(url)
    assert not media._GENERIC_IMG.search("https://i.pinimg.com/originals/76/64/90/7664909f.jpg")


def test_dedupe_videos_unknown_views():
    def M(i, views, dur):
        return Media(video_id=f"youtube:{i}", base=f"youtube:{i}", title="Bojalar - Yor", artists=["X"],
                     uploader="X", view_count=views, duration_s=dur)
    # ma'lum ko'rish soni (hatto kam bo'lsa ham) noma'lumidan ustun, uzunligidan qat'i nazar
    out, _ = dedupe_videos([M(1, 0, 900), M(2, 15, 100)])
    assert [m.base for m in out] == ["youtube:2"]
    out, _ = dedupe_videos([M(2, 15, 100), M(1, 0, 900), M(3, None, 950)])
    assert [m.base for m in out] == ["youtube:2"]
    # ikkalasi noma'lum -> uzunrog'i
    out, _ = dedupe_videos([M(1, 0, 100), M(2, None, 300), M(3, 0, 200)])
    assert [m.base for m in out] == ["youtube:2"]
    # ikkalasi ma'lum -> ko'prog'i; teng bo'lsa uzunrog'i
    out, _ = dedupe_videos([M(1, 500, 400), M(2, 900, 100)])
    assert [m.base for m in out] == ["youtube:2"]
    out, _ = dedupe_videos([M(1, 500, 100), M(2, 500, 300)])
    assert [m.base for m in out] == ["youtube:2"]


def test_progress_reports_bytes(server, tmp_path):
    """Yuklashlar sahifasi uchun: yt-dlp va rasm yuklovchisi baytlarni (yuklangan, umumiy) uzatadi."""
    seen = []

    def prog(x):
        pass
    prog.bytes = lambda d, t: seen.append((d, t))
    m = media.analyze(server + "/clip.mp4")["items"][0]
    media.process_media(with_opts(m, {"mode": "video"}), str(tmp_path / "v"), progress=prog)
    assert seen and seen[-1][0] == seen[-1][1] > 1000
    seen.clear()
    img = media.analyze(server + "/pin.html")["items"][0]
    media.process_media(with_opts(img, {"mode": "video"}), str(tmp_path / "i"), progress=prog)
    assert seen and seen[-1][0] == seen[-1][1] > 1000
