"""反解 --text-3：保持各皮肤中性色的色相/饱和度，只抬明度到对 surface 的 4.5:1 以上。

判据：WCAG 2.1 相对亮度，目标 4.55（留 0.05 余量），并给出 text-2 的实际对比作上限参考。
"""
import colorsys

TARGET = 4.70

CASES = [
    ("hig     dark ", "#242428", "#75757e", "#a3a3ab"),
    ("hig     light", "#ffffff", "#8b96a5", "#5a6673"),
    ("fluent  dark ", "#272727", "#8f8f8f", "#c7c7c7"),
    ("fluent  light", "#ffffff", "#8a8a8a", "#5c5c5c"),
    ("m3      dark ", "#191f1e", "#8b9693", "#b3bcb9"),
    ("m3      light", "#ffffff", "#67736f", "#46524e"),
    ("ant     dark ", "#1f1f1f", "#737373", "#a6a6a6"),
    ("ant     light", "#ffffff", "#8c8c8c", "#595959"),
]


def hex2rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lum(rgb):
    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def ratio(a, b):
    la, lb = lum(a), lum(b)
    if la < lb:
        la, lb = lb, la
    return (la + 0.05) / (lb + 0.05)


def rgb2hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(c))):02x}" for c in rgb)


def solve(bg_hex, fg_hex, target=TARGET, dark_bg=True):
    """保持 HSL 的 h/s，二分 l，找到满足目标的最近（最低）亮度。"""
    bg = hex2rgb(bg_hex)
    r, g, b = [c / 255 for c in hex2rgb(fg_hex)]
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    lo, hi = l, (1.0 if dark_bg else l)
    if dark_bg:
        lo, hi = l, 1.0
    else:
        lo, hi = 0.0, l
    best = None
    for _ in range(80):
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


print(f"{'skin/theme':14} {'surface':9} {'当前 text-3':11} {'现在':>5} {'建议':11} {'改后':>5} {'text-2':11} {'上限':>5}")
for name, bg, cur, t2 in CASES:
    dark_bg = lum(hex2rgb(bg)) < 0.5
    now = ratio(hex2rgb(bg), hex2rgb(cur))
    new = solve(bg, cur, dark_bg=dark_bg)
    newhex = rgb2hex(new)
    after = ratio(hex2rgb(bg), tuple(round(c) for c in new))
    t2r = ratio(hex2rgb(bg), hex2rgb(t2))
    print(f"{name:14} {bg:9} {cur:11} {now:5.2f} {newhex:11} {after:5.2f} {t2:11} {t2r:5.2f}")
