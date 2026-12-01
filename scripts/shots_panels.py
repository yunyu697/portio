"""面板 v5 落地截图：三皮肤 × 六态 + 浅色 pin。

走 app.js 的 #panels-demo 钩子（内部调用产品自己的 applyFold / openSidebarPeek 等），
不另画假界面。与设计原型 docs/design/panels-v4/shots 同视口：1440×900 @2x。
几何期望值不在这里写，归 scripts/check_panels.py（从 tokens.css 取）。

用法：python scripts/shots_panels.py
"""

from __future__ import annotations

import json
import re
import struct
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shots import find_chrome, png_size  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "ui" / "index.html"
OUT = ROOT / "docs" / "shots" / "panels"
WINDOW = "1440,900"
SCALE = 2
BUDGET = 6000

SKINS = ("hig", "fluent", "m3")
STATES = {
    "collapsed": "完全折叠：图标轨就是面板本身，终端铺满",
    "armed": "指针压在图标轨上：单侧外发光提示线亮起",
    "sess": "会话面板浮出：同一块从 0 起变宽到 264，盖住整条轨，提示线贴外缘",
    "pinned": "两块都 pin：图标轨让位，各占一列，终端让位",
    "armed-files": "指针压在右侧边缘：文件侧外发光提示线亮起",
    "files": "文件面板浮出：340 宽贴右，提示线贴面板左外缘",
}


def chrome(exe: str, url: str, profile: str, extra: list[str], timeout: int = 120):
    args = [
        exe, "--headless", "--disable-gpu", "--disable-gpu-compositing",
        "--disable-accelerated-2d-canvas", "--hide-scrollbars",
        "--allow-file-access-from-files", f"--force-device-scale-factor={SCALE}",
        f"--window-size={WINDOW}", f"--virtual-time-budget={BUDGET}",
        f"--user-data-dir={profile}", *extra, url,
    ]
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def main() -> int:
    exe = find_chrome()
    if not exe:
        print("找不到 Chrome")
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    base = UI.as_uri()
    jobs = [(s, "dark", st) for s in SKINS for st in STATES]
    jobs += [(s, "light", "sess") for s in SKINS]
    jobs += [(s, "light", "pinned") for s in SKINS]
    rows, bad = [], []
    for skin, theme, state in jobs:
        url = f"{base}#panels-demo?skin={skin}&theme={theme}&state={state}"
        out = OUT / f"{skin}-{theme}-{state}.png"
        with tempfile.TemporaryDirectory(prefix="portio-panel-") as prof:
            dom = chrome(exe, url, prof, ["--dump-dom"])
            m = re.search(r"<title>(.*?)</title>", dom.stdout or "", re.S)
            title = (m.group(1).strip() if m else "")
            if "ERR:" in title:
                bad.append(f"{out.name}: {title[:120]}")
                continue
            shot = chrome(exe, url, prof, [f"--screenshot={out}"])
            if shot.returncode != 0:
                bad.append(f"{out.name}: chrome exit {shot.returncode}")
                continue
        if not out.exists():
            bad.append(f"{out.name}: 没出文件")
            continue
        w, h = png_size(out)
        if (w, h) != (1440 * SCALE, 900 * SCALE):
            bad.append(f"{out.name}: {w}×{h}")
            continue
        rows.append({"file": out.name, "skin": skin, "theme": theme, "state": state,
                     "label": STATES.get(state, ""), "width": w, "height": h,
                     "bytes": out.stat().st_size})
        print(f"OK  {out.relative_to(ROOT)} {w}×{h} {out.stat().st_size}B")

    for b in bad:
        print("FAIL " + b)
    if rows and not bad:
        (OUT / "manifest.json").write_text(json.dumps({
            "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
            "window": [1440, 900], "scale": SCALE, "shots": rows,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"共 {len(rows)} 张，清单已写")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
