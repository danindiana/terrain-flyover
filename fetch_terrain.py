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

import argparse, json, sys, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

# Newton County, Arkansas
DEFAULT_BBOX = (35.755, 36.135, -93.525, -92.985)
UA = {"User-Agent": "terrain-grid/1.0 (personal topographic viewer)"}


def get(url, retries=4):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=45) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            if attempt == retries - 1:
                raise
            time.sleep(1.5 * (attempt + 1))


def fetch_copernicus(pts, progress):
    out = [None] * len(pts)
    batches = [(i, pts[i:i + 100]) for i in range(0, len(pts), 100)]

    def work(job):
        i, b = job
        url = ("https://api.open-meteo.com/v1/elevation?latitude="
               + ",".join("%.6f" % p[0] for p in b)
               + "&longitude=" + ",".join("%.6f" % p[1] for p in b))
        vals = get(url)["elevation"]
        out[i:i + len(vals)] = vals
        progress()

    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(work, batches))
    return out


def fetch_3dep(pts, progress):
    out = [None] * len(pts)

    def work(idx):
        lat, lon = pts[idx]
        url = ("https://epqs.nationalmap.gov/v1/json?"
               f"x={lon:.6f}&y={lat:.6f}&units=Meters&wkid=4326&includeDate=false")
        try:
            v = float(get(url, retries=2)["value"])
            out[idx] = None if v < -1000 else v
        except Exception:
            out[idx] = None
        progress()

    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(work, range(len(pts))))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-n", type=int, default=64, help="grid size per side (default 64)")
    ap.add_argument("--source", choices=["copernicus", "3dep"], default="copernicus")
    ap.add_argument("--bbox", nargs=4, type=float, metavar=("S", "N", "W", "E"),
                    default=list(DEFAULT_BBOX))
    ap.add_argument("--name", default="Newton County, Arkansas")
    ap.add_argument("-o", "--out", default="terrain.json")
    a = ap.parse_args()

    s, n, w, e = a.bbox
    N = a.n
    pts = [(s + (n - s) * r / (N - 1), w + (e - w) * c / (N - 1))
           for r in range(N) for c in range(N)]

    total_units = (len(pts) + 99) // 100 if a.source == "copernicus" else len(pts)
    state = {"i": 0, "t0": time.time()}

    def progress():
        state["i"] += 1
        pct = state["i"] / total_units * 100
        el = time.time() - state["t0"]
        eta = el / state["i"] * (total_units - state["i"]) if state["i"] else 0
        sys.stderr.write(f"\r  {pct:5.1f}%   eta {eta:5.0f}s ")
        sys.stderr.flush()

    label = "Copernicus GLO-90 (~90 m)" if a.source == "copernicus" else "USGS 3DEP (~10 m)"
    print(f"{a.name}", file=sys.stderr)
    print(f"  bbox   {s} {n} / {w} {e}", file=sys.stderr)
    print(f"  grid   {N}x{N} = {len(pts)} samples", file=sys.stderr)
    print(f"  source {label}\n", file=sys.stderr)

    try:
        elev = (fetch_copernicus if a.source == "copernicus" else fetch_3dep)(pts, progress)
    except Exception as ex:
        sys.stderr.write("\n")
        print(f"Fetch failed: {ex}", file=sys.stderr)
        print("No file written. A partial or invented grid would look fine and mean nothing.",
              file=sys.stderr)
        return 1

    sys.stderr.write("\n")
    good = [v for v in elev if isinstance(v, (int, float))]
    if len(good) < len(elev) * 0.9:
        print(f"Only {len(good)}/{len(elev)} samples returned. Not writing.", file=sys.stderr)
        return 1

    doc = {
        "name": a.name,
        "bbox": {"south": s, "north": n, "west": w, "east": e},
        "n": N,
        "source": label,
        "fetched": time.strftime("%Y-%m-%d %H:%M %Z"),
        "units": "meters",
        "elevation": [round(v, 1) if isinstance(v, (int, float)) else None for v in elev],
    }
    with open(a.out, "w") as f:
        json.dump(doc, f)

    lo, hi = min(good), max(good)
    print(f"\nWrote {a.out}  ({len(elev)} samples)", file=sys.stderr)
    print(f"  low   {lo:7.1f} m   {lo/0.3048:6.0f} ft", file=sys.stderr)
    print(f"  high  {hi:7.1f} m   {hi/0.3048:6.0f} ft", file=sys.stderr)
    print(f"  relief {(hi-lo)/0.3048:6.0f} ft", file=sys.stderr)
    print("\nPut it beside newton_county_flyover.html, then:", file=sys.stderr)
    print("  python3 -m http.server 8080", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
