"""把某一版的四份 Release 资产并进 docs/artifacts.json。

与 `merge_a149_artifacts.py` 同一形态：digest 不走 `gh release view`（gh 在这台机上会卡在
凭据交互），改读 REST API 落下来的 `release.json`——那是 `fetch_release_assets.py` 取下来的
`assets` 数组，字段名与 gh 的 `--json assets` 一致。

用法（版本串默认取 package.json 的当前版本，tag 默认 `v<版本>`）：

    python scripts/fetch_release_assets.py v1.4.7-Alpha2 assets-1.4.7-Alpha2
    python scripts/merge_a1470_artifacts.py v1.4.7-Alpha2 assets-1.4.7-Alpha2

每一份都必须「盘上那份的 sha256 与字节数」= 「Release 上的 digest 与 size」，对不上就退出，
不写半截清单。
"""

import argparse
import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAN = os.path.join(ROOT, "docs", "artifacts.json")


def current_version():
    with open(os.path.join(ROOT, "package.json"), encoding="utf-8") as f:
        return json.load(f)["version"]


def platforms(ver, dirname):
    """平台名只许用 check_artifact_manifest.py 的枚举：
    windows-x64 / macos-universal / linux-deb / linux-appimage。"""
    return {
        f"Portio_{ver}_x64-setup.exe": "windows-x64",
        f"Portio_{ver}_universal.dmg": "macos-universal",
        f"Portio_{ver}_amd64.deb": "linux-deb",
        f"Portio_{ver}_amd64.AppImage": "linux-appimage",
    }


def sha256(path):
    import hashlib

    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def release_assets(dirname):
    """读盘上那份 API 结果：asset 名 → (digest, size)。"""
    meta = os.path.join(ROOT, dirname, "release.json")
    if not os.path.isfile(meta):
        raise SystemExit(f"缺 {dirname}/release.json（先用 REST API 取 assets）")
    with open(meta, encoding="utf-8") as f:
        data = json.load(f)
    got = {}
    for a in data.get("assets", []):
        digest = (a.get("digest") or "").replace("sha256:", "").strip()
        got[a["name"]] = (digest, int(a.get("size") or 0))
    return got


def main(argv=None):
    ap = argparse.ArgumentParser(description="把一版 Release 资产并进 docs/artifacts.json")
    ap.add_argument("tag", nargs="?", help="形如 v1.4.7-Alpha2；省略时取 v<package.json 版本>")
    ap.add_argument("dir", nargs="?", help="下载目录；省略时取 assets-<版本>")
    a = ap.parse_args(argv)
    ver = current_version()
    tag = a.tag or f"v{ver}"
    if tag.lstrip("v") != ver:
        raise SystemExit(f"tag「{tag}」与当前版本「{ver}」对不上——先跑 check_versions.py")
    dirname = a.dir or f"assets-{ver}"

    rel = release_assets(dirname)
    with open(MAN, encoding="utf-8") as f:
        man = json.load(f)
    rows = man["artifacts"]
    added = 0
    for name, plat in platforms(ver, dirname).items():
        path = os.path.join(ROOT, dirname, name)
        if not os.path.isfile(path):
            raise SystemExit(f"缺文件：{dirname}/{name}（先下载）")
        if name not in rel:
            raise SystemExit(f"Release 上没有 {name}")
        digest, size = rel[name]
        if not digest:
            raise SystemExit(f"{name} 的 Release digest 是空的")
        got = sha256(path)
        n = os.path.getsize(path)
        if got != digest or n != size:
            raise SystemExit(f"{name} 与 Release digest 对不上：{n} {got} vs {size} {digest}")
        row = {"version": ver, "platform": plat, "source": "ci", "tag": tag,
               "asset": name, "file": f"{dirname}/{name}", "bytes": n, "sha256": got,
               "delivered": time.strftime("%Y-%m-%d")}
        for i, old in enumerate(rows):
            if old.get("asset") == name and old.get("tag") == tag:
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
    print(f"artifacts 现有 {len(rows)} 条（{ver} 新增 {added} 条）")


if __name__ == "__main__":
    main()
