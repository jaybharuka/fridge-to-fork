import pytest


@pytest.fixture(autouse=True)
def fresh_scan_guard():
    """The per-user rate limit and the in-flight counter live in process memory: no test may inherit another test's hits."""
    import app as a

    a.scan_limiter.reset()
    a.scan_slots.in_use = 0
    from fridge_to_fork import youtube_lookup

    youtube_lookup.search_cache.clear()
    youtube_lookup.status_cache.clear()
    yield
