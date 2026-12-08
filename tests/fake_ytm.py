"""ytmusicapi javoblarining soxta nusxasi (hujjatlardagi formatda). Internetsiz sinov uchun."""
import time


def th(url, w=120):
    return [{"url": url + "=w60-h60", "width": 60, "height": 60},
            {"url": url + f"=w{w}-h{w}", "width": w, "height": w},
            {"url": url + "=w544-h544", "width": 544, "height": 544}]


def song(vid, title, artist="Bojalar", aid="UCbojalar", album=None, views=None, vtype="MUSIC_VIDEO_TYPE_ATV"):
    return {"videoId": vid, "title": title, "artists": [{"name": artist, "id": aid}],
            "album": {"name": album, "id": "MPRE" + album} if album else None,
            "thumbnails": th(f"https://lh3.googleusercontent.com/{vid}"), "isAvailable": True,
            "videoType": vtype, "views": views, "duration": "3:41"}


CHART_TRACKS = [
    ("PESHTA", "Xamdam Sobirov", "358M"), ("Yur do'stim to'yiga borib kelamiz", "Shoxruxbek Ergashev", "7.1M"),
    ("hatikoali - GO! (mood video)", "hatikoali", "10M"), ("Aftok-Ход", "AFTOK", "2.7M"),
    ("Gel Dedim Geldin", "Cem Demir", "45M"), ("Dir Dir Dir", "Zoernod", "1.2M"),
    ("Sevgi (Official Video)", "Ozoda", "12M"), ("Sevgi", "Ozoda", "3M"),
    ("Yomg'ir", "Jaloliddin Ahmadaliyev", "8.8M"), ("Kel endi (Remix)", "Lola", "900K"),
    ("Bahor", "Shahzoda", "5M"), ("Dunyo", "Sardor Mamadaliyev", "4.4M"),
]


