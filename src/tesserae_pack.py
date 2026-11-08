# Frame-buffer conversions from Tesserae's packed .bin frames to each badge's
# own framebuffer layout. Pure Python so the host tests run them under CPython;
# the hot loops are small enough that MicroPython handles them in well under a
# second, and they're marked native when the decorator exists.

try:
    import micropython
    _native = micropython.native
except (ImportError, AttributeError):
    def _native(fn):
        return fn


def _bitrev_table():
    t = bytearray(256)
    for i in range(256):
        r = 0
        v = i
        for _ in range(8):
            r = (r << 1) | (v & 1)
            v >>= 1
        t[i] = r
    return t


BITREV = _bitrev_table()

# --- Badger 2040 W ---------------------------------------------------------
#
# PicoGraphics' 1-bit pen on the Inky Pack (296x128) stores the screen
# column-major: byte x*16 + y//8, bit 7-(y&7) (MSB = top pixel), 1 = white.
#
# The server's esp32_bw_bin frame is row-major, 8 px/byte, MSB = leftmost,
# 1 = white. The hardware entry declares a portrait 128x296 native buffer, so
# the renderer turns the 296x128 dashboard 90 degrees clockwise first. That
# makes native row r = dashboard column x, and native column c = 127 - y.
# Each 16-byte native row is therefore one dashboard column with y running
# bottom-to-top: reversing the 16 bytes and the bits inside each byte gives
# exactly PicoGraphics' layout.

BADGER2040_W = 296
BADGER2040_H = 128
BADGER2040_FRAME_BYTES = BADGER2040_W * BADGER2040_H // 8  # 4736


@_native
def badger2040_from_bin(src, fb):
    """Write a 4736-byte esp32_bw_bin frame (128x296 native) into ``fb``."""
    rev = BITREV
    stride = BADGER2040_H // 8  # 16 bytes per column
    for col in range(BADGER2040_W):
        base = col * stride
        last = base + stride - 1
        for j in range(stride):
            fb[base + j] = rev[src[last - j]]


# --- Badger 2350 -----------------------------------------------------------
#
# Badgeware's screen is a 264x176 RGBA buffer (4 bytes/px, row-major). The
# SSD1680 driver keeps only the top two bits of R|G|B per pixel, so there are
# four distinct levels: 0x00, 0x40, 0x80 and 0xC0..0xFF.
#
# The server's esp32_gray2_bin frame is row-major, 4 px/byte, MSB-first,
# 0b00 = black .. 0b11 = white, linear. Each source byte expands to 16 output
# bytes through a precomputed table, so the conversion is one slice copy per
# source byte.

BADGER2350_W = 264
BADGER2350_H = 176
BADGER2350_FRAME_BYTES = BADGER2350_W * BADGER2350_H // 4  # 11616

# Grey level (0 black .. 3 white) -> channel byte. Linear ramp over the
# driver's two significant bits.
GRAY4_TO_CHANNEL = (0x00, 0x40, 0x80, 0xFF)


def _gray2_rgba_table(levels=GRAY4_TO_CHANNEL):
    table = []
    for b in range(256):
        out = bytearray(16)
        for p in range(4):
            v = levels[(b >> (6 - 2 * p)) & 0b11]
            o = p * 4
            out[o] = v
            out[o + 1] = v
            out[o + 2] = v
            out[o + 3] = 0xFF  # alpha; the driver ignores it
        table.append(bytes(out))
    return table


_GRAY2_RGBA = None


def badger2350_from_bin(src, fb):
    """Expand an 11616-byte esp32_gray2_bin frame into the RGBA ``fb``
    (a memoryview over the 185856-byte screen buffer)."""
    global _GRAY2_RGBA
    if _GRAY2_RGBA is None:
        _GRAY2_RGBA = _gray2_rgba_table()
    table = _GRAY2_RGBA
    o = 0
    for b in src:
        fb[o:o + 16] = table[b]
        o += 16
