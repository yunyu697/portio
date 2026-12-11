"""把 v1.4.0-Alpha4 的四份 Release 资产并进 docs/artifacts.json。

用法：
    gh release download v1.4.0-Alpha4 --repo yunyu697/portio --dir alpha4-assets
    python scripts/merge_a4_artifacts.py
"""

import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAN = os.path.join(ROOT, "docs", "artifacts.json")
DIR = "alpha4-assets"
TAG = "v1.4.0-Alpha4"
VER = "1.4.0-Alpha4"

# size / sha256 取自 Release 自己的 digest，再与盘上那份逐份对
# 平台名只许用 check_artifact_manifest.py 的枚举：windows-x64 / macos-universal / linux-deb / linux-appimage
ASSETS = [
    ("Portio_1.4.0-Alpha4_x64-setup.exe", "windows-x64", 4615431,
     "2c09d1c69576cc123c08a8264802503392df6d2ffd71e56262b5560fb642e4fb"),
    ("Portio_1.4.0-Alpha4_universal.dmg", "macos-universal", 13386222,
     "bde4836bc4ffaa3b2c834e44f6d5d416651a3aa93ac5e336eae09a8dfacb4ec7"),
    ("Portio_1.4.0-Alpha4_amd64.deb", "linux-deb", 8535860,
     "42683cb5c7f32e1c12c6d267220b0a6d639ab9f6d438c140d2a4b937f566fa64"),
    ("Portio_1.4.0-Alpha4_amd64.AppImage", "linux-appimage", 86292984,
     "b1d44175c2f69d045c229b49b69d629160769b7c1a5aa3e1ad5a74692bbd9035"),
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
