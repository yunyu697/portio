#!/usr/bin/env python3
"""稿侧渲染：把 `design/portio-shell.html` 整页渲成图，再按帧裁出对稿要用的那一块。

以前这一步是手打的：`msedge --headless=new --force-device-scale-factor=2
--window-size=1200,7000 --screenshot ...`，然后靠肉眼在 2x 大图里找帧与裁框坐标——
坐标每次都要重找，写错一个数就裁到隔壁帧，而 DPP §7.7 只认「稿侧渲染 + 机侧截图」两张原图，
裁歪了等于没有证据。

这个脚本把三件事固下来：

1. **渲染**：整页 @`--scale`（默认 2）倍，宽度 `--width`（默认 1200），高度 `--height`（默认 7000）。
2. **找帧**：逐行看，整行都是页面底色的算分隔带；连续非分隔行就是「一帧」，依次编号 A、B、C…
   `--list` 只报帧，不裁图。
3. **裁图**：`--frame E --crop x1,y1,x2,y2`（2x 图上的绝对坐标）→ 出图；`--expect 1238x610`
   核一眼尺寸。裁框不在帧内就判红——**宁可红，不许悄悄裁到隔壁帧**。

顺带一条实话：稿侧渲染只证明「稿子长这样」，不证明机侧也一样；两张图都得在，各说各的。

退出码：0 好 / 1 裁框越界或尺寸对不上 / 4 找不到浏览器（按未验走，不拿旧图充数）。

用法：
    python scripts/render_design.py --list
    python scripts/render_design.py --frame E --crop 568,690,1806,1300 --expect 1238x610 \
        --out design/render/hig-themerow.png
    python scripts/render_design.py --frame E --out .tmp/frame-e.png --keep-full .tmp/full-2x.png
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESIGN = ROOT / "design" / "portio-shell.html"
RENDER_DIR = ROOT / "design" / "render"
REGISTRY = RENDER_DIR / "frames.json"

EXIT_OK = 0
EXIT_BAD = 1
EXIT_NO_BROWSER = 4

LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
# 一行里与页面底色差这么多的像素不超过 0.2% 就算「分隔带」
ROW_TOLERANCE = 6
ROW_NOISE = 0.002


def human_name(i: int) -> str:
    return LETTERS[i] if i < len(LETTERS) else f"Z{i - len(LETTERS) + 1}"


def find_browser() -> str | None:
    env = os.environ.get("PORTIO_CHROME")
    if env and Path(env).exists():
        return env
    for cand in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ):
        if Path(cand).exists():
            return cand
    for name in ("chrome", "google-chrome", "chromium", "microsoft-edge", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def render(browser: str, out: Path, *, width: int, height: int, scale: float,
           page: Path = DESIGN) -> Path:
    """整页截图。headless 的 `--window-size` 就是出图尺寸，不是「页面高度」。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="portio-render-"))
    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        "--no-default-browser-check",
        f"--user-data-dir={profile}",
        f"--force-device-scale-factor={scale:g}",
        f"--window-size={width},{height}",
        f"--screenshot={out}",
        page.resolve().as_uri(),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=180)
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    if not out.exists() or out.stat().st_size == 0:
        raise RuntimeError(f"渲染没出图：{out}")
    return out


def row_is_blank(img, y: int, bg: tuple[int, int, int]) -> bool:
    """这一行是不是「整行都是页面底色」的分隔带。"""
    width = img.size[0]
    data = img.crop((0, y, width, y + 1)).convert("RGB").tobytes()
    noise = 0
    for i in range(0, len(data), 3):
        if (abs(data[i] - bg[0]) > ROW_TOLERANCE
                or abs(data[i + 1] - bg[1]) > ROW_TOLERANCE
                or abs(data[i + 2] - bg[2]) > ROW_TOLERANCE):
            noise += 1
            if noise > width * ROW_NOISE:
                return False
    return True


def page_background(img) -> tuple[int, int, int]:
    """页面底色取左上角那一像素——稿子的最外层就是背景。"""
    return img.getpixel((0, 0))[:3]


