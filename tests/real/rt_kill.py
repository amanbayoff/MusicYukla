import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rt_common import Env, kill_tree, wait, make_song, local_job
from range_server import RangeServer

e = Env("kill")
www = os.path.join(e.root, "www"); os.makedirs(www)
make_song(os.path.join(www, "song.m4a"), seconds=60)
size = os.path.getsize(os.path.join(www, "song.m4a"))
srv = RangeServer(www, rate=100_000).start()
e.settings(parallel=1)
e.write_queue([local_job(srv.url("song.m4a"), "Kill sinov")], parallel=1)
print("fayl hajmi:", size)
try:
    p = e.launch()
    got = wait(lambda: (lambda d: max(d.values()) if d and max(d.values()) > size * 0.3 else None)(e.parts()), 60)
    print("o'ldirishdan oldin .part:", got)
    kill_tree(p)
    time.sleep(1)
    part_after_kill = max(e.parts().values())
    q = e.items()
    print("o'ldirilgandan keyin: .part =", part_after_kill, "| queue.json status:", [(x["status"], x.get("live")) for x in q])
    n1 = len(srv.log)
    p2 = e.launch()
    ok = wait(lambda: e.files(), 90)
    time.sleep(1)
    second = srv.log[n1:]
    print("qayta ochilgan seans so'rovlari (boshlanish bayti, yuborilgan):", [(s, n) for _, s, n in second])
    main_req = max(second, key=lambda x: x[2])
    print("NATIJA: fayl:", [os.path.basename(f) for f in ok or []], "| Range boshi =", main_req[1],
          "| .part o'ldirilganda =", part_after_kill, "| 2-seansda yuborilgan jami =", sum(n for _, _, n in second),
          "| butun fayl =", size)
    print("ISBOT:", "OK" if ok and main_req[1] >= part_after_kill - 65536 and main_req[1] > 0 and
          sum(n for _, _, n in second) < size - part_after_kill + 70000 else "XATO")
    print("queue.json oxirida:", e.queue())
    kill_tree(p2)
finally:
    srv.stop()
    e.cleanup()
