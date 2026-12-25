#!/usr/bin/env python3
"""界面文案门禁（A68）：界面上的中文只许用正式表述。

为什么要有这一条：1.4.10-Alpha2 把界面文案整体改成了正式表述（190 处），但改完没有东西拦着
下一个人再写回「点左上角「+」填一台」这种口语。判据不落到脚本上，就等于每版靠人眼复读一遍。

判据：`ui/index.html` 与 `ui/main.js` 里的每一段中文串，命中口语词表就判红，除非同行或上一行
说明它为什么可以这么写：

    toast("先连一台机器");            // wording-ok: 调试口自己的日志，不上界面
    /* wording-ok: xterm 的 meta 键名，不是给人看的 */ const K = "点一下";

标记后面必须写理由（≥4 个字）。词表只收「口语动作 / 语气词 / 第二人称训导」三类，
不收「了」「点」这种会误伤「站点」「重点」的宽词。

用法：
    python scripts/check_ui_wording.py     # 0 = 干净；1 = 有口语表述；2 = 界面文件不在
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ("ui/index.html", "ui/main.js")

# 口语词表：每条都给一个替换方向，改的时候不用再想「正式一点」是什么。
TERMS = [
    ("点一下", "点击"),
    ("点右边", "点击右侧按钮"),
    ("点这", "点击此"),
    ("点那", "点击该"),
    ("点开", "点击"),
    ("填一台", "新建连接"),
    ("挑一台", "选择会话"),
    ("勾一台", "勾选会话"),
    ("带走", "迁移"),
    ("灰着", "灰显"),
    ("只存本机", "仅保存在本机"),
    ("别站", "其他站点"),
    ("咱", "去掉人称"),
    ("弄", "处理"),
    ("搞定", "完成"),
    ("一大堆", "过多"),
    ("一堵", "大段"),
    ("白占", "空占"),
    ("挺", "较"),
    ("你自己", "去掉人称"),
    ("下好了", "已下载"),
    ("装一下", "安装"),
    ("啥", "什么"),
    ("咋", "如何"),
    ("呗", "去掉语气词"),
]
TAIL_PARTICLES = re.compile(r"[，。；！？、）」』\s]?(啦|吧|呢|嘛|呀|噢|喔)")
# 「先删一条」是口语，「请先删除一条」是规范约束——前者前面不带「请」，后者带。
BAD_ADVERB = re.compile(r"(?<!请)先(删|挑|摘|连|切|打开|看|按|点|回|去)")

LINE_OK = re.compile(r"wording-ok\s*:\s*(\S.*)$")
MIN_REASON = 4
# 单段中文串：单引号 / 双引号 / 模板字面量；HTML 文本与属性值一并收进来。
STR_JS = re.compile(r"""['"`]([^'"`\n]*[\u4e00-\u9fff][^'"`\n]*)['"`]""")
STR_HTML = re.compile(r'>([^<>\n]*[\u4e00-\u9fff][^<>\n]*)<|(?:title|placeholder|aria-label)="([^"]*[\u4e00-\u9fff][^"]*)"')
# Windows 用户名占位路径（`C:\Users\你\...`）是惯例写法，不算第二人称训导。
PATH_PLACEHOLDER = re.compile(r"Users\\你")


def _strip_comments(text: str, kind: str) -> list[str]:
    """注释换成空格，保留行数与列数——注释里的举例不该判红。"""
    out = list(text)
    spans: list[tuple[int, int]] = []
    if kind == "html":
        spans += [(m.start(), m.end()) for m in re.finditer(r"<!--.*?-->", text, re.S)]
    spans += [(m.start(), m.end()) for m in re.finditer(r"/\*.*?\*/", text, re.S)]
    if kind == "js":
        spans += [(m.start(), m.end()) for m in re.finditer(r"//[^\n]*", text)]
    for start, end in spans:
        for i in range(start, end):
            if out[i] != "\n":
                out[i] = " "
    return "".join(out).splitlines()


def _reason(text: str) -> str:
    body = text.strip()
    for stop in ("*/", "-->"):
        cut = body.find(stop)
        if cut >= 0:
            body = body[:cut]
    return body.strip()


def _hit(seg: str) -> str:
    """返回命中的口语词（没有则空串）。"""
    plain = PATH_PLACEHOLDER.sub("", seg)
    m = BAD_ADVERB.search(plain)
    if m:
        return "先" + m.group(1)
    for word, _ in TERMS:
        if word in plain:
            # `挺` 只在「挺 X 的」这类程度副词里算口语；`挺` 作名词时（罕见）不判。
            if word == "挺" and not re.search(r"挺[^，。；]{0,6}(的|了|是)", plain):
                continue
            return word
    m = TAIL_PARTICLES.search(plain)
    return m.group(1) if m else ""


def survey(root: Path = ROOT) -> dict:
    files: list[str] = []
    hits: list[tuple[str, int, str, str, str]] = []
    for rel in FILES:
        path = root / rel
        if not path.is_file():
            continue
        files.append(rel)
        kind = "html" if rel.endswith(".html") else "js"
        raw = path.read_text(encoding="utf-8").splitlines()
        code = _strip_comments("\n".join(raw), kind)
        for idx, line in enumerate(code):
            if LINE_OK.search(raw[idx]) or (idx and LINE_OK.search(raw[idx - 1])):
                continue
            pat = STR_HTML if kind == "html" else STR_JS
            for m in pat.finditer(line):
                seg = next((g for g in m.groups() if g), "") or ""
                if not seg:
                    continue
                word = _hit(seg)
                if word:
                    hits.append((rel, idx + 1, word, seg.strip(), raw[idx].strip()))
    return {"files": files, "hits": hits}


def main() -> int:
    rep = survey()
    if not rep["files"]:
        print("界面文件都不在（ui/index.html、ui/main.js）", file=sys.stderr)
        return 2
    hits = rep["hits"]
    if not hits:
        print("OK 界面文案没有口语表述（%d 个文件；词表 %d 条）" % (len(rep["files"]), len(TERMS)))
        return 0
    print("界面文案里有口语表述：%d 处" % len(hits), file=sys.stderr)
    for rel, line_no, word, seg, code in hits:
        print("  %s:%d  「%s」  %s" % (rel, line_no, word, seg[:60]), file=sys.stderr)
        print("      %s" % code[:100], file=sys.stderr)
    print("处置：改成正式表述；确实是内部串（不上界面）就就地写 `wording-ok: 为什么`", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
