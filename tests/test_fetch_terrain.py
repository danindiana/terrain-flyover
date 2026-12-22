"""Offline unit tests for fetch_terrain.py (network mocked, tmp_path output)."""

from __future__ import annotations

import io
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import fetch_terrain  # noqa: E402


class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._buf = io.BytesIO(payload)

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class TestUrlValidationAndSSRF:
    @pytest.mark.parametrize(
        "url",
        [
            "https://api.open-meteo.com/v1/elevation?latitude=35.8&longitude=-93.2",
            "https://epqs.nationalmap.gov/v1/json?x=-93.2&y=35.8&units=Meters",
            "https://API.OPEN-METEO.COM:443/v1/elevation",
        ],
    )
    def test_validate_url_accepts_allowlisted_https(self, url):
        assert fetch_terrain.validate_url(url) == url

    @pytest.mark.parametrize(
        "url",
        [
            "",
            "http://api.open-meteo.com/v1/elevation",
            "file:///etc/passwd",
            "ftp://api.open-meteo.com/v1/elevation",
            "https://169.254.169.254/latest/meta-data/",
            "https://127.0.0.1/admin",
            "https://evil.example.com/v1/elevation",
            "https://user:pass@api.open-meteo.com/v1/elevation",
            "https://api.open-meteo.com:8443/v1/elevation",
            "https://api.open-meteo.com/v1/elevation\r\nX-Injected: 1",
            "https://api.open-meteo.com/v1/elevation with spaces",
        ],
    )
    def test_validate_url_blocks_ssrf_and_bad_schemes(self, url):
        with pytest.raises(ValueError):
            fetch_terrain.validate_url(url)

    def test_redirect_handler_blocks_disallowed_target(self):
        handler = fetch_terrain._SafeRedirectHandler()
        req = urllib.request.Request("https://api.open-meteo.com/v1/elevation")
        with pytest.raises(ValueError, match="not in allowed"):
            handler.redirect_request(
                req,
                io.BytesIO(),
                302,
                "Found",
                {},
                "https://169.254.169.254/latest/meta-data/",
            )

    def test_redirect_handler_blocks_file_scheme(self):
        handler = fetch_terrain._SafeRedirectHandler()
        req = urllib.request.Request("https://api.open-meteo.com/v1/elevation")
        with pytest.raises(ValueError, match="Unsupported URL scheme"):
            handler.redirect_request(
                req,
                io.BytesIO(),
                302,
                "Found",
                {},
                "file:///etc/passwd",
            )


class TestGetRetriesAndBounds:
    def test_get_rejects_invalid_retries_and_timeout(self):
        url = "https://api.open-meteo.com/v1/elevation"
        with pytest.raises(ValueError):
            fetch_terrain.get(url, retries=0)
        with pytest.raises(ValueError):
            fetch_terrain.get(url, timeout=0)
        with pytest.raises(ValueError):
            fetch_terrain.get(url, timeout=float("nan"))

    def test_get_does_not_retry_ssrf_or_404(self, monkeypatch):
        calls = []

        def fake_open(req, *, timeout, allowed_hosts):
            calls.append(req.full_url)
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)

        monkeypatch.setattr(fetch_terrain, "_open_url", fake_open)
        monkeypatch.setattr(fetch_terrain.time, "sleep", lambda _s: None)

        with pytest.raises(ValueError):
            fetch_terrain.get("http://127.0.0.1/secret", retries=3)
        assert calls == []

        with pytest.raises(urllib.error.HTTPError):
            fetch_terrain.get("https://api.open-meteo.com/v1/elevation", retries=3)
        assert len(calls) == 1

    def test_get_retries_transient_429_then_succeeds(self, monkeypatch):
        attempts = {"n": 0}
        sleeps = []

        def fake_open(req, *, timeout, allowed_hosts):
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)
            return _FakeResponse(json.dumps({"elevation": [321.5]}).encode())

        monkeypatch.setattr(fetch_terrain, "_open_url", fake_open)
        monkeypatch.setattr(fetch_terrain.time, "sleep", sleeps.append)

        data = fetch_terrain.get("https://api.open-meteo.com/v1/elevation", retries=4)
        assert data == {"elevation": [321.5]}
        assert attempts["n"] == 3
        assert sleeps == [1.5, 3.0]

    def test_get_enforces_max_response_bytes(self, monkeypatch):
        monkeypatch.setattr(fetch_terrain, "MAX_RESPONSE_BYTES", 32)
        monkeypatch.setattr(
            fetch_terrain,
            "_open_url",
            lambda req, *, timeout, allowed_hosts: _FakeResponse(b"x" * 64),
        )
        with pytest.raises(ValueError, match="exceeds"):
            fetch_terrain.get("https://api.open-meteo.com/v1/elevation", retries=2)


