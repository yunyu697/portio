"""把 alpha3_e2e.py 的 alpha10 组拍的六张证据图并进 docs/shots/manifest.json。

为什么单独一步：shots.py 只认识它自己那 12 张基础场景，整份重写会吞掉
e2e 出的历史证据（Alpha9 就丢过 9 条）。这里按文件名 upsert，另把仍在盘上、
已被 e2e 重拍过的老条目按实际字节刷新——A31 要拿清单记的字节逐张对盘上那份，
图换了不刷新就是假绿。

用法：
    python scripts/merge_alpha10_shots.py
"""

import json
import os
import struct
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "shots")
MAN = os.path.join(OUT, "manifest.json")

ALPHA10 = [
    ("portio-light-cmdbar.png", "cmdbar", "light", "命令栏：一格一条芯片，点一下发出去"),
    ("portio-dark-cmdbar.png", "cmdbar", "dark", "命令栏：一格一条芯片，点一下发出去"),
    ("portio-light-compose.png", "compose", "light", "撰写窗格：贴底抽屉，草稿只留本机"),
    ("portio-dark-compose.png", "compose", "dark", "撰写窗格：贴底抽屉，草稿只留本机"),
    ("portio-light-rules.png", "rules", "light", "触发规则：文本/正则匹配，标色 · 提示 · 发送"),
    ("portio-dark-rules.png", "rules", "dark", "触发规则：文本/正则匹配，标色 · 提示 · 发送"),
]


def png_size(path):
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

    for file, scene, theme, label in ALPHA10:
        path = os.path.join(OUT, file)
        if not os.path.isfile(path):
            raise SystemExit(f"缺文件：{file}（先跑 python scripts\\alpha3_e2e.py）")
        w, h, n = png_size(path)
        row = {"file": file, "scene": scene, "theme": theme, "label": label,
               "width": w, "height": h, "bytes": n}
        for i, old in enumerate(shots):
            if old.get("file") == file:
                shots[i] = row
                break
        else:
            shots.append(row)
        print(f"  + {file}  {w}×{h}  {n} B")

    fresh = 0
    for item in shots:
        if not isinstance(item, dict):
            continue
        path = os.path.join(OUT, str(item.get("file") or ""))
        if not item.get("file") or not os.path.isfile(path):
            continue
        w, h, n = png_size(path)
        if (item.get("width"), item.get("height"), item.get("bytes")) != (w, h, n):
            item["width"], item["height"], item["bytes"] = w, h, n
            fresh += 1
            print(f"  ~ {item['file']}  {n} B")
    print(f"刷新了 {fresh} 条字节数")

    ver = "1.2.6-Alpha10"
    with open(os.path.join(ROOT, "package.json"), encoding="utf-8") as f:
        ver = json.load(f).get("version") or ver
    man["version"] = ver
    man["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    tmp = MAN + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MAN)
    print(f"manifest 现有 {len(shots)} 条，版本 {ver}")


if __name__ == "__main__":
    main()
