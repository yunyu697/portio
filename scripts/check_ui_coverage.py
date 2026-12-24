#!/usr/bin/env python3
"""界面元素覆盖矩阵门禁（A62）：矩阵里点的选择器得真在界面里，界面里的结构区域一个都不能没登记。

为什么要有这一条：A59 管「文档点的文件在不在」，A61 管「文档点的令牌名在不在」，
但**「界面上这个元素归哪条条款管」**没人管。旧的元素覆盖矩阵（`docs/design-spec-v1.md` §10）
写的是四皮肤时代的元素，界面重写后整份作废，一年多里新增的十四个浮层、队列侧栏、播放条
都没进过任何一张清单——于是「这个元素该多少高、什么状态、窄窗怎么退化」全靠临场决定。

判据分两半：

1. **表内自洽**：`docs/ui-coverage.md` 的「一、结构区域」与「二、控件与复合件」两张表，
   每行六个格子都得有内容；选择器列里的 `.类` / `#id` 必须真出现在 `ui/` 下（index.html、
   main.js、各皮肤 CSS 任一处）；条款列必须是 `§N`，且 `docs/design-spec.md` 真有第 N 节；
   状态列只认三种开头：`✓`（已实现且有条款）、`⚠`（已实现但条款不全）、`✗`（缺）。
2. **结构反向**：`ui/index.html` 里 `body` 与 `main` 的直接子元素（非 script/style/svg），
   每一个都要在「一、结构区域」里有自己那一行——**加了新区域却没进矩阵，判红**。
   这是「元素不在表里 = 规范有缺口」那句唯一能自动核的部分。

不核数值对不对（`关键数值` 那列是给人读的现状摘录，理想值在规范里）——
数值的正确性只有真机对稿能证明，不假装脚本能证。

用法：
    python scripts/check_ui_coverage.py      # 0 = 对得上；1 = 有问题；2 = 文档或界面文件不在
"""

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = Path("docs") / "ui-coverage.md"
SPEC = Path("docs") / "design-spec.md"
INDEX = Path("ui") / "index.html"
JS = Path("ui") / "main.js"
SKINS = Path("ui") / "skins"
REGION_HEAD = "## 一、"
CONTROL_HEAD = "## 二、"
SKIP_TAGS = {"script", "style", "svg", "noscript", "template", "link", "meta"}
STATUS_MARKS = ("✓", "⚠", "✗")
SEL = re.compile(r"`([^`]+)`")
CLASS_OR_ID = re.compile(r"([.#])([A-Za-z][A-Za-z0-9_-]*)")
SECT = re.compile(r"§\s*(\d+)")
SPEC_HEAD = re.compile(r"^##\s+(\d+)\.", re.M)


