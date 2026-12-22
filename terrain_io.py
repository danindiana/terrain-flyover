"""Shared terrain grid validation, schema construction, and atomic JSON I/O."""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Sequence

# Newton County, Arkansas
DEFAULT_BBOX: tuple[float, float, float, float] = (35.755, 36.135, -93.525, -92.985)
MIN_GRID_SIZE = 2
MAX_GRID_SIZE = 512

_SLUG_UNSAFE_RE = re.compile(r"[^a-z0-9_-]+")


def is_valid_elevation(value: Any) -> bool:
    """Return True iff *value* is a finite int/float (excluding bool)."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def validate_grid_size(
    n: Any,
    *,
    min_n: int = MIN_GRID_SIZE,
    max_n: int = MAX_GRID_SIZE,
) -> int:
    """Validate that grid side length *n* is an integer in [min_n, max_n]."""
    if isinstance(n, bool) or not isinstance(n, int):
        raise ValueError(f"Grid size must be an integer, got {n!r}")
    if n < min_n or n > max_n:
        raise ValueError(f"Grid size must be between {min_n} and {max_n}, got {n}")
    return n


def validate_bbox(
    south: float,
    north: float,
    west: float,
    east: float,
) -> tuple[float, float, float, float]:
    """Validate geographic bounding box coordinates."""
    coords = (south, north, west, east)
    if any(isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c) for c in coords):
        raise ValueError(f"Bounding box values must be finite numbers, got {coords!r}")
    s, n, w, e = (float(c) for c in coords)
    if not (-90.0 <= s < n <= 90.0):
        raise ValueError(f"Invalid latitude bounds: south={s}, north={n} (expected -90 <= S < N <= 90)")
    if not (-180.0 <= w < e <= 180.0):
        raise ValueError(f"Invalid longitude bounds: west={w}, east={e} (expected -180 <= W < E <= 180)")
    return (s, n, w, e)


def sanitize_slug(name: str) -> str:
    """Convert an arbitrary terrain name into a safe single-segment filename stem."""
    if not isinstance(name, str):
        raise ValueError("Terrain name must be a string")
    # Strip any path components first, then normalize remaining characters.
    slug = _SLUG_UNSAFE_RE.sub("_", name.strip().lower()).strip("._-")
    if not slug:
        raise ValueError(f"Terrain name {name!r} does not produce a valid filename")
    return slug


def build_terrain_doc(
    *,
    name: str,
    bbox: Sequence[float],
    n: int,
    source: str,
    elevation: Sequence[Any],
    fetched: str | None = None,
    units: str = "meters",
    river: list[list[int]] | None = None,
    roads: list[list[list[int]]] | None = None,
) -> dict[str, Any]:
    """Validate inputs and build a canonical terrain JSON dictionary."""
    grid_n = validate_grid_size(n)
    if len(bbox) != 4:
        raise ValueError(f"Bounding box must have 4 values (S, N, W, E), got {len(bbox)}")
    s, north, w, e = validate_bbox(bbox[0], bbox[1], bbox[2], bbox[3])
    expected_len = grid_n * grid_n
    if len(elevation) != expected_len:
        raise ValueError(f"Expected {expected_len} elevation samples for {grid_n}x{grid_n} grid, got {len(elevation)}")

    sanitized_elev = [
        round(float(v), 1) if is_valid_elevation(v) else None
        for v in elevation
    ]
    doc: dict[str, Any] = {
        "name": name,
        "bbox": {"south": s, "north": north, "west": w, "east": e},
        "n": grid_n,
        "source": source,
        "fetched": fetched if fetched is not None else time.strftime("%Y-%m-%d %H:%M %Z").strip(),
        "units": units,
        "elevation": sanitized_elev,
    }
    if river is not None:
        doc["river"] = river
    if roads is not None:
        doc["roads"] = roads
    return doc


def write_json_atomic(path: str | os.PathLike[str], doc: dict[str, Any]) -> Path:
    """Atomically write *doc* as strict JSON (no NaN/Infinity) to *path*."""
    target = Path(path)
    parent = target.parent if str(target.parent) else Path(".")
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = fh.name
            json.dump(doc, fh, allow_nan=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
        tmp_path = None
        return target
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
