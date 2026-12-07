"""17-band: "YouTube'ga kirish" - brauzerdan kukilarni olish (app/browser_login.py)."""
import http.cookiejar
import json
import os
import sqlite3
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import browser_login as bl  # noqa: E402

LOGGED = [{"name": "LOGIN_INFO", "value": "abc", "domain": ".youtube.com", "path": "/", "expires": 2000000000,
           "secure": True, "httpOnly": True},
          {"name": "PREF", "value": "f6=40000000", "domain": ".youtube.com", "path": "/", "expires": 2000000000,
           "secure": True, "httpOnly": False},
          {"name": "SID", "value": "s", "domain": ".google.com", "path": "/", "expires": -1,
           "secure": False, "httpOnly": False}]
ANON = [LOGGED[1]]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))


def test_login_detection():
    assert bl.is_logged_in(LOGGED) and not bl.is_logged_in(ANON)
    assert not bl.is_logged_in([dict(LOGGED[0], domain=".example.com")])


def test_netscape_file_loads_in_cookiejar(tmp_path):
    path = str(tmp_path / "c.txt")
    assert bl.write_netscape(LOGGED, path) == 3
    jar = http.cookiejar.MozillaCookieJar(path)
    jar.load(ignore_discard=True, ignore_expires=True)
    names = {c.name: c for c in jar}
    assert set(names) == {"LOGIN_INFO", "PREF", "SID"} and names["LOGIN_INFO"].value == "abc"
    from app import cookies
    st = cookies.status("file", path)
    assert st["ok"] and st["login"]


def _ff_profile(tmp_path, rows, wal=False):
    prof = tmp_path / "ff"
    prof.mkdir(exist_ok=True)
    db = prof / "cookies.sqlite"
    con = sqlite3.connect(db)
    if wal:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA wal_autocheckpoint=0")
    con.execute("CREATE TABLE IF NOT EXISTS moz_cookies (host TEXT, name TEXT, value TEXT, path TEXT, "
                "expiry INTEGER, isSecure INTEGER, isHttpOnly INTEGER)")
    con.execute("DELETE FROM moz_cookies")
    con.executemany("INSERT INTO moz_cookies VALUES (?,?,?,?,?,?,?)", rows)
    con.commit()
    return str(prof), con


def test_read_firefox_filters_domains_and_sees_wal(tmp_path):
    prof, con = _ff_profile(tmp_path, [
        (".youtube.com", "LOGIN_INFO", "v", "/", 2000000000000, 1, 1),   # millisekund
        (".bank.com", "secret", "x", "/", 2000000000, 1, 1),
        ("accounts.google.com", "LSID", "y", "/", 2000000000, 1, 1)], wal=True)
    try:
        got = bl.read_firefox(prof)
    finally:
        con.close()
    assert {c["name"] for c in got} == {"LOGIN_INFO", "LSID"}
    assert next(c for c in got if c["name"] == "LOGIN_INFO")["expires"] == 2000000000


def test_firefox_waits_until_login(tmp_path):
    prof, con = _ff_profile(tmp_path, [(".youtube.com", "PREF", "1", "/", 2000000000, 1, 0)])
    started = []

    def fake_popen(args):
        started.append(args)
        con.execute("INSERT INTO moz_cookies VALUES ('.youtube.com','SAPISID','z','/',2000000000,1,0)")
        con.commit()

    states = []
    got = bl.login_firefox("firefox.exe", progress=states.append, profile=prof, popen=fake_popen, interval=0.01,
                           timeout=5)
    con.close()
    assert started and started[0][1] == bl.LOGIN_URL and states == ["wait"] and bl.is_logged_in(got)


def test_firefox_already_logged_in_does_not_open_browser(tmp_path):
    prof, con = _ff_profile(tmp_path, [(".youtube.com", "LOGIN_INFO", "1", "/", 2000000000, 1, 0)])
    con.close()
    assert bl.is_logged_in(bl.login_firefox("firefox.exe", profile=prof, popen=lambda a: 1 / 0))


