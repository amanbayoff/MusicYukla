import sys, os, json, importlib.util
spec = importlib.util.spec_from_file_location("config100", os.path.join(sys.argv[1], "app", "config100.py"))
src = open(spec.origin, encoding="utf-8-sig").read().replace("from .paths import data_dir", "def data_dir(): return os.path.join(os.environ['APPDATA'], 'MusicYukla')")
ns = {"__name__": "config100"}; exec(compile(src, "config100", "exec"), ns)
os.environ["APPDATA"] = sys.argv[2]
S = ns["Settings"]()
S.set("first_run_done", True); S.set("quality", 192); S.set("theme", "light"); S.set("language", "ru")
S.set("download_dir", os.path.join(sys.argv[2], "MeningMusiqam")); S.set("max_name_len", 80)
print("1.0.0 Settings yozdi:", S.path)
