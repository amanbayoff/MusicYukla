import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rt_common import Env, kill_tree, wait, make_song, local_job
from range_server import RangeServer

e = Env("net")
www = os.path.join(e.root, "www"); os.makedirs(www)
make_song(os.path.join(www, "song.m4a"), seconds=60)
size = os.path.getsize(os.path.join(www, "song.m4a"))
srv = RangeServer(www, rate=100_000).start()
e.settings(parallel=1)
e.write_queue([local_job(srv.url("song.m4a"), "Tarmoq sinov")], parallel=1)
t0 = time.time()
try:
    p = e.launch()
    wait(lambda: (lambda d: d and max(d.values()) > size * 0.25)(e.parts()), 60)
    part = max(e.parts().values())
    srv.stop()
    print(f"{time.time()-t0:5.1f}s server o'chirildi (internet uzildi), .part = {part}")
    st = wait(lambda: (lambda it: it and it[0].get("live") == "net" and it[0])(e.items()), 90)
    print(f"{time.time()-t0:5.1f}s holat:", st and (st["status"], st["live"], st["message"]))
    time.sleep(20)
    it = e.items()[0]
    print(f"{time.time()-t0:5.1f}s 20 s keyin ham:", it["live"], "| xato emas:", it["live"] != "error")
    n = len(srv.log)
    srv.start()
    print(f"{time.time()-t0:5.1f}s server qaytdi (o'sha port {srv.port})")
    ok = wait(lambda: e.files(), 90)
    print(f"{time.time()-t0:5.1f}s fayl:", [os.path.basename(f) for f in ok or []])
    after = [(s, c) for _, s, c in srv.log[n:]]
    print("qaytgandan keyingi so'rovlar (boshi, yuborilgan):", after)
    big = max(after, key=lambda x: x[1]) if after else (0, 0)
    print("ISBOT:", "OK" if ok and st and big[0] > 0 else "XATO", f"| Range boshi {big[0]} (.part uzilishda {part})")
    kill_tree(p)
finally:
    srv.stop()
    e.cleanup()
