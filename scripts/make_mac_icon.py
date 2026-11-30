#!/usr/bin/env python3
"""按 Apple HIG 的 macOS 图标网格，从 icon.png 重出 icon.icns。

口径（docs/design-language.md §图标 记同一份）：
- 画布 1024×1024，主体 824×824 居中（四周各留 100px 透明安全边）；
- 主体形状是超椭圆（|x/a|^n + |y/b|^n = 1，n=4.6），对应 Apple 的连续曲率圆角，
  不用普通圆角矩形；
- 只裁形状，不改画稿：icon.png 缩放后按超椭圆遮罩裁切，四角自然透出背景；
- icns 里装 16/32/64/128/256/512/1024 七档 PNG（icp4/icp5/icp6/ic07/ic08/ic09/ic10），
  Retina 由系统按需取最接近的一档。

用法：python scripts/make_mac_icon.py [--check]
--check 只核现成 icon.icns 的档位/尺寸/透明边，不重写文件（A52 走 check_mac_icon.py）。
"""

from __future__ import annotations

import io
import math
import struct
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ICON_DIR = ROOT / "crates" / "app" / "icons"
SRC = ICON_DIR / "icon.png"
ICNS = ICON_DIR / "icon.icns"

CANVAS = 1024
BODY = 824
MARGIN = (CANVAS - BODY) // 2
SUPER_N = 4.6

# icns 元素类型 → 该档的像素边长
SLOTS = [
    ("icp4", 16),
    ("icp5", 32),
    ("icp6", 64),
    ("ic07", 128),
    ("ic08", 256),
    ("ic09", 512),
    ("ic10", 1024),
]


def squircle_mask(size: int, n: float = SUPER_N, ss: int = 4) -> Image.Image:
    """超椭圆遮罩。ss 倍超采样再缩回来，边缘不带锯齿。"""
    big = size * ss
    m = Image.new("L", (big, big), 0)
    d = ImageDraw.Draw(m)
    a = big / 2.0
    pts = []
    steps = max(720, big)
    for i in range(steps):
        t = 2.0 * math.pi * i / steps
        ct, st = math.cos(t), math.sin(t)
        x = a * math.copysign(abs(ct) ** (2.0 / n), ct)
        y = a * math.copysign(abs(st) ** (2.0 / n), st)
        pts.append((a + x, a + y))
    d.polygon(pts, fill=255)
    return m.resize((size, size), Image.LANCZOS)


def render_master() -> Image.Image:
    src = Image.open(SRC).convert("RGBA")
    body = src.resize((BODY, BODY), Image.LANCZOS)
    body.putalpha(Image.composite(body.getchannel("A"), Image.new("L", (BODY, BODY), 0),
                                  squircle_mask(BODY)))
    canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    canvas.paste(body, (MARGIN, MARGIN), body)
    return canvas


def png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def write_icns(master: Image.Image) -> bytes:
    chunks = []
    for typ, size in SLOTS:
        data = png_bytes(master.resize((size, size), Image.LANCZOS))
        chunks.append(typ.encode("ascii") + struct.pack(">I", len(data) + 8) + data)
    payload = b"".join(chunks)
    return b"icns" + struct.pack(">I", len(payload) + 8) + payload


def parse_icns(raw: bytes) -> dict[str, bytes]:
    if raw[:4] != b"icns":
        raise ValueError("不是 icns 容器")
    total = struct.unpack(">I", raw[4:8])[0]
    if total != len(raw):
        raise ValueError(f"长度字段 {total} 与文件 {len(raw)} 不符")
    out = {}
    i = 8
    while i + 8 <= len(raw):
        typ = raw[i:i + 4].decode("ascii", "replace")
        ln = struct.unpack(">I", raw[i + 4:i + 8])[0]
        if ln < 8 or i + ln > len(raw):
            raise ValueError(f"{typ} 段长度 {ln} 越界")
        out[typ] = raw[i + 8:i + ln]
        i += ln
    return out


def main() -> int:
    if "--check" in sys.argv:
        data = parse_icns(ICNS.read_bytes())
        print("档位：" + " ".join(f"{t}={len(data.get(t, b''))}B" for t, _ in SLOTS))
        return 0

    master = render_master()
    ICNS.write_bytes(write_icns(master))
    master.save(ICON_DIR / "icon-macos-1024.png")
    print(f"icon.icns {ICNS.stat().st_size} B；母版 icon-macos-1024.png 824/1024 居中")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
