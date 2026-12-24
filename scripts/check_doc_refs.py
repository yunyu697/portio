#!/usr/bin/env python3
"""文档引用门禁（A59）：现状文档里点到的仓库路径，必须真在盘上。

为什么要有这一条：`docs/` 里有一批文档在**声称现状**——「颜色只能来自 `ui/tokens.css`」
「`scripts/check_ui_scale.py` 会拦」「跑 `python scripts/check_changelog_fact.py`」。
这些路径被删、被改名、被写错之后，文档仍然一副理所当然的样子，读的人照着做才发现没有这个文件；
而门禁（A58）只管 `scripts/` 里的脚本有没有人用，管不到「文档说它存在」。

判据：扫 `docs/**/*.md` 与根 `README.md`，凡是反引号里以仓库顶层目录开头的路径
（`scripts/` `ui/` `crates/` `design/` `.github/` `assets/`），目标必须存在；带 `*` 的按 glob 判，
一个都匹配不上也算红。

不查的（写的是当时的事实，不回改）：

- `docs/progress.md`、`docs/autopilot-log.md`、`docs/release-notes.md`、`docs/audit-spacing.md`
  ——流水、日志、发布说明、审计快照；
- 根 `CHANGELOG.md` ——历史记录；
- 带日期（`2026-11-21`）或三段版本号（`v1.0.10-RC3`）的行 ——记录型句子；
- 围栏代码块里的行 ——多半是示例命令；
- `docs/shots/` 下的证据图 ——它们归 A31 与截图台账管。

用法：
    python scripts/check_doc_refs.py      # 0 = 都对得上；1 = 有指空的引用；2 = docs 目录不在
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOPS = ("scripts/", "ui/", "crates/", "design/", ".github/", "assets/")
HISTORY = {
    "progress.md",
    "autopilot-log.md",
    "release-notes.md",
    "audit-spacing.md",
    # 四皮肤时代的旧规范，2026-12-06 界面重写后作废；写的是当时的事实，不回改
    "design-spec-v1.md",
}
SKIP_ROOT = {"CHANGELOG.md"}
SKIP_PREFIX = ("docs/shots/",)
TICK = re.compile(r"`([^`\n]+)`")
RECORD_LINE = re.compile(r"20\d\d-\d\d-\d\d|\bv?\d+\.\d+\.\d+")
TRIM = "，。、；：）)】],.;:"
LINE_SUFFIX = re.compile(r":\d+(?:-\d+)?$")


def doc_files(root: Path) -> list[Path]:
    """要查的文档：`docs/` 顶层所有 md（去掉历史那几份）+ 根 README。

    `docs/ui/**` 是对稿与实测记录（每一轮长什么样、量到什么），写的是当时的事实，
    跟 `docs/progress.md` 同类，不在此列。
    """
    root = Path(root)
    out = [p for p in sorted((root / "docs").glob("*.md")) if p.name not in HISTORY]
    readme = root / "README.md"
    if readme.is_file():
        out.append(readme)
    return out


def refs_in(text: str) -> list[tuple[int, str]]:
    """抽出「看起来像仓库路径」的反引号内容，带行号。围栏代码块里的不算。"""
    out, fenced = [], False
    for no, line in enumerate(text.splitlines(), start=1):
        if line.strip().startswith("```"):
            fenced = not fenced
            continue
        if fenced or RECORD_LINE.search(line):
            continue
        for tok in TICK.findall(line):
            t = tok.strip()
            if not t.startswith(TOPS) or t.startswith(SKIP_PREFIX):
                continue
            if any(ch in t for ch in "<>…|()（） ") or "$" in t:
                continue
            out.append((no, LINE_SUFFIX.sub("", t.rstrip(TRIM))))
    return out


def missing_refs(root: Path, text: str) -> list[tuple[int, str]]:
    """引用里在盘上找不到的：带 `*` 的按 glob 判。"""
    root = Path(root)
    bad = []
    for no, rel in refs_in(text):
        if "*" in rel:
            if not any(root.glob(rel)):
                bad.append((no, rel))
        elif not (root / rel).exists():
            bad.append((no, rel))
    return bad


def survey(root: Path) -> dict:
    root = Path(root)
    if not (root / "docs").is_dir():
        return {"error": "docs 目录不在", "files": [], "bad": {}}
    files = doc_files(root)
    bad = {}
    for p in files:
        got = missing_refs(root, p.read_text(encoding="utf-8"))
        if got:
            bad[str(p.relative_to(root)).replace("\\", "/")] = got
    return {"error": None, "files": files, "bad": bad}


def main(argv=None, root=ROOT) -> int:
    got = survey(root)
    if got["error"]:
        print(got["error"], file=sys.stderr)
        return 2
    total = sum(len(v) for v in got["bad"].values())
    if total:
        print(f"文档指着不存在的仓库路径 {total} 处（改写文档，或把文件补回来）：")
        for rel, items in got["bad"].items():
            for no, tok in items:
                print(f"  - {rel}:{no} → {tok}")
        return 1
    print(f"OK {len(got['files'])} 份文档里的仓库路径都对得上盘上现状")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
