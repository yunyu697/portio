"""把 alpha3_e2e.py 拍的「全库搜索 / 上次值按站点」证据图并进 docs/shots/manifest.json。

同 Alpha5/6/7/8 的做法：按文件名 upsert，别整份重写（shots.py 只认识它自己那批）。
这一轮整跑 e2e 会把所有真链路图重拍一遍，字节数以盘上为准重记，标签不动。
"""

import json
import os
import struct
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "shots")
MAN = os.path.join(OUT, "manifest.json")

A9 = [
    ("portio-light-libsearch.png", "lib-search", "light",
     "命令库面板（浅色）：搜索框里打「重启」，标题「全库搜「重启」」、计数「2 条 · 搜全库」，"
     "本站那条与别站那条都在，每条尾部标「分组 · 站点」"),
    ("portio-dark-valssite.png", "vals-site", "dark",
     "运行命令面板（深色）：两个占位符各带来源标签——本站填过的 svc 写「上次用过」，"
     "只有通用那条的 dest 写「上次·通用」"),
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
    for file, scene, theme, label in A9:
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
    man["version"] = "1.2.8-Alpha9"
    man["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    tmp = MAN + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MAN)
    print(f"manifest 现有 {len(shots)} 条（重记字节 {drift} 张）")


if __name__ == "__main__":
    main()
