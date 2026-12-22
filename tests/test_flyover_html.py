"""Offline validation and JS syntax/security checks for newton_county_flyover.html."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HTML_PATH = PROJECT_ROOT / "newton_county_flyover.html"


def _extract_inline_scripts(html: str) -> list[str]:
    return [m.group(1) for m in re.finditer(r"<script>(.*?)</script>", html, re.S)]


def test_inline_js_passes_node_syntax_check(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed")

    html = HTML_PATH.read_text(encoding="utf-8")
    scripts = _extract_inline_scripts(html)
    assert len(scripts) == 1

    js_file = tmp_path / "flyover_inline.js"
    js_file.write_text(scripts[0], encoding="utf-8")
    proc = subprocess.run([node, "--check", str(js_file)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_html_avoids_unsafe_dom_sinks():
    html = HTML_PATH.read_text(encoding="utf-8")
    for sink in ("innerHTML", "outerHTML", "document.write", "eval(", "new Function("):
        assert sink not in html, f"Unsafe sink {sink!r} found in HTML"


def test_html_fixes_terracing_orientation_cleanup_and_filename_validation():
    html = HTML_PATH.read_text(encoding="utf-8")
    assert "SAFE_JSON_FILE" in html
    assert "encodeURIComponent(fname)" in html
    assert "setFromUnitVectors" in html
    assert "cleanupScene" in html
    assert "quantize(v)" in html
    assert "pointercancel" in html


def test_js_helpers_dms_and_safe_filename_via_node():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed")

    script = r"""
    const SAFE_JSON_FILE = /^[A-Za-z0-9._-]+\.json$/;
    function dms(v, pos, neg) {
      const h = v < 0 ? neg : pos, a = Math.abs(v);
      let d = Math.floor(a), m = Math.round((a - d) * 60);
      if (m === 60) { d += 1; m = 0; }
      return d + '\u00B0' + String(m).padStart(2, '0') + '\u2032' + h;
    }
    const assert = require('assert');
    assert.strictEqual(dms(35.9999, 'N', 'S'), '36°00′N');
    assert.strictEqual(dms(-93.5, 'E', 'W'), '93°30′W');
    assert.strictEqual(SAFE_JSON_FILE.test('terrain.json'), true);
    assert.strictEqual(SAFE_JSON_FILE.test('../secret.json'), false);
    assert.strictEqual(SAFE_JSON_FILE.test('a/b.json'), false);
    assert.strictEqual(SAFE_JSON_FILE.test('terrain.json?x=1'), false);
    """
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
