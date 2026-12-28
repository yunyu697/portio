#!/usr/bin/env python3
"""A64：文字与底色的对比，按登记表逐对算，不达标就得记账。

为什么要有这一条：`--text-3` / `--text-4` 在界面里被用了 105 次，`--error` 被当文字色用了 20 次，
但「这行字在它的底上到底读不读得清」从来没人量过——`docs/ui-coverage.md` §四 第三项就写着
「暗色下逐元素的可读性没有逐条量过，只量过主色与三级文字」。肉眼在浅底上分不出 4.76 与 4.10，
改一个令牌也没人会发现某一处悄悄掉到 2.8。

口径（`docs/design-spec.md` §8）：
  - **档位**只有五档，下限钉死在本脚本里（`TIERS`）——不许在文档里改数字，改了门禁就红；
  - **登记表**是「前景令牌 × 底色令牌」的对，两套主题各算一遍；
  - **已知不达标**是一本账：算出来不达标的每一对，必须在这本账里有一行（写清计划）；
    账里有、但实际已达标 → 也红，逼着改完就销账。账只减不增，新增一处不达标立刻红。

为什么记「令牌对」而不是「选择器」：一个令牌的对比跟它落在哪个选择器上无关，只跟底色有关；
按选择器开表会变成 105 行、每加一个 `color:` 就要抄一行，抄不完就会漂。选择器层面的事交给
A60（色值必须来自令牌）与 A63（尺寸与圆角同源）。

用法：
    python scripts/check_ui_contrast.py            # 核这一版
    python scripts/check_ui_contrast.py --list     # 只把量出来的对打一遍表

退出码：0 绿 / 1 破格 / 2 规范或皮肤不在。
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "docs" / "design-spec.md"
SKIN = ROOT / "ui" / "skins" / "hig.css"

# 档位下限，钉死在这里：文档里只能引用，不能改数字
TIERS = {"正文": 4.5, "说明": 4.5, "提示": 3.0, "占位": 3.0, "禁用": 1.6}
TIER_HEAD = "### 8.1"
ROWS_HEAD = "### 8.2"
DEBT_HEAD = "### 8.3"
# 反向核：这些是「会当文字用的」令牌，一个都不许漏在秤外面。
# 终端画布那两支（--term-bg / --term-fg）不在这里：它们由 main.js 的 termPalette 按八套配色写，
# 跟主题块不同源，硬拉到这张表里量的是「默认值」，等于拿假数据充数。
TEXT_TOKENS = ("--text", "--text-2", "--text-3", "--text-off",
               "--primary-ink", "--error-ink", "--success-ink", "--warning-ink")
# `--text-4` 退成非文字淡色（圆点、轨道、占位框线）：当 color 用一律破格
NON_TEXT_TOKENS = ("--text-4",)
# 只有这两种选择器可以拿禁用色当文字：真 disabled，以及列表项上的停用态 .off
OFF_ALLOWED = (":disabled", ".off")
# 整句说明与空态句（一句话、要读完才懂）：用「说明」档 --text-2，不许拿提示档凑
SENTENCE_SELECTORS = (".hint", ".foot-note", ".p-note", ".compose-hint", ".foot-hint",
                      ".sy-dir-hint", ".empty", ".h-empty", ".p-empty", ".q-empty",
                      ".cmp-empty", ".cmdbar-empty")
# 同一支令牌在这个皮肤里活在四个块里：:root（亮基础）、系统暗媒体查询、
# 显式 [data-theme="light"] / [data-theme="dark"]。少写一处，那一档主题下就是「没这个值」。
THEME_SYNC = ("--text", "--text-2", "--text-3", "--text-4", "--primary-ink",
              "--error-ink", "--success-ink", "--warning-ink",
              "--bg-layout", "--bg-container", "--term-bg", "--term-fg")
THEME_BLOCKS = {
    "亮（:root 基础）": r":root\s*\{",
    "暗（系统偏好）": r"@media\s*\(prefers-color-scheme:\s*dark\)\s*\{\s*:root\s*\{",
    '亮（显式 data-theme="light"）': r':root\[data-theme="light"\]\s*\{',
    '暗（显式 data-theme="dark"）': r':root\[data-theme="dark"\]\s*\{',
}

TOKEN_DEF = re.compile(r"(--[a-z0-9-]+)\s*:\s*([^;]+);")
HEX = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
FUNC = re.compile(r"^rgba?\(\s*([^)]+)\)$")


def tokens_of(block):
    """CSS 块里的 `--x: v;` 全取出来。后写的覆盖前写的（同一块里重复定义按后写的算）。"""
    return {k: v.strip() for k, v in TOKEN_DEF.findall(block)}


def block_at(text, start):
    """从 `start` 处的 `{` 起，配平括号取整块。"""
    i = text.index(start)
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
    raise ValueError(f"括号没配平：{text[i:i + 40]}")


def read_tokens(css_path=SKIN):
    """返回 (亮色令牌, 暗色令牌)。暗色块不存在时给空字典——继承按空处理，由调用方兜。"""
    text = Path(css_path).read_text(encoding="utf-8")
    light = tokens_of(block_at(text, ":root {"))
    dark = {}
    marker = "@media (prefers-color-scheme: dark)"
    if marker in text:
        tail = text[text.index(marker):]
        if ":root {" in tail:
            dark = tokens_of(block_at(tail, ":root {"))
    return light, dark


def parse_color(value):
    """把令牌值解析成 (r, g, b, a)。认 #rgb / #rrggbb / rgb() / rgba()，别的一律报错。"""
    v = value.strip()
    m = HEX.match(v)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0)
    m = FUNC.match(v)
    if m:
        parts = [p.strip() for p in m.group(1).replace("/", " ").replace(",", " ").split()]
        if len(parts) < 3:
            raise ValueError(f"颜色写不全：{value}")
        r, g, b = (float(p) for p in parts[:3])
        a = float(parts[3]) if len(parts) > 3 else 1.0
        return (r, g, b, a)
    raise ValueError(f"认不出的颜色：{value}")


