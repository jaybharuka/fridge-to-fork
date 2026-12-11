"""Made For Kids handling and caching on /api/youtube (YouTube Developer Policies III.E.4.j). A fake client stands in for
googleapis.com: no real call is made."""


import httpx
import pytest
from fastapi.testclient import TestClient

import app as a
from fridge_to_fork import youtube_lookup as yl
from tests.login import signed_in


class FakeResp:
    def __init__(self, data, status=200):
        self._data, self.status_code = data, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("x", request=None, response=None)

    def json(self):
        return self._data


def item(vid, title="T"):
    return {"id": {"videoId": vid}, "snippet": {"title": title, "channelTitle": "Ch", "thumbnails": {"medium": {"url": f"https://i.ytimg.com/{vid}.jpg"}}}}


class FakeYouTube:
    """search.list answers from `searches` (query -> ids); videos.list answers from `kids` (id -> madeForKids or None=absent)."""

    def __init__(self, searches, kids, fail_status=False, fail_search=False):
        self.searches, self.kids, self.fail_status, self.fail_search = searches, kids, fail_status, fail_search
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params)))
        if url == yl.SEARCH_URL:
            if self.fail_search:
                return FakeResp({}, 500)
            return FakeResp({"items": [item(v) for v in self.searches.get(params["q"], [])]})
        if self.fail_status:
            return FakeResp({}, 500)
        ids = params["id"].split(",")
        return FakeResp({"items": [{"id": i, "status": {"madeForKids": self.kids[i]}} for i in ids if self.kids.get(i) is not None]})

    def count(self, url):
        return sum(1 for u, _ in self.calls if u == url)


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "k")

    def install(fake):
        monkeypatch.setattr(a.httpx, "AsyncClient", lambda *args, **kw: fake)
        return signed_in(TestClient(a.app))

    return install


def ids(r):
    return [v["id"] for v in r.json()["videos"]]


def test_made_for_kids_videos_are_dropped_and_the_shape_is_unchanged(api):
    fake = FakeYouTube({"poha recipe": ["a", "kid", "b"]}, {"a": False, "kid": True, "b": False})
    r = api(fake).get("/api/youtube?dish=poha")
    assert ids(r) == ["a", "b"]
    assert set(r.json()) == {"videos", "first_thumbnail"}
    assert set(r.json()["videos"][0]) == {"id", "title", "channel", "thumbnail", "embed_url"}
    assert r.json()["first_thumbnail"] == "https://i.ytimg.com/a.jpg"


def test_one_status_call_covers_every_candidate_and_asks_for_status_only(api):
    fake = FakeYouTube({"poha recipe": ["a", "b"], "poha recipe Hindi": ["c"]}, {"a": False, "b": False, "c": False})
    api(fake).get("/api/youtube?dish=poha")
    assert fake.count(yl.VIDEOS_URL) == 1
    params = next(p for u, p in fake.calls if u == yl.VIDEOS_URL)
    assert params["part"] == "status" and set(params["id"].split(",")) == {"a", "b", "c"}


def test_a_video_whose_status_is_unknown_is_not_embedded(api):
    fake = FakeYouTube({"poha recipe": ["known", "missing"]}, {"known": False, "missing": None})
    assert ids(api(fake).get("/api/youtube?dish=poha")) == ["known"]


def test_if_the_status_lookup_fails_nothing_is_embedded(api):
    fake = FakeYouTube({"poha recipe": ["a", "b"]}, {"a": False, "b": False}, fail_status=True)
    r = api(fake).get("/api/youtube?dish=poha")
    assert r.status_code == 200 and r.json() == {"videos": [], "first_thumbnail": ""}


def test_the_same_dish_twice_uses_the_cache(api):
    fake = FakeYouTube({"poha recipe": ["a"]}, {"a": False})
    c = api(fake)
    c.get("/api/youtube?dish=poha")
    first = (fake.count(yl.SEARCH_URL), fake.count(yl.VIDEOS_URL))
    assert first == (4, 1)
    assert ids(c.get("/api/youtube?dish=poha")) == ["a"]
    assert (fake.count(yl.SEARCH_URL), fake.count(yl.VIDEOS_URL)) == first


def test_failed_calls_are_not_cached(api):
    fake = FakeYouTube({"poha recipe": ["a"]}, {"a": False}, fail_search=True)
    c = api(fake)
    assert ids(c.get("/api/youtube?dish=poha")) == []
    fake.fail_search = False
    assert ids(c.get("/api/youtube?dish=poha")) == ["a"]


def test_a_known_video_is_not_looked_up_again_for_another_dish(api):
    fake = FakeYouTube({"poha recipe": ["a"], "upma recipe": ["a", "b"]}, {"a": False, "b": False})
    c = api(fake)
    c.get("/api/youtube?dish=poha")
    c.get("/api/youtube?dish=upma")
    asked = [p["id"] for u, p in fake.calls if u == yl.VIDEOS_URL]
    assert asked == ["a", "b"]


def test_ttl_expiry_and_size_cap():
    now = [0.0]
    cache = yl.TtlCache(ttl=100, max_entries=2, clock=lambda: now[0])
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("c", 3)
    assert cache.get("a") is None and cache.get("b") == 2 and len(cache) == 2
    now[0] = 101
    assert cache.get("b") is None


def test_the_cache_lifetimes_are_hours_and_far_under_30_days():
    for ttl in (yl.SEARCH_TTL_SECONDS, yl.STATUS_TTL_SECONDS):
        assert 3600 <= ttl <= 24 * 3600
    assert yl.CACHE_MAX_ENTRIES <= 1000


def test_no_key_still_returns_the_empty_shape(monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    assert signed_in(TestClient(a.app)).get("/api/youtube?dish=poha").json() == {"videos": [], "first_thumbnail": ""}


def test_videos_embed_from_the_privacy_enhanced_domain_without_modestbranding(api):
    fake = FakeYouTube({"poha recipe": ["a"]}, {"a": False})
    url = api(fake).get("/api/youtube?dish=poha").json()["videos"][0]["embed_url"]
    assert url == "https://www.youtube-nocookie.com/embed/a?rel=0&color=white"
    assert "modestbranding" not in url
