"""谁拍图谁记账：把一张刚拍的图的字节数与拍摄时刻写进 `docs/shots/manifest.json`。

`manifest.json` 是 A31 与 press-kit 的唯一真值。以前只有 `shots.py` 会写它，于是 e2e 自己
重拍的那几张（队列进度、守护上传、同步计划这类活读数）在清单里永远是上一次的字节数，
A31 一跑就报「图跟清单记的对不上」——谁写图谁记账，才不会有这种假红。

`takenAt` 是同一件事的另一半：A31 判「这张图是不是本版拍的」要看它。只更新 bytes 不更新时刻，
等于把刚拍的图标成旧的（1.4.9-Alpha9 就栽在这儿：`--sync` 对齐了版本与字节，图一张没重拍，
清单看着全新，A31 判绿——DT-1946）。

拍图脚本（`alpha3_e2e.py` / `alpha4_e2e.py` / `files_e2e.py`）共用本模块，别各写一份。
"""

import datetime
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.path.join(os.path.dirname(HERE), "docs", "shots")

# e2e 独有场景的名字（shots.py 拍不到：终端 ⋯ 要已连接会话）。清单里没有这张时，新建行要带说明。
E2E_ONLY_LABELS = {
    "termmenu": "终端 ⋯ 菜单（五行键位写全）",
    "sync-plan": "同步预览：树形勾选与计划说明",
    "namebox": "新建文件夹名框（列表内就地输入）",
}


def now_stamp():
    """拍图时刻，与 `shots.py` 同一个格式（本地时刻带偏移，秒级）。"""
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def sync_manifest_bytes(name, size=None, shots=None):
    """重拍一张图就把清单里那条的字节数与拍摄时刻跟上（清单里没有这张就补一行）。"""
    shots = shots or SHOTS
    path = os.path.join(shots, "manifest.json")
    stamp = now_stamp()
    if size is None:
        full = os.path.join(shots, name)
        if not os.path.isfile(full):
            return
        size = os.path.getsize(full)
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return
    rows = doc.get("shots") or []
    for row in rows:
        if row.get("file") == name:
            if row.get("bytes") != size or row.get("takenAt") != stamp:
                row["bytes"] = size
                row["takenAt"] = stamp
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(doc, f, ensure_ascii=False, indent=2)
            return
    # 盘上有图就必须有账，否则 A31 反过来会报「盘上的图不在清单」。照文件名拆场景与主题。
    theme = "dark" if name.startswith("portio-dark-") else "light"
    scene = name[len("portio-"):].rsplit(".", 1)[0]
    scene = scene[len("dark-"):] if scene.startswith("dark-") else scene[len("light-"):]
    rows.append({"file": name, "scene": scene, "theme": theme,
                 "label": E2E_ONLY_LABELS.get(scene, ""),
                 "width": 2360, "height": 1380, "bytes": size, "takenAt": stamp})
    doc["shots"] = rows
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
