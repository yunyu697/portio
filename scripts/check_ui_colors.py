#!/usr/bin/env python3
"""界面色值门禁（A60）：界面文件里的颜色只许来自令牌。

为什么要有这一条：`docs/design-spec.md` 原本写着「颜色只能来自令牌，`check_design_tokens.py` 会拦」，
那个脚本随四皮肤坍缩成单一 HIG 皮肤时一起退场了，于是这句话成了空头支票——界面里新写一个
`#52c41a` 没有任何东西会红（A59 只能查出「文档点的文件不在」，查不出「规则没人执行」）。

判据：`ui/index.html` 与 `ui/main.js` 里出现的每一处色值字面量（`#rgb` `#rrggbb` `#rrggbbaa`
`rgb(` `rgba(` `hsl(` `hsla(`），当前行或上一行必须带一行标记，说明它为什么可以不是令牌：

    /* token-ok: 阴影材质，没有对应令牌 */          ← 对下行生效
    el.style.color = "#fff"; // token-ok: 掩码底色  ← 同行生效

成段的情况用块标记圈起来，块内每一处都算交代过：

    // token-ok-begin: xterm ANSI 16 色，语义由配色方案决定
    ...
    // token-ok-end

标记后面必须写理由（≥4 个字），`/* token-ok: */` 这种空话不算。CSS 令牌本体
（`ui/skins/*.css`）不在扫描范围——那里正是色值的唯一来源。

用法：
    python scripts/check_ui_colors.py        # 0 = 都交代过；1 = 有裸色值；2 = 界面文件不在
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ("ui/index.html", "ui/main.js")
# 色值字面量：十六进制 / 函数式。`#` 后面必须紧跟 3/4/6/8 位十六进制且右侧不是标识符字符，
# 这样 `href="#/hosts"`、`#drag-test` 这类选择器与锚点不会被误判。
COLOR = re.compile(
    r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![0-9a-zA-Z_-])"
    r"|\b(?:rgba?|hsla?)\s*\("
)
LINE_OK = re.compile(r"token-ok\s*:\s*(\S.*)$")
BLOCK_BEGIN = re.compile(r"token-ok-begin\s*:\s*(\S.*)$")
BLOCK_END = re.compile(r"token-ok-end\b")
MIN_REASON = 4


def _reason(text: str) -> str:
    """取标记里的理由；只用第一句，去掉收尾的注释符号。"""
    body = text.strip()
    for stop in ("*/", "-->", "#}"):
        cut = body.find(stop)
        if cut >= 0:
            body = body[:cut]
    return body.strip()


def strip_comments(text: str, kind: str) -> str:
    """把注释内容换成空格（保留换行与列数），注释里的色值不算数。

    注释里写「历史值 #000000」是说明，不是界面上的颜色；不剥掉的话，
    解释本身会被判成违规，最后只能靠往回删句子来换绿灯。
    """
    out = list(text)
    spans: list[tuple[int, int]] = []
    if kind == "html":
        for mm in re.finditer(r"<!--.*?-->", text, re.S):
            spans.append((mm.start(), mm.end()))
    for mm in re.finditer(r"/\*.*?\*/", text, re.S):
        spans.append((mm.start(), mm.end()))
    if kind == "js":
        for mm in re.finditer(r"//[^\n]*", text):
            spans.append((mm.start(), mm.end()))
    for start, end in spans:
        for i in range(start, end):
            if out[i] != "\n":
                out[i] = " "
    return "".join(out)


def survey(root: Path = ROOT) -> dict:
    """扫界面文件，返回 {"files": [..], "bare": [(文件, 行号, 色值, 行内容), ..]}。"""
    files: list[str] = []
    bare: list[tuple[str, int, str, str]] = []
    for rel in FILES:
        path = root / rel
        if not path.is_file():
            continue
        files.append(rel)
        kind = "html" if rel.endswith(".html") else "js"
        raw = path.read_text(encoding="utf-8").splitlines()
        code = strip_comments("\n".join(raw), kind).splitlines()
        in_block = False
        marked_prev = False  # 上一行是否是「带理由的行标记」，对当前行生效
        for idx, line in enumerate(raw, start=1):
            begin = BLOCK_BEGIN.search(line)
            if begin and _reason(begin.group(1)) and len(_reason(begin.group(1))) >= MIN_REASON:
                in_block = True
                continue
            if BLOCK_END.search(line):
                in_block = False
                continue
            own = LINE_OK.search(line)
            own_ok = bool(own and len(_reason(own.group(1))) >= MIN_REASON)
            here_ok = own_ok or in_block or marked_prev
            body = code[idx - 1] if idx - 1 < len(code) else ""
            for hit in COLOR.finditer(body):
                if not here_ok:
                    bare.append((rel, idx, hit.group(0), line.strip()[:120]))
            # 行标记只对紧接的下一行生效，不往下传
            marked_prev = own_ok
    return {"files": files, "bare": bare}


def main(argv=None, root: Path = ROOT) -> int:
    survey_data = survey(root)
    if not survey_data["files"]:
        print("界面文件不在：ui/index.html 与 ui/main.js 一个都没找到", file=sys.stderr)
        return 2
    bare = survey_data["bare"]
    head = f"扫描 {len(survey_data['files'])} 个界面文件"
    if not bare:
        print(f"{head}：色值全部来自令牌或已交代 → OK")
        return 0
    print(f"{head}：{len(bare)} 处裸色值没有交代", file=sys.stderr)
    for rel, line_no, token, text in bare:
        print(f"  {rel}:{line_no}  {token}   {text}", file=sys.stderr)
    print("处置：改用令牌（ui/skins/hig.css 里加一条），或就地说明理由 `token-ok: 为什么`", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
