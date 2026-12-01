"""面板 v5（Edge Peek）几何验收：期望值全部从 ui/tokens.css 读，不手写。

对三套皮肤各跑六态（collapsed / armed / sess / pinned / armed-files / files），
从 #panels-demo?state=…&measure=1 拿实测矩形，逐条比对令牌值。

验收口径（用户锁定）：
- 折叠态那一列图标就是面板本身：sess 态面板必须从 x=0 起，宽度 = --panel-w-sess，
  即"同一块变宽并盖住图标轨"，不是"轨 56 + 面板 264 并排"。
- 提示线线芯贴面板外缘、整块（线芯+光晕）落在面板之外，不得压进面板。
- 提示线不常驻：collapsed / pinned 两侧都必须是 0；armed 态对应侧 = --cue-armed，展开 = --cue-open。
- pin 之后图标轨让位（display:none），左列归 0。

用法：python scripts/check_panels.py [-v]
"""

from __future__ import annotations

import html
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shots import find_chrome  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "ui" / "index.html"
TOKENS = ROOT / "ui" / "tokens.css"
SKINS = ("hig", "fluent", "m3")
STATES = ("collapsed", "armed", "sess", "pinned", "armed-files", "files")
EPS = 1.0

TOKEN_RE = re.compile(r"--([a-z0-9-]+)\s*:\s*([^;{}]+);")


def read_tokens() -> dict[str, dict[str, float]]:
    """按皮肤取 --panel-* / --cue-* 的 px 值。只认 px 和简单 calc(a + b)。"""
    text = TOKENS.read_text(encoding="utf-8")
    # 切块：html{...} 是默认（hig），html[data-skin="x"]{...} 覆盖
    blocks: list[tuple[str, str]] = []
    for m in re.finditer(r"(html(?:\[[^\]]+\])*)\s*\{([^}]*)\}", text):
        blocks.append((m.group(1), m.group(2)))

    def px_of(raw: str, env: dict[str, float]) -> float | None:
        """px 值、无单位数值、以及 var/px 组成的 calc 求值。"""
        raw = raw.strip()
        if raw.endswith("px"):
            try:
                return float(raw[:-2])
            except ValueError:
                return None
        if raw.startswith("calc(") and raw.endswith(")"):
            inner = raw[5:-1]
            total = 0.0
            terms = re.findall(r"([+-]?)\s*(var\(--[a-z0-9-]+\)|[0-9.]+px)", inner)
            if not terms:
                return None
            for sign, term in terms:
                mul = -1.0 if sign == "-" else 1.0
                if term.startswith("var(--"):
                    key = term[6:-1]
                    if key not in env:
                        return None
                    total += mul * env[key]
                else:
                    total += mul * float(term[:-2])
            return total
        try:
            return float(raw)  # --cue-armed:.95 这类无单位数
        except ValueError:
            return None

    out: dict[str, dict[str, float]] = {}
    for skin in SKINS:
        env: dict[str, float] = {}
        for sel, body in blocks:
            if sel == "html" or sel == f'html[data-skin="{skin}"]':
                for k, v in TOKEN_RE.findall(body):
                    if not (k.startswith("panel-") or k.startswith("cue-")):
                        continue
                    val = px_of(v, env)
                    if val is not None:
                        env[k] = val
        out[skin] = env
    return out


def measure(exe: str, url: str, profile: str) -> dict:
    args = [
        exe, "--headless", "--disable-gpu", "--hide-scrollbars",
        "--allow-file-access-from-files", "--force-device-scale-factor=1",
        "--window-size=1440,900", "--virtual-time-budget=6000",
        f"--user-data-dir={profile}", "--dump-dom", url,
    ]
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=120)
    dom = r.stdout or ""
    m = re.search(r'<pre id="measure">(.*?)</pre>', dom, re.S)
    if not m:
        t = re.search(r"<title>(.*?)</title>", dom, re.S)
        raise RuntimeError("没拿到 measure：" + (t.group(1)[:160] if t else "无 title"))
    return json.loads(html.unescape(m.group(1)))


def close(a: float, b: float, eps: float = EPS) -> bool:
    return abs(float(a) - float(b)) <= eps


