# -*- coding: utf-8 -*-
"""皮肤注册值自检：hig.spec.json（唯一事实源）↔ ui/skins/*.css 的实际取值。

为什么要有它：e2e 的几何断言已经不写字面量了，改读 spec；若 CSS 悄悄偏离 spec，
断言会因为「spec 说 32、界面给了 36」而红，但那次红会被误读成功能坏了。
这个脚本把「spec 与 CSS 不一致」单独拎出来，红在哪一处一眼可见。

用法：python scripts/skin_spec_check.py [--json out.json]
退出码 0 = 全一致。
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SPEC = os.path.join(ROOT, "ui", "skins", "hig.spec.json")
CSS = os.path.join(ROOT, "ui", "skins", "hig.css")

# 选择器 → spec 键（该选择器的 height 必须等于注册值）
SELECTORS = {
    ".tab": "tab",
    ".seg": "seg",
    ".seg button": "segBtn",
    ".chip": "chip",
    ".cmdbar": "cmdbar",
    ".menu button": "menuItem",
    ".list li": "row",
    ".list li::before": "listBand",
    ".p-item": "row",
    ".q-row": "qRow",
    ".cmp-head": "tableHead",
    ".cmp-row": "tableRow",
    ".set-nav-item": "setNav",
    ".site-tab": "segBtn",
    ".p-tabs": "seg",
    ".p-tabs button": "segBtn",
    ".input-group": "gateField",
    ".icon-btn": "h",
    ".field input": "h",
}
# CSS 变量 → spec 键
TOKENS = {"--bar-h": "bar", "--h": "h", "--h-sm": "hSm", "--h-lg": "hLg"}

# 弹窗宽度 → spec 键。宽度此前是散在 CSS 里的字面量（416/420/460/520/560/600/620/720），
# 换版本时最容易悄悄漂的一处；这里按选择器把每一档钉到注册值上。
WIDTHS = {
    ".modal": "modalW",
    ".modal-wide": "modalWide",
    ".modal-set": "modalSet",
    ".modal-name": "modalName",
    ".modal-sync": "modalSync",
    ".modal-perm": "modalPerm",
    ".modal-editor": "modalEditor",
    ".modal-cmp": "modalCmp",
    ".modal-mask": "modalMask",
    ".pane-grip": "paneGrip",
}

# 终端那层的内衬与边界：工作区减重后靠「没有盒子」省面积，这两组值一旦漂回去，
# 第一行字前的固定开销会悄悄长回去（B1 前是 margin 12 + padding 10/12 + 1px 边 = 23）。
PADS = {".term-holder": ("termPadY", "termPadX")}
BORDERS = {".term-holder": ("border", "termBorder")}

# Windows 标题栏三钮（Windows 11 口径）：命中区 46×44 贴住窗口右上角、图形 10×10 1px 细线。
# 这组数不是「看着差不多就行」——命中区缩回 36、图形涨到 15px，鼠标一碰就露馅成自绘按钮，
# 所以在静态门禁钉死；装机上的实际读数另见 workarea_check.py 的 A53。
WIN = {"--win-btn": "winBtn", "--win-btn-h": "winBtnH", "--win-icon": "winIcon"}

# 版面节奏：这些选择器的「块级」间距决定分区的呼吸，值必须落在 spec.spacingScale 上。
# 只管块级（margin / 容器 padding / 元素 gap）；按钮与输入框的水平内距、徽标内距、
# 灯组 9px 这类光学值不进这张表，各自的理由写在 docs/DEVIATIONS.md。
RHYTHM = {
    ".brandline": "margin",
    ".gate .muted": "margin",
    ".list-head": "margin",
    ".field": "margin-bottom",
    ".set-note": "margin",
    ".set-nav-group": "margin",
    ".site-tabs": "margin",
    ".p-tabs": "margin",
    ".p-group": "padding",
    ".q-main": "padding-bottom",
    ".bar-sess": "gap",
    ".alert-row": "padding",
    ".alert-more": "padding",
    ".alias-empty": "padding",
    ".alias-group": "padding",
    ".twin-off-list": "padding",
    ".upd-freq": "padding",
    "#fwd-list .p-empty": "padding",
}


def strip_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def block(css, sel):
    """取选择器块的声明体；只认行首那种精确写法（`.seg {`、`.seg button {`）。

    允许行首缩进：`@media (min-width: …)` 里的规则本来就缩两格，断点内的门厅规则只有这种写法。
    """
    m = re.search(r"(?m)^[ \t]*" + re.escape(sel) + r"\s*\{([^}]*)\}", css)
    return m.group(1) if m else None


def last_height(body):
    """同一块里 height 可能写了多次，以最后一次为准（浏览器也是这么算的）。"""
    hs = re.findall(r"(?<![\w-])height:\s*([^;]+);", body)
    return hs[-1].strip() if hs else None


def px(v):
    m = re.match(r"^(-?\d+(?:\.\d+)?)px$", (v or "").strip())
    return float(m.group(1)) if m else None


def last_decl(body, prop):
    """同一块里同一属性可能写了多次，以最后一次为准（浏览器也是这么算的）。

    `max-width` 不算 `width`：正则前面挡住带连字符的写法。
    """
    hits = re.findall(r"(?<![\w-])" + re.escape(prop) + r":\s*([^;]+);", body or "")
    return hits[-1].strip() if hits else None


def resolve(v, root):
    """height 写成 var(--h) 时，回到 :root 里取令牌的实际 px。"""
    m = re.match(r"var\((--[\w-]+)\)", (v or "").strip())
    if not m:
        return v
    t = re.search(re.escape(m.group(1)) + r"\s*:\s*([^;]+);", root)
    return t.group(1) if t else v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    a = ap.parse_args()

    spec = json.load(open(SPEC, encoding="utf-8"))
    css = strip_comments(open(CSS, encoding="utf-8").read())

    rows, bad = [], 0
    # 令牌
    root = re.search(r"(?m)^:root\s*\{([^}]*)\}", css)
    rb = root.group(1) if root else ""
    for tok, key in TOKENS.items():
        m = re.search(re.escape(tok) + r"\s*:\s*([^;]+);", rb)
        got = px(m.group(1)) if m else None
        ok = got == float(spec[key])
        rows.append(("令牌 " + tok, key, spec[key], got, ok))
        bad += 0 if ok else 1
    # 选择器
    for sel, key in SELECTORS.items():
        body = block(css, sel)
        got = last_height(body) if body else None
        got = resolve(got, rb)
        num = px(got)
        ok = (num == float(spec[key])) if num is not None else False
        rows.append((sel, key, spec[key], got, ok))
        bad += 0 if ok else 1

    # 弹窗宽度：每一档都从 spec 取，CSS 只允许写注册值
    for sel, key in WIDTHS.items():
        body = block(css, sel)
        got = last_decl(body, "width")
        num = px(got)
        ok = (num == float(spec[key])) if num is not None else False
        rows.append(("宽度 " + sel, key, spec[key], got or "缺失", ok))
        bad += 0 if ok else 1

    # 高亮带自己也要对得上：高度与垂直内缩用的必须是同一个注册值，
    # 否则「视觉 24 + 热区 32」会悄悄退化成「带子 26、行 32」（文字会压到带子边）。
    band = block(css, ".list li::before")
    m = re.search(r"top:\s*calc\(\(100%\s*-\s*(\d+(?:\.\d+)?)px\)\s*/\s*2\)", band or "")
    got = (m.group(1) + "px") if m else None
    ok = got is not None and px(got) == float(spec["listBand"])
    rows.append((".list li::before 内缩", "listBand", spec["listBand"], got, ok))
    bad += 0 if ok else 1

    # 窗口三钮（Windows 支）：命中区与图形尺寸只许写注册值。
    # 注意 `:root[data-os="windows"]` 在皮肤里有**两块**（一块是字体栈、一块是三钮令牌），
    # 只取第一块会让三钮永远读不到值——2026-12-28 实测这一条就是这样长期红着，
    # 所以这里把所有同名块拼起来再取值。
    wm = re.finditer(r'(?m)^[ \t]*:root\[data-os="windows"\]\s*\{([^}]*)\}', css)
    wb = "".join(m.group(1) for m in wm)
    for tok, key in WIN.items():
        t = re.search(re.escape(tok) + r"\s*:\s*([^;]+);", wb)
        got = px(t.group(1)) if t else None
        ok = got == float(spec[key])
        rows.append(("窗口三钮 " + tok, key, spec[key], got, ok))
        bad += 0 if ok else 1

    # 版面节奏：块级间距必须在注册的刻度上，否则 14/18/22/26 这类半格值会一点点把版面拉散
    scale = [float(v) for v in spec["spacingScale"]]
    for sel, prop in RHYTHM.items():
        body = block(css, sel)
        m = re.search(r"(?<![\w-])" + re.escape(prop) + r":\s*([^;]+);", body or "")
        val = m.group(1).strip() if m else None
        nums = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)px", val or "")]
        off = [n for n in nums if n not in scale]
        ok = bool(nums) and not off
        rows.append((sel + " " + prop, "spacingScale",
                     "/".join(str(int(v)) for v in scale[-4:]) + "…",
                     val if val else "缺失", ok))
        bad += 0 if ok else 1

    # 分段控件当页签时不能被 flex 列拉满（拉满后两个词的轨道能横跨整张面板）
    body = block(css, ".p-tabs")
    m = re.search(r"align-self:\s*([^;]+);", body or "")
    got = m.group(1).strip() if m else None
    ok = got == spec["segTabsAlign"]
    rows.append((".p-tabs align-self", "segTabsAlign", spec["segTabsAlign"], got or "缺失", ok))
    bad += 0 if ok else 1

    # 终端内衬：padding 两值时取「上下 / 左右」，四值时取「上下 / 左右」两两合并
    for sel, (ky, kx) in PADS.items():
        body = block(css, sel)
        raw = last_decl(body, "padding")
        vals = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)px", raw or "")]
        got = None
        if len(vals) == 2:
            got = (vals[0], vals[1])
        elif len(vals) == 4:
            got = (vals[0], vals[1])
        elif len(vals) == 1:
            got = (vals[0], vals[0])
        want = (float(spec[ky]), float(spec[kx]))
        ok = got == want
        rows.append(("内衬 " + sel, "%s/%s" % (ky, kx), "%g/%g" % want,
                     "%g/%g" % got if got else "缺失", ok))
        bad += 0 if ok else 1

    # 边界：工作区的盒子必须没有边（0 = 不画线），画了就是盒子回来了
    for sel, (prop, key) in BORDERS.items():
        body = block(css, sel)
        raw = last_decl(body, prop)
        m = re.match(r"^(\d+(?:\.\d+)?)(?:px)?\b", (raw or "").strip())
        got = float(m.group(1)) if m else None
        ok = got == float(spec[key])
        rows.append(("边界 " + sel, key, spec[key], (raw or "缺失"), ok))
        bad += 0 if ok else 1

    # 门厅宽窗（T15）：断点、内容宽与两栏缝都只许取注册值，否则「宽屏并两栏」会悄悄缩回单列
    gate = spec.get("gate") or {}
    body = block(css, ".gate.has-recent .gate-inner")
    got = last_decl(body, "width")
    ok = px(got) == float(gate.get("wide", -1))
    rows.append(("门厅宽窗 .gate-inner", "gate.wide", gate.get("wide"), got or "缺失", ok))
    bad += 0 if ok else 1
    got = last_decl(body, "column-gap")
    ok = px(got) == float(gate.get("gutter", -1))
    rows.append(("门厅两栏缝 column-gap", "gate.gutter", gate.get("gutter"), got or "缺失", ok))
    bad += 0 if ok else 1
    m = re.search(r"@media \(min-width:\s*(\d+(?:\.\d+)?)px\)\s*\{\s*\.gate\.has-recent", css)
    got = (m.group(1) + "px") if m else "缺失"
    ok = m is not None and px(got) == float(gate.get("break", -1))
    rows.append(("门厅断点 @media", "gate.break", gate.get("break"), got, ok))
    bad += 0 if ok else 1

    for sel, key, want, got, ok in rows:
        print("%-18s %-10s 注册 %-5s CSS %-10s %s" % (sel, key, want, got, "OK" if ok else "MISMATCH"))
    print("\n%d 项，%d 项不一致" % (len(rows), bad))

    if a.json:
        json.dump({"ok": bad == 0,
                   "rows": [{"target": s, "key": k, "spec": w, "css": g, "ok": o}
                            for s, k, w, g, o in rows]},
                  open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
