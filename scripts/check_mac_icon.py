#!/usr/bin/env python3
"""A52：macOS 图标是不是按 Apple 网格重出过。

背后那条规矩（docs/design-language.md §图标）：macOS 的 .icns 不能把画稿铺满整张画布，
得是 1024 画布上 824 居中、超椭圆圆角、四周留透明安全边；档位也得齐（16/32/64/128/256/512/1024），
少一档 Dock / 访达 / 关于窗口就会去缩放别的档，边缘发糊。

这里不读生成脚本的常量，按校对口径自己量：真按 824/1024 量的，生成脚本改了网格这里就红。
"""

from __future__ import annotations

import io
import struct
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ICNS = ROOT / "crates" / "app" / "icons" / "icon.icns"

CANVAS = 1024
BODY = 824
MARGIN = (CANVAS - BODY) // 2  # 100
SLOTS = [
    ("icp4", 16),
    ("icp5", 32),
    ("icp6", 64),
    ("ic07", 128),
    ("ic08", 256),
    ("ic09", 512),
    ("ic10", 1024),
]


def parse(raw: bytes) -> dict[str, bytes]:
    if raw[:4] != b"icns":
        raise ValueError("不是 icns 容器（头四个字节不是 icns）")
    total = struct.unpack(">I", raw[4:8])[0]
    if total != len(raw):
        raise ValueError(f"长度字段 {total} 与文件实际 {len(raw)} 不符")
    out: dict[str, bytes] = {}
    i = 8
    while i + 8 <= len(raw):
        typ = raw[i:i + 4].decode("ascii", "replace")
        ln = struct.unpack(">I", raw[i + 4:i + 8])[0]
        if ln < 8 or i + ln > len(raw):
            raise ValueError(f"{typ} 段长度 {ln} 越界")
        out[typ] = raw[i + 8:i + ln]
        i += ln
    if i != len(raw):
        raise ValueError("档位之间有没被认领的尾巴")
    return out


def alpha(im: Image.Image) -> Image.Image:
    return im.convert("RGBA").getchannel("A")


def bbox(im: Image.Image, thr: int = 8) -> tuple[int, int, int, int] | None:
    a = alpha(im).point(lambda v: 255 if v > thr else 0)
    return a.getbbox()


def main() -> int:
    if not ICNS.is_file():
        print(f"找不到 {ICNS}", file=sys.stderr)
        return 1
    try:
        chunks = parse(ICNS.read_bytes())
    except ValueError as exc:
        print(f"icns 坏了：{exc}", file=sys.stderr)
        return 1

    problems: list[str] = []
    for typ, size in SLOTS:
        if typ not in chunks:
            problems.append(f"缺 {typ}（{size}px）这一档")
            continue
        try:
            im = Image.open(io.BytesIO(chunks[typ]))
            im.load()
        except Exception as exc:  # noqa: BLE001 - 解不出来就是坏档
            problems.append(f"{typ} 解不开：{exc}")
            continue
        if im.size != (size, size):
            problems.append(f"{typ} 是 {im.size[0]}×{im.size[1]}，应是 {size}×{size}")
            continue
        im = im.convert("RGBA")
        a = alpha(im)

        # 四角与整条外框都要透明：画稿不许碰到画布边。
        corners = [a.getpixel((0, 0)), a.getpixel((size - 1, 0)),
                   a.getpixel((0, size - 1)), a.getpixel((size - 1, size - 1))]
        if max(corners) > 3:
            problems.append(f"{typ} 四角不透明（alpha={corners}）")
        frame = max(
            max(a.getpixel((x, 0)) for x in range(size)),
            max(a.getpixel((x, size - 1)) for x in range(size)),
            max(a.getpixel((0, y)) for y in range(size)),
            max(a.getpixel((size - 1, y)) for y in range(size)),
        )
        if frame > 40:
            problems.append(f"{typ} 主体顶到了画布边（边框最大 alpha={frame}）")

        box = bbox(im)
        if box is None:
            problems.append(f"{typ} 整张都是透明的")
            continue
        w, h = box[2] - box[0], box[3] - box[1]
        want = BODY * size / CANVAS
        if abs(w - want) > max(1.5, size * 0.012) or abs(h - want) > max(1.5, size * 0.012):
            problems.append(f"{typ} 主体 {w}×{h}，按 {BODY}/{CANVAS} 应是 {want:.1f} 见方")
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        if abs(cx - size / 2) > 1.5 or abs(cy - size / 2) > 1.5:
            problems.append(f"{typ} 主体没居中（中心 {cx:.1f},{cy:.1f}，画布中心 {size/2:.1f}）")

        # 圆角得是真圆角：主体外框的角上要透，边的中点要实。
        # 16/32 两档主体只有十几像素，圆角占不到一个像素（缩放后角上本来就是实心），不作此判。
        if size >= 64:
            inset = max(3, round(size * 0.02))
            corner = a.getpixel((box[0] + inset, box[1] + inset))
            if corner > 60:
                problems.append(f"{typ} 角上没切（alpha={corner}，超椭圆圆角应透出背景）")
        mid_top = a.getpixel((size // 2, box[1] + 1))
        if mid_top < 200:
            problems.append(f"{typ} 顶边中点不实（alpha={mid_top}）")

    if problems:
        print("macOS 图标不合格：", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        return 1

    print(f"OK {ICNS.relative_to(ROOT)} {ICNS.stat().st_size} B：7 档齐（16–1024），"
          f"主体 {BODY}/{CANVAS} 居中、超椭圆四角透出、四边留透明安全边")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