VAR_ONLY = re.compile(r"^var\(\s*(--[a-z0-9-]+)\s*\)$")


def resolve_value(table, value, seen=()):
    """令牌值可能是另一支令牌（`--text-off: var(--text-4)`），一路解析到真值。

    返回 (真值, 走过的令牌链)。只认「整条值就是一个 var()」这种写法——`calc()` 混在里面
    就当算不出来，这里量的是颜色，不是算式。
    """
    m = VAR_ONLY.match(value.strip())
    if not m:
        return value.strip(), seen
    name = m.group(1)
    if name in seen:
        raise ValueError(f"令牌循环引用：{' → '.join(seen + (name,))}")
    if name not in table:
        raise ValueError(f"令牌 {name} 没有定义")
    return resolve_value(table, table[name], seen + (name,))


def over(fg, bg):
    """前景按 alpha 叠在底上——`rgba(0,0,0,.55)` 真的算 .55，不按不透明算。"""
    fr, fgg, fb, fa = fg
    br, bgg, bb = bg[0], bg[1], bg[2]
    return (fr * fa + br * (1 - fa), fgg * fa + bgg * (1 - fa), fb * fa + bb * (1 - fa), 1.0)


def luminance(color):
    def chan(x):
        x = x / 255.0
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4

    return 0.2126 * chan(color[0]) + 0.7152 * chan(color[1]) + 0.0722 * chan(color[2])


def contrast(fg, bg):
    """WCAG 相对对比：(亮+0.05)/(暗+0.05)。fg 先按 alpha 叠到 bg 上。"""
    a = luminance(over(fg, bg))
    b = luminance(bg)
    if a < b:
        a, b = b, a
    return (a + 0.05) / (b + 0.05)


def section_rows(text, head, next_heads):
    """取 `head` 之后、下一个 `### ` 之前的所有表格数据行（去掉表头与分隔线）。"""
    if head not in text:
        raise KeyError(f"规范里没有 {head}")
    body = text.split(head, 1)[1]
    stop = len(body)
    for h in next_heads:
        if h in body:
            stop = min(stop, body.index(h))
    # 没有点名下一个三级标题时（8.3 就是这样）也得在下一个 `### ` 收住：
    # 以前一路吃到文末，后面章节（如 §21.1 对稿表）的表格全被当成这本账的行，门禁凭空红一片。
    nxt = re.search(r"(?m)^### ", body)
    if nxt:
        stop = min(stop, nxt.start())
    body = body[:stop]
    rows = []
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells or all(set(c) <= set("-: ") for c in cells):
            continue
        rows.append(cells)
    return rows[1:] if rows else []


def code_of(cell):
    """表里写的 `` `--x` `` 去掉反引号。"""
    return cell.replace("`", "").strip()


def theme_blocks(css_text):
    """取出四个主题块的 {块名: {令牌: 值}}。天生的差异（shadow、h 档这类）不管，只比同步清单。"""
    out = {}
    for name, pat in THEME_BLOCKS.items():
        m = re.search(pat, css_text)
        if not m:
            out[name] = None
            continue
        i = m.end()
        j = css_text.index("}", i)
        body = css_text[i:j]
        pairs = {}
        for decl in re.finditer(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", body):
            pairs[decl.group(1)] = decl.group(2).strip()
        out[name] = pairs
    return out


def rules_of(css_text):
    """把 CSS 拆成 [(选择器, 声明体)]。@media 之类的外层花括号会带进来，够用于本门禁的两条核。"""
    return [(m.group(1), m.group(2))
            for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css_text)]


