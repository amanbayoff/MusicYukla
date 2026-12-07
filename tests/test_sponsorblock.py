"""SponsorBlock: so'rov (xesh prefiksi), saralash, filtrlash, 404 va xato."""
import hashlib
import json

import pytest

from app import sponsorblock as sb


def test_segments_parse_and_cache():
    sb._cache.clear()
    calls = []

    def fetch(url, params):
        calls.append((url, params))
        return 200, json.dumps([
            {"videoID": "other", "segments": [{"segment": [1, 5], "category": "sponsor", "actionType": "skip"}]},
            {"videoID": "abcdefghijk", "segments": [
                {"segment": [30.5, 40], "category": "sponsor", "actionType": "skip"},
                {"segment": [2, 9.25], "category": "music_offtopic", "actionType": "skip"},
                {"segment": [50, 50.5], "category": "sponsor", "actionType": "skip"},      # 1 s dan qisqa
                {"segment": [60, 70], "category": "intro", "actionType": "skip"},          # so'ralmagan tur
                {"segment": [80, 90], "category": "sponsor", "actionType": "mute"}]}])

    segs = sb.segments("abcdefghijk", ["sponsor", "music_offtopic"], fetch=fetch)
    assert segs == [[2.0, 9.25], [30.5, 40.0]]
    url, params = calls[0]
    assert url.endswith("/" + hashlib.sha256(b"abcdefghijk").hexdigest()[:4])
    assert "abcdefghijk" not in url and json.loads(params["categories"]) == ["sponsor", "music_offtopic"]
    assert sb.segments("abcdefghijk", ["music_offtopic", "sponsor"], fetch=fetch) == segs and len(calls) == 1


def test_segments_none_and_errors():
    sb._cache.clear()
    assert sb.segments("abcdefghijk", ["sponsor"], fetch=lambda u, p: (404, "Not Found")) == []
    assert sb.segments("abcdefghijk", [], fetch=lambda u, p: 1 / 0) == []
    with pytest.raises(OSError):
        sb.segments("zzzzzzzzzzz", ["sponsor"], fetch=lambda u, p: (500, ""))
    assert ("zzzzzzzzzzz", ("sponsor",)) not in sb._cache       # xato keshlanmaydi
