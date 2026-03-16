"""Content-hash caching for generated/extracted stems."""

import hashlib
import json
import shutil
from pathlib import Path

CACHE_DIR = Path(".sketchtune-cache")


def _ensure_cache_dir() -> Path:
    """Create cache directory if it doesn't exist."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR


def cache_key(*parts: str | dict) -> str:
    """Compute a SHA256 cache key from arbitrary inputs."""
    hasher = hashlib.sha256()
    for part in parts:
        if isinstance(part, dict):
            part = json.dumps(part, sort_keys=True)
        hasher.update(part.encode("utf-8"))
    return hasher.hexdigest()


def get(key: str) -> Path | None:
    """Return cached file path if it exists, else None."""
    cached = _ensure_cache_dir() / f"{key}.wav"
    if cached.exists():
        return cached
    return None


def put(key: str, file: Path) -> Path:
    """Copy a file into the cache under the given key. Returns the cached path."""
    dest = _ensure_cache_dir() / f"{key}.wav"
    if file != dest:
        shutil.copy2(file, dest)
    return dest