def load_spec(spec_path=SPEC):
    """读 §8 的三张表：档位（校验用）、登记对、已知不达标。"""
    text = Path(spec_path).read_text(encoding="utf-8")
    tiers = {}
    for cells in section_rows(text, TIER_HEAD, [ROWS_HEAD, DEBT_HEAD]):
        if len(cells) >= 2:
            tiers[cells[0]] = cells[1]
    pairs = []
    for cells in section_rows(text, ROWS_HEAD, [DEBT_HEAD]):
        if len(cells) >= 4:
            pairs.append((cells[0], cells[1], code_of(cells[2]), code_of(cells[3])))
    debt = []
    for cells in section_rows(text, DEBT_HEAD, []):
        if len(cells) >= 4:
            debt.append((code_of(cells[0]), code_of(cells[1]), cells[2], cells[3]))
    return tiers, pairs, debt


def survey(root=None):
    """核一遍，返回 (错误列表, 统计字典, 逐对结果)。`root` 只给单测换临时仓库用。"""
    base = Path(root) if root is not None else ROOT
    spec_path = base / "docs" / "design-spec.md"
    css_path = base / "ui" / "skins" / "hig.css"
    tiers, pairs, debt = load_spec(spec_path)
    light, dark = read_tokens(css_path)
    css_text = Path(css_path).read_text(encoding="utf-8")

    errors = []
    # ① 档位表必须与脚本里的下限一字不差：文档能写的只有引用，不许改数字
    for name, need in TIERS.items():
        got = tiers.get(name)
        if got is None:
            errors.append(f"§8.1 少了档位「{name}」（下限 {need}）")
        elif got.replace("：", "") != f"{need}":
            errors.append(f"§8.1 档位「{name}」写成 {got}，脚本钉的是 {need}——档位下限不许在文档里改")
    for name in tiers:
        if name not in TIERS:
            errors.append(f"§8.1 多了档位「{name}」（只有 {'/'.join(TIERS)} 五档）")

    # ② 每对都要算得出来
    results = []
    for role, tier, fg, bg in pairs:
        if tier not in TIERS:
            errors.append(f"§8.2「{role}」的档位「{tier}」不在五档里")
            continue
        if fg not in light:
            errors.append(f"§8.2「{role}」的前景令牌 {fg} 在 :root 里没有定义")
            continue
        if bg not in light:
            errors.append(f"§8.2「{role}」的底色令牌 {bg} 在 :root 里没有定义")
            continue
        got = {}
        for name, table in (("亮", light), ("暗", dark or light)):
            try:
                fg_val, fg_chain = resolve_value(table, table.get(fg, light[fg]))
                bg_val, _bg_chain = resolve_value(table, table.get(bg, light[bg]))
                got[name] = contrast(parse_color(fg_val), parse_color(bg_val))
            except ValueError as exc:
                errors.append(f"§8.2「{role}」算不出来：{exc}")
                got[name] = None
        if None in got.values():
            continue
        followed_in_dark = fg not in dark and any(tok in dark for tok in fg_chain)
        results.append({"role": role, "tier": tier, "fg": fg, "bg": bg,
                        "light": got["亮"], "dark": got["暗"],
                        "inherit": fg not in dark and not followed_in_dark})

    # ③ 不达标就得记账，账里的必须真不达标
    debt_keys = {(d[0], d[1]) for d in debt}
    failing = {}
    for r in results:
        need = TIERS[r["tier"]]
        worst = min(r["light"], r["dark"])
        if worst < need:
            failing[(r["fg"], r["bg"])] = r
            if (r["fg"], r["bg"]) not in debt_keys:
                errors.append(
                    f"「{r['role']}」{r['fg']} on {r['bg']} 只有 "
                    f"{r['light']:.2f}（亮）/ {r['dark']:.2f}（暗），档位「{r['tier']}」要 {need}"
                    f" —— 要么改色，要么在 §8.3 记账并写清计划")
    for fg, bg, _tier, plan in debt:
        key = (fg, bg)
        if key not in failing:
            if any(r["fg"] == fg and r["bg"] == bg for r in results):
                errors.append(f"§8.3 记的 {fg} on {bg} 已经达标了——请销账，账里不留过期货")
            else:
                errors.append(f"§8.3 记的 {fg} on {bg} 不在 §8.2 登记表里")
        if len(plan.strip()) < 6:
            errors.append(f"§8.3 的 {fg} on {bg} 没写计划（至少 6 个字，写清怎么改、什么时候改）")

    # ④ 反向核：会当文字用的令牌一个都不许漏秤
    listed = {fg for _r, _t, fg, _b in pairs}
    for tok in TEXT_TOKENS:
        if tok not in listed:
            errors.append(f"{tok} 是文字令牌，但 §8.2 没登记它——漏在秤外面的文字色等于没量")
        if tok not in light:
            continue

    # ⑤ 使用面反向核：淡色令牌不许当文字；禁用色只许出现在禁用态选择器里
    for sel, body in rules_of(css_text):
        bare = re.sub(r"/\*.*?\*/", "", sel, flags=re.S)
        for tok in NON_TEXT_TOKENS:
            if re.search(r"\bcolor:\s*var\(" + re.escape(tok) + r"\)", body):
                errors.append(f"{tok} 是非文字淡色，却被当成文字色用了（{' '.join(bare.split())[:50]}）"
                              f" —— 文字请用 §8.2 登记的那几支")
        if re.search(r"\bcolor:\s*var\(--text-off\)", body):
            if not any(k in bare for k in OFF_ALLOWED):
                errors.append(f"--text-off 只给禁用态用，"
                              f"但「{' '.join(bare.split())[:50]}」不是 :disabled / .off"
                              f" —— 普通文字请用 --text-3")
        if re.search(r"\bcolor:\s*var\(--text-3\)", body):
            hit = [k for k in SENTENCE_SELECTORS if k in bare]
            if hit:
                errors.append(f"「{' '.join(bare.split())[:50]}」是整句说明（{hit[0]}），"
                              f"却用提示档 --text-3 —— 一句话要读完才懂，得用说明档 --text-2")

    # ⑥ 主题块同步：同一个皮肤的四个块，文字与底色令牌一处都不许缺；亮的两块、暗的两块值必须相等
    blocks = theme_blocks(css_text)
    for name, pairs in blocks.items():
        if pairs is None:
            errors.append(f"找不到主题块「{name}」——四个块少一个，那一档主题就没有令牌可用")
            continue
        for tok in THEME_SYNC:
            if tok not in pairs:
                errors.append(f"主题块「{name}」没定义 {tok}——那一档下这支令牌要么继承别的档、要么直接失效")
    for light_name, dark_name in (("亮（:root 基础）", '亮（显式 data-theme="light"）'),
                                  ("暗（系统偏好）", '暗（显式 data-theme="dark"）')):
        a, b = blocks.get(light_name), blocks.get(dark_name)
        if not a or not b:
            continue
        for tok in THEME_SYNC:
            if tok in a and tok in b and a[tok] != b[tok]:
                errors.append(f"{tok} 在两套同一档主题里不一样："
                              f"{light_name} 是 {a[tok]}，{dark_name} 是 {b[tok]}"
                              f" —— 手选主题与跟系统会露出两种颜色")

    stat = {"pairs": len(results), "failing": len(failing), "debt": len(debt),
            "min": min((min(r["light"], r["dark"]) for r in results), default=0.0),
            "inherit": sorted({r["fg"] for r in results if r["inherit"]})}
    return errors, stat, results