def test_firefox_cancel(tmp_path):
    prof, con = _ff_profile(tmp_path, [])
    con.close()
    ev = threading.Event()
    ev.set()
    with pytest.raises(bl.LoginError) as ei:
        bl.login_firefox("firefox.exe", profile=prof, popen=lambda a: None, cancel=ev, interval=0.01)
    assert ei.value.key == "cancelled"


class FakeChromium:
    """DevTools protokolini taqlid qiladi: /json/version + websocket (Storage.getCookies, Browser.close)."""

    def __init__(self, login_after=2, close_early=False):
        self.login_after, self.close_early = login_after, close_early
        self.calls, self.args, self.closed = 0, None, False
        self.server = None

    def __call__(self, args):
        from websockets.sync.server import serve
        self.args = args
        port = int(next(a for a in args if a.startswith("--remote-debugging-port=")).split("=")[1])

        def process_request(conn, request):
            if request.path == "/json/version":
                body = json.dumps({"webSocketDebuggerUrl": f"ws://127.0.0.1:{port}/devtools/browser/x"})
                resp = conn.respond(200, body)
                resp.headers["Content-Type"] = "application/json"
                return resp
            return None

        def handler(ws):
            for raw in ws:
                msg = json.loads(raw)
                if msg["method"] == "Storage.getCookies":
                    self.calls += 1
                    if self.close_early:
                        ws.close()
                        return
                    cookies = LOGGED if self.calls >= self.login_after else ANON
                    ws.send(json.dumps({"id": msg["id"], "result": {"cookies": cookies}}))
                elif msg["method"] == "Browser.close":
                    self.closed = True
                    ws.send(json.dumps({"id": msg["id"], "result": {}}))

        self.server = serve(handler, "127.0.0.1", port, process_request=process_request)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        if self.server:
            self.server.shutdown()


def test_chromium_login_flow(tmp_path, monkeypatch):
    for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(k, raising=False)
    fake = FakeChromium(login_after=3)
    try:
        states = []
        res = bl.login({"id": "edge", "name": "Microsoft Edge", "kind": "chromium", "exe": "msedge.exe"},
                       progress=states.append, popen=fake, interval=0.01, timeout=10)
    finally:
        fake.stop()
    assert fake.args[0] == "msedge.exe" and any(a.startswith("--user-data-dir=") for a in fake.args)
    assert bl.LOGIN_URL in fake.args and fake.calls == 3 and fake.closed and states == ["wait"]
    assert res["count"] == 3 and os.path.isfile(res["path"]) and res["path"] == bl.cookies_path()
    assert os.path.isdir(bl.profile_dir("edge"))


def test_chromium_window_closed(tmp_path, monkeypatch):
    for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(k, raising=False)
    fake = FakeChromium(close_early=True)
    try:
        with pytest.raises(bl.LoginError) as ei:
            bl.login_chromium("chrome.exe", str(tmp_path / "p"), popen=fake, interval=0.01, timeout=5)
    finally:
        fake.stop()
    assert ei.value.key == "closed"


def test_chromium_not_starting(tmp_path):
    with pytest.raises(bl.LoginError) as ei:
        bl.login_chromium("chrome.exe", str(tmp_path / "p"), popen=lambda a: None, start_wait=0.5)
    assert ei.value.key == "start"


def test_logout(tmp_path):
    from app.config import Settings
    s = Settings(str(tmp_path / "s.json"))
    bl.write_netscape(LOGGED, bl.cookies_path())
    s.set("cookies_browser", "file")
    s.set("cookies_file", bl.cookies_path())
    s.set("yt_login", "{}")
    os.makedirs(bl.profile_dir("chrome"))
    bl.logout(s)
    assert not os.path.exists(bl.cookies_path()) and not os.path.exists(bl.profile_dir("chrome"))
    assert s.get("cookies_browser") == "" and s.get("yt_login") == ""
