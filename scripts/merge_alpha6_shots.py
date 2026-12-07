"""把 alpha3_e2e 这一轮重拍的证据图并进 docs/shots/manifest.json。

按文件名 upsert：队列 / 转发 / 权限这几组图每轮都由真链路重拍，字节会变，
但 shots.py 整份重写 manifest 只认识它自己那批；这里只改这批行的宽高与字节数。
版本串从 ui/index.html 现读，不再写死某一版。
"""

import json
import os
import re
import struct
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "shots")
MAN = os.path.join(OUT, "manifest.json")

A6 = [
    ("portio-light-queue.png", "queue", "light", "传输队列：一条运行中暂停在 28%，另一条排队已暂停，行尾「继续」"),
    ("portio-dark-queue.png", "queue", "dark", "传输队列（深色）：单任务暂停态与逐条进度"),
    ("portio-light-forward.png", "forward", "light", "端口转发：本地与动态两条规则，高级绑定默认关闭"),
    ("portio-dark-forward.png", "forward", "dark", "端口转发（深色）"),
    ("portio-light-forward-lan.png", "forward-lan", "light", "端口转发：高级 · 局域网已勾选，目标与端口可填"),
    ("portio-dark-forward-lan.png", "forward-lan", "dark", "端口转发：高级 · 局域网已勾选（深色）"),
    ("portio-light-perm.png", "perm", "light", "远端权限：3×3 rwx 勾选 + 三位八进制"),
    ("portio-dark-perm.png", "perm", "dark", "远端权限（深色）"),
    ("portio-light-find.png", "find", "light", "终端查找：ALPHA8-FIND-ONLY 命中 1/1，选中落在结果上"),
    ("portio-dark-find.png", "find", "dark", "终端查找（深色）"),
    ("portio-light-split.png", "split", "light", "会话分屏：两栏各占一半，各有自己的回滚与列数"),
    ("portio-dark-split.png", "split", "dark", "会话分屏（深色）"),
    ("portio-light-history.png", "history", "light", "命令历史：过滤命中 docker compose ps，Enter 发送 / 单击只填入"),
    ("portio-dark-history.png", "history", "dark", "命令历史（深色）"),
    ("portio-light-favs.png", "favs", "light", "书签与最近目录：按站点分桶，2/6 书签、2/5 最近"),
    ("portio-dark-favs.png", "favs", "dark", "书签与最近目录（深色）"),
    ("portio-light-scheme.png", "scheme", "light", "终端配色：Monokai .xcs 已导入，自定义档点亮"),
    ("portio-dark-scheme.png", "scheme", "dark", "终端配色（深色界面，终端配色不跟界面）"),
]


def size_of(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"不是 PNG：{path}")
    w, h = struct.unpack(">II", data[16:24])
    return w, h, len(data)


def main():
    with open(MAN, encoding="utf-8") as f:
        man = json.load(f)
    shots = man.setdefault("shots", [])
    for file, scene, theme, label in A6:
        path = os.path.join(OUT, file)
        if not os.path.isfile(path):
            raise SystemExit(f"缺文件：{file}（先跑 scripts/alpha3_e2e.py）")
        w, h, n = size_of(path)
        row = {"file": file, "scene": scene, "theme": theme, "label": label,
               "width": w, "height": h, "bytes": n}
        for i, old in enumerate(shots):
            if old.get("file") == file:
                shots[i] = row
                break
        else:
            shots.append(row)
        print(f"  {file}  {w}×{h}  {n} B")
    man["version"] = re.search(
        r'<span class="ver"[^>]*>([^<]+)</span>',
        open(os.path.join(ROOT, "ui", "index.html"), encoding="utf-8").read(),
    ).group(1).strip()
    man["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    tmp = MAN + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MAN)
    print(f"manifest 现有 {len(shots)} 条")


if __name__ == "__main__":
    main()