def main(argv, root=None):
    base = Path(root) if root is not None else ROOT
    spec_path = base / "docs" / "design-spec.md"
    css_path = base / "ui" / "skins" / "hig.css"
    as_list = "--list" in argv
    if not spec_path.exists():
        print(f"找不到规范：{spec_path}")
        return 2
    if not css_path.exists():
        print(f"找不到皮肤：{css_path}")
        return 2
    try:
        errors, stat, results = survey(base)
    except (KeyError, ValueError) as exc:
        print(f"读不下去：{exc}")
        return 2
    if as_list:
        print(f"{'角色':16}{'档位':6}{'亮':>6}{'暗':>7}  前景 on 底色")
        for r in results:
            print(f"{r['role'][:14]:16}{r['tier']:6}{r['light']:6.2f}{r['dark']:7.2f}  "
                  f"{r['fg']} on {r['bg']}{'（暗色继承亮色）' if r['inherit'] else ''}")
        return 0
    if errors:
        for e in errors:
            print(f"[红] {e}")
        print(f"\n共 {len(errors)} 处。")
        return 1
    tail = f"，其中 {stat['debt']} 对记账中（只减不增）" if stat["debt"] else "，没有一笔欠账"
    inherit = f"；{len(stat['inherit'])} 支文字令牌暗色下继承亮色" if stat["inherit"] else ""
    print(f"OK 文字与底色 {stat['pairs']} 对按五档算过，最低 {stat['min']:.2f}{tail}{inherit}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
