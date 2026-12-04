from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path
from threading import Lock

from .client import ComfyVideoResult

HASH_CHUNK_BYTES = 1024 * 1024
_digest_cache: dict[tuple[str, int, int], str] = {}
_cache_lock = Lock()


def local_result_path(output_root: Path, result: ComfyVideoResult) -> Path | None:
    try:
        root = output_root.resolve(strict=True)
        candidate = (root / result.subfolder / result.filename).resolve(strict=True)
        _ = candidate.relative_to(root)
    except (OSError, ValueError):
        return None
    return candidate if candidate.is_file() else None


def sha256_of_file(path: Path) -> str:
    stat = path.stat()
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    with _cache_lock:
        cached = _digest_cache.get(key)
    if cached is not None:
        return cached
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(HASH_CHUNK_BYTES):
            digest.update(chunk)
    value = digest.hexdigest()
    with _cache_lock:
        _digest_cache[key] = value
    return value


def integrity_headers(output_root: Path, result: ComfyVideoResult) -> Mapping[str, str]:
    path = local_result_path(output_root, result)
    if path is None:
        return {}
    return {"X-Content-SHA256": sha256_of_file(path)}
