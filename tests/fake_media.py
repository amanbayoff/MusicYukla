"""app.media tarmoq funksiyalarining soxtasi (smoke test uchun)."""
import os
import subprocess
import tempfile
import time

import conftest  # noqa: F401  (bin\ ni PATH ga qo'shadi)
from app import media
from app.media import media_from_info

NOW = int(time.time())
# ichki brauzer uchun soxta "YouTube" sahifasi (internetsiz): ovozli video (VP9/Opus, YouTube formati)
SITE = tempfile.mkdtemp()
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=30",
                "-f", "lavfi", "-i", "sine=duration=30", "-c:v", "libvpx-vp9", "-deadline", "realtime", "-c:a", "libopus",
                "-shortest", os.path.join(SITE, "v.webm")], check=True)
with open(os.path.join(SITE, "yt_home.html"), "w", encoding="utf-8") as _f:
    _f.write('<html><body style="background:#0f0f0f;color:#fff;font:20px sans-serif"><h1>YouTube (soxta)</h1>'
             '<div id="movie_player"><video id="v" src="v.webm" autoplay loop width="480"></video></div></body></html>')
HOME_FILE = os.path.join(SITE, "yt_home.html")
# soxta "YouTube Music": pastki pleer paneli (ytmusic-player-bar), navigator.mediaSession, ⏮/⏭ tugmalari
with open(os.path.join(SITE, "ytm.html"), "w", encoding="utf-8") as _f:
    _f.write("""<html><body style="background:#000;color:#fff"><h1>YouTube Music (soxta)</h1>
<div id="movie_player"><video id="v" src="v.webm" loop width="320"></video></div>
<ytmusic-player-bar><img src=""><span class="title"></span><span class="byline"></span>
<button class="previous-button" onclick="go(-1)">prev</button><button class="next-button" onclick="go(1)">next</button>
</ytmusic-player-bar>
<script>
var songs=[["Qo'shiq A","Ijrochi A"],["Qo'shiq B","Ijrochi B"],["Qo'shiq C","Ijrochi C"]], cur=0;
function show(){document.querySelector('.title').textContent=songs[cur][0];
 document.querySelector('.byline').textContent=songs[cur][1]+' \u2022 Album';
 navigator.mediaSession.metadata=new MediaMetadata({title:songs[cur][0], artist:songs[cur][1],
  artwork:[{src:'https://lh3.googleusercontent.com/ytm'+cur+'=w544-h544'}]});}
function go(d){cur=(cur+d+songs.length)%songs.length; show(); var v=document.getElementById('v');
 v.currentTime=0; v.play();}
show();
</script></body></html>""")
MUSIC_FILE = os.path.join(SITE, "ytm.html")


def analyze(url):
    time.sleep(0.05)
    if "bad.example" in url:
        raise RuntimeError("ERROR: Unsupported URL: " + url)
    if "pinterest" in url:
        m = media_from_info({"id": "123", "title": "Chiroyli rasm", "ext": "jpg", "url": "https://i.pinimg.com/x.jpg",
                             "extractor_key": "Pinterest", "webpage_url": url})
        m.kind = "image"
        return {"title": m.title, "items": [m], "playlist": False}
    if "watch?v=" in url and "list=" not in url:     # bitta video (ichki brauzerdan "Yuklab olish")
        vid = url.split("v=")[1].split("&")[0]
        m = media_from_info({"id": vid, "title": f"Video {vid}", "channel": "Kanal", "duration": 120,
                             "ie_key": "Youtube", "url": url})
        return {"title": m.title, "items": [m], "playlist": False}
    items = [media_from_info({"id": f"pl{i}", "title": f"Qo'shiq {i}", "channel": "Kanal", "duration": 200 + i,
                              "ie_key": "Youtube", "url": f"https://www.youtube.com/watch?v=pl{i}"},
                             playlist="Test playlist") for i in range(5)]
    return {"title": "Test playlist", "items": items, "playlist": True}


media.analyze = analyze