class TestFetchSourcesAndCLI:
    def test_fetch_copernicus_batches_and_sanitizes(self, monkeypatch):
        pts = [(35.8 + i * 0.001, -93.2) for i in range(105)]
        seen_batches = []

        def fake_get(url, retries=4):
            lat_part = url.split("latitude=")[1].split("&")[0]
            count = len(lat_part.split(","))
            seen_batches.append(count)
            vals = [300.0 + idx for idx in range(count)]
            if count == 5:
                vals[0] = float("nan")
                vals[1] = True
            return {"elevation": vals}

        monkeypatch.setattr(fetch_terrain, "get", fake_get)
        ticks = []
        result = fetch_terrain.fetch_copernicus(pts, lambda: ticks.append(1))

        assert sorted(seen_batches) == [5, 100]
        assert len(ticks) == 2
        assert len(result) == 105
        assert result[0] == 300.0
        assert result[100] is None
        assert result[101] is None
        assert result[102] == 302.0

    def test_fetch_copernicus_length_mismatch_raises(self, monkeypatch):
        monkeypatch.setattr(fetch_terrain, "get", lambda _url: {"elevation": [1.0]})
        with pytest.raises(ValueError, match="Expected 3"):
            fetch_terrain.fetch_copernicus([(35.8, -93.2)] * 3, lambda: None)

    def test_fetch_3dep_filters_sentinel_nan_and_errors(self, monkeypatch):
        responses = [
            {"value": "345.2"},
            {"value": "-1000000"},
            {"value": "nan"},
            {"value": True},
        ]
        idx_map = {f"{-93.2 + i * 0.01:.6f}": r for i, r in enumerate(responses)}

        def fake_get(url, retries=2):
            for key, resp in idx_map.items():
                if f"x={key}" in url:
                    return resp
            raise urllib.error.URLError("timeout")

        monkeypatch.setattr(fetch_terrain, "get", fake_get)
        pts = [(35.8, -93.2 + i * 0.01) for i in range(5)]
        out = fetch_terrain.fetch_3dep(pts, lambda: None)
        assert out == [345.2, None, None, None, None]

    def test_main_writes_atomic_json(self, tmp_path, monkeypatch):
        out_file = tmp_path / "terrain.json"
        monkeypatch.setattr(
            fetch_terrain,
            "fetch_copernicus",
            lambda pts, progress: (progress(), [310.25 + i for i in range(len(pts))])[1],
        )

        rc = fetch_terrain.main(["-n", "4", "-o", str(out_file), "--name", "Test Quad"])
        assert rc == 0
        doc = json.loads(out_file.read_text(encoding="utf-8"))
        assert doc["name"] == "Test Quad"
        assert doc["n"] == 4
        assert len(doc["elevation"]) == 16
        assert doc["elevation"][0] == 310.2

    def test_main_refuses_write_below_90_percent_valid(self, tmp_path, monkeypatch):
        out_file = tmp_path / "terrain.json"
        monkeypatch.setattr(
            fetch_terrain,
            "fetch_copernicus",
            lambda pts, progress: [300.0 if i < 10 else None for i in range(len(pts))],
        )
        rc = fetch_terrain.main(["-n", "4", "-o", str(out_file)])
        assert rc == 1
        assert not out_file.exists()

    def test_main_rejects_invalid_grid_and_bbox(self, tmp_path):
        out_file = tmp_path / "bad.json"
        assert fetch_terrain.main(["-n", "1", "-o", str(out_file)]) == 2
        assert fetch_terrain.main(["--bbox", "36.5", "35.5", "-93.5", "-93.0", "-o", str(out_file)]) == 2
        assert not out_file.exists()
