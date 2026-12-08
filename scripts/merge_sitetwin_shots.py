"""把 alpha3_e2e.py 拍的「同一台机器的另一种写法」证据图并进 docs/shots/manifest.json。

同前几版：按文件名 upsert，不整份重写（shots.py 只认识它自己那批）。
这一轮整跑 e2e 会把所有真链路图重拍一遍，字节数以盘上为准重记，标签不动。
"""

import json
import os
import struct
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "shots")
MAN = os.path.join(OUT, "manifest.json")

SHOTS = [
    ("portio-dark-sitetwin.png", "site-twin", "dark",
     "运行面板（深色）：新会话用另一种写法连上同一台机器，行尾标「同机 · 127.0.0.1」——值记在那个键上"),
    ("portio-light-sitetwin.png", "site-twin-merged", "light",
     "运行面板（浅色）：点一下并过去之后，预填拿到原来那份值并标「上次用过」，行尾提示已消失"),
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
    for file, scene, theme, label in SHOTS:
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
    man["version"] = "1.2.10-Alpha2"
    man["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    tmp = MAN + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MAN)
    print(f"manifest 现有 {len(shots)} 条（重记字节 {drift} 张）")


if __name__ == "__main__":
    main()
