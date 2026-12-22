#!/usr/bin/env python3
"""
terrain_gen.py — Generate synthetic terrain with rivers, roads, and optional voxel quantization.

Usage:
    ./terrain_gen.py                    # Default: 5-octave, balanced, regenerate all .json files
    ./terrain_gen.py --name "Custom"    # Single terrain variant with given name
"""

from __future__ import annotations

import argparse
import math
import random
import sys
import time
from typing import Any, Sequence

from terrain_io import (
    DEFAULT_BBOX,
    build_terrain_doc,
    is_valid_elevation,
    sanitize_slug,
    validate_grid_size,
    write_json_atomic,
)


def _require_finite(value: float, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number, got {value!r}")
    return float(value)


def perlin_like_noise(x: float, y: float, seed: int = 0) -> float:
    """Deterministic 2D gradient noise function (does not mutate global RNG state)."""
    xf_in = _require_finite(x, "x")
    yf_in = _require_finite(y, "y")

    def hash_coords(ix: int, iy: int) -> tuple[float, float]:
        rng = random.Random((ix * 73856093) ^ (iy * 19349663) ^ seed)
        return rng.uniform(-1.0, 1.0), rng.uniform(-1.0, 1.0)

    xi, yi = int(math.floor(xf_in)), int(math.floor(yf_in))
    xf, yf = xf_in - xi, yf_in - yi

    u = xf * xf * (3.0 - 2.0 * xf)
    v = yf * yf * (3.0 - 2.0 * yf)

    g00 = hash_coords(xi, yi)
    g10 = hash_coords(xi + 1, yi)
    g01 = hash_coords(xi, yi + 1)
    g11 = hash_coords(xi + 1, yi + 1)

    d00 = g00[0] * xf + g00[1] * yf
    d10 = g10[0] * (xf - 1.0) + g10[1] * yf
    d01 = g01[0] * xf + g01[1] * (yf - 1.0)
    d11 = g11[0] * (xf - 1.0) + g11[1] * (yf - 1.0)

    nx0 = d00 * (1.0 - u) + d10 * u
    nx1 = d01 * (1.0 - u) + d11 * u
    return nx0 * (1.0 - v) + nx1 * v


def fbm(
    x: float,
    y: float,
    octaves: int = 5,
    persistence: float = 0.55,
    seed: int = 0,
) -> float:
    """Fractional Brownian Motion — multi-octave gradient noise in ~[0, 1]."""
    xf = _require_finite(x, "x")
    yf = _require_finite(y, "y")
    if isinstance(octaves, bool) or not isinstance(octaves, int) or octaves < 1:
        raise ValueError(f"octaves must be an integer >= 1, got {octaves!r}")
    pers = _require_finite(persistence, "persistence")
    if pers <= 0.0:
        raise ValueError(f"persistence must be > 0, got {persistence!r}")

    result = 0.0
    amplitude = 1.0
    frequency = 1.0
    max_value = 0.0

    for i in range(octaves):
        result += perlin_like_noise(xf * frequency, yf * frequency, seed=seed + i) * amplitude
        max_value += amplitude
        amplitude *= pers
        frequency *= 2.0

    return (result / max_value) * 0.5 + 0.5


def _validate_elev_grid(elev: Sequence[Any], n: int) -> None:
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError(f"Grid size n must be an integer >= 1, got {n!r}")
    if len(elev) != n * n:
        raise ValueError(f"Elevation length {len(elev)} does not match {n}x{n} grid")


def flow_to_river(elev: Sequence[Any], n: int) -> list[list[int]]:
    """Generate river by steepest-descent flow from highest point to local minimum/edge."""
    _validate_elev_grid(elev, n)

    best_start_idx: int | None = None
    max_elev = -math.inf
    for idx, val in enumerate(elev):
        if is_valid_elevation(val) and float(val) > max_elev:
            max_elev = float(val)
            best_start_idx = idx
    if best_start_idx is None:
        raise ValueError("Elevation grid contains no valid finite numeric samples")

    start_row, start_col = best_start_idx // n, best_start_idx % n
    river = [[start_row, start_col]]
    row, col = start_row, start_col
    visited = {(row, col)}

    while True:
        best_neighbor: tuple[int, int] | None = None
        best_elev = float(elev[row * n + col])

        for dr, dc in ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)):
            nr, nc = row + dr, col + dc
            if 0 <= nr < n and 0 <= nc < n and (nr, nc) not in visited:
                raw_neighbor = elev[nr * n + nc]
                if not is_valid_elevation(raw_neighbor):
                    continue
                neighbor_elev = float(raw_neighbor)
                if neighbor_elev < best_elev:
                    best_elev = neighbor_elev
                    best_neighbor = (nr, nc)

        if best_neighbor is None:
            break

        row, col = best_neighbor
        visited.add((row, col))
        river.append([row, col])

        if len(river) > n * 2:
            break

    return river


