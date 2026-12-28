#!/usr/bin/env python3
"""控件尺寸与间距栅格门禁（A63）：间距只许偶数格、同类控件的尺必须同源、圆角与令牌同值就得用令牌。

为什么要有这一条：A60 管颜色去哪取，A61 管令牌名真假，A62 管元素有没有被条款盖到，
但**「这个数该是多少」没人管**——于是输入框高度散在 24 / 26 / 28 三处、`.find` 里的输入框
比旁边同排的控件矮 4px 还大一号字、`.btn-sm` 的小字比 `.btn` 还大。这些都不是「某处写错」，
而是**同一件事没有一个统一的尺**，只有真机盯才能发现。

判据分三半：

1. **间距栅格**：`padding*` / `margin*` / `gap*` 的裸像素值必须是 0、1（发丝线与微调）或偶数；
   奇数（3 / 5 / 7 / 9 / 11 …）一律算破格，除非就地写 `scale-ok: 理由`（理由 ≥4 字，
   写在同行或紧接的上一行注释里）。
2. **控件尺寸族**：`docs/design-spec.md` §7 那张表登记了「按钮 / 图标钮 / 输入」三族，
   每族写明成员选择器与允许的高度、字号档位。核三件事：
   - 每个成员选择器在 CSS 里真有规则（登记了却没有 = 表过期）；
   - 成员的**有效值**（同一规则内后写的盖先写的）落在允许档位里；
   - 标了「同尺」的族，成员高度必须全部跟密度令牌走（`var(--h)` 或 `var(--h) - 2`），
     不许再写死像素——写死的那一个，换密度时就会自己掉队。
   另外反着核一遍：表里写进允许档位的每个值，至少得有一个成员真在用（防「先随手写一张档位表」）。
3. **圆角同源**：`border-radius` 的裸像素值如果**等于某个 `--r-*` 令牌的值**，必须写成 `var()`——
   同值不同源，改令牌那天它不掉队；剩下的只认光学小档 1 / 2 / 4 / 8、胶囊 100、圈 50%、0，
   以及「对令牌做有限位移」的 `calc(var(--r) + 2px)`。
4. **字号分档**：常态只用两档——正文 13、说明 12（另有 11 微档、14 强调、16/20/23 标题）。
   12 只许挂在说明/元信息族身上（计数、时间、快捷键、表头、chip、注句），这一族的成员登记在
   `ui/skins/hig.spec.json` 的 `captionSelectors`；正文族的核心成员（`.list li`、`.field input`、
   `.btn`、`.fh`、`.f-size`、`#edit-text` …，登记在 `bodyCoreSelectors`）必须真在 13 档。
   两个方向都核：CSS 里写了 12 却不在清单里 → 红；清单里登记了却不在 CSS，或值不是 12 → 红。
   档位覆盖块 `[data-ui-size=…]` 不参与分档——那是整档缩放，不是把正文降级成注。

不核「多少像素好看」——那只有真机能定；这条只管「同类东西是不是同一个尺、同一个来源」。

用法：
    python scripts/check_ui_scale.py      # 0 = 合判据；1 = 破格；2 = 规范或界面文件不在
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = Path("docs") / "design-spec.md"
SPEC_JSON = Path("ui") / "skins" / "hig.spec.json"
SKINS = Path("ui") / "skins"
INDEX = Path("ui") / "index.html"
JS = Path("ui") / "main.js"
FAMILY_HEAD = "## 7."
ROWS_HEAD = "### 7.1"
DENSITIES = (None, "compact", "loose")
SPACE_PROPS = {
    "padding", "padding-top", "padding-right", "padding-bottom", "padding-left",
    "margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
    "gap", "row-gap", "column-gap",
}
MARK = re.compile(r"scale-ok\s*:\s*(.*?)\s*(?:\*/|$)")
MIN_REASON = 4
RADIUS_PROPS = {
    "border-radius",
    "border-top-left-radius", "border-top-right-radius",
    "border-bottom-left-radius", "border-bottom-right-radius",
}
# 圆角的光学小档：比最小令牌还小，靠肉眼看，不跟令牌走；胶囊与圈另有写法
RADIUS_OPTICAL = {"1", "2", "4", "8"}
RADIUS_PILL = "100px"
ROOT_BLOCK = re.compile(r":root\s*\{([^}]*)\}")
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
DECL = re.compile(r"([-a-zA-Z][-a-zA-Z0-9]*)\s*:\s*([^;]+)")
PX = re.compile(r"(-?\d+(?:\.\d+)?)px")
TOKEN = re.compile(r"var\(\s*(--[A-Za-z0-9_-]+)\s*\)")
CALC = re.compile(r"calc\(\s*var\(\s*(--[A-Za-z0-9_-]+)\s*\)\s*([-+])\s*(\d+(?:\.\d+)?)px\s*\)")
SHIFT = re.compile(r"^(--[A-Za-z0-9_-]+)\s*([-+])\s*(\d+(?:\.\d+)?)$")
INLINE_STYLE = re.compile(r"style=\"([^\"]*)\"")
JS_STYLE = re.compile(r"style\.([a-zA-Z]+)\s*=\s*['\"]([^'\"]+)['\"]")
TIER_SPLIT = re.compile(r"\s*/\s*")
MEMBER_SPLIT = re.compile(r"[、,]\s*")
SEL_IN_TICK = re.compile(r"`([^`]+)`")


def strip_comments(text: str):
    """去掉注释，但把每行的 scale-ok 理由留在旁边（按行号回看用）。"""
    lines = text.splitlines()
    keep = []
    for no, line in enumerate(lines, start=1):
        m = MARK.search(line)
        keep.append((no, m.group(1) if m else None))
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S), dict(keep)


def rules_of(css: str) -> dict:
    """选择器 → 该规则的有效声明（同一规则内后写的盖先写的）。"""
    out: dict[str, dict] = {}
    for m in RULE.finditer(css):
        sel = " ".join(m.group(1).split())
        eff = {}
        for d in DECL.finditer(m.group(2)):
            eff[d.group(1).strip().lower()] = " ".join(d.group(2).split())
        out.setdefault(sel, {}).update(eff)
    return out


def line_of(css_text: str, needle: str) -> int:
    for no, line in enumerate(css_text.splitlines(), start=1):
        if needle in line:
            return no
    return 0


def allowed_tiers(cell: str) -> set:
    """`22 / 28 / 36` → {"22","28","36"}；`--h / --h - 2` → {"--h","--h-2"}；`—` → 空集。"""
    cell = cell.strip()
    if cell in ("—", "-", "—（不核）", "不核"):
        return set()
    got = set()
    for part in TIER_SPLIT.split(cell):
        part = part.strip()
        if not part:
            continue
        part = part.replace("`", "")
        calc = CALC.search(part)
        token = TOKEN.search(part)
        shift = SHIFT.match(part)
        if calc:
            got.add(f"{calc.group(1)}{calc.group(2)}{int(float(calc.group(3)))}")
        elif token:
            got.add(token.group(1))
        elif shift:
            got.add(f"{shift.group(1)}{shift.group(2)}{int(float(shift.group(3)))}")
        else:
            got.add(part.replace("px", ""))
    return got


def shape_of(value: str):
    """把一个尺寸声明归一成可比较的形状 + 是否裸像素。"""
    calc = CALC.search(value)
    if calc:
        return f"{calc.group(1)}{calc.group(2)}{int(float(calc.group(3)))}", False
    token = TOKEN.search(value)
    if token:
        return token.group(1), False
    px = PX.search(value)
    if px:
        num = float(px.group(1))
        return (str(int(num)) if num == int(num) else str(num)), True
    return None, False


def family_rows(text: str):
    """取 §7 那张表：[(行号, [五格…])]。"""
    rows = []
    inside = False
    for no, line in enumerate(text.splitlines(), start=1):
        if line.startswith("## "):
            inside = line.startswith(FAMILY_HEAD)
            continue
        if line.startswith("### "):
            # §7 下面还有 §7.1（并排的行）等小节，各自有表，别串到这张
            inside = False
            continue
        if not inside or not line.lstrip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        if cells and cells[0] in ("族", ""):
            continue
        rows.append((no, cells))
    return rows


def pair_rows(text: str):
    """取 §7.1「并排的行」那张表：[(行号, [三格…])]。"""
    rows = []
    inside = False
    for no, line in enumerate(text.splitlines(), start=1):
        if line.startswith("## ") or line.startswith("### "):
            inside = line.startswith(ROWS_HEAD)
            if line.startswith("## "):
                inside = False
            continue
        if not inside or not line.lstrip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        if cells and cells[0] in ("族", ""):
            continue
        rows.append((no, cells))
    return rows


def selector_members(sel: str) -> list[str]:
    return [s.strip() for s in sel.split(",") if s.strip()]


def height_under(ordered, sel: str, density):
    """某个密度上下文下选择器的有效高度（同一条规则内后写盖先写，跨规则后写盖先写）。"""
    got = None
    for rule_sel, eff in ordered:
        parts = selector_members(rule_sel)
        hit = sel in parts
        if density:
            hit = hit or f':root[data-density="{density}"] {sel}' in parts
        if hit and "height" in eff:
            got = eff["height"]
    return got


def survey(root: Path = ROOT) -> dict:
    root = Path(root)
    spec = root / SPEC
    skins = root / SKINS
    if not spec.is_file() or not skins.is_dir():
        return {"error": "docs/design-spec.md 或 ui/skins/ 不在", "bad": [], "stat": {}}
    spec_text = spec.read_text(encoding="utf-8")
    bad: list[str] = []

    # ---------- 一、间距栅格 ----------
    space_sites = 0
    for css_path in sorted(skins.glob("*.css")):
        raw = css_path.read_text(encoding="utf-8")
        clean, marks = strip_comments(raw)
        for m in RULE.finditer(clean):
            sel = " ".join(m.group(1).split())
            need_line = line_of(raw, sel)
            eff = {}
            for d in DECL.finditer(m.group(2)):
                eff[d.group(1).strip().lower()] = " ".join(d.group(2).split())
            for prop, val in eff.items():
                if prop not in SPACE_PROPS:
                    continue
                for num in PX.findall(val):
                    space_sites += 1
                    v = float(num)
                    if v in (0.0, 1.0) or v % 2 == 0:
                        continue
                    reason = marks.get(need_line) or marks.get(need_line - 1)
                    if reason is not None and len(reason) >= MIN_REASON:
                        continue
                    bad.append(
                        f"{css_path.name}:{need_line} `{sel}` 的 {prop}: {val} 是奇数间距"
                        f"——改成偶数，或就地写 `scale-ok: 理由`"
                    )
    # 内联样式与脚本里改的间距
    for path, pattern in ((INDEX, INLINE_STYLE), (JS, None)):
        if not (root / path).is_file():
            continue
        text = (root / path).read_text(encoding="utf-8")
        if pattern:
            for m in pattern.finditer(text):
                body = m.group(1)
                for d in DECL.finditer(body):
                    if d.group(1).strip().lower() not in SPACE_PROPS:
                        continue
                    for num in PX.findall(d.group(2)):
                        space_sites += 1
                        v = float(num)
                        if v in (0.0, 1.0) or v % 2 == 0:
                            continue
                        no = text[: m.start()].count("\n") + 1
                        bad.append(f"{path}:{no} 内联 {d.group(1).strip()}: {d.group(2).strip()} 是奇数间距")
        else:
            for m in JS_STYLE.finditer(text):
                prop = re.sub(r"([A-Z])", lambda x: "-" + x.group(1).lower(), m.group(1))
                if prop not in SPACE_PROPS:
                    continue
                for num in PX.findall(m.group(2)):
                    space_sites += 1
                    v = float(num)
                    if v in (0.0, 1.0) or v % 2 == 0:
                        continue
                    no = text[: m.start()].count("\n") + 1
                    bad.append(f"{path}:{no} 脚本设的 {prop}: {m.group(2)} 是奇数间距")

    # ---------- 二、控件尺寸族 ----------
    rows = family_rows(spec_text)
    if not rows:
        bad.append("规范 §7 里没有控件尺寸族那张表（表头或节号改过？）")
    rule_map = {}
    clean_texts = []
    for css_path in sorted(skins.glob("*.css")):
        raw = css_path.read_text(encoding="utf-8")
        clean, marks = strip_comments(raw)
        clean_texts.append((css_path.name, clean, marks, raw))
        for sel, eff in rules_of(clean).items():
            rule_map.setdefault(sel, {}).update(eff)

    px_tok = px_tokens(clean_texts)

    families = 0
    members = 0
    for no, cells in rows:
        if len(cells) != 5:
            bad.append(f"§7 第 {no} 行：{len(cells)} 个格子，应为 5 个（族 / 成员 / 高度 / 字号 / 同尺）")
            continue
        name, member_cell, h_cell, f_cell, same = cells
        if not all((name, member_cell, h_cell)):
            bad.append(f"§7 第 {no} 行：族名、成员、允许高度不能空着")
            continue
        if same not in ("✓", "—", "✓ 同尺", "同尺"):
            bad.append(f"§7 第 {no} 行（{name}）：同尺列只认 ✓ 或 —")
        strict = same.startswith("✓")
        h_allowed = allowed_tiers(h_cell)
        f_allowed = allowed_tiers(f_cell)
        sels = [s for span in SEL_IN_TICK.findall(member_cell) for s in MEMBER_SPLIT.split(span) if s.strip()]
        if len(sels) < 2:
            bad.append(f"§7 第 {no} 行（{name}）：一族至少要登记两个成员，一个不叫族")
            continue
        families += 1
        used_h, used_f = set(), set()
        for sel in sels:
            sel = sel.strip()
            members += 1
            rule = rule_map.get(sel)
            if rule is None:
                bad.append(f"§7 第 {no} 行（{name}）：成员 `{sel}` 在皮肤 CSS 里没有规则")
                continue
            raw_h = rule.get("height")
            if not raw_h:
                bad.append(f"§7 第 {no} 行（{name}）：成员 `{sel}` 没写 height，族里没法对尺")
                continue
            shape, is_px = shape_of(raw_h)
            used_h.add(shape)
            if shape not in h_allowed:
                bad.append(
                    f"§7 第 {no} 行（{name}）：`{sel}` 的高是 {raw_h}，不在允许档位 {h_cell} 里"
                )
            if strict and is_px:
                bad.append(
                    f"§7 第 {no} 行（{name}）：`{sel}` 的高写死了 {raw_h}——同尺族必须跟密度令牌走"
                    f"（`var(--h)` 或 `calc(var(--h) - 2px)`）"
                )
            raw_f = rule.get("font-size")
            if f_allowed and raw_f:
                # 字号走令牌（`var(--fs-12)`）时要解析回真值再对档位，
                # 否则整张档位表都成了摆设、还会反过来报「没有成员在用」。
                resolved_f = resolve_tokens(raw_f, px_tok)
                fshape, _ = shape_of(resolved_f)
                if fshape is None or "var(" in resolved_f:
                    bad.append(f"§7 第 {no} 行（{name}）：`{sel}` 的字号 {raw_f} 解析不出档位"
                               f"（令牌在 :root 里没定义成像素？）")
                    continue
                used_f.add(fshape)
                if fshape not in f_allowed:
                    bad.append(
                        f"§7 第 {no} 行（{name}）：`{sel}` 的字号是 {raw_f}，不在允许档位 {f_cell} 里"
                    )
        for tier in h_allowed - used_h:
            bad.append(f"§7 第 {no} 行（{name}）：允许档位 `{tier}` 没有任何成员在用，删掉或补成员")
        for tier in f_allowed - used_f:
            bad.append(f"§7 第 {no} 行（{name}）：允许字号 `{tier}` 没有任何成员在用，删掉或补成员")

    # ---------- 三、圆角同源 ----------
    radius_sites = 0
    tok_by_value = radius_tokens(clean_texts)
    for name, clean, marks, raw in clean_texts:
        for m in RULE.finditer(clean):
            sel = " ".join(m.group(1).split())
            eff = {}
            for d in DECL.finditer(m.group(2)):
                eff[d.group(1).strip().lower()] = " ".join(d.group(2).split())
            need_line = line_of(raw, sel)
            for prop, val in eff.items():
                if prop not in RADIUS_PROPS:
                    continue
                radius_sites += 1
                verdict = judge_radius(val, tok_by_value)
                if verdict is None:
                    continue
                reason = marks.get(need_line) or marks.get(need_line - 1)
                if reason is not None and len(reason) >= MIN_REASON:
                    continue
                bad.append(f"{name}:{need_line} `{sel}` 的 {prop}: {val} {verdict}")

    # ---------- 四、并排的行同尺 ----------
    pair_sites = 0
    ordered = []
    for name, clean, marks, raw in clean_texts:
        for m in RULE.finditer(clean):
            sel = " ".join(m.group(1).split())
            eff = {}
            for d in DECL.finditer(m.group(2)):
                eff[d.group(1).strip().lower()] = " ".join(d.group(2).split())
            ordered.append((sel, eff))
    prows = pair_rows(spec_text)
    if not prows:
        bad.append("规范 §7.1 里没有「并排的行」那张表（节号或表头改过？）")
    for no, cells in prows:
        if len(cells) != 3:
            bad.append(f"§7.1 第 {no} 行：{len(cells)} 个格子，应为 3 个（族 / 成员 / 走密度）")
            continue
        family, member_cell, dens_cell = cells
        group = [s for s in MEMBER_SPLIT.split(member_cell.replace("`", "").strip()) if s]
        if len(group) < 2:
            bad.append(f"§7.1 第 {no} 行（{family}）：只登记了 {len(group)} 个成员，并排至少两个")
            continue
        for density in DENSITIES:
            got = {}
            for sel in group:
                h = height_under(ordered, sel, density)
                pair_sites += 1 if density is DENSITIES[0] else 0
                if h is None:
                    bad.append(
                        f"§7.1 第 {no} 行（{family}）：`{sel}` 在"
                        f"{'常规' if density is None else density}密度下没有 height 规则"
                    )
                    continue
                got[sel] = h
            if len(got) != len(group):
                continue
            distinct = set(got.values())
            if len(distinct) > 1:
                detail = "、".join(f"`{k}` {v}" for k, v in got.items())
                bad.append(
                    f"§7.1 第 {no} 行（{family}）："
                    f"{'常规' if density is None else density}密度下行高不一致 —— {detail}"
                    f"；并排显示必须同尺（同一密度下逐档比，别只看默认档）"
                )

    # ---------- 五、字号分档 ----------
    font_sites = 0
    meta_path = root / SPEC_JSON
    caps, core = [], []
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        caps = meta.get("captionSelectors") or []
        core = meta.get("bodyCoreSelectors") or []
    else:
        bad.append("ui/skins/hig.spec.json 不在——字号分档的成员清单没有出处")
    if not caps:
        bad.append("hig.spec.json 里 captionSelectors 是空的——12 档就没人管了")
    if not core:
        bad.append("hig.spec.json 里 bodyCoreSelectors 是空的——正文档没人守")
    eff_fs = {}
    for sel, eff in ordered:
        if "font-size" in eff:
            eff_fs[sel] = " ".join(eff["font-size"].split())

    def font_px(val):
        """字号解析成真值：`var(--fs-12)` 回 :root 取 12px；裸 `12px` 直接用。"""
        got = PX.search(resolve_tokens(val or "", px_tok))
        return float(got.group(1)) if got else None

    cap_set = set(caps)
    for sel, val in eff_fs.items():
        if sel.startswith(":root["):
            continue  # 档位覆盖块：整档缩放，不分档
        font_sites += 1
        if font_px(val) == 12.0 and sel not in cap_set:
            bad.append(
                f"`{sel}` 的字号是 12 档，但它不在说明族清单里——"
                f"正文与控件一律 13 档；要留在 12 就登记进 hig.spec.json 的 captionSelectors"
            )
    for sel in caps:
        val = eff_fs.get(sel)
        if val is None:
            bad.append(f"说明族登记了 `{sel}`，但皮肤 CSS 里它没有 font-size 规则（清单过期）")
        elif font_px(val) != 12.0:
            bad.append(f"说明族登记了 `{sel}`，CSS 里却是 {val}（清单与实现不一致）")
    for sel in core:
        val = eff_fs.get(sel)
        if font_px(val) != 13.0:
            bad.append(f"正文档核心成员 `{sel}` 不是 13 档（读到的是 {val or '缺失'}）——这一族掉回 12 界面就糊")

    return {
        "error": None,
        "bad": bad,
        "stat": {
            "space": space_sites,
            "families": families,
            "members": members,
            "radius": radius_sites,
            "pair": pair_sites,
            "font": font_sites,
            "caption": len(caps),
            "body": len([1 for sel in core if font_px(eff_fs.get(sel)) == 13.0]),
            "bodyTotal": len(core),
        },
    }


def px_tokens(clean_texts) -> dict:
    """`{"--fs-12": "12px", "--h": "28px" …}`：:root 里所有 `--x: Npx` 的令牌。

    字号令牌化之后，规则里写的是 `var(--fs-12)`，不解析回来就核不到档位——
    而且解析回来才守得住「改令牌值会不会掉出档位」这件事。
    """
    out = {}
    for entry in clean_texts:
        for block in ROOT_BLOCK.finditer(entry[1]):
            for d in DECL.finditer(block.group(1)):
                name = d.group(1).strip()
                if not name.startswith("--"):
                    continue
                px = PX.fullmatch(d.group(2).strip())
                if px:
                    out[name] = f"{px.group(1)}px"
    return out


def resolve_tokens(value: str, tokens: dict) -> str:
    """把 `var(--fs-12)` 换成它定义的值，好让后面的 shape_of 拿到真尺寸。"""
    def sub(m):
        return tokens.get(m.group(1), m.group(0))
    return TOKEN.sub(sub, value)


def radius_tokens(clean_texts) -> dict:
    """`{5.0: "--r-sm", 6.0: "--r", 10.0: "--r-lg"}`，只看 `--r` 一族。"""
    out = {}
    for entry in clean_texts:
        clean = entry[1]
        for block in ROOT_BLOCK.finditer(clean):
            for d in DECL.finditer(block.group(1)):
                name = d.group(1).strip()
                if not name.startswith("--r"):
                    continue
                px = PX.search(d.group(2))
                if px:
                    out[float(px.group(1))] = name
    return out


def judge_radius(val: str, tok_by_value: dict):
    """返回 None 表示合判据；返回字符串表示该怎么改。"""
    v = val.strip()
    if v in ("0", "0px"):
        return None
    if v.startswith("var(") or v.startswith("calc("):
        return None
    if v == RADIUS_PILL or v in ("50%", "9999px"):
        return None
    px = PX.fullmatch(v)
    if not px:
        return "既不是像素也不是令牌，圆角只认 px / var / calc / 50%"
    num = float(px.group(1))
    key = str(int(num)) if num == int(num) else str(num)
    if num in tok_by_value:
        return f"与令牌 `{tok_by_value[num]}` 同值却写成裸值——改用 `var({tok_by_value[num]})`"
    if key in RADIUS_OPTICAL:
        return None
    return "不在圆角档上（令牌 `--r-*` / 光学小档 1 / 2 / 4 / 8 / 胶囊 100 / 圈 50%）"


def main(argv=None, root=ROOT) -> int:
    got = survey(root)
    if got["error"]:
        print(got["error"], file=sys.stderr)
        return 2
    if got["bad"]:
        print(f"控件尺寸与间距栅格 {len(got['bad'])} 处破格：")
        for item in got["bad"]:
            print(f"  - {item}")
        return 1
    s = got["stat"]
    print(
        f"OK 间距 {s['space']} 处全在偶数格上（1 只作发丝），"
        f"{s['families']} 个控件族 {s['members']} 个成员的尺都对得上，"
        f"{s['radius']} 处圆角都在令牌或光学档上，"
        f"{s['pair']} 处并排行在三档密度下同尺，"
        f"字号 {s['font']} 处只分两档（说明族 {s['caption']} 条留 12，"
        f"正文档核心 {s['body']}/{s['bodyTotal']} 条在 13）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
