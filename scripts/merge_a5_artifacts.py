"""把 v1.4.0-Alpha5 的四份 Release 资产并进 docs/artifacts.json。

用法：
    gh release download v1.4.0-Alpha5 --repo yunyu697/portio --dir alpha5-assets
    python scripts/merge_a5_artifacts.py
"""

import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAN = os.path.join(ROOT, "docs", "artifacts.json")
DIR = "alpha5-assets"
TAG = "v1.4.0-Alpha5"
VER = "1.4.0-Alpha5"

# size / sha256 取自 Release 自己的 digest，再与盘上那份逐份对
# 平台名只许用 check_artifact_manifest.py 的枚举：windows-x64 / macos-universal / linux-deb / linux-appimage
ASSETS = [
    ("Portio_1.4.0-Alpha5_x64-setup.exe", "windows-x64", 4615055,
     "549eefd07410d1d80ffb8df9f374ab852a94594576413a1b39ed91728bc0afc0"),
    ("Portio_1.4.0-Alpha5_universal.dmg", "macos-universal", 13385187,
     "6b798d29e53ad4663395641ac115c12e3684995c5893b762fd00df0b7e395bf7"),
    ("Portio_1.4.0-Alpha5_amd64.deb", "linux-deb", 8535992,
     "283c972552af916e7bc469abce343b1b96bbc2a311e51419a7447e1de98fe7e3"),
    ("Portio_1.4.0-Alpha5_amd64.AppImage", "linux-appimage", 86292984,
     "8b29c0369d9138097bed14e233866d2f6e8b7de9e25189c43d3d1a186e8b0ef7"),
]


def sha256(path):
    import hashlib

    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    with open(MAN, encoding="utf-8") as f:
        man = json.load(f)
    rows = man["artifacts"]

    for name, plat, size, digest in ASSETS:
        path = os.path.join(ROOT, DIR, name)
        if not os.path.isfile(path):
            raise SystemExit(f"缺文件：{DIR}/{name}（先 gh release download）")
        got = sha256(path)
        n = os.path.getsize(path)
        if got != digest or n != size:
            raise SystemExit(f"{name} 与 Release digest 对不上：{n} {got} vs {size} {digest}")
        row = {"version": VER, "platform": plat, "source": "ci", "tag": TAG,
               "asset": name, "file": f"{DIR}/{name}", "bytes": n, "sha256": got,
               "delivered": time.strftime("%Y-%m-%d")}
        for i, old in enumerate(rows):
            if old.get("asset") == name and old.get("tag") == TAG:
                rows[i] = row
                break
        else:
            rows.append(row)
        print(f"  + {name}  {n} B  {got[:12]}…")

    tmp = MAN + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MAN)
    print(f"artifacts 现有 {len(rows)} 条")


if __name__ == "__main__":
    main()
