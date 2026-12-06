"""把 alpha3_e2e.py 拍的转发页证据图并进 docs/shots/manifest.json。

shots.py 整份重写 manifest，只认识它自己那批；e2e 出的真链路证据会被写丢。
这里按文件名 upsert，不动其它条目。Alpha5 换的是转发页布局，原有亮暗两张要按新字节更新。
"""

import json
import os
import struct
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "shots")
MAN = os.path.join(OUT, "manifest.json")

A5 = [
    ("portio-light-forward.png", "forward", "light", "端口转发：本地与动态两条规则，高级绑定默认关闭"),
    ("portio-dark-forward.png", "forward", "dark", "端口转发（深色）"),
    ("portio-light-forward-lan.png", "forward-lan", "light", "端口转发：高级 · 局域网已勾选，目标与端口可填"),
    ("portio-dark-forward-lan.png", "forward-lan", "dark", "端口转发：高级 · 局域网已勾选（深色）"),
    # 同一次 e2e 顺带重拍的队列 / 权限图：内容没改布局，但字节变了，清单得跟着走
    ("portio-light-queue.png", "queue", "light", "传输队列：并发 1 / 限速 1 MB/s / 暂停中，逐条进度"),
    ("portio-dark-queue.png", "queue", "dark", "传输队列（深色）：暂停态与逐条进度"),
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
    for file, scene, theme, label in A5:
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
    man["version"] = "1.2.6-Alpha5"
    man["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    tmp = MAN + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MAN)
    print(f"manifest 现有 {len(shots)} 条")


if __name__ == "__main__":
    main()
