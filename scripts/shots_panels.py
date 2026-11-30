"""面板 v3 落地截图：三皮肤 × 四态（折叠 / 会话浮层 / 文件浮层 / 双 pin）+ 浅色双 pin。

走 app.js 的 #panels-demo 钩子（内部调用产品自己的 applyFold / openSidebarPeek 等），
不另画假界面。规格与 docs/shots 一致：1180×690 @2x。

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
WINDOW = "1180,690"
SCALE = 2
BUDGET = 6000

SKINS = ("hig", "fluent", "m3")
STATES = {
    "collapsed": "完全折叠：只有 rail 图标栏，终端铺满",
    "sess": "会话面板悬停浮层：覆盖终端左侧，终端宽度不变",
    "files": "文件面板悬停浮层：340 宽贴右，终端宽度不变",
    "pinned": "两块都 pin：各占一列，终端让位",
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
        if (w, h) != (1180 * SCALE, 690 * SCALE):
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
            "window": [1180, 690], "scale": SCALE, "shots": rows,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"共 {len(rows)} 张，清单已写")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
