"""把 alpha3_e2e.py 的 alpha11 组拍的那张证据图并进 docs/shots/manifest.json。

为什么单独一步：shots.py 只认识它自己那 12 张基础场景，整份重写会吞掉 e2e 出的历史证据。
这里按文件名 upsert，另把仍在盘上、已被 e2e 重拍过的老条目按实际字节刷新——
A31 要拿清单记的字节逐张对盘上那份，图换了不刷新就是假绿。

用法：
    python scripts/merge_alpha11_shots.py
"""

import json
import os
import struct
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "shots")
MAN = os.path.join(OUT, "manifest.json")

# 1.4.0-Alpha1：抽屉头只剩三个钮，其余五个动作在「更多」里；命令栏入口已上顶栏
ALPHA11 = [
    ("portio-light-drawer-more.png", "drawer-more", "light",
     "文件抽屉头：队列 / 更多 / 关闭三个钮，「更多」五行 · 命令栏在顶栏"),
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

    for file, scene, theme, label in ALPHA11:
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

    ver = "1.4.0-Alpha1"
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
