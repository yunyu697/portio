"""1.3.0-Alpha3：队列行多了「跟随 / ≤1M」这颗单条上限按钮，两张队列图重拍、
两张新证据图（行内 ≤1M + 小菜单同屏）入库后按盘上字节重记。"""

import json
import os
import struct
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "shots")
MAN = os.path.join(OUT, "manifest.json")

SHOTS = [
    ("portio-light-queue.png", "queue", "light",
     "传输队列：一条运行中暂停在 28%、另一条排队已暂停，行尾「继续」；每行带单条上限（跟随 / ≤1M）"),
    ("portio-dark-queue.png", "queue", "dark",
     "传输队列（深色）：单任务暂停态、逐条进度与行内单条上限"),
    ("portio-light-queue-cap.png", "queue-cap", "light",
     "传输队列：行内单条上限选中「≤1M」，小菜单四项（跟随 / ≤1M / ≤5M / ≤10M），当前档带标记"),
    ("portio-dark-queue-cap.png", "queue-cap", "dark",
     "传输队列（深色）：单条上限小菜单与「≤1M」当前档"),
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
        print(f"  新增/更新 {file}  {w}x{h}  {n} B")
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
    man["version"] = "1.3.0-Alpha3"
    man["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    tmp = MAN + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MAN)
    print(f"manifest 现有 {len(shots)} 条（重记字节 {drift} 张）")


if __name__ == "__main__":
    main()
