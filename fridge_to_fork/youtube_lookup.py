"""YouTube Data API lookups for /api/youtube: search.list, then videos.list (part=status) to read madeForKids.

Developer Policies III.E.4.j: an app that embeds a video must look up its Made For Kids status and, for videos designated Made
For Kids, turn off tracking and keep all data collection compliant with the law (COPPA, GDPR). We take the simplest compliant
route: a Made For Kids video is never embedded, and a video whose status we could not read is treated the same way (fail
closed). III.E.4.d allows storing non-authorised API data for at most 30 days; the caches below keep it for hours, in memory
only (lost on every restart, nothing written to disk).
"""

from __future__ import annotations

import time
from collections import OrderedDict
from typing import Callable

import httpx

SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"

SEARCH_TTL_SECONDS = 6 * 3600
STATUS_TTL_SECONDS = 12 * 3600
CACHE_MAX_ENTRIES = 500  # ~4 small dicts per search entry: well under a megabyte


class TtlCache:
    """A small in-memory cache: entries expire after ttl seconds and the oldest go first once max_entries is reached."""

    def __init__(self, ttl: float, max_entries: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl = ttl
        self._max = max_entries
        self._clock = clock
        self._items: OrderedDict[object, tuple[float, object]] = OrderedDict()

    def get(self, key):
        hit = self._items.get(key)
        if hit is None:
            return None
        stored_at, value = hit
        if self._clock() - stored_at >= self._ttl:
            del self._items[key]
            return None
        return value

    def put(self, key, value) -> None:
        self._items[key] = (self._clock(), value)
        self._items.move_to_end(key)
        while len(self._items) > self._max:
            self._items.popitem(last=False)

    def clear(self) -> None:
        self._items.clear()

    def __len__(self) -> int:
        return len(self._items)


search_cache = TtlCache(SEARCH_TTL_SECONDS, CACHE_MAX_ENTRIES)
status_cache = TtlCache(STATUS_TTL_SECONDS, CACHE_MAX_ENTRIES * 4)  # video id -> True when made for kids


async def search(client: httpx.AsyncClient, api_key: str, query: str) -> list[dict]:
    """One search.list call, cached by query text. Never raises; a failed call returns [] and is not cached."""
    cached = search_cache.get(query)
    if cached is not None:
        return cached
    params = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "videoEmbeddable": "true",
        "videoDuration": "medium",
        "maxResults": 4,
        "key": api_key,
    }
    try:
        resp = await client.get(SEARCH_URL, params=params, timeout=10)
        resp.raise_for_status()
        items = resp.json().get("items", [])
    except (httpx.HTTPError, ValueError):
        return []
    search_cache.put(query, items)
    return items


async def not_made_for_kids(client: httpx.AsyncClient, api_key: str, video_ids: list[str]) -> set[str]:
    """The ids that are confirmed NOT Made For Kids, using one videos.list call for all ids not already known.

    A video missing from the answer, or any failed call, leaves its id out: it is not embedded."""
    known: dict[str, bool] = {}
    unknown: list[str] = []
    for vid in video_ids:
        cached = status_cache.get(vid)
        if cached is None:
            unknown.append(vid)
        else:
            known[vid] = cached
    if unknown:
        try:
            resp = await client.get(
                VIDEOS_URL,
                params={"part": "status", "id": ",".join(unknown), "maxResults": 50, "key": api_key},
                timeout=10,
            )
            resp.raise_for_status()
            for item in resp.json().get("items", []):
                flag = item.get("status", {}).get("madeForKids")
                if isinstance(flag, bool) and item.get("id"):
                    known[item["id"]] = flag
                    status_cache.put(item["id"], flag)
        except (httpx.HTTPError, ValueError):
            pass
    return {vid for vid in video_ids if known.get(vid) is False}
