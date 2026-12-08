"""把 alpha3_e2e.py 拍的自定义命令证据图并进 docs/shots/manifest.json。

shots.py 整份重写 manifest，只认识它自己那批；e2e 出的真链路证据会被写丢。
这里按文件名 upsert。Alpha5 这轮整跑 e2e 会把所有真链路图重拍一遍，
字节数以盘上为准重记一遍，免得清单与实际图对不上；图本身没变只是重拍，标签不动。
"""

import json
import os
import struct
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "shots")
MAN = os.path.join(OUT, "manifest.json")

A5 = [
    ("portio-light-cmds.png", "cmd-lib", "light",
     "自定义命令：左分组右命令，命令栏星标 2/20、库 2/120 条，旧命令栏已迁入"),
    ("portio-dark-cmds.png", "cmd-lib", "dark", "自定义命令（深色）"),
    ("portio-light-cmdrun.png", "cmd-run", "light",
     "运行命令：占位符 name 已填，两台会话都勾上再发"),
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
        print(f"  新增/更新 {file}  {w}×{h}  {n} B")
    # 同轮 e2e 重拍的老图：只核字节，不重写标签
    drift = 0
    for row in shots:
        path = os.path.join(OUT, row["file"])
        if not os.path.isfile(path):
            raise SystemExit(f"清单里有、盘上没有：{row['file']}")
        w, h, n = size_of(path)
        if row.get("bytes") != n:
            print(f"  重记字节 {row['file']}  {row.get('bytes')} -> {n} B")
            drift += 1
        row["width"], row["height"], row["bytes"] = w, h, n
    man["version"] = "1.2.7-Alpha5"
    man["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    tmp = MAN + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MAN)
    print(f"manifest 现有 {len(shots)} 条（重记字节 {drift} 张）")


if __name__ == "__main__":
    main()
