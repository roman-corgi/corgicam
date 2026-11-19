"""Design the "roman2" (Band 1, blue) and "roman4" (Band 4, soft red) colour maps in OKLab and print their anchors
for core/stretch._ANCHORS.

Lightness runs linearly from black to white (perceptually uniform) for "roman2"; "roman4" bends it to hold the red. "roman2": the hue starts 32° on the red
side of the Roman navy (#00276b), so the shadows lean purple, and returns to the Roman light blue (#70cbff)
by the mid-tones. "roman4": purple shadows, crimson mid-tones, a vermilion bright end, white only at the very top. Chroma is clipped into the sRGB gamut. Usage: python tools/make_roman_cmap.py [roman2|roman4]
"""
import numpy as np

M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566], [0.0883024619, 0.2817188376, 0.6299787005]])
M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099], [0.0259040371, 0.7827717662, -0.8086757660]])


def srgb_to_lin(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - 0.055)


def rgb_to_oklab(rgb):
    return np.cbrt(srgb_to_lin(rgb) @ M1.T) @ M2.T


def oklab_to_lin(lab):
    return ((lab @ np.linalg.inv(M2).T) ** 3) @ np.linalg.inv(M1).T


def lch(lab):
    return lab[..., 0], np.hypot(lab[..., 1], lab[..., 2]), np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360


def from_lch(L, C, h):
    h = np.radians(h)
    return np.stack([L, C * np.cos(h), C * np.sin(h)], axis=-1)


def hexrgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])


def build(keys, n=256):
    """keys: (t, L, chroma, hue°); L, C and hue interpolated over t, chroma reduced until inside sRGB."""
    t = np.linspace(0, 1, n)
    ts, Ls, Cs = (np.array([k[i] for k in keys]) for i in range(3))
    hs = np.unwrap(np.radians([k[3] for k in keys]))
    L, C, h = np.interp(t, ts, Ls), np.interp(t, ts, Cs), np.degrees(np.interp(t, ts, hs))
    out = np.zeros((n, 3))
    for i in range(n):
        c = C[i]
        while c > 0 and not np.all((oklab_to_lin(from_lch(L[i], c, h[i])) >= -1e-4) & (oklab_to_lin(from_lch(L[i], c, h[i])) <= 1 + 1e-4)):
            c -= 0.002
        out[i] = lin_to_srgb(oklab_to_lin(from_lch(L[i], c, h[i])))
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)


def roman2(shift: float = 32.0) -> np.ndarray:
    _Ln, _Cn, hn = lch(rgb_to_oklab(hexrgb("#00276b")))
    _Ll, _Cl, hl = lch(rgb_to_oklab(hexrgb("#70cbff")))
    return build([(0, 0, 0, hn + shift), (0.30, 0.30, 0.17, hn + shift), (0.55, 0.55, 0.15, hn + shift * 0.4),
                  (0.72, 0.72, 0.14, hl), (1, 1, 0, hl)])


def roman4(shift: float = -62.0) -> np.ndarray:
    """Red for Band 4 (Max's pick, "D4"): shadows well toward purple (``shift`` from the Roman red's hue), crimson at
    mid lightness, then the red is *held*: lightness lags the linear ramp (by up to 0.12) through the upper half so
    the bright end stays a vermilion red instead of fading to pink, and only the last few percent run to white."""
    _Lr, _Cr, hr = lch(rgb_to_oklab(hexrgb("#e2433b")))
    return build([(0, 0, 0, hr + shift), (0.26, 0.26, 0.19, hr + shift), (0.48, 0.48, 0.26, hr - 10),
                  (0.72, 0.62, 0.27, hr + 2), (0.90, 0.78, 0.24, hr + 16), (0.97, 0.93, 0.10, hr + 22), (1, 1, 0, hr + 24)])


MAPS = {"roman2": roman2, "roman4": roman4}


if __name__ == "__main__":
    import sys
    name = sys.argv[1] if len(sys.argv) > 1 else "roman2"
    table = MAPS[name]()
    step = 4
    idx = list(range(0, 256, step)) + [255]
    print(f'    "{name}": [')
    for i in idx:
        print(f"        ({i / 255:.4f}, ({table[i, 0]}, {table[i, 1]}, {table[i, 2]})),")
    print("    ],")
    # how far linear RGB interpolation between these anchors strays from the designed table
    xs = np.array(idx) / 255
    t = np.linspace(0, 1, 256)
    interp = np.stack([np.interp(t, xs, table[idx, c].astype(float)) for c in range(3)], axis=1)
    print("# max anchor-interpolation error:", int(np.abs(interp - table).max()), "/ 255")
