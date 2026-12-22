"""Offline unit tests for terrain_gen.py."""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import terrain_gen  # noqa: E402


class TestNoiseAndSpline:
    def test_perlin_deterministic_and_does_not_mutate_global_rng(self):
        random.seed(12345)
        expected_next = random.random()

        random.seed(12345)
        v1 = terrain_gen.perlin_like_noise(1.25, 2.75, seed=7)
        v2 = terrain_gen.perlin_like_noise(1.25, 2.75, seed=7)
        actual_next = random.random()

        assert v1 == v2
        assert actual_next == expected_next

    def test_perlin_rejects_non_finite(self):
        with pytest.raises(ValueError):
            terrain_gen.perlin_like_noise(float("nan"), 1.0)
        with pytest.raises(ValueError):
            terrain_gen.perlin_like_noise(1.0, float("inf"))

    def test_fbm_seed_varies_output_and_validates_params(self):
        a = terrain_gen.fbm(1.3, 2.4, octaves=4, persistence=0.55, seed=0)
        b = terrain_gen.fbm(1.3, 2.4, octaves=4, persistence=0.55, seed=42)
        assert math.isfinite(a) and math.isfinite(b)
        assert a != b

        with pytest.raises(ValueError):
            terrain_gen.fbm(1.0, 1.0, octaves=0)
        with pytest.raises(ValueError):
            terrain_gen.fbm(1.0, 1.0, persistence=0.0)
        with pytest.raises(ValueError):
            terrain_gen.fbm(float("nan"), 1.0)

    def test_catmull_rom_endpoints(self):
        assert terrain_gen.catmull_rom_spline(0.0, 10.0, 20.0, 30.0, 0.0) == pytest.approx(10.0)
        assert terrain_gen.catmull_rom_spline(0.0, 10.0, 20.0, 30.0, 1.0) == pytest.approx(20.0)
        assert terrain_gen.catmull_rom_spline(0.0, 10.0, 20.0, 30.0, 0.5) == pytest.approx(15.0)
        with pytest.raises(ValueError):
            terrain_gen.catmull_rom_spline(0.0, 1.0, 2.0, 3.0, float("nan"))


class TestRiversAndRoads:
    def test_flow_to_river_descends_monotonically(self):
        # 3x3 slope descending from (0,0)=90 down to (2,2)=10
        elev = [
            90.0, 80.0, 70.0,
            80.0, 50.0, 40.0,
            70.0, 40.0, 10.0,
        ]
        river = terrain_gen.flow_to_river(elev, 3)
        assert river[0] == [0, 0]
        assert river[-1] == [2, 2]
        heights = [elev[r * 3 + c] for r, c in river]
        assert all(heights[i] > heights[i + 1] for i in range(len(heights) - 1))

    def test_flow_to_river_handles_non_finite_and_invalid_grid(self):
        elev = [100.0, float("nan"), 50.0, 10.0]
        river = terrain_gen.flow_to_river(elev, 2)
        assert river == [[0, 0], [1, 1]]

        with pytest.raises(ValueError):
            terrain_gen.flow_to_river([float("nan")] * 4, 2)
        with pytest.raises(ValueError):
            terrain_gen.flow_to_river([1.0, 2.0], 2)

    def test_find_low_path_has_no_duplicate_trailing_vertex(self):
        elev = [float(r + c) for r in range(5) for c in range(5)]
        path = terrain_gen.find_low_path(elev, 5, 0, 0, 4, 4)
        assert path[0] == [0, 0]
        assert path[-1] == [4, 4]
        assert len(path) >= 2
        assert path[-1] != path[-2]

    def test_find_low_path_rejects_out_of_bounds_coords(self):
        elev = [100.0] * 9
        with pytest.raises(ValueError):
            terrain_gen.find_low_path(elev, 3, -1, 0, 2, 2)
        with pytest.raises(ValueError):
            terrain_gen.find_low_path(elev, 3, 0, 0, 3, 2)

    def test_generate_roads_connects_both_diagonals(self):
        elev = [300.0 + (r - c) ** 2 for r in range(6) for c in range(6)]
        roads = terrain_gen.generate_roads(elev, 6)
        assert len(roads) == 2
        assert roads[0][0] == [0, 0] and roads[0][-1] == [5, 5]
        assert roads[1][0] == [5, 0] and roads[1][-1] == [0, 5]
        for road in roads:
            assert road[-1] != road[-2]


class TestCreateTerrainAndCLI:
    def test_create_terrain_seeds_differ_and_writes_valid_json(self, tmp_path):
        out1 = tmp_path / "t1.json"
        out2 = tmp_path / "t2.json"
        t1 = terrain_gen.create_terrain("Alpha", 8, 4, 150, seed=0, outfile=str(out1))
        t2 = terrain_gen.create_terrain("Beta", 8, 4, 150, seed=99, outfile=str(out2))

        assert t1["elevation"] != t2["elevation"]
        assert len(t1["elevation"]) == 64
        assert all(250.0 <= v <= 500.0 for v in t1["elevation"])
        loaded = json.loads(out1.read_text(encoding="utf-8"))
        assert loaded["n"] == 8
        assert len(loaded["roads"]) == 2
        assert len(loaded["river"]) >= 1

    def test_main_sanitizes_name_against_path_traversal(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        rc = terrain_gen.main(["-n", "6", "--name", "../../etc/evil"])
        assert rc == 0
        expected = tmp_path / "etc_evil.json"
        assert expected.exists()
        assert list(tmp_path.iterdir()) == [expected]

    def test_main_all_variants_respects_n_flag(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        rc = terrain_gen.main(["-n", "8"])
        assert rc == 0
        for fname in ("terrain.json", "high_frequency_detail.json", "smooth_rolling_hills.json"):
            doc = json.loads((tmp_path / fname).read_text(encoding="utf-8"))
            assert doc["n"] == 8
            assert len(doc["elevation"]) == 64

    def test_main_rejects_invalid_n(self):
        assert terrain_gen.main(["-n", "1"]) == 2
        assert terrain_gen.main(["-n", "9999"]) == 2
