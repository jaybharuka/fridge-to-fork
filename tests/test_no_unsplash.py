"""Unsplash is removed from the app: no source file and no built output may mention it.

Docs (docs/) and the changelog are exempt, as is tests/eval_data/ (it records where some test photos were licensed from).
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXEMPT_PREFIXES = ("docs/", "tests/eval_data/")
THIS_FILE = "tests/test_no_unsplash.py"
BINARY = {".png", ".jpg", ".jpeg", ".webp", ".ico", ".woff", ".woff2", ".pyc", ".lock"}


def _tracked_sources():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    for name in filter(None, out):
        p = ROOT / name
        if name.startswith(EXEMPT_PREFIXES) or name == THIS_FILE or "changelog" in name.lower():
            continue
        if p.suffix.lower() in BINARY or not p.is_file():
            continue
        yield name, p


def test_no_source_file_mentions_unsplash():
    hits = [n for n, p in _tracked_sources() if "unsplash" in p.read_text(encoding="utf-8", errors="ignore").lower()]
    assert hits == []


def test_the_built_frontend_does_not_mention_unsplash():
    built = ROOT / "frontend" / ".next"
    if not built.is_dir():
        return  # nothing built here; CI builds first
    hits = []
    for p in built.rglob("*"):
        if "cache" in p.relative_to(built).parts or not p.is_file() or p.suffix in BINARY | {".map"}:
            continue
        if p.stat().st_size < 5_000_000 and b"unsplash" in p.read_bytes().lower():
            hits.append(str(p.relative_to(built)))
    assert hits == []
