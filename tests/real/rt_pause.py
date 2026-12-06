import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rt_common import Env, kill_tree, wait, make_song, local_job
from range_server import RangeServer

e = Env("pause")
www = os.path.join(e.root, "www"); os.makedirs(www)
make_song(os.path.join(www, "song.m4a"), seconds=60)
size = os.path.getsize(os.path.join(www, "song.m4a"))
srv = RangeServer(www, rate=100_000).start()
e.settings(parallel=1)
e.write_queue([local_job(srv.url("song.m4a"), "Pauza sinov")], parallel=1)
log = os.path.join(e.appdata, "driver_log.jsonl")
try:
    p = e.launch(driver=["pause_close:0.3"])
    rc = p.wait(120)
    print("1-seans tugadi, kod", rc)
    print("  jurnal:", [json.loads(l) for l in open(log, encoding="utf-8")])
    print("  queue.json:", [(x["status"], x.get("live")) for x in e.items()], "| .part:", list(e.parts().values()))
    part = max(e.parts().values())
    n = len(srv.log)
    # 2-seans: oddiy ochish - to'xtatilgani o'zi boshlanmasligi kerak
    p2 = e.launch()
    time.sleep(12)
    print("2-seans (12 s): queue.json:", [(x["status"], x.get("live")) for x in e.items()],
          "| serverga yangi so'rov:", len(srv.log) - n, "| fayl:", e.files())
    kill_tree(p2)
    # 3-seans: ▶ bosiladi
    open(log, "w").close()
    p3 = e.launch(driver=["resume_click"])
    rc3 = p3.wait(150)
    ev = [json.loads(l) for l in open(log, encoding="utf-8")]
    print("3-seans kod", rc3, "| jurnal:", ev)
    after = [(s, c) for _, s, c in srv.log[n:]]
    big = max(after, key=lambda x: x[1]) if after else (0, 0)
    print("▶ dan keyingi so'rovlar:", after)
    files = e.files()
    print("ISBOT:", "OK" if files and big[0] >= part - 65536 and big[0] > 0 else "XATO",
          f"| Range boshi {big[0]}, .part {part}, fayl {[os.path.basename(f) for f in files]}")
finally:
    srv.stop()
    e.cleanup()
