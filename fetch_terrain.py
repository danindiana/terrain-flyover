#!/usr/bin/env python3
"""
fetch_terrain.py — pull a real elevation grid and write terrain.json

Standard library only. No pip install, no API key.

    ./fetch_terrain.py                    # Newton County, AR at 64x64
    ./fetch_terrain.py -n 96              # finer grid (slower)
    ./fetch_terrain.py --source 3dep      # USGS 3DEP 10 m, US only, much slower
    ./fetch_terrain.py --bbox 35.9 36.05 -93.45 -93.30 --name "Ponca Quad"

Sources
  copernicus  Open-Meteo serving Copernicus GLO-90 (~90 m). Batches of 100
              points per request, so a 64x64 grid is 41 requests. Fast.
  3dep        USGS 3D Elevation Program via the National Map point service
              (1/3 arc-second, ~10 m). One point per request, so a 64x64 grid
              is 4096 requests at ~0.1 s each. Roughly 8 minutes. Worth it if
              you want individual hollows to resolve.

Output: terrain.json next to this script. Put it beside the HTML viewer.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Collection, Sequence

from terrain_io import (
    DEFAULT_BBOX,
    build_terrain_doc,
    is_valid_elevation,
    validate_bbox,
    validate_grid_size,
    write_json_atomic,
)

UA = {"User-Agent": "terrain-grid/1.0 (personal topographic viewer)"}
ALLOWED_HOSTS: frozenset[str] = frozenset({
    "api.open-meteo.com",
    "epqs.nationalmap.gov",
})
DEFAULT_TIMEOUT = 45
MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MiB safety cap
RETRYABLE_HTTP_STATUS = frozenset({408, 429, 500, 502, 503, 504})


def validate_url(url: str, allowed_hosts: Collection[str] = ALLOWED_HOSTS) -> str:
    """Validate that *url* is an HTTPS URL targeting an explicitly allowlisted host."""
    if not isinstance(url, str) or not url:
        raise ValueError("URL must be a non-empty string")
    if any(ch.isspace() or ord(ch) < 32 for ch in url):
        raise ValueError("URL contains whitespace or control characters")

    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"Unsupported URL scheme {parsed.scheme!r}; only 'https' is allowed")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URL must not contain embedded credentials")

    host = (parsed.hostname or "").lower()
    allowed_lower = {h.lower() for h in allowed_hosts}
    if not host or host not in allowed_lower:
        raise ValueError(f"Host {host!r} is not in allowed elevation API hosts")

    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"Invalid port in URL: {exc}") from exc
    if port not in (None, 443):
        raise ValueError(f"Unexpected port {port}; only default HTTPS (443) is allowed")

    return url


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Prevent open-redirect SSRF by validating every redirect target."""

    def __init__(self, allowed_hosts: Collection[str] = ALLOWED_HOSTS) -> None:
        super().__init__()
        self._allowed_hosts = frozenset(h.lower() for h in allowed_hosts)

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        validate_url(resolved, allowed_hosts=self._allowed_hosts)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def _open_url(
    req: urllib.request.Request,
    *,
    timeout: float,
    allowed_hosts: Collection[str],
):
    opener = urllib.request.build_opener(_SafeRedirectHandler(allowed_hosts))
    return opener.open(req, timeout=timeout)


def get(
    url: str,
    retries: int = 4,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    allowed_hosts: Collection[str] = ALLOWED_HOSTS,
) -> Any:
    """Fetch JSON from an allowlisted HTTPS URL with bounded size and retry backoff."""
    if isinstance(retries, bool) or not isinstance(retries, int) or retries < 1:
        raise ValueError(f"retries must be an integer >= 1, got {retries!r}")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError(f"timeout must be a positive finite number, got {timeout!r}")

    validate_url(url, allowed_hosts=allowed_hosts)

    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with _open_url(req, timeout=timeout, allowed_hosts=allowed_hosts) as resp:
                raw = resp.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise ValueError(f"Response exceeds {MAX_RESPONSE_BYTES} byte limit")
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRYABLE_HTTP_STATUS or attempt == retries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, UnicodeDecodeError):
            if attempt == retries - 1:
                raise
        time.sleep(1.5 * (attempt + 1))

    raise RuntimeError("Unreachable retry loop termination")


def build_grid_points(
    bbox: Sequence[float],
    n: int,
) -> list[tuple[float, float]]:
    """Build an N x N row-major list of (lat, lon) points covering *bbox*."""
    grid_n = validate_grid_size(n)
    s, north, w, e = validate_bbox(bbox[0], bbox[1], bbox[2], bbox[3])
    return [
        (s + (north - s) * r / (grid_n - 1), w + (e - w) * c / (grid_n - 1))
        for r in range(grid_n)
        for c in range(grid_n)
    ]


