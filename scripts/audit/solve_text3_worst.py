"""按「最不利背景」（各皮肤 surface-3 / local 块）反解 --text-3，目标 4.70。

深色取更亮的底、浅色取更暗的底，这样同一档文字在所有实底上都过 4.5。
"""
import colorsys

TARGET = 4.70

# (皮肤, 主题, 最不利背景, 当前 text-3)
CASES = [
    ("hig", "dark", "#35353b", "#8d8d95"),
    ("hig", "light", "#eef2f5", "#687586"),
    ("fluent", "dark", "#333333", "#909090"),
    ("fluent", "light", "#f0f0f0", "#747474"),
    ("m3", "dark", "#262c2b", "#8b9693"),
    ("m3", "light", "#e8efec", "#67736f"),
    ("ant", "dark", "#2e2e2e", "#898989"),
    ("ant", "light", "#f0f0f0", "#747474"),
]


def hex2rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lum(rgb):
    return 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2])


def ratio(a, b):
    la, lb = lum(a), lum(b)
    if la < lb:
        la, lb = lb, la
    return (la + 0.05) / (lb + 0.05)


def rgb2hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(c))):02x}" for c in rgb)


def solve(bg_hex, fg_hex, target=TARGET):
    bg = hex2rgb(bg_hex)
    r, g, b = [c / 255 for c in hex2rgb(fg_hex)]
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    dark_bg = lum(bg) < 0.5
    lo, hi = (l, 1.0) if dark_bg else (0.0, l)
    best = None
    for _ in range(90):
        mid = (lo + hi) / 2
        rgb = tuple(c * 255 for c in colorsys.hls_to_rgb(h, mid, s))
        if ratio(bg, rgb) >= target:
            best = rgb
            if dark_bg:
                hi = mid
            else:
                lo = mid
        else:
            if dark_bg:
                lo = mid
            else:
                hi = mid
    return best


print(f"{'皮肤':8}{'主题':7}{'最差底':9}{'现色':10}{'现在':>5}  {'建议':9}{'改后':>5}  {'对 surface':>10}")
for skin, theme, bg, cur in CASES:
    new = solve(bg, cur)
    newhex = rgb2hex(new)
    base = {"hig": "#242428", "fluent": "#272727", "m3": "#191f1e", "ant": "#1f1f1f"}[skin]
    if theme == "light":
        base = "#ffffff"
    print(f"{skin:8}{theme:7}{bg:9}{cur:10}{ratio(hex2rgb(bg), hex2rgb(cur)):5.2f}  "
          f"{newhex:9}{ratio(hex2rgb(bg), tuple(round(c) for c in new)):5.2f}  "
          f"{ratio(hex2rgb(base), tuple(round(c) for c in new)):10.2f}")
