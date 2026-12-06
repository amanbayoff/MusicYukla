import json, os, sys, time, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rt_common import Env, kill_tree, wait

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QGuiApplication
_a = QGuiApplication([])
from app.ytm import YTM
y = YTM()
art = y.artist(y.search("Bojalar")["artists"][0]["browseId"])
tracks = [t for t in art["tracks"] if not t.is_video][20:30]
print("qo'shiqlar:", [t.title for t in tracks])

e = Env("yt")
e.settings(parallel=3)
e.write_queue(tracks, name="Bojalar", parallel=3, normalize=True)
log = os.path.join(e.appdata, "driver_log.jsonl")
t0 = time.time()
try:
    p = e.launch(driver=["close_done:3"])
    rc = p.wait(300)
    ev = [json.loads(l) for l in open(log, encoding="utf-8")]
    print(f"{time.time()-t0:5.1f}s 1-seans yopildi (kod {rc}):", ev[0])
    items = e.items()
    print("  queue.json:", collections.Counter(x["status"] for x in items), "| .part fayllar:", len(e.parts()),
          "| tayyor fayllar:", len(e.files()))
    p2 = e.launch()
    ok = wait(lambda: len(e.files()) >= 10 and e.queue() == [], 400, step=1)
    print(f"{time.time()-t0:5.1f}s 2-seans: fayllar {len(e.files())}, queue.json bo'sh: {e.queue() == []}")
    kill_tree(p2)
    from mutagen.mp3 import MP3
    from mutagen.id3 import ID3
    from app import downloader as d
    files = sorted(e.files())
    bad = []
    for f in files:
        a = MP3(f)
        tags = ID3(f)
        lufs = d.measure_loudness(f)["input_i"]
        okf = a.info.bitrate == 320000 and a.info.length > 60 and tags.getall("APIC") and abs(lufs + 14) <= 1.0
        if not okf:
            bad.append((os.path.basename(f), a.info.bitrate, round(a.info.length), bool(tags.getall("APIC")), lufs))
    names = [os.path.basename(f) for f in files]
    print("fayllar:", names)
    print("takror nomlar:", [n for n, c in collections.Counter(names).items() if c > 1], "| (n) li nusxalar:",
          [n for n in names if "(2)" in n])
    print("qolgan chala papkalar:", os.listdir(e.partial) if os.path.isdir(e.partial) else [])
    print("muammoli:", bad)
    print("ISBOT:", "OK" if len(files) == 10 and not bad else "XATO")
finally:
    e.cleanup()
