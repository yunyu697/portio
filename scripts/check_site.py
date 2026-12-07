#!/usr/bin/env python3
"""离线说明页与这一版产品的对表：`docs/site/index.html` 不许写产品里没有的东西。

2026-12-05 界面重写后，设置面板、会话面板、传输队列、终端查找与分屏都已回到产品里；
旧黑名单里还留着「设置里」「会话栏」「传输队列」这些词，页面只要正常介绍现有能力就会被误判。
现在只留**确实没有的入口/路径**，不再拿能力名当禁词：

1. **版本串**：页面里出现的每一个版本号都得等于仓库版本（`ui/index.html` 的 span.ver），
   且至少出现三处（侧栏署名 / 首屏 / 安装包文件名或页脚）——装的是哪一版，页面上得写死。
2. **目录与章节**：侧栏 `#toc` 的每一项都要有对应 `<section id>`，每个 section 也都要进目录，
   顺序一致。少一节、多一节、锚点写错都会让读者跳到空处。
3. **不许许诺不存在的入口**：已知主机/文件面板/运行日志/快捷键不在「设置」里，
   也没有「传输台账」这个页面。页面里把路径写成这些就是假话，直接红。
   顺着这条也核一遍页面里点名的 `docs/...` 路径必须真存在。

这步不看渲染效果，只看页面说的和代码里有的对不对得上。
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "ui" / "index.html"
SITE = ROOT / "docs" / "site" / "index.html"

VER_RE = re.compile(r"\d+\.\d+\.\d+(?:-Alpha\d+|-RC\d+)?")
TOC_RE = re.compile(r'<nav id="toc">(.*?)</nav>', re.S)
TOC_LINK_RE = re.compile(r'<a href="#([^"]+)">')
SECTION_RE = re.compile(r'<section id="([^"]+)"')
DOCPATH_RE = re.compile(r"<code>(docs/[^<]+\.(?:md|html|json))</code>")

# 这一版产品里确实没有的入口/路径：页面上一旦写成「在哪做」，就是假话。
# 只禁承诺句，不禁能力名——设置面板、会话面板、传输队列、快捷键与分屏现在都有，
# 「传输队列」这类词出现在功能说明里是正常的（DT-417）。
FORBIDDEN = (
    "设置 → 已知主机",
    "设置 → 文件面板",
    "设置 → 运行日志",
    "设置 → 快捷键",
    "传输台账",
)


def read_version(ui_text: str) -> str:
    m = re.search(r'<span class="ver"[^>]*>(.*?)</span>', ui_text)
    return m.group(1).strip() if m else ""


def paged_versions(site_text: str) -> str:
    """去掉「版本与进度」那一节再找版本串：那一节本来就该提到上一版叫什么，
    要做的是别的节里不许留着过期版本号（读者会拿它去对安装包名字）。"""
    start = site_text.find('<section id="ver">')
    if start < 0:
        return site_text
    stop = site_text.find("</section>", start)
    return site_text[:start] + (site_text[stop:] if stop > 0 else "")


def check_versions(site_text: str, ver: str) -> list[str]:
    problems: list[str] = []
    for got in sorted(set(VER_RE.findall(paged_versions(site_text)))):
        if got != ver:
            problems.append(f"说明页版本串过期：{got} ≠ {ver}")
    if site_text.count(ver) < 3:
        problems.append(f"当前版本 {ver} 在说明页里只出现 {site_text.count(ver)} 次"
                        "（侧栏 / 首屏 / 安装或页脚，至少三处）")
    return problems


def check_toc(site_text: str) -> list[str]:
    problems: list[str] = []
    m = TOC_RE.search(site_text)
    if not m:
        return ["说明页里找不到 <nav id=\"toc\">（侧栏目录）"]
    toc = TOC_LINK_RE.findall(m.group(1))
    sections = SECTION_RE.findall(site_text)
    if len(toc) != len(set(toc)):
        problems.append("侧栏目录里有重复锚点")
    for anchor in toc:
        if anchor not in sections:
            problems.append(f"目录指向 #{anchor}，正文里没有这一节")
    for sec in sections:
        if sec not in toc:
            problems.append(f"正文有 section#{sec}，目录里没进去")
    if toc and sections and toc != [s for s in sections if s in toc]:
        problems.append("目录顺序与正文顺序不一致（读者按顺序翻会跳来跳去）")
    return problems


def check_claims(site_text: str) -> list[str]:
    problems: list[str] = []
    for bad in FORBIDDEN:
        if bad in site_text:
            line = site_text[:site_text.index(bad)].count("\n") + 1
            problems.append(f"说明页第 {line} 行还在写「{bad}」，这一版没有这个能力")
    for rel in sorted(set(DOCPATH_RE.findall(site_text))):
        if not (ROOT / rel).exists():
            problems.append(f"说明页点名的路径不存在：{rel}")
    return problems


def main() -> int:
    ui_text = UI.read_text(encoding="utf-8")
    site_text = SITE.read_text(encoding="utf-8")
    ver = read_version(ui_text)
    if not ver:
        print("FAIL 读不到 ui/index.html 里的版本串（span.ver）")
        return 1
    problems = check_versions(site_text, ver) + check_toc(site_text) + check_claims(site_text)
    if problems:
        for p in problems:
            print(f"FAIL {p}")
        print(f"共 {len(problems)} 处对不上（说明页 docs/site/index.html 与这一版产品不同步）")
        return 1
    sections = len(SECTION_RE.findall(site_text))
    print(f"OK 说明页 {sections} 节、目录一致、无越界承诺、版本 v{ver} 三处以上对得上")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