def find_frames(img, *, min_height: int = 40) -> list[tuple[int, int]]:
    """返回 [(y1, y2)]，半开区间；只收够高的块，避免把一条分隔里的一像素脏点当成帧。"""
    bg = page_background(img)
    height = img.size[1]
    frames: list[tuple[int, int]] = []
    start: int | None = None
    for y in range(height):
        blank = row_is_blank(img, y, bg)
        if blank:
            if start is not None:
                if y - start >= min_height:
                    frames.append((start, y))
                start = None
        elif start is None:
            start = y
    if start is not None and height - start >= min_height:
        frames.append((start, height))
    return frames


def parse_box(text: str) -> tuple[int, int, int, int]:
    try:
        x1, y1, x2, y2 = (int(v) for v in text.replace(" ", "").split(","))
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"裁框要写成 x1,y1,x2,y2：{text!r}") from e
    if x2 <= x1 or y2 <= y1:
        raise argparse.ArgumentTypeError(f"裁框右下角必须大于左上角：{text!r}")
    return x1, y1, x2, y2


def parse_size(text: str) -> tuple[int, int]:
    try:
        w, h = (int(v) for v in text.lower().replace(" ", "").split("x"))
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"尺寸要写成 1238x610：{text!r}") from e
    return w, h


def pick_frame(frames: list[tuple[int, int]], key: str) -> tuple[int, int] | None:
    """按 A、B、C… 取帧；没有就返回 None。"""
    key = key.strip().upper()
    if key not in LETTERS:
        return None
    idx = LETTERS.index(key)
    return frames[idx] if idx < len(frames) else None


def box_inside(box: tuple[int, int, int, int], frame: tuple[int, int] | None) -> bool:
    """裁框是不是整块落在这帧的纵向范围里。不在就判红——裁到隔壁帧等于没有证据。"""
    if frame is None:
        return True
    return frame[0] <= box[1] and box[3] <= frame[1]


