"""End-to-end layout tests: dashboard PNG -> real Tesserae renderer -> badge
conversion -> pixels read back the way each badge's display driver reads them.

Needs a tesserae checkout (TESSERAE_REPO, default ../tesserae) and its
Python environment (Pillow, pydantic). Skipped when it isn't there.
"""

import importlib
import io
import os
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
TESSERAE = Path(os.environ.get("TESSERAE_REPO", ROOT.parent / "tesserae")).resolve()

if not (TESSERAE / "renderers" / "esp32_bw_bin" / "renderer.py").exists():
    pytest.skip("tesserae checkout not found", allow_module_level=True)
sys.path.insert(0, str(TESSERAE))

Image = pytest.importorskip("PIL.Image")
page_store = pytest.importorskip("app.state.page_store")
tesserae_pack = importlib.import_module("tesserae_pack")


def _renderer(name):
    spec = importlib.util.spec_from_file_location(
        "r_" + name, TESSERAE / "renderers" / name / "renderer.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _png(img):
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_badger2040w_mono_lands_upright_in_picographics_layout():
    w, h = 296, 128
    rnd = random.Random(7)
    img = Image.new("L", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = 255 if rnd.random() < 0.5 else 0
    # An asymmetric marker so a mirror or a half-turn can't pass by luck.
    for y in range(10):
        for x in range(30):
            px[x, y] = 0

    panel = page_store.Panel(w=w, h=h, gamut="mono", native_w=128, native_h=296)
    out = _renderer("esp32_bw_bin").transform(
        _png(img.convert("RGB")), panel=panel, settings={"dither": "none"})
    assert len(out) == tesserae_pack.BADGER2040_FRAME_BYTES

    fb = bytearray(len(out))
    tesserae_pack.badger2040_from_bin(out, fb)

    # PicoGraphics_Pen1BitY::set_pixel: byte y/8 + x*h/8, bit 7-(y&7), 1=white.
    for y in range(h):
        for x in range(w):
            bit = (fb[y // 8 + x * (h // 8)] >> (7 - (y & 7))) & 1
            assert bit == (1 if px[x, y] else 0), (x, y)


def test_badger2350_gray4_levels_map_to_driver_planes():
    w, h = 264, 176
    levels = (0, 85, 170, 255)
    rnd = random.Random(11)
    img = Image.new("L", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = levels[rnd.randrange(4)]
    for y in range(8):
        for x in range(40):
            px[x, y] = 0

    panel = page_store.Panel(w=w, h=h, gamut="gray_4", native_w=w, native_h=h)
    out = _renderer("esp32_gray2_bin").transform(
        _png(img.convert("RGB")), panel=panel, settings={"dither": "none"})
    assert len(out) == tesserae_pack.BADGER2350_FRAME_BYTES

    fb = bytearray(w * h * 4)
    tesserae_pack.badger2350_from_bin(out, memoryview(fb))

    # SSD1680::update keeps the top two bits of R|G|B.
    for y in range(h):
        for x in range(w):
            o = (x + y * w) * 4
            code = ((fb[o] | fb[o + 1] | fb[o + 2]) >> 6) & 0b11
            assert code == levels.index(px[x, y]), (x, y)
            assert fb[o + 3] == 0xFF
