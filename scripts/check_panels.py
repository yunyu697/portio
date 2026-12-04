"""面板几何验收（v6 单元素变宽）：几何期望值全部从 SPEC-v6.md §3.1 读，不手写、也不从被检文件读。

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
SPEC = ROOT / "docs" / "design" / "panels-v4" / "SPEC-v6.md"
SKINS = ("hig", "fluent", "m3", "ant")
STATES = ("collapsed", "armed", "sess", "pinned", "armed-files", "files")
EPS = 0.5

TOKEN_RE = re.compile(r"--([a-z0-9-]+)\s*:\s*([^;{}]+);")


def alpha_of(css_color) -> float:
    """从 computed color 里取 alpha。Chrome 对 color-mix 会给 `color(srgb r g b / a)`，
    对普通写法则给 `rgba(r, g, b, a)`；两种都要认。"""
    c = (css_color or "").strip()
    if not c:
        return 0.0
    if c.startswith("rgba"):
        return float(c.rsplit(",", 1)[1].rstrip(") "))
    if "/" in c:
        return float(c.rsplit("/", 1)[1].rstrip(") "))
    return 1.0


def read_tokens() -> dict[str, dict[str, float]]:
    """几何期望值来自 docs/design/panels-v4/SPEC-v6.md §3.1（唯一真值源）。

    DT-32 的教训：以前这里直接解析被检文件 ui/tokens.css，把 --panel-rail 改坏它照样全绿。
    现在规范表是期望，tokens.css 是实况，两边对不上就红。
    不透明度（--cue-armed / --cue-open）不是几何量，规范表也没有，仍从主题令牌读。
    """
    from check_panels_spec import read_spec_table

    spec = read_spec_table(str(SPEC))

    def num(name: str, skin: str) -> float:
        row = spec.get(name)
        if not row:
            raise SystemExit(f"SPEC §3.1 缺行：{name}")
        raw = row[skin].replace("`", "").strip()
        if raw.endswith("px"):
            raw = raw[:-2]
        try:
            return float(raw)
        except ValueError:
            raise SystemExit(f"SPEC §3.1 的 {name}/{skin} 不是数值：{row[skin]!r}")

    # 不透明度：仍是主题令牌的取值（.95 / 1 这类），只读这两个
    css = TOKENS.read_text(encoding="utf-8")
    blocks: list[tuple[str, str]] = []
    for m in re.finditer(r"(html(?:\[[^\]]+\])*)\s*\{([^}]*)\}", css):
        blocks.append((m.group(1), m.group(2)))

    out: dict[str, dict[str, float]] = {}
    for skin in SKINS:
        env: dict[str, float] = {
            "panel-rail": num("--rail", skin),
            "panel-w-sess": num("--side-w", skin),
            "panel-w-files": num("--files-w", skin),
            "files-rail": num("--files-rail-w", skin),
            "cue-box": num("--cue-w", skin) + num("--cue-glow", skin),
            "panel-gutter": num("--gap", skin),
            "panel-radius": num("--r-card", skin),
            "pad-x": num("--pad-x", skin),
            "inset-row": num("--inset-row", skin),
            "cmdbar": num("--cmdbar", skin),
            "appbar-h": num("--appbar-h", skin),
            "windowbar-h": num("--windowbar-h", skin),
            "tab-h": num("--tab-h", skin),
            "tab-r": num("--tab-r", skin),
            "ctxbar-h": num("--ctxbar-h", skin),
            "panehead-h": num("--panehead-h", skin),
            "split-gap": num("--split-gap", skin),
            "pane-r": num("--pane-r", skin),
            "pane-r-b": num("--pane-r-b", skin),
            "pane-edge": num("--pane-edge", skin),
            "pane-inset": num("--pane-inset", skin),
            "panehead-line": num("--panehead-line", skin),
            "splitter-w": num("--splitter-w", skin),
        }
        for sel, body in blocks:
            if sel == "html" or sel == f'html[data-skin="{skin}"]':
                for k, v in TOKEN_RE.findall(body):
                    if k in ("cue-armed", "cue-open"):
                        try:
                            env[k] = float(v.strip())
                        except ValueError:
                            pass
        for need in ("cue-armed", "cue-open"):
            if need not in env:
                raise SystemExit(f"{skin} 的 --{need} 读不到")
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

    # ==== 标题区层数：结构差异必须被断言，否则四套同构也能全绿 ====
    # Fluent 2 的标题区是两层（标题行 + 命令栏），其余三套只有一行、命令区 display:contents。
    # 期望值全部由 --cmdbar 与实测矩形推出来，不写死像素。
    cb = tk["cmdbar"]
    tb0, cc, wctl = m["titlebar"], m["cmd"], m["winCtl"]
    # 标题区三件套：总高、页签高、页签圆角——三套皮肤在这三个数上必须各按自己的规范。
    want("标题区高 = --appbar-h", tb0[3], tk["appbar-h"])
    want("页签高 = --tab-h", m["tab1"][3], tk["tab-h"])
    want("页签圆角 = --tab-r", m["tab1R"], tk["tab-r"])
    # 摆位也是结构：HIG 页签从工具栏左缘起排（macOS 工具栏控件贴左边），Ant 压到页头底边（下划线页签）。
    skin5 = (tag or state).split("/")[0]
    if skin5 == "hig":
        want("HIG 页签贴工具栏左缘 + 14", m["tabs"][0], 14, 1)
    if skin5 == "ant":
        # 页头自带 1px 下边框，页签贴在内容盒底边，所以允许 1px 差
        want("Ant 页签贴页头底边", m["tabs"][1] + m["tabs"][3], tb0[1] + tb0[3], 1)
    # ==== 面板头：四套的高度与动作形态各不相同（HIG 极简 28 / Fluent 命令条 28 / M3 40 圆形 / Ant 页签式 40）====
    ph = m["ph"]
    want("面板头高 = --panehead-h", ph[3], tk["panehead-h"])
    if skin5 == "hig":
        want("HIG 面板头动作 24", (m["phIcon"][2], m["phIcon"][3]), (24, 24))
        want("HIG 面板头不画 header rule", m["phBorder"], 0)
    if skin5 == "fluent":
        want("Fluent 面板头动作 28", (m["phIcon"][2], m["phIcon"][3]), (28, 28))
        want("Fluent 命令条有下边框", m["phBorder"], 1)
    if skin5 == "m3":
        want("M3 面板头动作 36", (m["phIcon"][2], m["phIcon"][3]), (36, 36))
        want("M3 面板头无下边框", m["phBorder"], 0)
    if skin5 == "ant":
        want("Ant 标题带 2px 下划线", m["phLblBorder"], 2)
        want("Ant 标题占满面板头", abs(m["phLbl"][3] - (ph[3] - 1)) <= 1, True)
    # ==== 双栏容器：连续面（HIG/Fluent）/ 独立卡（M3）/ 边框盒（Ant）三种容器语义 ====
    two_col = m["ds"].get("filesPinned") == "true" or m["ds"].get("filesOpen") == "true"
    if two_col:
        want("双栏缝隙 = --split-gap", m["splitGap"], tk["split-gap"], 1)
    else:
        # 单栏：HIG/Fluent/Ant 终端铺满；M3 收起态的把手条还在，终端照旧让一份 gutter
        want("单栏模式终端让位 = M3 保 gutter / 其余 0", m["splitGap"], tk["panel-gutter"] if skin5 == "m3" else 0)
    want("卡面圆角 = --pane-r", m["paneR"][0], tk["pane-r"])
    want("卡面下角 = --pane-r-b", m["paneR"][1], tk["pane-r-b"])
    want("卡面描边 = --pane-edge", m["paneEdge"], tk["pane-edge"])
    want("卡内缩进（纵向）= --pane-inset", m["paneInset"], tk["pane-inset"])
    want("分隔子宽 = --splitter-w", m["splitterW"], tk["splitter-w"])
    want("面板头下边线 = --panehead-line", m["phBorder"], tk["panehead-line"], 0.5)
    if skin5 == "hig":
        if two_col:
            want("HIG 两栏贴死无缝", m["splitGap"], 0)
        want("HIG 无卡面无圆角", m["paneR"], [0, 0])
        want("HIG 不描边", m["paneEdge"], 0)
        want("HIG 用一条 1px 发丝分隔", m["splitterW"], 1)
        want("HIG 会话栏靠线分隔", m["sideEdge"], 1)
    if skin5 == "fluent":
        if two_col:
            want("Fluent 连续面无缝隙", m["splitGap"], 0)
        want("Fluent 只圆上两角 4", m["paneR"], [4, 0])
        want("Fluent 不描边", m["paneEdge"], 0)
        want("Fluent 1px 发丝分隔", m["splitterW"], 1)
    if skin5 == "m3":
        if two_col:
            want("M3 两块卡之间 12", m["splitGap"], 12)
        want("M3 四角全圆 12", m["paneR"], [12, 12])
        want("M3 不描边", m["paneEdge"], 0)
        want("M3 卡头自卡顶下沉 8", m["paneInset"], 8)
        want("M3 平时不画分隔线", m["splitterW"], 0)
        want("M3 会话栏不用线条", m["sideEdge"], 0)
    if skin5 == "ant":
        if two_col:
            want("Ant 边框盒缝隙 8", m["splitGap"], 8)
        want("Ant 直角不圆", m["paneR"], [0, 0])
        want("Ant 四边 1px 描边", m["paneEdge"], 1)
        want("Ant 4px 常显分隔手柄", m["splitterW"], 4)
        want("Ant 会话栏 1px 线", m["sideEdge"], 1)

    # ==== 内容区工具条：四套不是同一根 bar（HIG 平滑条 / Fluent CommandBar / M3 56 图标条 / Ant PageHeader）====
    sb = m["stageBar"]
    want("内容区工具条高 = --ctxbar-h", sb[3], tk["ctxbar-h"])
    if skin5 == "hig":
        want("HIG 标题在段控之前", m["sbTitle"][0] < m["sbSeg"][0], True)
        want("HIG 段控在动作之前", m["sbSeg"][0] < m["sbTools"][0], True)
        want("HIG 只留一条 hairline", m["sbBorder"], 1)
        want("HIG 不画竖分隔线", m["sbDivDisp"], "none")
    if skin5 == "fluent":
        want("Fluent 标题最左", m["sbTitle"][0] < m["sbTools"][0], True)
        want("Fluent 命令按钮在段控之前", m["sbTools"][0] < m["sbSeg"][0], True)
        want("Fluent 命令栏有下边框", m["sbBorder"], 1)
        want("Fluent 段控推到最右", abs((m["sbSeg"][0] + m["sbSeg"][2]) - (sb[0] + sb[2])) <= 14, True)
    if skin5 == "m3":
        want("M3 动作宽 40（触控下限）", m["tool1"][2], 40)
        want("M3 动作高 40（触控下限）", m["tool1"][3], 40)
        want("M3 动作不写文字", m["toolLbl"][2], 0)
        want("M3 工具条不画下边框", m["sbBorder"], 0)
    if skin5 == "ant":
        want("Ant 画竖分隔线", m["sbDivDisp"], "block")
        want("Ant 分隔线宽 1", m["sbDiv"][2], 1)
        want("Ant 分隔线紧跟标题", m["sbDiv"][0] > m["sbTitle"][0], True)
        want("Ant 段控压在最右", m["sbSeg"][0] > m["sbTools"][0], True)
    if cb > 0:
        rows = [v for v in m["titleRows"].split() if v not in ("none", "")]
        want("标题区两行", len(rows), 2)
        want("命令栏是独立一行", m["cmdDisplay"], "flex")
        want("命令栏高 = --cmdbar", cc[3], cb)
        want("命令栏贴标题区底边", cc[1] + cc[3], tb0[1] + tb0[3])
        want("命令栏整宽", cc[2], tb0[2])
        want("窗口按钮仍在第一行", wctl[1] + wctl[3] <= cc[1], True)
    else:
        want("没有命令栏这一层", m["cmdDisplay"], "contents")
        # 标题区层数按 --windowbar-h 判：HIG 是「标题带 + 窗口工具栏」两层，其余三套仍一层。
        rows = [v for v in m["titleRows"].split() if v not in ("none", "")]
        wb = tk["windowbar-h"]
        if wb > 0:
            sz = [float(v.rstrip("px")) for v in rows]
            want("HIG 标题区两层", len(rows), 2)
            want("窗口工具栏层 = --windowbar-h", sz[1] if len(sz) > 1 else -1, wb)
            want("标题带层 = 总高 − 窗口工具栏", sz[0] if sz else -1, tk["appbar-h"] - wb)
            want("页签垂直居中于窗口工具栏层",
                 m["tabs"][1], tb0[1] + tk["appbar-h"] - wb + (wb - m["tabs"][3]) / 2, 1)
        else:
            want("标题区单行", m["titleRows"] in ("none", ""), True)
        want("命令区不占位", cc[2], 0)

    # 右热区必须真的贴窗口右缘（右边还有 --panel-gutter 的卡片外边距，right:0 会留死带）
    want("右热区贴窗口右缘", m["hzFiles"][0] + m["hzFiles"][2], m["vw"])
    want("右热区够厚", m["hzFiles"][2] >= tk["cue-box"], True)

    # ==== 右侧不许再长出空白带（用户反复指的那条）====
    # 折叠态右栏零宽：终端右缘应当只让出 --gap 一份，跟左侧（轨 + --gap）对称；让两份就是 24px 死带。
    # 展开态右栏占列：面板右缘同样只让 --gap，终端与面板之间也正好 --gap。
    gap = tk["panel-gutter"]
    term_right = m["term"][0] + m["term"][2]
    files_shown = m["ds"].get("filesPinned") == "true" or m["ds"].get("filesOpen") == "true"
    want("终端左缘 = 左栏右缘 + --gap", m["term"][0] - (s[0] + s[2]), gap)
    # 圆角只有一条规则：**有间隙的角才圆，贴死的边一律直角**。
    # 左栏从窗口左边长出来、上下贴边 → 四角全直角；
    # 终端与文件栏是内容区的卡片，上方是工具栏、外侧有 --gap → 上两角 = --panel-radius，
    # 底边贴着状态栏（0 间隙）→ 下两角必须是 0，否则圆角悬空成「一尖一圆」。
    # 四刀的圆角不再由「有没有间隙」推，而是各套自己的 --pane-r / --pane-r-b：
    # HIG 0/0、Fluent 4/0（只圆上）、M3 12/12（独立卡四角）、Ant 0/0（直角盒）。
    prer = tk["pane-r"]
    prer_b = tk["pane-r-b"]
    want("左栏四角 = 0（贴窗口三边）", m["rSide"], [0, 0, 0, 0])
    want("终端上两角 = --pane-r", [m["rTerm"][0], m["rTerm"][1]], [round(prer), round(prer)])
    want("终端底两角 = --pane-r-b", [m["rTerm"][2], m["rTerm"][3]], [round(prer_b), round(prer_b)])
    if files_shown:
        want("右栏上两角 = --pane-r", [m["rFiles"][0], m["rFiles"][1]], [round(prer), round(prer)])
        want("右栏底两角 = --pane-r-b", [m["rFiles"][2], m["rFiles"][3]], [round(prer_b), round(prer_b)])
    want("终端底边与状态栏间隙 = 0（圆角规则的前提）", m["gapTermBottom"], 0)
    if files_shown:
        want("展开态右栏右缘贴窗口右边距", m["vw"] - (sf[0] + sf[2]), gap)
        want("终端与右栏之间 = --split-gap", sf[0] - term_right, tk["split-gap"], 1)
    else:
        # 收起态右栏宽 = --files-rail-w（HIG/Fluent/Ant 为 0 整条消失；M3 为 68 的把手条）。
        # 终端右缘据此让位：窗口右 − gap − 收起宽，两侧仍对称。
        # 变量名不能叫 rail：函数作用域里会遮蔽上面那句 rail = tk["panel-rail"]，把左轨断言一起带偏。
        f_rail = tk["files-rail"]
        # 右栏还在占位时，窗口右到终端右缘 = 右边距(gap) + 收起宽 + 中缝(gap)。
        # 收起宽为 0 时右栏整条消失，中缝也不存在，只剩右边距。
        span = gap + f_rail + (gap if f_rail else 0)
        want("收起态终端右缘 = 窗口右 − gap − 收起宽", m["vw"] - term_right, span)
        if f_rail:
            want("收起态右栏宽 = --files-rail-w", sf[2], f_rail)
            want("收起态右栏右缘贴窗口右边距", m["vw"] - (sf[0] + sf[2]), gap)

    # 提示线本体尺寸 = --cue-box（线芯 + 单侧光晕），所有态都一样
    want("cue 宽 = --cue-box", cs[2], box)
    want("cue 高铺满", cs[3] > 0, True)

    # ==== 头部那颗 + 是同一元素、两种宽（SPEC-v6.3）====
    # 折叠：方块在 --panel-rail 里水平居中；展开：整行入口，左右各让 --pad-x。
    # 两态的 top 必须一样——它就是同一个按钮在原地变宽，不是换了一个按钮。
    nb = m["newBtn"]
    padx = tk["pad-x"]
    want("+ 上沿：两态都从栏内边距开始", nb[1] - s[1], padx)
    if state in ("collapsed",):
        want("折叠态 + 水平居中于图标列", nb[0] + nb[2] / 2, rail / 2)
        want("折叠态 + 不显示文字", m["newBtnLblOp"], 0)
        # 40 宽的方块里文字仍占位，图标必须锁住宽度，否则被 flex 收成 0（v6.3 回归）
        want("折叠态 + 图标没被文字挤扁", m["newBtnIcon"][2] >= 12, True)
    if state in ("sess",):
        want("展开态 + 左缘 = --pad-x", nb[0] - s[0], padx)
        want("展开态 + 右缘 = 栏右缘 - --pad-x", s[0] + s[2] - (nb[0] + nb[2]), padx)
        want("展开态 + 显示文字", m["newBtnLblOp"], 1)
        want("会话标题在 + 之下（不再和它抢第一行）", m["head"][1] > nb[1] + nb[3], True)
        # v6.4：图标列收起后，标题与 + 共用同一条文字线（都在面板内距里）
        want("标题文字线 = 面板左缘 + pad-x + inset-row", m["headText"][0] - s[0], padx + tk["inset-row"])

    # 不常驻：折叠 / pin 两侧都必须灭
    # ==== 面板 v6：折叠 = 这根栏本身窄到 48；展开 = 同一元素变宽（SPEC-v6.1 P-15）====
    if state in ("collapsed",):
        want("左提示线不常驻", m["cueSessOp"], 0)
        want("右提示线不常驻", m["cueFilesOp"], 0)
        want("折叠左列 = --panel-rail", m["cols"][0], rail)
        want("折叠面板宽 = --panel-rail（不再归 0）", s[2], rail)
        want("折叠右栏宽 = --files-rail-w", sf[2], tk["files-rail"])
        want("图标轨可见", m["railDisplay"], "flex")
        want("轨宽 = --panel-rail", m["rail"][2], rail)
        want("终端从轨之后起", m["stage"][0], rail)
        # v6.5：缩略格是「格」，不是一列裸字（SPEC §6.4 / P-16）
        tb = m.get("tileBg") or {}
        want("缩略格有常驻底块（alpha ≥ 0.03）", alpha_of(tb.get("bg")) >= 0.03, True)
        want("缩略格底块钳在轨内（≤ rail - 4）", tb.get("w", 999) <= rail - 4, True)
        # v6.5 P-17：格内只许有字形，v5 的轨内主机名标签会横着压到终端
        tkg = m.get("tileKids") or {}
        kids = tkg.get("kids") or []
        want("缩略格子元素只有字形", kids, ["tile-glyph"])
        want("缩略格内无横向溢出", tkg.get("over", 999) <= 0, True)

    if state == "armed":
        want("armed 左提示线 = --cue-armed", m["cueSessOp"], tk["cue-armed"])
        want("armed 右提示线灭", m["cueFilesOp"], 0)
        want("armed 线芯贴轨外缘", cs[0], rail)
        want("armed 面板仍是轨宽", s[2], rail)

    if state == "sess":
        want("浮出面板从 x=0 起（轨在栏内，不位移）", s[0], 0)
        want("浮出面板宽 = --panel-w-sess", s[2], ws)
        # "同一块"：轨与面板同一个矩形起点与高度，不是并排两块
        want("轨与面板同一个 x", m["rail"][0], s[0])
        want("轨与面板同一条上沿", m["rail"][1], s[1])
        want("轨与面板同一条下沿", m["rail"][3], s[3])
        want("轨常驻可见（v6 不再隐去）", m["railOp"], 1)
        want("图标列收窄到 0：缩略被完整列表取代（v6.4）", m["rail"][2], 0)
        want("图标列不靠隐形退出（opacity 仍 1，纯宽度裁）", m["railOp"], 1)
        want("浮出态提示线 = --cue-open", m["cueSessOp"], tk["cue-open"])
        want("线芯贴面板外缘", cs[0], s[0] + s[2])
        want("提示线整块在面板之外", cs[0] >= s[0] + s[2] - EPS, True)
        want("提示线与面板同高", cs[3], s[3])

    if state == "pinned":
        want("pin 后左列 = --panel-w-sess（栏即面板）", m["cols"][0], ws)
        want("pin 后图标列同样收窄到 0", m["rail"][2], 0)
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
