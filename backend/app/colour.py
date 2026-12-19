"""StitchHaven colour maths (phase 0.5, ADR 0009, COLOUR.md).

Pure functions, no I/O. Lab is CIELAB with a D65 white (the white of sRGB and
Display P3, so no chromatic adaptation is needed). Matching uses CIEDE2000.
"""

from __future__ import annotations

import math

Lab = tuple[float, float, float]
RGB = tuple[float, float, float]

# D65 reference white (CIE 1931 2°), Y = 1.
_WHITE = (0.95047, 1.0, 1.08883)

# Linear RGB -> XYZ (D65) for the two colour spaces we draw in.
_SRGB_TO_XYZ = (
    (0.4124564, 0.3575761, 0.1804375),
    (0.2126729, 0.7151522, 0.0721750),
    (0.0193339, 0.1191920, 0.9503041),
)
_XYZ_TO_SRGB = (
    (3.2404542, -1.5371385, -0.4985314),
    (-0.9692660, 1.8760108, 0.0415560),
    (0.0556434, -0.2040259, 1.0572252),
)
_XYZ_TO_P3 = (
    (2.4934969, -0.9313836, -0.4027108),
    (-0.8294890, 1.7626641, 0.0236247),
    (0.0358458, -0.0761724, 0.9568845),
)


def _mul(m: tuple[tuple[float, float, float], ...], v: RGB) -> RGB:
    return (
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
    )


def _decode(c: float) -> float:
    """sRGB / Display P3 transfer curve (they share it): encoded 0..1 -> linear."""
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _encode(c: float) -> float:
    c = min(1.0, max(0.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def _xyz_to_lab(xyz: RGB) -> Lab:
    def f(t: float) -> float:
        return t ** (1 / 3) if t > (6 / 29) ** 3 else t / (3 * (6 / 29) ** 2) + 4 / 29

    fx, fy, fz = (f(xyz[i] / _WHITE[i]) for i in range(3))
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def _lab_to_xyz(lab: Lab) -> RGB:
    fy = (lab[0] + 16) / 116
    fx = fy + lab[1] / 500
    fz = fy - lab[2] / 200

    def g(t: float) -> float:
        return t**3 if t > 6 / 29 else 3 * (6 / 29) ** 2 * (t - 4 / 29)

    return (g(fx) * _WHITE[0], g(fy) * _WHITE[1], g(fz) * _WHITE[2])


def srgb_to_lab(rgb255: tuple[int, int, int]) -> Lab:
    """8-bit sRGB -> Lab (D65)."""
    linear = (_decode(rgb255[0] / 255), _decode(rgb255[1] / 255), _decode(rgb255[2] / 255))
    return _xyz_to_lab(_mul(_SRGB_TO_XYZ, linear))


def hex_to_lab(hex_colour: str) -> Lab:
    h = hex_colour.lstrip("#")
    return srgb_to_lab((int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)))


def lab_to_srgb_hex(lab: Lab) -> str:
    """Lab -> #rrggbb (out-of-gamut values are clipped)."""
    linear = _mul(_XYZ_TO_SRGB, _lab_to_xyz(lab))
    return "#" + "".join(f"{round(_encode(c) * 255):02x}" for c in linear)


def lab_to_p3(lab: Lab) -> RGB:
    """Lab -> Display P3 components 0..1 (clipped), for CSS ``color(display-p3 …)``."""
    linear = _mul(_XYZ_TO_P3, _lab_to_xyz(lab))
    return (_encode(linear[0]), _encode(linear[1]), _encode(linear[2]))


def p3_string(lab: Lab) -> str:
    """Display P3 as stored in ``thread_catalogue.p3``: "r g b", 4 decimals."""
    return " ".join(f"{c:.4f}" for c in lab_to_p3(lab))


def delta_e_2000(lab1: Lab, lab2: Lab) -> float:
    """CIEDE2000 colour difference (Sharma, Wu and Dalal 2005), kL = kC = kH = 1."""
    l1, a1, b1 = lab1
    l2, a2, b2 = lab2
    c1 = math.hypot(a1, b1)
    c2 = math.hypot(a2, b2)
    c_bar7 = ((c1 + c2) / 2) ** 7
    g = 0.5 * (1 - math.sqrt(c_bar7 / (c_bar7 + 25**7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)

    def hue(b: float, a: float) -> float:
        if a == 0 and b == 0:
            return 0.0
        h = math.degrees(math.atan2(b, a))
        return h + 360 if h < 0 else h

    h1p, h2p = hue(b1, a1p), hue(b2, a2p)
    dlp = l2 - l1
    dcp = c2p - c1p
    if c1p * c2p == 0:
        dhp = 0.0
    elif abs(h2p - h1p) <= 180:
        dhp = h2p - h1p
    elif h2p - h1p > 180:
        dhp = h2p - h1p - 360
    else:
        dhp = h2p - h1p + 360
    d_hp = 2 * math.sqrt(c1p * c2p) * math.sin(math.radians(dhp / 2))

    lp_bar = (l1 + l2) / 2
    cp_bar = (c1p + c2p) / 2
    if c1p * c2p == 0:
        hp_bar = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        hp_bar = (h1p + h2p) / 2
    elif h1p + h2p < 360:
        hp_bar = (h1p + h2p + 360) / 2
    else:
        hp_bar = (h1p + h2p - 360) / 2
    t = (
        1
        - 0.17 * math.cos(math.radians(hp_bar - 30))
        + 0.24 * math.cos(math.radians(2 * hp_bar))
        + 0.32 * math.cos(math.radians(3 * hp_bar + 6))
        - 0.20 * math.cos(math.radians(4 * hp_bar - 63))
    )
    d_theta = 30 * math.exp(-(((hp_bar - 275) / 25) ** 2))
    cp_bar7 = cp_bar**7
    r_c = 2 * math.sqrt(cp_bar7 / (cp_bar7 + 25**7))
    s_l = 1 + (0.015 * (lp_bar - 50) ** 2) / math.sqrt(20 + (lp_bar - 50) ** 2)
    s_c = 1 + 0.045 * cp_bar
    s_h = 1 + 0.015 * cp_bar * t
    r_t = -math.sin(math.radians(2 * d_theta)) * r_c
    return math.sqrt(
        (dlp / s_l) ** 2 + (dcp / s_c) ** 2 + (d_hp / s_h) ** 2 + r_t * (dcp / s_c) * (d_hp / s_h)
    )


def nudge(lab: Lab, *, lighter: float = 0, warmer: float = 0, vivid: float = 0) -> Lab:
    """The calibration screen's three controls, in Lab.

    ``lighter`` adds to L. ``warmer`` moves the hue towards yellow-red (+b, a bit
    of +a). ``vivid`` scales the chroma by (1 + vivid / 20), keeping the hue.
    """
    light, a, b = lab
    light = min(100.0, max(0.0, light + lighter))
    a += warmer * 0.3
    b += warmer
    scale = max(0.0, 1 + vivid / 20)
    return (light, a * scale, b * scale)
