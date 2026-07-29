#!/usr/bin/env python3
"""
terrain_gen.py — Generate synthetic terrain with rivers, roads, and optional voxel quantization.

Usage:
    ./terrain_gen.py                    # Default: 5-octave, balanced, regenerate all .json files
    ./terrain_gen.py --name "Custom"    # Single terrain variant with given name
"""

import argparse, json, math, random

def perlin_like_noise(x, y, seed=0):
    """Simple gradient noise function (Perlin-like)"""
    def hash_coords(ix, iy):
        random.seed((ix * 73856093) ^ (iy * 19349663) ^ seed)
        return random.uniform(-1, 1), random.uniform(-1, 1)

    xi, yi = int(math.floor(x)), int(math.floor(y))
    xf, yf = x - xi, y - yi

    u = xf * xf * (3 - 2 * xf)
    v = yf * yf * (3 - 2 * yf)

    g00 = hash_coords(xi, yi)
    g10 = hash_coords(xi + 1, yi)
    g01 = hash_coords(xi, yi + 1)
    g11 = hash_coords(xi + 1, yi + 1)

    d00 = g00[0] * xf + g00[1] * yf
    d10 = g10[0] * (xf - 1) + g10[1] * yf
    d01 = g01[0] * xf + g01[1] * (yf - 1)
    d11 = g11[0] * (xf - 1) + g11[1] * (yf - 1)

    nx0 = d00 * (1 - u) + d10 * u
    nx1 = d01 * (1 - u) + d11 * u
    return nx0 * (1 - v) + nx1 * v

def fbm(x, y, octaves=5, persistence=0.55):
    """Fractional Brownian Motion - multi-octave noise"""
    result = 0
    amplitude = 1
    frequency = 1
    max_value = 0

    for i in range(octaves):
        result += perlin_like_noise(x * frequency, y * frequency, seed=i) * amplitude
        max_value += amplitude
        amplitude *= persistence
        frequency *= 2

    return (result / max_value) * 0.5 + 0.5

def flow_to_river(elev, n):
    """Generate river by steepest-descent flow from highest point to local minimum/edge."""
    # Find highest point
    max_elev = max(elev)
    start_idx = elev.index(max_elev)
    start_row, start_col = start_idx // n, start_idx % n

    river = [[start_row, start_col]]
    row, col = start_row, start_col
    visited = {(row, col)}

    while True:
        # Find 8-connected neighbor with lowest elevation
        best_neighbor = None
        best_elev = elev[row * n + col]

        for dr, dc in [(-1,-1), (-1,0), (-1,1), (0,-1), (0,1), (1,-1), (1,0), (1,1)]:
            nr, nc = row + dr, col + dc
            if 0 <= nr < n and 0 <= nc < n and (nr, nc) not in visited:
                neighbor_elev = elev[nr * n + nc]
                if neighbor_elev < best_elev:
                    best_elev = neighbor_elev
                    best_neighbor = (nr, nc)

        if best_neighbor is None:
            break  # Local minimum or all neighbors visited

        row, col = best_neighbor
        visited.add((row, col))
        river.append([row, col])

        if len(river) > n * 2:  # Prevent infinite loops
            break

    return river

def catmull_rom_spline(p0, p1, p2, p3, t):
    """Catmull-Rom spline interpolation for smooth roads."""
    t2, t3 = t * t, t * t * t
    return (0.5 * (2*p1 + (-p0 + p2)*t + (2*p0 - 5*p1 + 4*p2 - p3)*t2 +
                   (-p0 + 3*p1 - 3*p2 + p3)*t3))

def find_low_path(elev, n, start_row, start_col, end_row, end_col):
    """Find a path biased toward low elevation using basic greedy + smoothing."""
    path = [[start_row, start_col]]
    row, col = start_row, start_col

    while (row, col) != (end_row, end_col) and len(path) < n * 3:
        # Step toward end, prefer lower elevation neighbors
        drow = 0 if row == end_row else (1 if row < end_row else -1)
        dcol = 0 if col == end_col else (1 if col < end_col else -1)

        candidates = [(row + drow, col + dcol)]  # Primary direction
        if drow != 0 and dcol != 0:
            candidates.extend([(row + drow, col), (row, col + dcol)])  # Diagonal alternatives

        best = None
        best_elev = float('inf')
        for nr, nc in candidates:
            if 0 <= nr < n and 0 <= nc < n:
                if elev[nr * n + nc] < best_elev:
                    best_elev = elev[nr * n + nc]
                    best = (nr, nc)

        if best is None:
            break
        row, col = best
        path.append([row, col])

    path.append([end_row, end_col])
    return path

def generate_roads(elev, n):
    """Generate 1-2 roads as smooth paths connecting opposite edges."""
    roads = []

    # Road 1: NW to SE
    start_row, start_col = 0, 0
    end_row, end_col = n - 1, n - 1
    road1 = find_low_path(elev, n, start_row, start_col, end_row, end_col)
    roads.append(road1)

    # Road 2: SW to NE (optional, adds variety)
    start_row, start_col = n - 1, 0
    end_row, end_col = 0, n - 1
    road2 = find_low_path(elev, n, start_row, start_col, end_row, end_col)
    roads.append(road2)

    return roads

def create_terrain(name, n, octaves, scale_factor, seed=0, outfile=None):
    """Generate complete terrain with elevation, river, and roads."""
    random.seed(seed)

    elevation = []
    for row in range(n):
        for col in range(n):
            x = col / n
            y = row / n

            base = 300 + (x * 60) + (y * 40)
            fbm_val = fbm(x * 8, y * 8, octaves=octaves, persistence=0.58)
            noise_component = (fbm_val - 0.5) * scale_factor

            elev_val = base + noise_component
            elev_val = max(250, min(500, elev_val))
            elevation.append(round(elev_val, 1))

    river = flow_to_river(elevation, n)
    roads = generate_roads(elevation, n)

    terrain = {
        "name": f"Newton County, Arkansas — {name}",
        "bbox": {"south": 35.755, "north": 36.135, "west": -93.525, "east": -92.985},
        "n": n,
        "source": f"Perlin noise ({octaves}-octave fBm, {name})",
        "fetched": "2026-07-29",
        "units": "meters",
        "elevation": elevation,
        "river": river,
        "roads": roads
    }

    if outfile:
        with open(outfile, 'w') as f:
            json.dump(terrain, f)
        lo, hi = min(elevation), max(elevation)
        print(f"✓ {outfile} ({n}×{n}, relief {hi-lo:.0f}m, {len(river)} river nodes, {len(roads)} roads)")

    return terrain

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-n", type=int, default=64, help="grid size (default 64)")
    ap.add_argument("--name", default=None, help="Single terrain name; if omitted, regenerate all variants")
    a = ap.parse_args()

    if a.name:
        # Single terrain
        create_terrain(a.name, a.n, 5, 160, 0, f"{a.name.lower().replace(' ', '_')}.json")
    else:
        # All three variants
        variants = [
            ("Balanced Terrain", 64, 5, 160, 0),
            ("High Frequency Detail", 64, 7, 140, 1),
            ("Smooth Rolling Hills", 64, 3, 100, 2),
        ]

        for name, n, octaves, scale, seed in variants:
            if name == "Balanced Terrain":
                outfile = "terrain.json"
            else:
                outfile = name.lower().replace(' ', '_') + '.json'
            create_terrain(name, n, octaves, scale, seed, outfile)

if __name__ == "__main__":
    main()