class FakeYTMusic:
    delay = 0.05
    fail = None  # Exception bo'lsa shu chiqariladi

    def _d(self):
        time.sleep(self.delay)
        if self.fail:
            raise self.fail

    def search(self, query, filter=None, limit=20):
        self._d()
        if "zzz" in query or "ззз" in query:
            return []
        if filter == "artists":
            return [{"resultType": "artist", "artist": "Bojalar", "browseId": "UCbojalar",
                     "subscribers": "1.2M", "thumbnails": th("https://lh3.googleusercontent.com/art_bojalar")},
                    {"resultType": "artist", "artist": "Bojalar Music", "browseId": "UCbojalar2",
                     "subscribers": "15K", "thumbnails": th("https://lh3.googleusercontent.com/art_b2")}]
        if filter == "songs":
            return [song("s1", "Yor-yor", album="Yor-yor", views="3.1M"),
                    song("s2", "Bojalar", album="Bojalar", views="1.1M"),
                    song("s3", "Ёр-ёр", album="Ёр", views="200K")]
        if filter == "videos":
            v = song("v1", "Bojalar - Yor-yor (Official Video)", views="9.9M", vtype="MUSIC_VIDEO_TYPE_OMV")
            v["resultType"] = "video"
            v["thumbnails"] = [{"url": "https://i.ytimg.com/vi/v1/hqdefault.jpg", "width": 480, "height": 360}]
            return [v]
        if filter in ("featured_playlists", "community_playlists"):
            return [{"browseId": "VLPLfallback", "title": f"Top 50 {query}", "resultType": "playlist"}]
        return []

    def get_artist(self, cid):
        self._d()
        return {
            "name": "Bojalar", "subscribers": "1.2M", "views": "1,000,000 views",
            "thumbnails": th("https://lh3.googleusercontent.com/art_bojalar", 400),
            "songs": {"browseId": "VLPLsongs", "results": []},
            "albums": {"browseId": "UCbojalar", "params": "p1", "results": []},
            "singles": {"browseId": "UCbojalar", "params": "p2", "results": []},
            "videos": {"browseId": "VLPLvideos", "results": []},
        }

    def get_playlist(self, pid, limit=100, **kw):
        self._d()
        if pid == "VLPLsongs":
            return {"tracks": [song("s1", "Yor-yor", album="Yor-yor", views="3.1M"),
                               song("s2", "Bojalar", album="Bojalar", views="1.1M"),
                               song("s4", "Sog'indim (Live)", album="Konsert 2019", views="500K"),
                               song("s5", "Yor-yor (DJ Remix)", album="Remixes", views="120K")]}
        if pid == "VLPLvideos":
            out = []
            for i, title in enumerate(["Bojalar - Yor-yor (Official Video)", "Yor-yor [Lyrics]",
                                       "Bojalar - Sog'indim (klip)", "Bojalar - Yangi qo'shiq (Премьера клипа 2024)",
                                       "Bojalar - Ёр-ёр (mood video)"]):
                v = song(f"v{i}", title, views=f"{i + 1}M", vtype="MUSIC_VIDEO_TYPE_OMV")
                v["album"] = None
                out.append(v)
            return {"tracks": out}
        if pid.startswith("VLPLchart") or pid == "PLchartRU" or pid == "VLPLfallback":
            return {"title": "Top 50", "tracks": [song(f"c{i}", tt, a, f"UC{i}", views=v,
                                                     vtype="MUSIC_VIDEO_TYPE_OMV")
                                                for i, (tt, a, v) in enumerate(CHART_TRACKS * 5)][:limit or 100]}
        if pid.startswith("OLAKtrend"):
            return {"title": "Trending " + pid[9:], "tracks": [song(f"t{i}", f"Trend qo'shiq {i}", f"Ijrochi {i}",
                                                                   f"UCt{i}") for i in range(30)]}
        return {"tracks": []}

    def get_artist_albums(self, cid, params, limit=100):
        self._d()
        if params == "p1":
            return [{"title": "Bojalar", "browseId": "MPREalb1", "year": "2018",
                     "thumbnails": th("https://lh3.googleusercontent.com/alb1")},
                    {"title": "Konsert 2019", "browseId": "MPREalb2", "year": "2019",
                     "thumbnails": th("https://lh3.googleusercontent.com/alb2")}]
        return [{"title": f"Singl {i}", "browseId": f"MPREsg{i}", "year": "2023",
                 "thumbnails": th(f"https://lh3.googleusercontent.com/sg{i}")} for i in range(6)]

    def get_album(self, bid):
        self._d()
        if bid == "MPREalb1":
            tr = [song("s2", "Bojalar"), song("a2", "Ota"), song("a3", "Ona"), song("s1", "Yor-yor")]
        elif bid == "MPREalb2":
            tr = [song("s4", "Sog'indim (Live)"), song("a5", "Ota (Live)")]
        else:
            i = bid[-1]
            tr = [song(f"sg{i}", f"Singl qo'shiq {i}")]
        for x in tr:
            x["album"] = None
            x["thumbnails"] = None
        return {"title": {"MPREalb1": "Bojalar", "MPREalb2": "Konsert 2019"}.get(bid, f"Singl {bid[-1]}"),
                "type": "Album" if bid.startswith("MPREalb") else "Single", "year": "2020",
                "thumbnails": th(f"https://lh3.googleusercontent.com/{bid}"), "tracks": tr}

    location = ""

    def set_location(self, country):
        """ytmusicapi: YTMusic(location=...) - UZ qo'llab-quvvatlanmaydi."""
        if country not in ("KZ", "RU"):
            raise Exception("Location not supported")
        self.location = country

    def get_explore(self):
        self._d()
        if not self.location:
            return {}
        return {"trending": {"playlist": "VLOLAKtrend" + self.location,
                             "items": [song(f"ti{i}", f"Trend item {i}") for i in range(5)]},
                "new_videos": [song(f"nv{i}", f"Yangi klip {i}", vtype="MUSIC_VIDEO_TYPE_OMV") for i in range(10)]}

    def get_watch_playlist(self, videoId=None, radio=False, limit=25, **kw):
        """Radio: o'xshash qo'shiqlar (har urug' uchun har xil - cheksiz manba)."""
        self._d()
        return {"tracks": [song(f"r{videoId}_{i}"[:30], f"Radio {videoId} {i}", f"Radio ijrochi {videoId} {i}",
                                f"UCr{i}") for i in range(min(limit, 25))]}

    def get_charts(self, country="ZZ"):
        self._d()
        if country == "RU":
            return {"countries": {"selected": {"text": "Russia"}, "options": ["RU", "ZZ", "US"]},
                    "videos": [{"title": "Top Music Videos Russia", "playlistId": "PLchartRU"}],
                    "artists": [{"title": f"Artist {i}", "browseId": f"UCa{i}", "subscribers": f"{i}M",
                                 "thumbnails": th(f"https://lh3.googleusercontent.com/ca{i}")} for i in range(10)]}
        # UZ/KZ: chart yo'q -> global qaytadi
        return {"countries": {"selected": {"text": "Global"}, "options": ["RU", "ZZ", "US"]},
                "videos": [{"title": "Top Music Videos Global", "playlistId": "PLglobal"}], "artists": []}