def load_registry(path: Path = REGISTRY) -> dict:
    """`design/render/frames.json`：每张已提交的稿侧帧，裁框与应有尺寸就记在这里。

    坐标别散落在文档和我的脑子里：文档只写「按登记渲」，脚本按登记裁，门禁按登记核。
    """
    if not path.exists():
        return {}
    import json

    data = json.loads(path.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_")}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="稿侧渲染 + 按帧裁图")
    ap.add_argument("--page", default=None, help="稿子路径（默认 design/portio-shell.html）")
    ap.add_argument("--width", type=int, default=1200, help="渲染宽度（CSS 像素，默认 1200）")
    ap.add_argument("--height", type=int, default=7000, help="渲染高度（CSS 像素，默认 7000）")
    ap.add_argument("--scale", type=float, default=2.0, help="缩放（默认 2，对稿按 2x）")
    ap.add_argument("--list", action="store_true", help="只列帧")
    ap.add_argument("--frame", default=None, help="要裁的帧（A、B、C…）")
    ap.add_argument("--crop", type=parse_box, default=None, help="裁框 x1,y1,x2,y2（2x 图绝对坐标）")
    ap.add_argument("--expect", type=parse_size, default=None, help="核尺寸，如 1238x610")
    ap.add_argument("--out", default=None, help="出图路径（默认 design/render/<帧>.png）")
    ap.add_argument("--entry", default=None,
                    help="按 design/render/frames.json 里的登记渲一张（帧号、裁框、应有尺寸都从里头读）")
    ap.add_argument("--all-entries", action="store_true",
                    help="把登记里的每一张都渲一遍（门禁 A55 用这个：证明已提交的帧都能复现）")
    ap.add_argument("--out-dir", default=None, help="配合 --all-entries：都渲到这个目录（不覆盖原件）")
    ap.add_argument("--keep-full", default=None, help="把整页大图也留一份到这个路径")
    args = ap.parse_args(argv)

    try:
        from PIL import Image
    except ImportError:
        print("没有 Pillow：渲染完也没法找帧、裁图（pip install pillow 之后再跑）")
        return EXIT_NO_BROWSER

    browser = find_browser()
    if not browser:
        print("找不到 Chrome / Edge：这一条按未验走，不拿旧图充数")
        return EXIT_NO_BROWSER

    page = Path(args.page).resolve() if args.page else DESIGN
    if not page.exists():
        print(f"稿子不在：{page}")
        return EXIT_BAD

    jobs: list[dict] = []
    if args.all_entries or args.entry:
        registry = load_registry()
        if not registry:
            print(f"没有登记可渲：{REGISTRY}")
            return EXIT_BAD
        names = sorted(registry) if args.all_entries else [args.entry]
        for name in names:
            entry = registry.get(name)
            if not entry:
                print(f"登记里没有这一张：{name}")
                return EXIT_BAD
            jobs.append({
                "name": name,
                "frame": entry["frame"],
                "crop": tuple(entry["crop"]),
                "expect": tuple(entry["expect"]) if entry.get("expect") else None,
                "out": Path(args.out_dir) / name if args.out_dir else RENDER_DIR / name,
            })
    else:
        if not (args.list or args.frame or args.crop):
            print("没说要裁哪一帧：加 --frame E 或 --crop x1,y1,x2,y2，或者 --entry <png 名>")
        jobs.append({
            "name": args.out or (f"{args.frame.strip().upper()}.png" if args.frame else "frame.png"),
            "frame": args.frame,
            "crop": args.crop,
            "expect": args.expect,
            "out": Path(args.out) if args.out else (RENDER_DIR / f"{args.frame.strip().upper()}.png"
                                                    if args.frame else None),
        })

    with tempfile.TemporaryDirectory(prefix="portio-render-out-") as tmp:
        full = Path(args.keep_full) if args.keep_full else Path(tmp) / "full.png"
        render(browser, full, width=args.width, height=args.height, scale=args.scale, page=page)
        img = Image.open(full)
        frames = find_frames(img)
        print(f"整页：{img.size[0]}×{img.size[1]}（@{args.scale:g}x），共 {len(frames)} 帧")

        if args.list:
            for i, (y1, y2) in enumerate(frames):
                print(f"  {human_name(i)}  y {y1}–{y2}  (高 {y2 - y1})")
            return EXIT_OK

        bad = 0
        for job in jobs:
            if job["out"] is None:
                for i, (y1, y2) in enumerate(frames):
                    print(f"  {human_name(i)}  y {y1}–{y2}  (高 {y2 - y1})")
                continue
            frame_range = None
            if job["frame"]:
                frame_range = pick_frame(frames, job["frame"])
                if frame_range is None:
                    print(f"{job['name']}：没有帧 {job['frame']}（--list 能看到有哪些）")
                    bad += 1
                    continue
            if job["crop"]:
                box = job["crop"]
                if not box_inside(box, frame_range):
                    print(f"{job['name']}：裁框 y {box[1]}–{box[3]} 不在帧 {job['frame']} 的 y "
                          f"{frame_range[0] if frame_range else '?'}–"
                          f"{frame_range[1] if frame_range else '?'} 里：不裁"
                          f"（裁到隔壁帧就等于没有证据）")
                    bad += 1
                    continue
                if box[2] > img.size[0] or box[3] > img.size[1]:
                    print(f"{job['name']}：裁框超出整页 {img.size[0]}×{img.size[1]}：不裁")
                    bad += 1
                    continue
                cropped = img.crop(box)
            else:
                cropped = img.crop((0, frame_range[0], img.size[0], frame_range[1]))

            out = job["out"]
            out.parent.mkdir(parents=True, exist_ok=True)
            cropped.save(out)
            got = cropped.size
            ok = job["expect"] is None or got == job["expect"]
            print(f"{job['name']}：{out}  {got[0]}×{got[1]}  {out.stat().st_size} B"
                  + ("" if ok else f"  ✗ 要 {job['expect'][0]}×{job['expect'][1]}"))
            if not ok:
                bad += 1
        return EXIT_OK if bad == 0 else EXIT_BAD


if __name__ == "__main__":
    sys.exit(main())
