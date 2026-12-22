"""Offline unit tests for terrain_io shared validation and atomic I/O."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import terrain_io  # noqa: E402


class TestValidation:
    @pytest.mark.parametrize("val", [0, 1, -12.5, 345.67, 1e6])
    def test_is_valid_elevation_accepts_finite_numbers(self, val):
        assert terrain_io.is_valid_elevation(val) is True

    @pytest.mark.parametrize(
        "val",
        [True, False, None, "123", float("nan"), float("inf"), float("-inf"), [], {}],
    )
    def test_is_valid_elevation_rejects_invalid_values(self, val):
        assert terrain_io.is_valid_elevation(val) is False

    @pytest.mark.parametrize("n", [2, 16, 64, 512])
    def test_validate_grid_size_valid(self, n):
        assert terrain_io.validate_grid_size(n) == n

    @pytest.mark.parametrize("n", [0, 1, -5, 513, 10000, True, False, 4.5, "64"])
    def test_validate_grid_size_invalid(self, n):
        with pytest.raises(ValueError):
            terrain_io.validate_grid_size(n)

    def test_validate_bbox_valid(self):
        assert terrain_io.validate_bbox(35.755, 36.135, -93.525, -92.985) == (
            35.755,
            36.135,
            -93.525,
            -92.985,
        )

    @pytest.mark.parametrize(
        "coords",
        [
            (36.0, 35.0, -93.5, -93.0),  # south > north
            (35.0, 35.0, -93.5, -93.0),  # south == north
            (35.0, 36.0, -92.0, -93.0),  # west > east
            (-91.0, 36.0, -93.5, -93.0),  # south < -90
            (35.0, 91.0, -93.5, -93.0),  # north > 90
            (35.0, 36.0, -181.0, -93.0),  # west < -180
            (35.0, 36.0, -93.5, 181.0),  # east > 180
            (math.nan, 36.0, -93.5, -93.0),
            (35.0, math.inf, -93.5, -93.0),
            (True, 36.0, -93.5, -93.0),
        ],
    )
    def test_validate_bbox_invalid(self, coords):
        with pytest.raises(ValueError):
            terrain_io.validate_bbox(*coords)

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("High Frequency Detail", "high_frequency_detail"),
            ("  Ponca Quad!  ", "ponca_quad"),
            ("../../etc/passwd", "etc_passwd"),
            ("..\\..\\evil", "evil"),
        ],
    )
    def test_sanitize_slug(self, raw, expected):
        slug = terrain_io.sanitize_slug(raw)
        assert slug == expected
        assert "/" not in slug
        assert "\\" not in slug
        assert ".." not in slug

    @pytest.mark.parametrize("raw", ["", "   ", "///", "...", "---"])
    def test_sanitize_slug_rejects_empty(self, raw):
        with pytest.raises(ValueError):
            terrain_io.sanitize_slug(raw)


class TestDocumentAndAtomicIO:
    def test_build_terrain_doc_sanitizes_elevation(self):
        doc = terrain_io.build_terrain_doc(
            name="Test",
            bbox=terrain_io.DEFAULT_BBOX,
            n=2,
            source="unit-test",
            elevation=[100.123, float("nan"), True, 200.987],
            fetched="2026-01-01",
        )
        assert doc["elevation"] == [100.1, None, None, 201.0]
        assert doc["n"] == 2
        assert doc["bbox"]["south"] == 35.755

    def test_build_terrain_doc_length_mismatch_raises(self):
        with pytest.raises(ValueError, match="Expected 4"):
            terrain_io.build_terrain_doc(
                name="Test",
                bbox=terrain_io.DEFAULT_BBOX,
                n=2,
                source="unit-test",
                elevation=[100.0, 200.0],
            )

    def test_write_json_atomic_success_and_no_tmp_leftover(self, tmp_path):
        target = tmp_path / "terrain.json"
        doc = {"n": 2, "elevation": [1.0, 2.0, 3.0, 4.0]}
        terrain_io.write_json_atomic(target, doc)

        assert json.loads(target.read_text(encoding="utf-8")) == doc
        assert list(tmp_path.iterdir()) == [target]

    def test_write_json_atomic_preserves_existing_on_nan_error(self, tmp_path):
        target = tmp_path / "terrain.json"
        original = {"ok": True}
        target.write_text(json.dumps(original), encoding="utf-8")

        with pytest.raises(ValueError):
            terrain_io.write_json_atomic(target, {"bad": float("nan")})

        assert json.loads(target.read_text(encoding="utf-8")) == original
        assert list(tmp_path.iterdir()) == [target]
