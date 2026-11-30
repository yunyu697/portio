"""用同一份 tokens.json 验收原型：起无头 Chrome 渲染，读回实测值逐条对表。

判定全部来自渲染结果（getComputedStyle / getBoundingClientRect），不写死期望值：
期望值一律从 tokens.json 读，所以改令牌就自动改验收口径。

用法：
    python audit.py                 # 3 皮肤 × 2 主题 + 窄窗，全部对表并出图
    python audit.py --no-shot       # 只对表不出图
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOKENS = HERE / "tokens.json"
PROTO = HERE / "prototype.html"
SHOTS = HERE / "shots"

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]


def chrome() -> str:
    for p in CHROME_CANDIDATES:
        if Path(p).exists():
            return p
    raise SystemExit("找不到 Chrome / Edge")


def run(url: str, size: str, dump: bool) -> str:
    args = [chrome(), "--headless", "--disable-gpu", "--hide-scrollbars",
            "--force-device-scale-factor=2", f"--window-size={size}",
            "--virtual-time-budget=4000", "--no-first-run", "--no-default-browser-check",
            "--user-data-dir=" + str(HERE / ".chrome-profile")]
    if dump:
        args.append("--dump-dom")
    else:
        shot = url.split("&shot=")[1]
        args += [f"--screenshot={shot}", url.split("&shot=")[0]]
    if dump:
        args.append(url)
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    return p.stdout


def parse_audit(dom: str) -> dict:
    m = re.search(r'<pre id="audit">(.*?)</pre>', dom, re.S)
    if not m:
        raise SystemExit("页面没吐出 #audit：验收钩子没跑起来")
    return json.loads(m.group(1))


def hex_rgb(s: str) -> tuple[int, int, int]:
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def css_rgb(s: str) -> tuple[int, int, int]:
    nums = [int(float(x)) for x in re.findall(r"[\d.]+", s)[:3]]
    return tuple(nums)


def luminance(rgb: tuple[int, int, int]) -> float:
    def f(c: float) -> float:
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (f(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def secs(px_ms: float) -> str:
    return f"{px_ms / 1000:.3f}s"


def parse_s(v: str) -> float:
    """'0.15s, 0.15s' -> 0.15"""
    first = v.split(",")[0].strip()
    return round(float(first.replace("s", "")), 3)


def check(skin: str, theme: str, m: dict, tok: dict, out: list[str]) -> int:
    common = tok["common"]
    s = tok["skins"][skin]
    g, colors, motion = s["geometry"], s["themes"][theme], s["motion"]
    v, me = m["vars"], m["measured"]
    fails = 0

    def expect(label: str, got, want, ok=None):
        nonlocal fails
        good = ok if ok is not None else got == want
        if not good:
            fails += 1
            out.append(f"  ✗ {label}: 实测 {got!r} ≠ 期望 {want!r}")

    expect("rail 宽度", me["railWidth"], g["rail"])
    expect("会话面板宽", v["sessionsW"], common["sessionsWidth"])
    expect("文件面板宽", me["filesWidth"], common["filesWidth"])
    expect("面板圆角", me["filesRadius"], g["panelRadius"])
    expect("面板标题行高", me["headHeight"], g["headerRow"])
    expect("pin 命中区", me["pinWidth"], g["pinSize"])
    expect("右缘热区", me["hotzoneWidth"], common["hotzone"])
    # 核心行为：悬停展开是浮层，终端宽度一像素都不许变
    expect("悬停展开不重排终端", me["termAfterOpen"], me["termBefore"])
    expect("展开后不透明度", me["filesOpacity"], "1")
    expect("展开后有投影", me["filesShadow"] != "none", True)
    expect("展开时长", parse_s(me["filesTransition"]), motion["openMs"] / 1000)
    # 颜色：面板底与正文、副文字、标题三级都从令牌来且对比度达标
    expect("面板底色", css_rgb(me["filesColor"]), hex_rgb(colors["surface"]))
    body_c = contrast(css_rgb(me["textColor"]), css_rgb(me["filesColor"]))
    title_c = contrast(css_rgb(me["titleColor"]), css_rgb(me["filesColor"]))
    expect("正文对比度 ≥ 7", round(body_c, 2), 7.0, ok=body_c >= 7.0)
    expect("三级文字对比度 ≥ 3", round(title_c, 2), 3.0, ok=title_c >= 3.0)
    out.append(f"  正文 {body_c:.1f}:1 · 标题 {title_c:.1f}:1 · 面板 {me['filesWidth']}×{me['headHeight']} · 圆角 {me['filesRadius']}")
    return fails


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-shot", action="store_true")
    args = ap.parse_args()

    tok = json.loads(TOKENS.read_text(encoding="utf-8"))
    SHOTS.mkdir(exist_ok=True)
    base = PROTO.as_uri()
    total_fail = 0
    lines: list[str] = []

    for skin, spec in tok["skins"].items():
        for theme in spec["themes"]:
            q = f"?audit=1&skin={skin}&theme={theme}&norestore=1&state=files-open"
            dom = run(base + q, "1440,900", dump=True)
            m = parse_audit(dom)
            head = f"[{skin}/{theme}] {spec['label']} · 宽窗 1440×900"
            lines.append(head)
            n = check(skin, theme, m, tok, lines)
            total_fail += n
            lines.append("  PASS" if n == 0 else f"  {n} 条不符")
            if not args.no_shot:
                for state, name in (("files-open", "files-open"), ("sess-open", "sess-open"),
                                    ("both-pinned", "both-pinned"), ("none", "collapsed")):
                    shot = SHOTS / f"{skin}-{theme}-{name}.png"
                    run(f"{base}?skin={skin}&theme={theme}&norestore=1&still=1&state={state}&shot={shot.as_posix()}", "1440,900", dump=False)

    # 固定展开：终端必须让出「面板宽 + 间距」，且会话面板占位后宽度等于令牌
    for skin in tok["skins"]:
        g = tok["skins"][skin]["geometry"]
        q = f"?audit=1&skin={skin}&theme=dark&norestore=1&state=none"
        m0 = parse_audit(run(base + q, "1440,900", dump=True))
        q = f"?audit=1&skin={skin}&theme=dark&norestore=1&state=files-pinned"
        m1 = parse_audit(run(base + q, "1440,900", dump=True))
        f = 0
        want = m0["measured"]["termBefore"] - tok["common"]["filesWidth"]
        got = m1["measured"]["termBefore"]
        if abs(got - want) > 2:
            f += 1
            lines.append(f"  ✗ 固定文件面板后终端宽度 {got} 不等于「折叠 {m0['measured']['termBefore']} − 面板 {tok['common']['filesWidth']}」")
        lines.append(f"[{skin}/dark] 文件面板固定展开 · " + ("PASS" if f == 0 else f"{f} 条不符"))
        total_fail += f

    # 窄窗：会话必须回 rail、pin 隐藏，文件面板仍然只能悬停
    for skin in tok["skins"]:
        q = f"?audit=1&skin={skin}&theme=dark&norestore=1&state=files-open"
        dom = run(base + q, "980,760", dump=True)
        m = parse_audit(dom)
        f = 0
        if m["measured"]["sessPinHidden"] is not True:
            f += 1
            lines.append("  ✗ 窄窗会话 pin 没隐藏")
        if m["measured"]["sessPinned"] != "false":
            f += 1
            lines.append("  ✗ 窄窗会话仍然占位")
        lines.append(f"[{skin}/dark] 窄窗 980×760 · " + ("PASS" if f == 0 else f"{f} 条不符"))
        total_fail += f
        if not args.no_shot:
            shot = SHOTS / f"{skin}-narrow-collapsed.png"
            run(f"{base}?skin={skin}&theme=dark&norestore=1&still=1&state=none&shot={shot.as_posix()}", "980,760", dump=False)

    print("\n".join(lines))
    print()
    groups = len(tok['skins']) * len(next(iter(tok['skins'].values()))['themes']) + 2 * len(tok['skins'])
    print(f"汇总：{groups} 组 · "
          f"{'全绿' if total_fail == 0 else str(total_fail) + ' 条不符'}")
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