def catmull_rom_spline(p0: float, p1: float, p2: float, p3: float, t: float) -> float:
    """Catmull-Rom spline interpolation."""
    v0 = _require_finite(p0, "p0")
    v1 = _require_finite(p1, "p1")
    v2 = _require_finite(p2, "p2")
    v3 = _require_finite(p3, "p3")
    tv = _require_finite(t, "t")
    t2 = tv * tv
    t3 = t2 * tv
    return 0.5 * (
        2.0 * v1
        + (-v0 + v2) * tv
        + (2.0 * v0 - 5.0 * v1 + 4.0 * v2 - v3) * t2
        + (-v0 + 3.0 * v1 - 3.0 * v2 + v3) * t3
    )


def find_low_path(
    elev: Sequence[Any],
    n: int,
    start_row: int,
    start_col: int,
    end_row: int,
    end_col: int,
) -> list[list[int]]:
    """Find a grid path biased toward lower elevations from start to end."""
    _validate_elev_grid(elev, n)
    for label, coord in (
        ("start_row", start_row),
        ("start_col", start_col),
        ("end_row", end_row),
        ("end_col", end_col),
    ):
        if isinstance(coord, bool) or not isinstance(coord, int) or not (0 <= coord < n):
            raise ValueError(f"{label} must be an integer in [0, {n - 1}], got {coord!r}")

    path = [[start_row, start_col]]
    row, col = start_row, start_col

    while (row, col) != (end_row, end_col) and len(path) < n * 3:
        drow = 0 if row == end_row else (1 if row < end_row else -1)
        dcol = 0 if col == end_col else (1 if col < end_col else -1)

        candidates = [(row + drow, col + dcol)]
        if drow != 0 and dcol != 0:
            candidates.extend([(row + drow, col), (row, col + dcol)])

        best: tuple[int, int] | None = None
        best_elev = math.inf
        for nr, nc in candidates:
            if 0 <= nr < n and 0 <= nc < n:
                raw = elev[nr * n + nc]
                val = float(raw) if is_valid_elevation(raw) else math.inf
                if best is None or val < best_elev:
                    best_elev = val
                    best = (nr, nc)

        if best is None:
            break
        row, col = best
        path.append([row, col])

    if path[-1] != [end_row, end_col]:
        path.append([end_row, end_col])
    return path


def generate_roads(elev: Sequence[Any], n: int) -> list[list[list[int]]]:
    """Generate two diagonal roads biased toward low-elevation corridors."""
    _validate_elev_grid(elev, n)
    road1 = find_low_path(elev, n, 0, 0, n - 1, n - 1)
    road2 = find_low_path(elev, n, n - 1, 0, 0, n - 1)
    return [road1, road2]


