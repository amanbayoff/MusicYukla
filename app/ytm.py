"""YouTube Music bilan ishlash (ytmusicapi): qidiruv, artist, chartlar."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .errors import UserError
from .i18n import t
from .models import Track, dedupe, track_from_item
from .textutil import cyr_to_lat, has_cyrillic, has_latin, lat_to_cyr

COUNTRIES = {"UZ": "Uzbekistan", "KZ": "Kazakhstan", "RU": "Russia"}
_FALLBACK_QUERIES = {
    "UZ": ["Top 50 Uzbekistan", "Uzbekistan Top 100", "O'zbekiston top qo'shiqlar", "Узбекистан топ"],
    "KZ": ["Top 50 Kazakhstan", "Kazakhstan Top 100", "Казахстан топ 50", "Қазақстан топ"],
    "RU": ["Top 50 Russia", "Россия топ 100", "Russia Top 100"],
}
# "Trenddagi (yangi chiqqan) qo'shiqlar": get_explore() faqat SUPPORTED_LOCATIONS dagi davlatlar uchun
# (UZ yo'q) - shunda va xato bo'lsa, shu qidiruvlar bo'yicha playlistlar ({y} - joriy yil)
_TREND_QUERIES = {
    "UZ": ["Yangi o'zbek qo'shiqlari {y}", "Uzbek new songs {y}", "Trending Uzbekistan", "Новые узбекские песни {y}",
           "O'zbek xit {y}"],
    "KZ": ["Trending Kazakhstan", "Казахстан новинки {y}", "Qazaq new songs {y}", "Жаңа қазақ әндері {y}"],
    "RU": ["Trending Russia", "Новинки {y}", "Хиты {y} новые", "Russia new songs {y}"],
}
TREND_N = 40
MORE_N = 20                # "Ko'proq ko'rsatish": har bosishda shuncha yangi qo'shiq
MORE_CALLS = 14            # bitta bosishda eng ko'pi bilan shuncha tarmoq so'rovi


class YTM:
    """Har bir thread uchun alohida YTMusic obyekti (requests.Session thread-safe emas)."""

    def __init__(self, factory=None):
        self._local = threading.local()
        self._factory = factory
        self._chart_cache: dict[tuple, tuple[float, dict]] = {}
        self._trend_cache: dict[tuple, tuple[float, dict]] = {}
        self._more: dict[str, dict] = {}     # "Ko'proq ko'rsatish" holati (davlat bo'yicha)
        self._more_lock = threading.Lock()   # ikki fon oqimi bitta holatni (pool) bir vaqtda o'zgartirmasin

    def api_at(self, country: str):
        """Shu davlat "joylashuvi" bilan YTMusic (get_explore uchun). Qo'llab-quvvatlanmasa - None."""
        cache = getattr(self._local, "loc", None)
        if cache is None:
            cache = self._local.loc = {}
        if country not in cache:
            try:
                if self._factory:
                    inst = self._factory()
                    if hasattr(inst, "set_location"):
                        inst.set_location(country)
                else:
                    from ytmusicapi import YTMusic
                    inst = YTMusic(language="en", location=country)
            except Exception:  # noqa: BLE001 - masalan UZ: "Location not supported"
                inst = None
            cache[country] = inst
        return cache[country]

    def api(self):
        inst = getattr(self._local, "inst", None)
        if inst is None:
            if self._factory:
                inst = self._factory()
            else:
                from ytmusicapi import YTMusic
                inst = YTMusic(language="en")
            self._local.inst = inst
        return inst

    # ------------------------------------------------------------ qidiruv
    def search(self, query: str) -> dict:
        query = (query or "").strip()
        if not query:
            return {"artists": [], "tracks": []}
        alt = None
        if has_cyrillic(query) and not has_latin(query):
            alt = cyr_to_lat(query)
        elif has_latin(query) and not has_cyrillic(query):
            alt = lat_to_cyr(query)

        jobs = [("artists", query, 10), ("songs", query, 40), ("videos", query, 20)]
        if alt and alt.lower() != query.lower():
            jobs += [("artists", alt, 6), ("songs", alt, 20)]

        def run(job):
            flt, q, lim = job
            return flt, self.api().search(q, filter=flt, limit=lim)

        with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
            futures = [ex.submit(run, j) for j in jobs]
            results, errors = [], []
            for f in futures:
                try:
                    results.append(f.result())
                except Exception as e:  # bitta so'rov xatosi hammasini buzmasin
                    errors.append(e)
        if errors and not results:
            raise errors[0]

        artists, seen = [], set()
        tracks = []
        for flt, items in results:
            for it in items or []:
                if flt == "artists":
                    bid = it.get("browseId")
                    name = it.get("artist") or it.get("title") or ""
                    if bid and bid not in seen and name:
                        seen.add(bid)
                        thumbs = it.get("thumbnails") or []
                        artists.append({
                            "browseId": bid, "name": name,
                            "subtitle": it.get("subscribers") or "",
                            "thumb": thumbs[-1]["url"] if thumbs else "",
                        })
                else:
                    tr = track_from_item(it, source=flt)
                    if tr:
                        tracks.append(tr)
        # artistlar: so'rovga aniqroq moslari oldinga
        ql = cyr_to_lat(query).lower()
        artists.sort(key=lambda a: 0 if cyr_to_lat(a["name"]).lower() == ql else 1)
        return {"artists": artists, "tracks": dedupe(tracks)}

    # ------------------------------------------------------------ artist
    def artist(self, browse_id: str, progress=None) -> dict:
        """Artistning barcha qo'shiqlari: Songs + albomlar + singllar + videolar, dublikatsiz."""
        api = self.api()
        art = api.get_artist(browse_id)
        name = art.get("name") or ""
        thumbs = art.get("thumbnails") or []
        info = {
            "browseId": browse_id, "name": name,
            "subscribers": art.get("subscribers") or "",
            "views": art.get("views") or "",
            "thumb": thumbs[-1]["url"] if thumbs else "",
            "albums": [],
        }
        tracks: list[Track] = []

        def add(items, source, album=None):
            for it in items or []:
                tr = track_from_item(it, source=source, album=album,
                                     fallback_artist=name, fallback_artist_id=browse_id)
                if tr:
                    tracks.append(tr)

        # 1) Songs
        songs = art.get("songs") or {}
        if progress:
            progress(t("load_songs"))
        if songs.get("browseId"):
            try:
                pl = api.get_playlist(songs["browseId"], limit=None)
                add(pl.get("tracks"), "song")
            except Exception:
                add(songs.get("results"), "song")
        else:
            add(songs.get("results"), "song")

        # 2) Albomlar va singllar ro'yxati
        releases = []
        for kind in ("albums", "singles"):
            sec = art.get(kind) or {}
            items = sec.get("results") or []
            if sec.get("browseId") and sec.get("params"):
                try:
                    items = api.get_artist_albums(sec["browseId"], sec["params"], limit=None) or items
                except Exception:
                    pass
            for it in items:
                if it.get("browseId"):
                    releases.append((kind, it))
        seen_alb = set()
        releases = [r for r in releases if not (r[1]["browseId"] in seen_alb or seen_alb.add(r[1]["browseId"]))]

        def fetch_album(rel):
            kind, it = rel
            alb = self.api().get_album(it["browseId"])
            return kind, it, alb

        done = 0
        album_results = []
        if releases:
            with ThreadPoolExecutor(max_workers=6) as ex:
                for fut in [ex.submit(fetch_album, r) for r in releases]:
                    try:
                        album_results.append(fut.result())
                    except Exception:
                        pass
                    done += 1
                    if progress:
                        progress(t("load_albums", n=done, total=len(releases)))
        for kind, it, alb in album_results:
            album_meta = {
                "title": alb.get("title") or it.get("title") or "",
                "browseId": it["browseId"],
                "thumbnails": alb.get("thumbnails") or it.get("thumbnails"),
            }
            th = album_meta["thumbnails"] or []
            info["albums"].append({
                "browseId": it["browseId"], "title": album_meta["title"],
                "year": alb.get("year") or it.get("year") or "",
                "type": alb.get("type") or ("Single" if kind == "singles" else "Album"),
                "thumb": th[-1]["url"] if th else "",
            })
            add(alb.get("tracks"), "single" if kind == "singles" else "album", album=album_meta)

        # 3) Videolar (ko'p o'zbek artistlari qo'shiqni faqat klip qilib chiqaradi)
        vids = art.get("videos") or {}
        if progress:
            progress(t("load_videos"))
        if vids.get("browseId"):
            try:
                pl = api.get_playlist(vids["browseId"], limit=None)
                add(pl.get("tracks"), "video")
            except Exception:
                add(vids.get("results"), "video")
        else:
            add(vids.get("results"), "video")
        for tr in tracks:
            if tr.source == "video":
                tr.is_video = tr.is_video or not tr.album

        # faqat shu artistga tegishlilari (boshqa artistning videolari aralashmasin)
        def belongs(tr: Track) -> bool:
            if browse_id in tr.artist_ids or tr.source in ("album", "single", "song"):
                return True
            low = name.lower()
            return any(low in a.lower() or a.lower() in low for a in tr.artists) or low in tr.title.lower()

        tracks = [tr for tr in tracks if belongs(tr)]
        info["tracks"] = dedupe(tracks, title_only=True)
        info["raw_count"] = len(tracks)
        return info

    # ------------------------------------------------------------ chartlar
    def charts(self, country: str, top: int = 50) -> dict:
        """Qaytaradi: {tracks, artists, source, method}. method: 'charts' yoki 'search'."""
        ck = (country, top)
        cached = self._chart_cache.get(ck)
        if cached and time.time() - cached[0] < 1800:
            return cached[1]
        api = self.api()
        result = None
        chart_error = None
        try:
            ch = api.get_charts(country=country)
            countries = ch.get("countries") or {}
            options = countries.get("options") or []
            selected = str((countries.get("selected") or {}).get("text") or "")
            pls = ch.get("videos") or ch.get("daily") or ch.get("weekly") or []
            is_global = selected.lower() in ("global", "весь мир", "worldwide") or "global" in str(
                (pls[0].get("title") if pls else "")).lower()
            if pls and (country in options if options else not is_global):
                pl = api.get_playlist(pls[0]["playlistId"], limit=max(top, 50))
                tracks = [tr for tr in (track_from_item(x, "chart") for x in pl.get("tracks") or []) if tr]
                if len(tracks) >= 5:
                    artists = []
                    for a in ch.get("artists") or []:
                        th = a.get("thumbnails") or []
                        if a.get("browseId"):
                            artists.append({"browseId": a["browseId"], "name": a.get("title") or "",
                                            "subtitle": a.get("subscribers") or "",
                                            "thumb": th[-1]["url"] if th else ""})
                    result = {"tracks": dedupe(tracks)[:top], "artists": artists,
                              "source": pls[0].get("title") or "YouTube Music Charts", "method": "charts"}
        except Exception as e:
            chart_error = e

        if result is None:
            result = self._charts_fallback(country, top)
            if result is None:
                if chart_error:
                    raise chart_error
                raise UserError(t("err_no_chart"))
        elif len(result["tracks"]) < top and top > 50:
            # chart playlisti qisqa (masalan 50 ta): Top 100 ommabop playlistlar bilan to'ldiriladi
            extra = self._charts_fallback(country, top)
            if extra:
                result["tracks"] = dedupe(result["tracks"] + extra["tracks"])[:top]
        self._chart_cache[ck] = (time.time(), result)
        return result

    def _charts_fallback(self, country: str, top: int):
        api = self.api()
        result = None
        tried = 0
        for q in _FALLBACK_QUERIES.get(country, []):
            for flt in ("featured_playlists", "community_playlists"):
                try:
                    found = api.search(q, filter=flt, limit=5)
                except Exception:
                    continue
                for pl in found[:3]:
                    pid = pl.get("browseId") or pl.get("playlistId")
                    if not pid:
                        continue
                    try:
                        data = api.get_playlist(pid, limit=max(top, 50))
                    except Exception:
                        continue
                    tracks = [tr for tr in (track_from_item(x, "chart") for x in data.get("tracks") or []) if tr]
                    if len(tracks) < 10:
                        continue
                    if result is None:
                        result = {"tracks": dedupe(tracks)[:top], "artists": [],
                                  "source": data.get("title") or pl.get("title") or q, "method": "search"}
                    else:
                        result["tracks"] = dedupe(result["tracks"] + tracks)[:top]
                    if top <= 50:
                        return result
                    tried += 1   # Top 100: bir nechta playlistdan yig'iladi (4 tagacha)
                    if len(result["tracks"]) >= top or tried >= 4:
                        return result
        return result

    # ------------------------------------------------------------ trenddagi (yangi) qo'shiqlar
    def trending(self, country: str, n: int = TREND_N) -> dict:
        """Hozir trenddagi / yangi chiqqan qo'shiqlar. Qaytaradi: {tracks, artists, source, method}."""
        ck = (country, n)
        cached = self._trend_cache.get(ck)
        if cached and time.time() - cached[0] < 1800:
            return cached[1]
        result = None
        err = None
        try:
            result = self._trending_explore(country, n)
        except Exception as e:  # noqa: BLE001
            err = e
        if result is None or len(result["tracks"]) < n // 2:
            more = self._trending_search(country, n, result)
            result = more or result
        if not result or not result["tracks"]:
            if err:
                raise err
            raise UserError(t("err_no_trend"))
        self._trend_cache[ck] = (time.time(), result)
        return result

    def _trending_explore(self, country: str, n: int):
        api = self.api_at(country)
        if api is None:
            return None
        ex = api.get_explore() or {}
        tracks: list[Track] = []
        source = ""
        tr = ex.get("trending") or {}
        pid = str(tr.get("playlist") or "")
        if pid:
            pid = pid[2:] if pid.startswith("VL") else pid
            try:
                pl = api.get_playlist(pid, limit=n + 20)
                tracks += [x for x in (track_from_item(i, "trend") for i in pl.get("tracks") or []) if x]
                source = pl.get("title") or ""
            except Exception:  # noqa: BLE001 - playlist ochilmasa karuseldagi qo'shiqlar
                pass
            if not tracks:
                tracks += [x for x in (track_from_item(i, "trend") for i in tr.get("items") or []) if x]
        if len(tracks) < n:   # yangi chiqqan kliplar bilan to'ldirish
            tracks += [x for x in (track_from_item(i, "trend") for i in ex.get("new_videos") or []) if x]
        tracks = dedupe(tracks)[:n]
        if not tracks:
            return None
        return {"tracks": tracks, "artists": [], "source": source or "YouTube Music Explore", "method": "explore"}

    def _trending_search(self, country: str, n: int, base: dict | None):
        api = self.api()
        year = time.localtime().tm_year
        result = dict(base) if base else None
        tried = 0
        for q in _TREND_QUERIES.get(country, []):
            q = q.format(y=year)
            got = False
            for flt in ("featured_playlists", "community_playlists"):
                if got:
                    break  # shu so'rov bo'yicha featured topildi - community kerak emas
                try:
                    found = api.search(q, filter=flt, limit=5)
                except Exception:  # noqa: BLE001
                    continue
                for pl in found[:2]:
                    pid = pl.get("browseId") or pl.get("playlistId")
                    if not pid:
                        continue
                    try:
                        data = api.get_playlist(pid, limit=n + 10)
                    except Exception:  # noqa: BLE001
                        continue
                    tracks = [x for x in (track_from_item(i, "trend") for i in data.get("tracks") or []) if x]
                    if len(tracks) < 5:
                        continue
                    got = True
                    tried += 1
                    if result is None:
                        result = {"tracks": dedupe(tracks)[:n], "artists": [],
                                  "source": data.get("title") or pl.get("title") or q, "method": "search"}
                    else:
                        result["tracks"] = dedupe(result["tracks"] + tracks)[:n]
                    if len(result["tracks"]) >= n or tried >= 3:
                        return result
        return result

    # ------------------------------------------------------------ trenddagi: "Ko'proq ko'rsatish"
    def trending_more(self, country: str, shown: list[Track], n: int = MORE_N) -> dict:
        """Ko'rsatilganlardan (shown) tashqari yana n ta trenddagi qo'shiq - dublikatsiz va tugamaydi.
        Manbalar ketma-ket: trend playlistining davomi -> yangi kliplar -> trend qidiruvlari (playlistlar,
        qo'shiqlar) -> chart -> o'xshash qo'shiqlar radiosi (ko'rsatilganlardan; cheksiz).
        Qaytaradi: {tracks}. Hech narsa topilmasa UserError (tugma qoladi, qayta bosish mumkin)."""
        with self._more_lock:
            return self._trending_more(country, shown, n)

    def reset_more(self, country: str | None = None):
        """Ro'yxat qaytadan yuklandi: "Ko'proq" manbalari boshidan (ishlayotgan oqim eski holat bilan tugaydi)."""
        if country is None:
            self._more = {}
        else:
            self._more.pop(country, None)

    def _trending_more(self, country: str, shown: list[Track], n: int) -> dict:
        st = self._more.setdefault(country, {"step": 0, "pool": [], "radio": 0})
        ids = {tr.video_id for tr in shown}
        keys = {tr.key for tr in shown}
        out: list[Track] = []

        def take():
            while st["pool"] and len(out) < n:
                tr = st["pool"].pop(0)
                if tr.video_id in ids or tr.key in keys:
                    continue
                ids.add(tr.video_id)
                keys.add(tr.key)
                out.append(tr)

        take()
        steps = self._more_steps(country)
        calls = 0
        err = None
        while len(out) < n and calls < MORE_CALLS:
            calls += 1
            try:
                if st["step"] < len(steps):
                    st["step"] += 1
                    got = steps[st["step"] - 1]()
                else:
                    got = self._more_radio(st, shown + out)
            except Exception as e:  # noqa: BLE001 - bitta manba ishlamasa keyingisi
                err, got = e, []
            st["pool"].extend(dedupe([x for x in got if x]))
            take()
        if not out:
            if err is not None:
                raise err
            raise UserError(t("err_no_more"))
        return {"tracks": out}

    def _more_steps(self, country: str) -> list:
        year = time.localtime().tm_year
        steps = []

        def explore_playlist():
            api = self.api_at(country)
            if api is None:
                return []
            ex = api.get_explore() or {}
            pid = str((ex.get("trending") or {}).get("playlist") or "")
            pid = pid[2:] if pid.startswith("VL") else pid
            got = []
            if pid:
                pl = api.get_playlist(pid, limit=200)
                got += [track_from_item(i, "trend") for i in pl.get("tracks") or []]
            got += [track_from_item(i, "trend") for i in ex.get("new_videos") or []]
            return got

        steps.append(explore_playlist)
        for q in _TREND_QUERIES.get(country, []):
            q = q.format(y=year)

            def playlists(q=q):
                got = []
                for flt in ("featured_playlists", "community_playlists"):
                    try:
                        found = self.api().search(q, filter=flt, limit=5)
                    except Exception:  # noqa: BLE001
                        continue
                    for pl in found[:3]:
                        pid = pl.get("browseId") or pl.get("playlistId")
                        if not pid:
                            continue
                        try:
                            data = self.api().get_playlist(pid, limit=100)
                        except Exception:  # noqa: BLE001
                            continue
                        got += [track_from_item(i, "trend") for i in data.get("tracks") or []]
                return got

            def songs(q=q):
                return [track_from_item(i, "trend") for i in self.api().search(q, filter="songs", limit=40) or []]

            steps += [playlists, songs]
        steps.append(lambda: list(self.charts(country, 100)["tracks"]))
        return steps

    def _more_radio(self, st: dict, seeds: list[Track]) -> list:
        """Cheksiz manba: ko'rsatilgan qo'shiqlarning "radio"si (o'xshash qo'shiqlar), navbat bilan."""
        if not seeds:
            return []
        seed = seeds[st["radio"] % len(seeds)]
        st["radio"] += 1
        data = self.api().get_watch_playlist(videoId=seed.video_id, radio=True, limit=50) or {}
        return [track_from_item(i, "trend") for i in data.get("tracks") or []]
