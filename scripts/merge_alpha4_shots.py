"""把 alpha4_e2e.py 拍的 4 张证据图并进 docs/shots/manifest.json。

shots.py 整份重写 manifest，只认识它自己那批；e2e 出的真链路证据会被写丢。
这里按文件名 upsert，不动其它条目。
"""

import json
import os
import struct
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "shots")
MAN = os.path.join(OUT, "manifest.json")

A4 = [
    ("alpha4-split-light.png", "split", "light", "会话分屏：两栏各占一半，活动栏顶部主色线"),
    ("alpha4-split-dark.png", "split", "dark", "会话分屏（深色）"),
    ("alpha4-sync-plan-light.png", "sync-plan", "light", "同步计划：上传方向、4 项含 1 冲突跳过、守护上传未开启"),
    ("alpha4-sync-watch-dark.png", "sync-watch", "dark", "守护上传（深色）：已传 1 · 14B · 刚上传 fresh.txt"),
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
    for file, scene, theme, label in A4:
        path = os.path.join(OUT, file)
        if not os.path.isfile(path):
            raise SystemExit(f"缺文件：{file}（先跑 scripts/alpha4_e2e.py）")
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
    man["version"] = "1.2.6-Alpha4"
    man["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    tmp = MAN + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MAN)
    print(f"manifest 现有 {len(shots)} 条")


if __name__ == "__main__":
    main()