def fetch_copernicus(
    pts: Sequence[tuple[float, float]],
    progress: Callable[[], None],
) -> list[float | None]:
    """Fetch elevations in 100-point batches from Open-Meteo Copernicus GLO-90."""
    if not pts:
        return []
    out: list[float | None] = [None] * len(pts)
    batches = [(i, pts[i:i + 100]) for i in range(0, len(pts), 100)]

    def work(job: tuple[int, Sequence[tuple[float, float]]]) -> None:
        i, batch = job
        url = (
            "https://api.open-meteo.com/v1/elevation?latitude="
            + ",".join(f"{p[0]:.6f}" for p in batch)
            + "&longitude="
            + ",".join(f"{p[1]:.6f}" for p in batch)
        )
        payload = get(url)
        if not isinstance(payload, dict) or not isinstance(payload.get("elevation"), list):
            raise ValueError("Unexpected Open-Meteo payload: missing 'elevation' list")
        vals = payload["elevation"]
        if len(vals) != len(batch):
            raise ValueError(f"Expected {len(batch)} elevation values, got {len(vals)}")
        out[i:i + len(batch)] = [
            float(v) if is_valid_elevation(v) else None
            for v in vals
        ]
        progress()

    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(work, batches))
    return out


def fetch_3dep(
    pts: Sequence[tuple[float, float]],
    progress: Callable[[], None],
) -> list[float | None]:
    """Fetch point elevations from USGS 3DEP (National Map EPQS)."""
    if not pts:
        return []
    out: list[float | None] = [None] * len(pts)

    def work(idx: int) -> None:
        lat, lon = pts[idx]
        url = (
            "https://epqs.nationalmap.gov/v1/json?"
            f"x={lon:.6f}&y={lat:.6f}&units=Meters&wkid=4326&includeDate=false"
        )
        try:
            payload = get(url, retries=2)
            raw_val = payload["value"] if isinstance(payload, dict) else None
            if isinstance(raw_val, bool):
                out[idx] = None
            else:
                v = float(raw_val)
                out[idx] = None if (not math.isfinite(v) or v < -1000.0) else v
        except (KeyError, TypeError, ValueError, urllib.error.URLError, TimeoutError, OSError):
            out[idx] = None
        progress()

    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(work, range(len(pts))))
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("-n", type=int, default=64, help="grid size per side (default 64)")
    ap.add_argument("--source", choices=["copernicus", "3dep"], default="copernicus")
    ap.add_argument(
        "--bbox",
        nargs=4,
        type=float,
        metavar=("S", "N", "W", "E"),
        default=list(DEFAULT_BBOX),
    )
    ap.add_argument("--name", default="Newton County, Arkansas")
    ap.add_argument("-o", "--out", default="terrain.json")
    a = ap.parse_args(argv)

    try:
        grid_n = validate_grid_size(a.n)
        s, north, w, e = validate_bbox(*a.bbox)
    except ValueError as exc:
        print(f"Invalid arguments: {exc}", file=sys.stderr)
        return 2

    pts = build_grid_points((s, north, w, e), grid_n)

    total_units = (len(pts) + 99) // 100 if a.source == "copernicus" else len(pts)
    state = {"i": 0, "t0": time.time()}
    progress_lock = threading.Lock()

    def progress() -> None:
        with progress_lock:
            state["i"] += 1
            done = state["i"]
            pct = done / total_units * 100
            el = time.time() - state["t0"]
            eta = el / done * (total_units - done) if done else 0.0
            sys.stderr.write(f"\r  {pct:5.1f}%   eta {eta:5.0f}s ")
            sys.stderr.flush()

    label = "Copernicus GLO-90 (~90 m)" if a.source == "copernicus" else "USGS 3DEP (~10 m)"
    print(f"{a.name}", file=sys.stderr)
    print(f"  bbox   {s} {north} / {w} {e}", file=sys.stderr)
    print(f"  grid   {grid_n}x{grid_n} = {len(pts)} samples", file=sys.stderr)
    print(f"  source {label}\n", file=sys.stderr)

    try:
        elev = (fetch_copernicus if a.source == "copernicus" else fetch_3dep)(pts, progress)
    except Exception as ex:
        sys.stderr.write("\n")
        print(f"Fetch failed: {ex}", file=sys.stderr)
        print(
            "No file written. A partial or invented grid would look fine and mean nothing.",
            file=sys.stderr,
        )
        return 1

    sys.stderr.write("\n")
    good = [float(v) for v in elev if is_valid_elevation(v)]
    if len(good) < len(elev) * 0.9:
        print(f"Only {len(good)}/{len(elev)} samples returned. Not writing.", file=sys.stderr)
        return 1

    doc = build_terrain_doc(
        name=a.name,
        bbox=(s, north, w, e),
        n=grid_n,
        source=label,
        elevation=elev,
    )
    write_json_atomic(a.out, doc)

    lo, hi = min(good), max(good)
    print(f"\nWrote {a.out}  ({len(elev)} samples)", file=sys.stderr)
    print(f"  low   {lo:7.1f} m   {lo / 0.3048:6.0f} ft", file=sys.stderr)
    print(f"  high  {hi:7.1f} m   {hi / 0.3048:6.0f} ft", file=sys.stderr)
    print(f"  relief {(hi - lo) / 0.3048:6.0f} ft", file=sys.stderr)
    print("\nPut it beside newton_county_flyover.html, then:", file=sys.stderr)
    print("  python3 -m http.server 8080", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