def check(state: str, tk: dict[str, float], m: dict, fails: list[str], tag: str = "") -> int:
    """返回断言条数。fails 收集失败项。"""
    rail = tk["panel-rail"]
    ws = tk["panel-w-sess"]
    wf = tk["panel-w-files"]
    box = tk["cue-box"]
    n = 0

    def want(label: str, got, exp, eps: float = EPS):
        nonlocal n
        n += 1
        if isinstance(exp, (int, float)):
            ok = close(got, exp, eps)
        else:
            ok = got == exp
        if not ok:
            fails.append(f"[{tag or state}] {label}: 实测 {got} ≠ 期望 {exp}")

    s, sf, cs, cf = m["sidebar"], m["files"], m["cueSess"], m["cueFiles"]

    # 提示线本体尺寸 = --cue-box（线芯 + 单侧光晕），所有态都一样
    want("cue 宽 = --cue-box", cs[2], box)
    want("cue 高铺满", cs[3] > 0, True)

    # 不常驻：折叠 / pin 两侧都必须灭
    if state in ("collapsed",):
        want("左提示线不常驻", m["cueSessOp"], 0)
        want("右提示线不常驻", m["cueFilesOp"], 0)
        want("折叠左列 = --panel-rail", m["cols"][0], rail)
        want("折叠面板不占宽", s[2], 0)
        want("图标轨可见", m["railDisplay"], "flex")
        want("轨宽 = --panel-rail", m["rail"][2], rail)
        want("终端从轨之后起", m["stage"][0], rail)

    if state == "armed":
        want("armed 左提示线 = --cue-armed", m["cueSessOp"], tk["cue-armed"])
        want("armed 右提示线灭", m["cueFilesOp"], 0)
        want("armed 线芯贴轨外缘", cs[0], rail)
        want("armed 面板仍不占宽", s[2], 0)

    if state == "sess":
        want("浮出面板从 x=0 起（盖住轨）", s[0], 0)
        want("浮出面板宽 = --panel-w-sess", s[2], ws)
        # "同一块"：轨与面板必须同一个矩形起点与高度，不是并排两块
        want("轨与面板同一个 x", m["rail"][0], s[0])
        want("轨与面板同一条上沿", m["rail"][1], s[1])
        want("轨与面板同一条下沿", m["rail"][3], s[3])
        want("浮出时轨本体隐去（不让图标透过玻璃）", m["railOp"], 0)
        want("浮出态提示线 = --cue-open", m["cueSessOp"], tk["cue-open"])
        want("线芯贴面板外缘", cs[0], s[0] + s[2])
        want("提示线整块在面板之外", cs[0] >= s[0] + s[2] - EPS, True)
        want("提示线与面板同高", cs[3], s[3])

    if state == "pinned":
        want("pin 后左列归 0", m["cols"][0], 0)
        want("pin 后图标轨隐藏", m["railDisplay"], "none")
        want("pin 面板从 0 起", s[0], 0)
        want("pin 面板宽 = --panel-w-sess", s[2], ws)
        want("pin 后舞台让位", m["stage"][0], ws)
        want("pin 后左提示线灭", m["cueSessOp"], 0)
        want("pin 后右提示线灭", m["cueFilesOp"], 0)

    if state == "armed-files":
        want("armed 右提示线 = --cue-armed", m["cueFilesOp"], tk["cue-armed"])
        want("armed 左提示线灭", m["cueSessOp"], 0)

    if state == "files":
        want("文件浮出宽 = --panel-w-files", sf[2], wf)
        want("浮出态右提示线 = --cue-open", m["cueFilesOp"], tk["cue-open"])
        want("右线芯贴文件面板外缘", cf[0] + cf[2], sf[0])
        want("右提示线整块在面板之外", cf[0] + cf[2] <= sf[0] + EPS, True)
        want("文件浮出不动终端列", m["cols"][0], rail)
    return n


def main() -> int:
    exe = find_chrome()
    if not exe:
        print("找不到 Chrome")
        return 2
    try:
        tk = read_tokens()
    except Exception as e:  # noqa: BLE001
        print(f"读 tokens.css 失败：{e}")
        return 2
    base = UI.as_uri()
    total, fails = 0, []
    for skin in SKINS:
        t = tk[skin]
        missing = [k for k in ("panel-rail", "panel-w-sess", "panel-w-files", "cue-box",
                               "cue-armed", "cue-open") if k not in t]
        if missing:
            fails.append(f"[tokens] {skin} 缺 {missing}")
            continue
        for state in STATES:
            url = f"{base}#panels-demo?skin={skin}&theme=dark&state={state}&measure=1"
            with tempfile.TemporaryDirectory(prefix="portio-check-") as prof:
                try:
                    m = measure(exe, url, prof)
                except Exception as e:  # noqa: BLE001
                    fails.append(f"[{skin}/{state}] 量测失败：{e}")
                    continue
            total += check(state, t, m, fails, tag=f"{skin}/{state}")
        print(f"{skin}: rail={t['panel-rail']:.0f} sess={t['panel-w-sess']:.0f} "
              f"files={t['panel-w-files']:.0f} cue={t['cue-box']:.0f}")

    for f in fails:
        print("FAIL " + f)
    print(f"PASS {total - len(fails)} FAIL {len(fails)}（断言 {total} 条）")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
