"""核对 SPEC-v6.md 的令牌表与交互稿 v14 的实际令牌是否一致。

期望值只来自 docs/design/panels-v4/SPEC-v6.md 的 §3.1 表格，不在本脚本里写常量。
用法：python scripts/check_panels_spec.py
"""
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = os.path.join(ROOT, "docs", "design", "panels-v4", "SPEC-v6.md")
PROTO = os.path.join(ROOT, "ui", "_design", "v14.html")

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
    """从 v14.html 的 html[data-skin=...] 令牌块里取值。"""
    src = io.open(path, encoding="utf-8").read()
    out = {}
    for skin, _ in SKINS:
        m = re.search(r'html\[data-skin="%s"\]\{(.*?)\}' % skin, src, re.S)
        if not m:
            raise SystemExit("找不到 %s 的令牌块" % skin)
        body = m.group(1)
        vals = {}
        for name, value in re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", body):
            vals[name] = value.strip()
        out[skin] = vals
    return out


def norm(v):
    v = v.strip().replace("`", "")
    if v.endswith("px"):
        v = v[:-2]
    return v


def main():
    spec = read_spec_table(SPEC)
    real = read_proto_tokens(PROTO)
    fails, checks = [], 0

    for label, css in TOKEN_MAP:
        row = spec.get(label)
        if not row:
            fails.append("SPEC 缺行：%s" % label)
            continue
        for skin, title in SKINS:
            want, got = row[skin], real[skin].get(css)
            if not re.fullmatch(r"-?\d+(\.\d+)?", want):
                continue  # 「派生 / 文字说明」行不参与数值比对
            checks += 1
            if got is None:
                fails.append("%s %s：稿子里没有 %s" % (title, label, css))
            elif norm(got) != norm(want):
                fails.append("%s %s：规范 %s，稿子 %s" % (title, label, want, got))

    # --gap 必须是 cue-w + cue-glow 派生
    for skin, title in SKINS:
        v = real[skin]
        if "calc(var(--cue-w) + var(--cue-glow))" not in v.get("--gap", ""):
            fails.append("%s --gap 不是 cue-w + cue-glow 派生：%s" % (title, v.get("--gap")))

    # 主色
    accent_row = spec.get("主色")
    for skin, title in SKINS:
        checks += 1
        if accent_row and norm(accent_row[skin]).lower() != norm(real[skin].get("--accent", "")).lower():
            fails.append("%s 主色：规范 %s，稿子 %s" % (title, accent_row[skin], real[skin].get("--accent")))

    # 出处：每一行都必须写来源（官方 或 P-NN）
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
