"""把 files_e2e.py 顺手拍的证据图并进 docs/shots/manifest.json。

为什么单独一步：shots.py 每次整份重写 manifest（它只知道自己那 12 张），
e2e 出的 5 张真链路证据会被写丢。这里按文件名 upsert，不改动其它条目。
"""

import json
import os
import struct
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "shots")
MAN = os.path.join(OUT, "manifest.json")

E2E = [
    ("portio-light-files.png", "files", "文件栏：远端真目录 + 行尾「更多」入口"),
    ("portio-light-files-menu.png", "files-menu", "文件右键菜单：编辑 / 下载 / 重命名 / 复制路径 / 删除"),
    ("portio-light-editor.png", "editor", "远端文本就地编辑：等宽编辑框 + Ctrl+S 写回"),
    ("portio-light-local.png", "local", "本机栏：同一套文件操作"),
    ("portio-light-update.png", "update", "预发布态：稳定通道置灰并写明原因"),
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
    for file, scene, label in E2E:
        path = os.path.join(OUT, file)
        if not os.path.isfile(path):
            raise SystemExit(f"缺文件：{file}（先跑 scripts/files_e2e.py）")
        w, h, n = size_of(path)
        row = {"file": file, "scene": scene, "theme": "light", "label": label,
               "width": w, "height": h, "bytes": n}
        for i, old in enumerate(shots):
            if old.get("file") == file:
                shots[i] = row
                break
        else:
            shots.append(row)
        print(f"  {file}  {w}×{h}  {n} B")
    man["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    tmp = MAN + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MAN)
    print(f"manifest 现有 {len(shots)} 条")


if __name__ == "__main__":
    main()