def create_terrain(
    name: str,
    n: int,
    octaves: int,
    scale_factor: float,
    seed: int = 0,
    outfile: str | None = None,
) -> dict[str, Any]:
    """Generate complete synthetic terrain with elevation, river, and roads."""
    grid_n = validate_grid_size(n)
    if isinstance(octaves, bool) or not isinstance(octaves, int) or octaves < 1:
        raise ValueError(f"octaves must be an integer >= 1, got {octaves!r}")
    scale = _require_finite(scale_factor, "scale_factor")

    elevation: list[float] = []
    # Carve a natural west-to-east Ozark gorge (Buffalo River valley) plus ridge fBm
    # while staying strictly inside [250.0, 500.0] m for schema & test invariants.
    phase = (seed * 1.37) % (2.0 * math.pi)
    for row in range(grid_n):
        for col in range(grid_n):
            x = col / max(1, grid_n - 1)
            y = row / max(1, grid_n - 1)

            # Broad Boston Mountains west-to-east drainage slope + sinuous canyon trough
            valley_y = 0.50 + 0.16 * math.sin(x * math.pi * 2.1 + phase)
            dist_valley = abs(y - valley_y)
            canyon = -62.0 * math.exp(-((dist_valley / 0.14) ** 2))
            ridge_shoulders = 38.0 * (1.0 - math.exp(-((dist_valley / 0.24) ** 2)))

            base = 352.0 - (x * 46.0) + ridge_shoulders + canyon
            # Non-integer domain offset avoids Perlin integer-lattice zero pinning
            # when grid_n is a divisor/multiple of 8 (e.g. 8, 16, 64).
            fbm_val = fbm(x * 7.5 + 0.37, y * 7.5 + 0.73, octaves=octaves, persistence=0.58, seed=seed)
            noise_component = (fbm_val - 0.5) * scale

            elev_val = max(250.0, min(500.0, base + noise_component))
            elevation.append(round(elev_val, 1))

    # Trace a continuous mainstem river along the carved Buffalo River valley floor
    # (picking the lowest valley-corridor cell in each column west -> east)
    river: list[list[int]] = []
    prev_r: int | None = None
    for col in range(grid_n):
        x = col / max(1, grid_n - 1)
        vy = 0.50 + 0.16 * math.sin(x * math.pi * 2.1 + phase)
        center_r = int(round(vy * (grid_n - 1)))
        lo_r = max(0, center_r - max(2, grid_n // 12))
        hi_r = min(grid_n - 1, center_r + max(2, grid_n // 12))
        if prev_r is not None:
            lo_r = max(lo_r, prev_r - 2)
            hi_r = min(hi_r, prev_r + 2)
        best_r = min(range(lo_r, hi_r + 1), key=lambda rr: elevation[rr * grid_n + col])
        river.append([best_r, col])
        prev_r = best_r
    if len(river) < 2:
        river = flow_to_river(elevation, grid_n)
    roads = generate_roads(elevation, grid_n)

    terrain = build_terrain_doc(
        name=f"Newton County, Arkansas — {name}",
        bbox=DEFAULT_BBOX,
        n=grid_n,
        source=f"Perlin noise ({octaves}-octave fBm, {name})",
        elevation=elevation,
        fetched=time.strftime("%Y-%m-%d"),
        units="meters",
        river=river,
        roads=roads,
    )

    if outfile:
        write_json_atomic(outfile, terrain)
        lo, hi = min(elevation), max(elevation)
        print(
            f"✓ {outfile} ({grid_n}×{grid_n}, relief {hi - lo:.0f}m, "
            f"{len(river)} river nodes, {len(roads)} roads)"
        )

    return terrain


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-n", type=int, default=64, help="grid size (default 64)")
    ap.add_argument(
        "--name",
        default=None,
        help="Single terrain name; if omitted, regenerate all variants",
    )
    ap.add_argument(
        "-o",
        "--out",
        default=None,
        help="Optional output path when --name is specified",
    )
    a = ap.parse_args(argv)

    try:
        grid_n = validate_grid_size(a.n)
    except ValueError as exc:
        print(f"Invalid grid size: {exc}", file=sys.stderr)
        return 2

    if a.name is not None:
        try:
            outfile = a.out if a.out is not None else f"{sanitize_slug(a.name)}.json"
        except ValueError as exc:
            print(f"Invalid terrain name: {exc}", file=sys.stderr)
            return 2
        create_terrain(a.name, grid_n, 5, 160, 0, outfile)
        return 0

    variants = [
        ("Balanced Terrain", grid_n, 5, 160, 0),
        ("High Frequency Detail", grid_n, 7, 140, 1),
        ("Smooth Rolling Hills", grid_n, 3, 100, 2),
    ]

    for name, n_val, octaves, scale, seed in variants:
        outfile = "terrain.json" if name == "Balanced Terrain" else f"{sanitize_slug(name)}.json"
        create_terrain(name, n_val, octaves, scale, seed, outfile)
    return 0


if __name__ == "__main__":
    sys.exit(main())
