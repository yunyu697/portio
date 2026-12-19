"""把 v1.4.1-Alpha4 的四份 Release 资产并进 docs/artifacts.json。

与 merge_a143_artifacts.py 同一形态，差别只有一处：digest 不走 `gh release view`
（gh 在这台机上会卡在凭据交互），改读 `alpha14-4-assets/release.json`——那是用
GitHub REST API 取下来的 `assets` 数组，字段名与 gh 的 `--json assets` 一致。

用法：
    python scripts/fetch_release_assets.py v1.4.1-Alpha4 alpha14-4-assets     # 拉资产 + 落 release.json
    python scripts/merge_a143_artifacts.py
"""

import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAN = os.path.join(ROOT, "docs", "artifacts.json")
DIR = "alpha14-4-assets"
TAG = "v1.4.1-Alpha4"
VER = "1.4.1-Alpha4"

# 平台名只许用 check_artifact_manifest.py 的枚举：windows-x64 / macos-universal / linux-deb / linux-appimage
PLATFORMS = {
    f"Portio_{VER}_x64-setup.exe": "windows-x64",
    f"Portio_{VER}_universal.dmg": "macos-universal",
    f"Portio_{VER}_amd64.deb": "linux-deb",
    f"Portio_{VER}_amd64.AppImage": "linux-appimage",
}


def sha256(path):
    import hashlib

    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def release_assets():
    """读盘上那份 API 结果：asset 名 → (digest, size)。"""
    meta = os.path.join(ROOT, DIR, "release.json")
    if not os.path.isfile(meta):
        raise SystemExit(f"缺 {DIR}/release.json（先用 REST API 取 assets）")
    with open(meta, encoding="utf-8") as f:
        data = json.load(f)
    got = {}
    for a in data.get("assets", []):
        digest = (a.get("digest") or "").replace("sha256:", "").strip()
        got[a["name"]] = (digest, int(a.get("size") or 0))
    return got


def main():
    rel = release_assets()
    with open(MAN, encoding="utf-8") as f:
        man = json.load(f)
    rows = man["artifacts"]

    added = 0
    for name, plat in PLATFORMS.items():
        path = os.path.join(ROOT, DIR, name)
        if not os.path.isfile(path):
            raise SystemExit(f"缺文件：{DIR}/{name}（先下载）")
        if name not in rel:
            raise SystemExit(f"Release 上没有 {name}")
        digest, size = rel[name]
        if not digest:
            raise SystemExit(f"{name} 的 Release digest 是空的")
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
            added += 1
        print(f"  + {name}  {n} B  {got[:12]}…")

    tmp = MAN + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MAN)
    print(f"artifacts 现有 {len(rows)} 条（新增 {added} 条）")


if __name__ == "__main__":
    main()
