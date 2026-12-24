#!/usr/bin/env python3
"""文档令牌门禁（A61）：文档里点到的 CSS 令牌名，必须在皮肤 CSS 里真的定义过。

为什么要有这一条：A59 管「文档点的文件在不在」，A60 管「界面文件里有没有裸色值」，
中间还空着一格——**文档说「这个令牌管着那块颜色」，而 CSS 里根本没有这个令牌**。
`docs/design-spec.md` §2 色彩表与 §3 尺度表就长期描述着上一代令牌体系（`--bg` / `--surface` / `--r-4`），
读的人照着改，改完发现 `var(--surface)` 什么都不做——比没有文档更坏。

判据：扫的是 A59 那批「现状文档」（`docs/` 顶层 md 去掉流水与历史 + 根 `README.md`），
围栏代码块里的不算，带日期或三段版本号的行不算。反引号里的令牌按三种形态判：

- 纯令牌 `` `--primary` ``：必须能在 `ui/skins/*.css` 里找到定义（`--primary:`）；
- 变量用法 `` `var(--x)` ``：取出 `var()` 里的名字，同样必须存在；
- 家族 `` `--accent-*` ``：不要求每个具体名字都在，但至少要有一支存在（前缀 `--accent-` 命中即可）。

例外只在现场交代：同一行或上一行写 `<!-- token-ok: 理由 -->`（Markdown 里不可见，理由 ≥4 字）。
典型要交代的是命令行开关——`--dump-dom`、`--failed` 这类压根不是 CSS 令牌，
但它们太长太像，与其在脚本里养一张「哪些不是令牌」的名单，不如让写的人说一句。

用法：
    python scripts/check_doc_tokens.py      # 0 = 都对得上；1 = 有令牌名对不上；2 = 文档或皮肤目录不在
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_doc_refs as refs  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SKINS = Path("ui") / "skins"
PURE = re.compile(r"^--[a-z0-9-]+$")
FAMILY = re.compile(r"^--[a-z0-9-]+-\*$")
VAR = re.compile(r"var\(\s*(--[a-z0-9-]+)\s*\)")
DEF = re.compile(r"(--[a-z0-9-]+)\s*:")
MARK = re.compile(r"token-ok\s*:\s*(\S.*?)\s*-->")
MIN_REASON = 4


def defined_tokens(root: Path = ROOT) -> set:
    """皮肤 CSS 里定义过的令牌名（含内联在一条规则里的多个定义）。"""
    out = set()
    skins = root / SKINS
    if not skins.is_dir():
        return out
    for css in sorted(skins.glob("*.css")):
        out |= set(DEF.findall(css.read_text(encoding="utf-8")))
    return out


def _mark(line: str) -> bool:
    got = MARK.search(line)
    return bool(got and len(got.group(1)) >= MIN_REASON)


def spans_of(text: str):
    """逐行抽反引号内容：跳过围栏块与记录型句子，返回 (行号, 内容, 是否已交代)。"""
    fenced = False
    prev_marked = False
    for no, line in enumerate(text.splitlines(), start=1):
        if line.strip().startswith("```"):
            fenced = not fenced
            prev_marked = False
            continue
        if fenced:
            continue
        marked = _mark(line)
        skip = bool(refs.RECORD_LINE.search(line))
        for span in refs.TICK.findall(line):
            yield no, span.strip(), (marked or prev_marked or skip)
        prev_marked = marked


def names_in(span: str) -> tuple[list[str], list[str]]:
    """把反引号内容拆成（要核的令牌名, 要核前缀的家族）。"""
    if FAMILY.match(span):
        return [], [span[:-1]]
    if PURE.match(span):
        return [span], []
    return VAR.findall(span), []


def missing(root: Path = ROOT) -> dict:
    """返回 {"error": .., "files": [...], "bad": {文件: [(行号, 名字, 种别)]}}。"""
    root = Path(root)
    if not (root / "docs").is_dir() or not (root / SKINS).is_dir():
        return {"error": "docs 或 ui/skins 目录不在", "files": [], "bad": {}}
    have = defined_tokens(root)
    bad: dict[str, list] = {}
    files = refs.doc_files(root)
    for p in files:
        rel = str(p.relative_to(root)).replace("\\", "/")
        for no, span, skip in spans_of(p.read_text(encoding="utf-8")):
            if skip:
                continue
            names, prefixes = names_in(span)
            for name in names:
                if name not in have:
                    bad.setdefault(rel, []).append((no, name, "CSS 没有这个令牌"))
            for pre in prefixes:
                if not any(h.startswith(pre) for h in have):
                    bad.setdefault(rel, []).append((no, pre + "*", "以它开头的令牌一个都没有"))
    return {"error": None, "files": files, "bad": bad}


def main(argv=None, root=ROOT) -> int:
    got = missing(root)
    if got["error"]:
        print(got["error"], file=sys.stderr)
        return 2
    total = sum(len(v) for v in got["bad"].values())
    if total:
        print(f"文档点着不存在的令牌 {total} 处（改成真令牌，或就地说明它不是令牌）：")
        for rel, items in got["bad"].items():
            for no, name, why in items:
                print(f"  - {rel}:{no} → {name}（{why}）")
        return 1
    print(f"OK {len(got['files'])} 份文档里的令牌名都对得上皮肤 CSS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