class Skeleton(HTMLParser):
    """取 body 与 main 的直接子元素（(父, 标签, 首个类名)）。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.out: list[tuple[str, str, str]] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag == "body":
            self.stack = ["body"]
            return
        if self.stack and self.stack[-1] in ("body", "main") and tag not in SKIP_TAGS:
            self.out.append((self.stack[-1], tag, cls[0] if cls else ""))
        if tag not in ("br", "img", "input", "meta", "link", "hr", "source", "wbr"):
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.stack:
            while self.stack and self.stack.pop() != tag:
                pass


def tables(text: str) -> dict:
    """按节切出表行：{"region": [(行号, [六格…])], "control": [...]}。"""
    got = {"region": [], "control": []}
    bucket = None
    for no, line in enumerate(text.splitlines(), start=1):
        if line.startswith("## "):
            if line.startswith(REGION_HEAD):
                bucket = "region"
            elif line.startswith(CONTROL_HEAD):
                bucket = "control"
            else:
                bucket = None
            continue
        if bucket is None or not line.lstrip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        if cells and cells[0] in ("元素", ""):
            continue
        got[bucket].append((no, cells))
    return got


def corpus(root: Path) -> str:
    parts = []
    for p in (root / INDEX, root / JS):
        if p.is_file():
            parts.append(p.read_text(encoding="utf-8"))
    skins = root / SKINS
    if skins.is_dir():
        for css in sorted(skins.glob("*.css")):
            parts.append(css.read_text(encoding="utf-8"))
    return "\n".join(parts)


def has_selector(text: str, sigil: str, name: str) -> bool:
    """`.类` 出现在 CSS 规则里、或 HTML 的 class= 里；`#id` 出现在 CSS 或 HTML 的 id= 里。"""
    if sigil == ".":
        pats = (
            rf"\.{re.escape(name)}(?![A-Za-z0-9_-])",
            rf'class="[^"]*(?<![A-Za-z0-9_-]){re.escape(name)}(?![A-Za-z0-9_-])',
            rf"classList\.(?:add|toggle|remove)\(['\"]{re.escape(name)}['\"]",
        )
    else:
        pats = (
            rf"#{re.escape(name)}(?![A-Za-z0-9_-])",
            rf'id="{re.escape(name)}"',
            rf"getElementById\(['\"]{re.escape(name)}['\"]",
        )
    return any(re.search(p, text) for p in pats)


def spec_sections(root: Path) -> set:
    p = root / SPEC
    if not p.is_file():
        return set()
    return set(SPEC_HEAD.findall(p.read_text(encoding="utf-8")))


def survey(root: Path = ROOT) -> dict:
    root = Path(root)
    doc = root / DOC
    if not doc.is_file() or not (root / INDEX).is_file():
        return {"error": "docs/ui-coverage.md 或 ui/index.html 不在", "bad": [], "stat": {}}
    text = doc.read_text(encoding="utf-8")
    got = tables(text)
    have = corpus(root)
    secs = spec_sections(root)
    bad: list[str] = []

    for kind, rows in got.items():
        label = "结构区域" if kind == "region" else "控件与复合件"
        if not rows:
            bad.append(f"{label}：一张表都没有（或表头写法变了）")
        for no, cells in rows:
            if len(cells) != 6:
                bad.append(f"{label} 第 {no} 行：{len(cells)} 个格子，应为 6 个")
                continue
            name, sel, sect, value, status, gap = cells
            if not all((name, sel, sect, value, status, gap)):
                empty = [
                    k for k, v in zip(("元素", "选择器", "条款", "关键数值", "状态", "缺口"), cells) if not v
                ]
                bad.append(f"{label} 第 {no} 行（{name or '?'}）：空着 {'、'.join(empty)}")
            for span in SEL.findall(sel):
                for sigil, word in CLASS_OR_ID.findall(span):
                    if not has_selector(have, sigil, word):
                        bad.append(f"{label} 第 {no} 行（{name}）：选择器 `{sigil}{word}` 在界面上找不到")
            refs = SECT.findall(sect)
            if not refs:
                bad.append(f"{label} 第 {no} 行（{name}）：条款列没写 §N")
            for ref in refs:
                if secs and ref not in secs:
                    bad.append(f"{label} 第 {no} 行（{name}）：规范里没有第 {ref} 节")
            if not status.startswith(STATUS_MARKS):
                bad.append(f"{label} 第 {no} 行（{name}）：状态列要以 ✓ / ⚠ / ✗ 开头")

    # 结构反向：界面骨架里的区域必须都登记过
    sk = Skeleton()
    sk.feed((root / INDEX).read_text(encoding="utf-8"))
    listed = "\n".join(sel for _, cells in got["region"] for sel in cells[1:2])
    for parent, tag, cls in sk.out:
        key = f"`{'.' + cls if cls else tag}`"
        if key not in listed:
            bad.append(f"界面骨架：{parent} 下的 `{tag}{('.' + cls) if cls else ''}` 没在「一、结构区域」里登记")

    return {
        "error": None,
        "bad": bad,
        "stat": {
            "region": len(got["region"]),
            "control": len(got["control"]),
            "skeleton": len(sk.out),
        },
    }


def main(argv=None, root=ROOT) -> int:
    got = survey(root)
    if got["error"]:
        print(got["error"], file=sys.stderr)
        return 2
    if got["bad"]:
        print(f"界面元素覆盖矩阵 {len(got['bad'])} 处对不上（补矩阵或补界面，别让两边各说各话）：")
        for item in got["bad"]:
            print(f"  - {item}")
        return 1
    s = got["stat"]
    print(
        f"OK 覆盖矩阵 {s['region']} 个结构区域 + {s['control']} 个控件族，"
        f"界面骨架的 {s['skeleton']} 个直接子元素全都登记过"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
