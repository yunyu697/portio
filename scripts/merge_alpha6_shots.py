"""把 Alpha6 单任务暂停的证据图并进 docs/shots/manifest.json。

alpha3_e2e.py 这轮重拍了队列 / 转发 / 权限三组图：队列布局没变，但画面从
「队列级暂停」换成了「某一行已暂停、行尾继续」；其余几组是同一轮重拍，字节也变了。
shots.py 整份重写 manifest 只认识它自己那批，所以这里按文件名 upsert。
"""

import json
import os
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
    man["version"] = "1.2.6-Alpha6"
    man["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    tmp = MAN + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MAN)
    print(f"manifest 现有 {len(shots)} 条")


if __name__ == "__main__":
    main()
