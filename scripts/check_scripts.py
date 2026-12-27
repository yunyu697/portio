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

3. 顺带管 `rc.py` 自己的接线：计划表（`CHECKS`）、分发处（`elif code == "Ax"`）、模块首部那行
   `A1–Ax` 三段必须对得上。以前这三段只靠四条 `test_rc_*.py` 比对，而它们只在整库单测里跑——
   1.4.9-Alpha6 加 A58 时计划表与分派都进了、首部没进位，单跑门禁与四道文档门禁全绿，
   整库 703 条却有 4 红（`57 != 58`）。首部那行不是注释摆设，它是测试的真值来源。

用法：
    python scripts/check_scripts.py        # 0 = 全登记且接线一致；1 = 有孤儿 / 台账指空 / 接线不一致；2 = 台账本身不在
"""

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC_REL = Path("docs") / "scripts.md"
DOC_REF = re.compile(r"scripts/([A-Za-z0-9_\-]+\.(?:py|ps1))")
RC_REL = Path("scripts") / "rc.py"
HEADER = re.compile(r"A1\s*[–\-—]\s*A(\d+)")
PLAN_ITEM = re.compile(r'\("A(\d+)"')
DISPATCH = re.compile(r'^\s*(?:el)?if\s+code\s*==\s*"A(\d+)"', re.MULTILINE)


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


def plan_codes(text: str) -> list[int]:
    """计划表里的门禁号：优先按语法树取 `plan = [(...), ...]`，取不到再退回正则。

    为什么不用正则一路扫：`rc.py` 后面还有 `results.append(("A49", …))` 这种结果元组，
    全文正则会把同一个号数两遍，报出假的重号——判据自己先得是对的对象（DT-61）。
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:
        tree = None
    best: list[str] = []
    if tree is not None:
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.List):
                continue
            if not any(isinstance(t, ast.Name) and t.id == "plan" for t in node.targets):
                continue
            codes = []
            for elt in node.value.elts:
                if not isinstance(elt, ast.Tuple) or not elt.elts:
                    continue
                first = elt.elts[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    codes.append(first.value)
            if len(codes) > len(best):
                best = codes
    if not best:
        return [int(m.group(1)) for m in PLAN_ITEM.finditer(text)]
    return [int(c[1:]) for c in best if re.fullmatch(r"A\d+", c)]


def parse_rc(text: str) -> dict:
    """读 `rc.py` 的三段接线：首部编号、计划表、分发分支。

    分派认 `if/elif code == "A<号>"`——一条门禁只要在任何地方写了分支就算数，
    这样「删了计划表忘了删分支」也躲不过去。
    `plan` 为空就当「这份不是 rc 本体」（夹具里的小文件），不掺和接线判定。
    """
    lines = text.splitlines()
    header = None
    for line in lines[:60]:
        m = HEADER.search(line)
        if m:
            header = int(m.group(1))
            break
    dispatch = [int(m.group(1)) for m in DISPATCH.finditer(text)]
    return {"header": header, "plan": plan_codes(text), "dispatch": dispatch}


def wiring_issues(text: str) -> list[str]:
    """三段对不上就说清差在哪：加门禁不是只改计划表一行。"""
    got = parse_rc(text)
    if not got["plan"]:
        return []
    issues = []
    if got["header"] is None:
        issues.append("首部没有 `A1–Ax` 编号行（它是四条 test_rc_* 的真值来源）")
    dup = sorted({c for c in got["plan"] if got["plan"].count(c) > 1})
    if dup:
        issues.append("计划表里重号：" + "、".join(f"A{c}" for c in dup) + "（取号得跟着上一个往后排）")
    last = max(got["plan"])
    if got["header"] is not None and got["header"] != last:
        issues.append(f"首部写 A1–A{got['header']}，计划表最大号是 A{last}（加/删门禁时这行要一起进位）")
    missing = sorted(set(got["plan"]) - set(got["dispatch"]))
    if missing:
        issues.append("计划表点名、分发处没有分支：" + "、".join(f"A{c}" for c in missing))
    extra = sorted(set(got["dispatch"]) - set(got["plan"]))
    if extra:
        issues.append("分发处有分支、计划表没点名：" + "、".join(f"A{c}" for c in extra))
    return issues


def shot_stamp_issues(root: Path, extra: dict | None = None) -> list[str]:
    """自己往 docs/shots/ 写图、却不烙界面指纹的脚本。

    2026-12-27 现场：`multwin_e2e.py` 自己开文件写两张图，没走 `App.shot()` 那道闸，
    也没调 `sync_manifest_bytes()`，A31 只看到「字节对得上、没有指纹」，
    单人分辨不出是「没真重拍」还是「拍了没登记」。判据在这里拦死。
    """
    keep = {"shots.py", "shots_round.py", "shots_manifest.py"}   # 这三个本身就是清单的出入口
    scripts = Path(root) / "scripts"
    writes = re.compile(r"os\.path\.join\(\s*(?:a3\.)?SHOTS")
    issues = []
    for p in sorted(scripts.glob("*.py")):
        if p.name in keep or p.name.startswith("test_"):
            continue
        text = p.read_text(encoding="utf-8")
        # 只算「自己开文件写进 docs/shots」：走 App.shot() 的脚本不碰路径，
        # `TAKE_SHOTS` / `--no-shots` 这种字样也不算。
        if writes.search(text) and '"wb"' in text and ".png" in text and "sync_manifest_bytes" not in text:
            issues.append(f"scripts/{p.name} 自己往 docs/shots/ 写图，却没调 sync_manifest_bytes"
                          "（图换了清单里就没指纹，A31 判红）")
    return issues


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
            "wiring": wiring_issues(rc_text), "doc": doc}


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
    if got["wiring"]:
        print("rc.py 三段接线对不上（计划表 / 分发处 / 首部编号）：")
        for line in got["wiring"]:
            print(f"  - {line}")
        return 1
    stamps = shot_stamp_issues(root)
    if stamps:
        print("出图脚本没把界面指纹写进清单：")
        for line in stamps:
            print(f"  - {line}")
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
