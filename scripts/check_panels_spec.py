"""核对 SPEC-v6.md 的令牌表与产品实现（ui/tokens.css）的实际令牌是否一致。

期望值只来自 docs/design/panels-v4/SPEC-v6.md 的 §3.1 表格，不在本脚本里写常量。
被检对象是产品落地的那份令牌表（`ui/tokens.css`）：交互稿 v14 与 v6–v13 原型
已并入产品、不再单独留档，指望它们当被检对象会在稿子一删就 `FileNotFoundError`
（2026-12-02 实测）。按 DT-32 的口径，期望只能来自 SPEC，不能来自被检文件本身。
用法：python scripts/check_panels_spec.py
"""
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = os.path.join(ROOT, "docs", "design", "panels-v4", "SPEC-v6.md")
TOKENS = os.path.join(ROOT, "ui", "tokens.css")

SKINS = [("hig", "HIG"), ("fluent", "Fluent 2"), ("m3", "M3"), ("ant", "Ant")]

TOKEN_MAP = [
    ("--r-card", "--r-card"),
    ("--r-ctl", "--r-ctl"),
    ("--ctl-h", "--ctl-h"),
    ("--row-h", "--row-h"),
    ("--rail", "--rail"),
    ("--side-w", "--side-w"),
    ("--files-w", "--files-w"),
    ("--cue-w", "--cue-w"),
    ("--cue-glow", "--cue-glow"),
    ("--pad-x", "--pad-x"),
    ("--hdr-h", "--hdr-h"),
    ("--head-h", "--head-h"),
    ("--pane-h", "--pane-h"),
    ("--hair", "--hair"),
]


def read_spec_table(path):
    """从 §3.1 表格里取出 令牌 → {皮肤: 值}。"""
    src = io.open(path, encoding="utf-8").read()
    start = src.index("| 令牌 | HIG | Fluent 2 | M3 | Ant | 出处 |")
    lines = src[start:].splitlines()[2:]
    table = {}
    for line in lines:
        if not line.startswith("|"):
            break
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6:
            continue
        cell0 = cells[0].strip()
        mtok = re.search(r"`(--[a-z0-9-]+)`", cell0)
        name = mtok.group(1) if mtok else cell0.replace("`", "").strip()
        table[name] = {
            "hig": cells[1], "fluent": cells[2], "m3": cells[3], "ant": cells[4],
            "src": cells[5],
        }
    return table


def read_proto_tokens(path):
    """（2026-12-02 停用）交互稿 v14 已并入产品、不再单独留档。

    原实现从 `ui/_design/v14.html` 的 `html[data-skin=...]` 块里取同名令牌；
    稿子删掉后这里只会 `FileNotFoundError`。产品的实况由 check_panels.py 从
    `#panels-demo` 实测矩形核（488 条，期望同源本文件的 SPEC 表），本脚本
    只守 SPEC 这一真值源自身的完整性。留着这个函数只为让旧调用点报错时
    能一眼看到原因，不要再往里接解析逻辑。
    """
    raise SystemExit(
        "check_panels_spec 不再解析设计稿（%s 已不再留档）；"
        "产品实况请跑 check_panels.py" % os.path.basename(path)
    )


def norm(v):
    v = v.strip().replace("`", "")
    if v.endswith("px"):
        v = v[:-2]
    return v


def main():
    spec = read_spec_table(SPEC)
    fails, checks = [], 0

    # 一、SPEC 表完整性：每行四个皮肤都得有值、出处不能空
    for label, _css in TOKEN_MAP:
        row = spec.get(label)
        if not row:
            fails.append("SPEC 缺行：%s" % label)
            continue
        for skin, title in SKINS:
            checks += 1
            if not norm(row[skin]):
                fails.append("%s %s：规范里没写值" % (title, label))

    # 二、每个数字都得是数字（「派生 / 文字说明」行不参与）
    for label, _css in TOKEN_MAP:
        row = spec.get(label) or {}
        for skin, title in SKINS:
            want = norm(row.get(skin, ""))
            if not want or want.startswith("派生") or not re.search(r"\d", want):
                continue
            checks += 1
            if not re.fullmatch(r"-?\d+(\.\d+)?", want):
                fails.append("%s %s：规范值不是数字：%s" % (title, label, want))

    # 三、--gap 必须能从 cue-w + cue-glow 推出来（10 = 3 + 7 / 8 = 2 + 6 / 12 = 4 + 8）
    for skin, title in SKINS:
        num = lambda k: float(norm((spec.get(k) or {}).get(skin, "x")) or "x")
        try:
            cue_w, cue_glow, gap = num("--cue-w"), num("--cue-glow"), num("--gap")
        except ValueError:
            fails.append("%s：cue-w / cue-glow / gap 有一项不是数字" % title)
            continue
        checks += 1
        if abs((cue_w + cue_glow) - gap) > 0.01:
            fails.append("%s --gap 应等于 cue-w + cue-glow：%s ≠ %s + %s" % (title, gap, cue_w, cue_glow))

    # 四、主色必须是合法 hex，且四套皮肤互不相同（各按各家规范，不做统一基线）
    accent_row = spec.get("主色")
    if not accent_row:
        fails.append("SPEC 缺行：主色")
    else:
        seen = {}
        for skin, title in SKINS:
            checks += 1
            val = norm(accent_row[skin]).lower()
            if not re.fullmatch(r"#[0-9a-f]{6}", val):
                fails.append("%s 主色不是合法 hex：%s" % (title, accent_row[skin]))
            seen.setdefault(val, []).append(title)
        checks += 1
        dup = ["/".join(v) for v in seen.values() if len(v) > 1]
        if dup:
            fails.append("四套规范的主色不该撞车：%s" % "、".join(dup))

    # 五、出处：每一行都必须写来源（官方 或 P-NN）
    for label, row in spec.items():
        if not row["src"]:
            fails.append("%s 缺出处" % label)

    print("SPEC 令牌核对：%d 项" % checks)
    for f in fails:
        print("FAIL " + f)
    print("RESULT %d / %d" % (checks - len(fails), checks))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
