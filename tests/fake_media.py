"""app.media tarmoq funksiyalarining soxtasi (smoke test uchun)."""
import os
import subprocess
import tempfile
import time

import conftest  # noqa: F401  (bin\ ni PATH ga qo'shadi)
from app import media
from app.media import media_from_info

NOW = int(time.time())
_CLIP = os.path.join(tempfile.mkdtemp(), "clip.mp4")
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=5",
                "-f", "lavfi", "-i", "sine=duration=5", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                "-shortest", _CLIP], check=True)


def _v(i, title, ch, views, dur, days):
    return media_from_info({"id": f"vid{i}", "title": title, "channel": ch, "view_count": views,
                            "duration": dur, "timestamp": NOW - days * 86400, "ie_key": "Youtube",
                            "url": f"https://www.youtube.com/watch?v=vid{i}"})


def yt_search(query, n=40):
    time.sleep(0.05)
    base = [
        _v(1, "Bojalar - Yor (Official Video)", "UzMusic", 1_000_000, 230, 400),
        _v(2, "Yor", "Bojalar", 5_000_000, 230, 380),
        _v(3, "Bojalar - Yor (klip)", "Mega TV", 5_000_000, 260, 30),
        _v(4, "Божалар - Ёр", "Kanal", 10, 230, 3),
        _v(5, "Bojalar - Yor (Remix)", "DJ Uz", 90_000, 200, 2),
        _v(6, "MAFIA REAL HAYOTDA, BLOGGERLAR BILAN!", "Axror Alixonov", 3_300_000, 4363, 365),
        _v(7, "GTA 6 Без Нарушения Законов!", "MrBeast Gaming", 22_000_000, 2554, 1),
        _v(8, "Ai'ni buzib ko'ramiz. 5 kunlik masterklass", "Haad TC", 4_100, 3600, 0),
        _v(9, "Bojalar - Sevgi", "Bojalar", 700_000, 250, 900),
        _v(10, "Jonli efir: yangi qo'shiqlar", "Bojalar", 12_000, 5400, 10),
    ]
    return base[:n]


def analyze(url):
    time.sleep(0.05)
    if "bad.example" in url:
        raise RuntimeError("ERROR: Unsupported URL: " + url)
    if "pinterest" in url:
        m = media_from_info({"id": "123", "title": "Chiroyli rasm", "ext": "jpg", "url": "https://i.pinimg.com/x.jpg",
                             "extractor_key": "Pinterest", "webpage_url": url})
        m.kind = "image"
        return {"title": m.title, "items": [m], "playlist": False}
    items = [media_from_info({"id": f"pl{i}", "title": f"Qo'shiq {i}", "channel": "Kanal", "duration": 200 + i,
                              "ie_key": "Youtube", "url": f"https://www.youtube.com/watch?v=pl{i}"},
                             playlist="Test playlist") for i in range(5)]
    return {"title": "Test playlist", "items": items, "playlist": True}


def stream_video(url, max_h=720):
    time.sleep(0.1)
    return {"url": "file://" + _CLIP, "title": "", "uploader": "", "view_count": 3_300_000, "like_count": 67_000,
            "timestamp": NOW - 365 * 86400, "description": "Tavsif qatori 1\nQator 2\nQator 3\nQator 4\nQator 5",
            "duration": 5, "channel_follower_count": 2_100_000}


media.yt_search = yt_search
media.analyze = analyze
media.stream_video = stream_video
