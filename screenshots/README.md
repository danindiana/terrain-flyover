# Screenshots — Newton County Terrain Flyover

This directory contains screenshots of the terrain viewer in different states and modes.

## Gallery

### 01. Terrain Overview
**File:** `01_terrain_overview.png`

Default view of Newton County terrain with 10× vertical exaggeration. Shows:
- Blue and gray terrain mesh with contour lines
- Procedurally generated elevation data
- Fly-over camera mode (automated)
- Legend and controls visible in bottom-right

### 02. High Vertical Exaggeration (30×)
**File:** `02_high_exaggeration_30x.png`

Same terrain with dramatic 30× vertical exaggeration slider. Demonstrates:
- Extreme relief emphasizing terrain features
- Steeper-looking mountains and valleys
- Terrain detail becomes more pronounced
- Good for detailed examination of topography

### 03. Terraced Mode Enabled
**File:** `03_terraced_mode_enabled.png`

Minecraft-style voxel terracing with 10-meter height bands. Shows:
- Elevation quantized into flat-topped plateaus
- Stepped geometry creating blocky appearance
- Distinct terrace faces and risers
- Alternative visualization of terrain structure

### 04. Orbit Camera Mode
**File:** `04_orbit_camera_mode.png`

Rotational camera view circling the terrain. Demonstrates:
- 360-degree orbital perspective
- Terrain viewed from different angle
- Automatic rotation around terrain center
- Full 3D visualization of relief

### 05. Fly-Over Mode (Default)
**File:** `05_fly_over_mode_default.png`

Automated flyover mode with smooth camera path. Shows:
- West-to-east transect following Buffalo River drainage
- Dynamic camera animation
- Terrain at low altitude for scenic effect
- Interactive fly-through experience

### 06. High-Frequency Terrain Variant
**File:** `06_high_frequency_terrain_variant.png`

Loaded from `high_frequency_detail.json` using file picker. Demonstrates:
- 7-octave Perlin noise (more detail than balanced variant)
- Finer-grained ridge and valley structure
- Same region with different procedural parameters
- Shows terrain variant selection capability

## Viewing Details

- **Resolution:** 1280×720 (standard widescreen)
- **Engine:** Three.js WebGL rendering
- **Terrain:** 64×64 elevation grid (4,096 samples)
- **Coverage:** Newton County, Arkansas (35.755–36.135°N, 93.525–92.985°W)

## Feature Highlights Shown

✅ **Terrain Generation**
- Multi-octave Perlin noise (fBm)
- Natural-looking topology
- Realistic relief proportions

✅ **Rivers & Roads**
- Blue cylinder river paths (steepest-descent)
- Gray cylinder roads (diagonal paths)
- Both follow procedural algorithms

✅ **Interactive Modes**
- Smooth camera transitions
- Multiple viewing angles
- High dynamic range of vertical exaggeration

✅ **Terrain Variants**
- Switchable terrain files
- Different noise parameters
- Same region, different characteristics

✅ **Voxel Terracing**
- Minecraft-style blocky terrain
- 10-meter height quantization
- Flat-topped plateau geometry

## How to Generate Your Own

```bash
# Run the viewer
python3 -m http.server 9234
# → http://localhost:9234/newton_county_flyover.html

# Interact with the terrain
# 1. Drag slider to change vertical exaggeration (1–50×)
# 2. Click "Terraced" checkbox to toggle blocky mode
# 3. Change camera mode (Fly/Orbit/Hold)
# 4. Select different terrain from dropdown
# 5. Take screenshots with your browser's screenshot tool
```

## Browser DevTools Tips

- **F12:** Open developer console to see render logs
- Watch for: "River rendered as N segment cylinders", "Road N rendered as N segment cylinders"
- Check for any JavaScript errors if rivers/roads don't appear

---

**Captured:** 2026-07-29  
**Viewer Version:** Work In Progress  
**Three.js:** r128 (CDN)  
**WebGL:** 2.0
