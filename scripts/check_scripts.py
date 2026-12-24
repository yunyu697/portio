#!/usr/bin/env python3
"""脚本台账门禁（A58）：`scripts/` 下每个脚本都得说得出「谁在用它」，不许躺着没人跑。

为什么要这一条：到 1.4.9-Alpha6 为止 `scripts/` 堆了 71 个 py，其中一批是某轮现场量完就再没人碰的
一次性探针（`desktop_icon_compare.py`、`desktop_icon_size.py` 这类），既不被 import、也不进门禁、
文档里也一个字没提——它们不会报错，只会让人以为「这东西还在用」。这一版把「谁是入口、谁是库、
谁该删」写进 `docs/scripts.md`，并让门禁两头都对：

1. 正向：每个 `scripts/*.py` / `*.ps1` 必须是下面之一——
   - `test_*`（A35 的 discover 会跑到）；
   - 被别的脚本 `import`（库）；
   - 名字出现在 `rc.py`（门禁本体）；
   - 名字出现在 `.github/workflows/*.yml`（流水里跑）；
   - 名字出现在 `docs/scripts.md`（人跑的入口，登记过）。
   都不是 → 红，点名「没人用」，处置只有两种：删掉，或者写进 `docs/scripts.md`。
2. 反向：`docs/scripts.md` 里点到 `scripts/<某个文件>` 的，那个文件必须真在——台账指空同样红
   （文档里写着「跑 python scripts/<名>.py」，文件却早被删了，比没写更坑）。

判据只认「引用」不看「时长」：一个脚本半年没跑没关系，只要它还挂在门禁 / 流水 / 入口表里，
就是有人负责的；没人提的才算孤儿。

用法：
    python scripts/check_scripts.py        # 0 = 全登记；1 = 有孤儿或台账指空；2 = 台账本身不在
"""

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC_REL = Path("docs") / "scripts.md"
DOC_REF = re.compile(r"scripts/([A-Za-z0-9_\-]+\.(?:py|ps1))")


def script_files(root: Path) -> list[Path]:
    """要过账的脚本：`scripts/` 下的 py 与 ps1（`__init__.py` 这类壳不算）。"""
    d = Path(root) / "scripts"
    return sorted(p for p in d.iterdir()
                  if p.is_file() and p.suffix in (".py", ".ps1") and not p.name.startswith("__"))


def importers(root: Path, stem: str, files: list[Path]) -> list[str]:
    """谁 import 了 <stem>：只认 `import stem` / `from stem import …`（字符串里提到不算）。"""
    pat = re.compile(rf"^\s*(?:import\s+{re.escape(stem)}\b|from\s+{re.escape(stem)}\s+import)",
                     re.MULTILINE)
    out = []
    for p in files:
        if p.suffix != ".py" or p.stem == stem:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if pat.search(text):
            out.append(p.name)
    return out


def imports_of(path: Path) -> set[str]:
    """这个脚本 import 了哪些同目录模块（只是给报告用的明细，不参与判定）。"""
    try:
        tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return set()
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
    return {m + ".py" for m in out if m}


def survey(root: Path) -> dict:
    """把 scripts/ 逐个归类。返回 {files, how, orphans, dangling, doc, error}。"""
    root = Path(root)
    doc = root / DOC_REL
    if not doc.is_file():
        return {"error": f"台账不在：{DOC_REL}（每个脚本都得在这里登记它是干什么的）",
                "files": [], "how": {}, "orphans": [], "dangling": []}
    files = script_files(root)
    py_files = [p for p in files if p.suffix == ".py"]
    doc_names = set(DOC_REF.findall(doc.read_text(encoding="utf-8")))
    rc = root / "scripts" / "rc.py"
    rc_text = rc.read_text(encoding="utf-8") if rc.is_file() else ""
    wf_dir = root / ".github" / "workflows"
    wf_text = "\n".join(p.read_text(encoding="utf-8")
                        for p in sorted(wf_dir.glob("*.y*ml"))) if wf_dir.is_dir() else ""

    how, orphans = {}, []
    for p in files:
        users = importers(root, p.stem, py_files) if p.suffix == ".py" else []
        if p.name == "rc.py":
            how[p.name] = "入口（回归总入口）"
        elif p.suffix == ".py" and p.name.startswith("test_"):
            how[p.name] = "测试（A35 discover）"
        elif users:
            how[p.name] = "库（被 " + "、".join(users[:2]) + " import）"
        elif p.name in rc_text:
            how[p.name] = "门禁（rc.py）"
        elif p.name in wf_text:
            how[p.name] = "流水（workflow）"
        elif p.name in doc_names:
            how[p.name] = "入口（docs/scripts.md）"
        else:
            orphans.append(p.name)
    all_names = {p.name for p in files}
    dangling = sorted(n for n in doc_names if n not in all_names)
    return {"error": None, "files": files, "how": how, "orphans": orphans, "dangling": dangling,
            "doc": doc}


def main(argv=None, root=ROOT) -> int:
    got = survey(root)
    if got["error"]:
        print(got["error"], file=sys.stderr)
        return 2
    scripts = Path(root) / "scripts"
    if got["orphans"]:
        print(f"没人用的脚本 {len(got['orphans'])} 个（删掉，或写进 docs/scripts.md 说清谁在什么时候跑它）：")
        for name in got["orphans"]:
            n = len((scripts / name).read_text(encoding="utf-8").splitlines())
            print(f"  - scripts/{name}（{n} 行）")
        return 1
    if got["dangling"]:
        print(f"台账指着不存在的脚本 {len(got['dangling'])} 个（docs/scripts.md 该改了）：")
        for name in got["dangling"]:
            print(f"  - scripts/{name}")
        return 1
    kinds = {}
    for kind in got["how"].values():
        key = kind.split("（")[0]
        kinds[key] = kinds.get(key, 0) + 1
    detail = "、".join(f"{k} {v} 个" for k, v in sorted(kinds.items()))
    print(f"OK {len(got['files'])} 个脚本全都说得出谁在用（{detail}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
