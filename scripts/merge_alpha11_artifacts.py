"""把 v1.4.0-Alpha1 的四份 Release 资产并进 docs/artifacts.json。

用法：
    python scripts/merge_alpha11_artifacts.py
"""

import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAN = os.path.join(ROOT, "docs", "artifacts.json")
DIR = "alpha11-assets"
TAG = "v1.4.0-Alpha1"
VER = "1.4.0-Alpha1"

# (asset 文件名, 平台名, size, sha256)——size/sha256 均取自 Release 自己给的 digest，再与盘上那份逐份对
# 平台名只许用 check_artifact_manifest.py 的枚举：windows-x64 / macos-universal / linux-deb / linux-appimage
# （写 windows-nsis、macos-dmg 这类「按产物类型起的名」会被 A48 判红，见 DP-109）
ASSETS = [
    ("Portio_1.4.0-Alpha1_x64-setup.exe", "windows-x64", 4600145,
     "aaba8652c4b63ccb6f67bd91cf169100a01a6af0d51fe1f35002f12b7d8ed496"),
    ("Portio_1.4.0-Alpha1_universal.dmg", "macos-universal", 13347755,
     "3af2582eec42244347faafe0c3c23a34413af08fbe4714ee02a80d6cdfab7979"),
    ("Portio_1.4.0-Alpha1_amd64.deb", "linux-deb", 8513486,
     "d964d70080c895eeb31dd4f924de9ee934bedf8b8f91f6a790ce45de7f8a6d62"),
    ("Portio_1.4.0-Alpha1_amd64.AppImage", "linux-appimage", 86284792,
     "28811005ad9fe7fd5486e9e82aff321dbfaeee8f21bdc14288db9f47b40d8110"),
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
