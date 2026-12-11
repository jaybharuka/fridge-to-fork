"""/api/dish-image and /api/ingredient-image return what Unsplash's API Guidelines need for the credit line. A fake client stands
in for api.unsplash.com: no real call is made."""

from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

import app as a
from tests.login import signed_in

PHOTO = {
    "urls": {"regular": "https://images.unsplash.com/photo-1?w=1080", "small": "https://images.unsplash.com/photo-1?w=400"},
    "user": {"name": "Annie Spratt", "links": {"html": "https://unsplash.com/@anniespratt"}},
    "links": {"html": "https://unsplash.com/photos/abc123", "download_location": "https://api.unsplash.com/photos/abc123/download"},
}


class FakeResp:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


class FakeUnsplash:
    def __init__(self, results):
        self.results, self.calls = results, []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url, params=None, headers=None):
        self.calls.append(url)
        return FakeResp({"results": self.results})


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", "k")

    def make(results):
        monkeypatch.setattr(a.httpx, "AsyncClient", lambda *args, **kw: FakeUnsplash(results))
        return signed_in(TestClient(a.app))

    return make


def utm(url):
    q = parse_qs(urlsplit(url).query)
    return q.get("utm_source") == ["fridge_to_fork"] and q.get("utm_medium") == ["referral"]


@pytest.mark.parametrize("path,size", [("/api/dish-image?dish=poha", "regular"), ("/api/ingredient-image?name=egg", "small")])
def test_the_answer_carries_the_credit_and_every_link_has_the_utm_pair(client, path, size):
    body = client([PHOTO]).get(path).json()
    assert body["found"] is True and body["image_url"] == PHOTO["urls"][size]
    credit = body["credit"]
    assert credit["photographer"] == "Annie Spratt"
    assert urlsplit(credit["photographer_url"]).path == "/@anniespratt"
    assert urlsplit(credit["photo_url"]).path == "/photos/abc123"
    assert urlsplit(credit["unsplash_url"]).netloc == "unsplash.com"
    assert all(utm(credit[k]) for k in ("photographer_url", "photo_url", "unsplash_url"))


def test_an_existing_query_string_is_kept(client):
    photo = {**PHOTO, "links": {"html": "https://unsplash.com/photos/abc123?ref=x"}}
    url = client([photo]).get("/api/dish-image?dish=poha").json()["credit"]["photo_url"]
    assert parse_qs(urlsplit(url).query)["ref"] == ["x"] and utm(url)


@pytest.mark.parametrize("path", ["/api/dish-image?dish=poha", "/api/ingredient-image?name=egg"])
def test_a_photo_that_cannot_be_credited_is_not_used(client, path):
    no_user = {**PHOTO, "user": {}}
    assert client([no_user]).get(path).json() == {"image_url": "", "found": False}


def test_no_results_still_means_not_found(client):
    assert client([]).get("/api/dish-image?dish=poha").json() == {"image_url": "", "found": False}
