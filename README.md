# Newton County Terrain Flyover

![Status](https://img.shields.io/badge/status-active-brightgreen?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-blue?style=flat-square)
![WebGL](https://img.shields.io/badge/graphics-WebGL-green?style=flat-square)
![Three.js](https://img.shields.io/badge/engine-Three.js-black?style=flat-square)
![Python](https://img.shields.io/badge/generator-Python-3776ab?style=flat-square)
![Tests](https://img.shields.io/badge/tests-94%20passed-brightgreen?style=flat-square)

An interactive 3D topographic relief visualization of Newton County, Arkansas (Boston Mountains & Buffalo River watershed) featuring carved watershed terrain generation, continuous spline rivers & ridge roads, 200 ft marching-squares contours, dynamic sun hillshading, live cursor elevation/coordinate probing, and optional 10-meter stepped terracing.

## Highlights & Features

- **96×96 Carved Watershed Terrain (`terrain_gen.py`)**: Multi-octave fBm Perlin relief with a sinuous west-to-east carved Buffalo River gorge, continuous 96-node river spline, and terrain-hugging diagonal ridge roads across three bundled variants (`terrain.json`, `high_frequency_detail.json`, `smooth_rolling_hills.json`).
- **Real-Data Elevation Fetcher (`fetch_terrain.py`)**: Stdlib-only HTTPS fetcher with SSRF allowlist & atomic JSON writes for Copernicus GLO-90 (~90 m) and USGS 3DEP (~10 m).
- **Interactive WebGL Viewer (`newton_county_flyover.html`)**:
  - ACES Filmic tone-mapped Three.js rendering with three-point topographic relief lighting + interactive **Sun Azimuth (0°–360°)** slider
  - **Smooth vs. Flat Shading**, **200 ft Contours**, and **Terraced (10 m steps)** real-time toggles
  - Continuous `CatmullRomCurve3` `TubeGeometry` spline rendering for the Buffalo River and ridge roads
  - **Live Cursor Raycast Probe** displaying real-time elevation (ft & m) and DMS latitude/longitude under the mouse
  - **In-HUD Dataset Switcher**, **PNG Snapshot Export (`P`)**, and full keyboard shortcuts (`F` Fly, `O` Orbit, `Space` Hold, `T` Terraced, `S` Smooth, `C` Contours, `R` Reset, `H` Hide HUD)
- **Offline Test Suite (`tests/`)**: 94 pytest tests covering noise determinism, hydrology, SSRF URL/redirect guards, atomic JSON I/O, and Node JS syntax/XSS checks.

## Features

### Terrain Generation
- **Perlin Noise**: 5-octave fBm for natural-looking topology
- **Multiple Variants**: Balanced, High-Frequency Detail, Smooth Rolling Hills
- **Real Coordinates**: Grid-based 64×64 elevation samples
- **Relief**: 100-400 meter range, typical of the Ozarks

### Visualization
- **3D Rendering**: WebGL + Three.js
- **Smooth Terrain**: Vertex-colored Lambert shading with flat shading
- **Contour Lines**: 200 ft elevation contours
- **Rivers**: Blue cylinders following steepest-descent paths
- **Roads**: Gray cylinders on terrain-optimized smooth routes

### Interactive Controls
- **Camera Modes**:
  - Fly Over: Automated west-to-east transect
  - Orbit: Rotational view around terrain
  - Hold: Manual drag-to-rotate control
- **Vertical Exaggeration**: 1–50× slider (default 10×)
- **Terraced Mode**: Toggle 10-meter height quantization for blocky look
- **File Loader**: Dropdown menu for terrain variant selection

### Terrain Files
```json
{
  "name": "Newton County, Arkansas — [Variant]",
  "bbox": {"south": 35.755, "north": 36.135, "west": -93.525, "east": -92.985},
  "n": 64,
  "source": "Perlin noise (5-octave fBm)",
  "elevation": [/* 4096 samples */],
  "river": [[row, col], ...],
  "roads": [[[row, col], ...], [[row, col], ...]]
}
```

## Screenshots

### Terrain Overview (Default 10× Vertical Exaggeration)
![Terrain Overview](screenshots/01_terrain_overview.png)
*Interactive 3D visualization of Newton County terrain with contour lines, fly-over camera mode, and terrain statistics visible.*

### High Vertical Exaggeration (30×)
![High Exaggeration](screenshots/02_high_exaggeration_30x.png)
*Dramatic 30× vertical exaggeration emphasizing terrain relief and mountain features. Demonstrates slider range and dramatic topographic visualization.*

### Terraced Mode (Minecraft-Style 10-meter Steps)
![Terraced Elevation](screenshots/03_terraced_mode_enabled.png)
*Voxel-quantized terrain with flat-topped plateaus and stepped geometry. Creates blocky Minecraft-like appearance while maintaining physical accuracy.*

### Orbit Camera Mode
![Orbit View](screenshots/04_orbit_camera_mode.png)
*Rotational 360-degree view demonstrating automatic orbital camera mode. Provides panoramic perspective of terrain topology.*

### Fly-Over Mode (Automated Transect)
![Flyover Mode](screenshots/05_fly_over_mode_default.png)
*Automated west-to-east flyover along Buffalo River drainage. Shows dynamic camera animation and scenic low-altitude perspective.*

### High-Frequency Terrain Variant
![High-Frequency Detail](screenshots/06_high_frequency_terrain_variant.png)
*7-octave Perlin noise variant showing fine-grained ridge and valley structure. Demonstrates terrain variant loading via dropdown selector.*

**See [screenshots/README.md](screenshots/README.md) for detailed descriptions of each view.**

## Getting Started

### Prerequisites
- Modern browser with WebGL support (Chrome, Firefox, Safari, Edge)
- Python 3.7+ (for terrain generation only)

### Running the Viewer

```bash
cd 2026-07-29_001504_session

# Start HTTP server
python3 -m http.server 9234

# Open in browser
# → http://localhost:9234/newton_county_flyover.html
```

### Generating Terrain

```bash
# Regenerate all terrain variants
python3 terrain_gen.py

# Generate single variant
python3 terrain_gen.py --name "Custom Terrain"

# Fetch real USGS/Copernicus data (when APIs available)
python3 fetch_terrain.py
```

## Architecture

### Frontend: `newton_county_flyover.html` (21 KB)
- Vanilla HTML5 + Three.js (CDN)
- PlaneGeometry with height-mapped vertices
- Dynamic mesh quantization for terraced mode
- Cylinder-based river/road rendering
- Responsive to viewport resize

### Generator: `terrain_gen.py`
- Perlin-like gradient noise
- Fractional Brownian Motion (fBm) for multi-octave synthesis
- Steepest-descent river flow simulation
- Terrain-optimized road path finding (greedy + smoothing)
- JSON output with river/roads metadata

### Data Fetcher: `fetch_terrain.py` (Real Data)
- Open-Meteo Copernicus GLO-90 (~90m resolution, fast)
- USGS 3DEP (~10m resolution, slow but detailed)
- No API key required
- Threaded batch requests

## File Structure

```
2026-07-29_001504_session/
├── newton_county_flyover.html    # Main viewer (WebGL)
├── terrain_gen.py                # Synthetic terrain + features
├── fetch_terrain.py              # Real elevation data fetcher
├── terrain.json                  # Balanced terrain variant
├── high_frequency_detail.json    # High-detail variant
├── smooth_rolling_hills.json     # Smooth variant
├── SESSION.md                    # Detailed documentation
└── README.md                     # This file
```

## Terrain Data

### Elevation Grid
- **Size**: 64×64 (4,096 samples)
- **Coverage**: Newton County, AR (35.755–36.135°N, 93.525–92.985°W)
- **Relief**: ~100–400 m, ~6 major ridge systems
- **Source**: Procedural (Perlin) or real (USGS/Copernicus)

### River
- **Generation**: Steepest-descent flow from terrain maximum
- **Output**: Grid coordinates `[[row, col], ...]`
- **Visualization**: Blue cylinders, radius 0.5 world units

### Roads
- **Generation**: Two diagonal paths (NW↔SE, SW↔NE) biased toward low elevation
- **Output**: Two paths of grid coordinates `[[[row, col], ...], ...]`
- **Visualization**: Gray cylinders, radius 0.35 world units

## Interaction Guide

### Mouse
- **Drag**: Rotate camera (Hold mode)
- **Scroll**: Zoom in/out
- **Click "Fly Over" / "Orbit" / "Hold"**: Switch camera modes

### Keyboard
- **F12**: Open developer console (see render logs)

### UI Controls
- **Vertical Exaggeration Slider**: Drag 1–50× for relief emphasis
- **Terraced Checkbox**: Toggle 10m step quantization
- **Load Selected File**: Switch to dropdown-selected terrain
- **Browse Files**: Manual file picker

## Performance

| Metric | Value |
|--------|-------|
| Terrain Resolution | 64×64 = 4,096 vertices |
| Framerate | 60 FPS (modern GPU) |
| Load Time | ~1 second (terrain.json + Three.js) |
| Memory | ~30 MB (terrain + geometry buffers) |

## Known Issues / WIP

- [x] Screenshots captured (6 views of different modes)
- [ ] Real USGS/Copernicus data fetch sometimes rate-limited
- [ ] River/roads cylinder rendering relies on manual orientation math
- [ ] No mobile touch controls yet
- [ ] Contour lines don't auto-update in terraced mode
- [ ] Camera modes don't interpolate smoothly when switching

## Technical Notes

### Terrain Quantization (Terraced Mode)
When toggled, elevation is snapped to 10-meter bands *before* normalization:
```js
const STEP_M = 10;
const stepped = Math.round(v / STEP_M) * STEP_M;
```
This keeps terrace heights physically accurate regardless of vertical exaggeration.

### River/Road Rendering
Paths are rendered as chains of cylinders connecting consecutive grid points. Each segment:
1. Calculates distance between start/end points
2. Creates a CylinderGeometry of that length
3. Positions at segment midpoint
4. Orients via `lookAt()` and `rotateZ(π/2)`

### Camera Modes
- **Fly Over**: Time-parameterized path `t ∈ [0,1]` with hardcoded west-to-east transect
- **Orbit**: Spherical coordinates `(az, el, dist)` rotated around terrain center
- **Hold**: Free camera, rotation via mouse delta, zoom via scroll

## Contributing

This is an experimental project. Contributions welcome via pull requests.

## License

MIT License — see LICENSE file (if present) or contact author.

## Author

Generated as part of Claude AI terrain visualization experimentation.

---

**Last Updated:** 2026-07-29  
**Status:** Work In Progress  
**Try it:** http://localhost:9234/newton_county_flyover.html
