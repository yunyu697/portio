#!/usr/bin/env python3
"""一版收口只跑这一条：下载四份 Release 资产 → 逐份核 sha256/字节 → 并进 `docs/artifacts.json`
→ 顺手跑 A48。

以前每版都新造一份 `merge_<版本>_artifacts.py`：`merge_a9`、`merge_a10` …… `merge_a1470`，
十八份、一千六百多行，彼此的差别只有版本串与目录名。这类脚本每版都要我手抄一遍，抄错的代价
是「清单里记的是上一版的字节」；攒到这一版已经没有哪一份是「当前那份」，只有一摞历史。

现在只留这一个入口，参数是版本串：

    python scripts/release_assets.py                        # tag 取 v<package.json 版本>
    python scripts/release_assets.py v1.4.9-Alpha7          # 指定 tag
    python scripts/release_assets.py --dir assets-x         # 资产已经下好了，只核 + 并 + 跑 A48
    python scripts/release_assets.py --no-download          # 盘上没有就报错，不联网
    python scripts/release_assets.py --no-gate              # 只并清单，不跑 A48（离线自测用）

三条硬规矩（少一条都不写清单）：

1. tag 必须等于当前版本：`v<package.json 的 version>`。tag 与版本对不上时不许「先并了再说」。
2. 每份都必须「盘上 sha256 + 字节」=「Release 的 digest + size」，差一个字节就整批不写，
   免得清单里出现半截状态。
3. 只认 `check_artifact_manifest.py` 那套平台枚举与四个文件名，多一份不认、少一份不写。

退出码：0 全部对上（A48 也绿或明确报未验但无 FAIL）；1 有对不上的地方；4 A48 报未验。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "docs" / "artifacts.json"
REPO = "yunyu697/portio"
TOKEN_FILE = r"C:\ProgramData\.gh_tok"

# 平台名只许用 check_artifact_manifest.py 的枚举
PLATFORMS = ("windows-x64", "macos-universal", "linux-deb", "linux-appimage")


class MergeError(RuntimeError):
    """有对不上的地方：一个字节都不写。"""


def current_version(root: Path = ROOT) -> str:
    with (root / "package.json").open(encoding="utf-8") as f:
        return json.load(f)["version"]


def asset_table(ver: str) -> dict[str, str]:
    """这一版的四份资产 → 平台名。"""
    return {
        f"Portio_{ver}_x64-setup.exe": "windows-x64",
        f"Portio_{ver}_universal.dmg": "macos-universal",
        f"Portio_{ver}_amd64.deb": "linux-deb",
        f"Portio_{ver}_amd64.AppImage": "linux-appimage",
    }


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_release_meta(dirname: Path) -> dict[str, tuple[str, int]]:
    """读 `release.json`（GitHub REST API 的 releases/tags 结果）：asset 名 → (digest, size)。"""
    meta = dirname / "release.json"
    if not meta.is_file():
        raise MergeError(f"缺 {meta}（先让本脚本下载，或用 fetch 拿到 assets 清单）")
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise MergeError(f"{meta} 读不成 JSON（{e}）")
    got: dict[str, tuple[str, int]] = {}
    for a in data.get("assets") or []:
        name = str(a.get("name") or "")
        if not name:
            continue
        digest = str(a.get("digest") or "").replace("sha256:", "").strip()
        got[name] = (digest, int(a.get("size") or 0))
    if not got:
        raise MergeError(f"{meta} 里一份资产都没有")
    return got


def verify(dirname: Path, ver: str) -> list[tuple[str, str, int, str]]:
    """核四个文件：返回 [(asset, platform, bytes, sha256)]，任何一份对不上就抛。"""
    rel = read_release_meta(dirname)
    out: list[tuple[str, str, int, str]] = []
    for name, plat in asset_table(ver).items():
        path = dirname / name
        if not path.is_file():
            raise MergeError(f"缺文件：{path}（先下载）")
        if name not in rel:
            raise MergeError(f"Release 上没有 {name}")
        digest, size = rel[name]
        if not digest:
            raise MergeError(f"{name} 的 Release digest 是空的，没得核")
        got, n = sha256_of(path), path.stat().st_size
        if n != size or got != digest:
            raise MergeError(f"{name} 与 Release 对不上：盘上 {n} B {got[:12]}…，"
                             f"Release {size} B {digest[:12]}…")
        out.append((name, plat, n, got))
    return out


def merge(manifest: Path, ver: str, tag: str, dirname: str,
          files: list[tuple[str, str, int, str]], delivered: str | None = None) -> tuple[int, int]:
    """把四条并进清单；同一 tag 同一份已存在时原地替换（可重跑）。返回（总数，新增）。"""
    data = json.loads(manifest.read_text(encoding="utf-8"))
    rows = data.get("artifacts")
    if not isinstance(rows, list):
        raise MergeError(f"{manifest} 里没有 artifacts 那一串")
    day = delivered or time.strftime("%Y-%m-%d")
    added = 0
    for name, plat, n, sha in files:
        row = {"version": ver, "platform": plat, "source": "ci", "tag": tag,
               "asset": name, "file": f"{dirname}/{name}", "bytes": n, "sha256": sha,
               "delivered": day}
        for i, old in enumerate(rows):
            if old.get("asset") == name and old.get("tag") == tag:
                rows[i] = row
                break
        else:
            rows.append(row)
            added += 1
    tmp = manifest.with_suffix(manifest.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, manifest)
    return len(rows), added


def download(tag: str, dirname: Path, fetch=None, log=print) -> None:
    """按 tag 把资产与 release.json 落到 dirname（已存在且字节对得上就跳过）。"""
    fetch = fetch or default_fetch
    rel = json.loads(fetch(f"https://api.github.com/repos/{REPO}/releases/tags/{tag}"))
    assets = rel.get("assets") or []
    if not assets:
        raise MergeError(f"{tag} 这个 Release 上一份资产都没有")
    dirname.mkdir(parents=True, exist_ok=True)
    log(f"{tag}：{len(assets)} 份资产")
    for a in assets:
        name, size = str(a["name"]), int(a.get("size") or 0)
        path = dirname / name
        if path.is_file() and path.stat().st_size == size:
            log(f"  = {name}  {size} B（已在盘上）")
            continue
        blob = fetch(str(a["url"]), accept="application/octet-stream")
        if len(blob) != size:
            raise MergeError(f"{name} 下载了 {len(blob)} B，Release 上是 {size} B")
        path.write_bytes(blob)
        log(f"  + {name}  {size} B")
    meta = dirname / "release.json"
    meta.write_text(json.dumps({"tag": tag, "tag_name": tag, "assets": assets},
                               ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    log(f"落到 {dirname.name}/（release.json 已写）")


def token() -> str:
    env = (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "").strip()
    if env:
        return env
    with open(TOKEN_FILE, encoding="utf-8") as f:
        return f.read().strip()


def default_fetch(url: str, accept: str = "application/vnd.github+json") -> bytes:
    import urllib.request

    req = urllib.request.Request(url, headers={
        "Authorization": f"token {token()}",
        "Accept": accept,
        "User-Agent": "portio-release-assets",
    })
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.read()


def run_gate(root: Path = ROOT) -> int:
    """跑 A48（交付物溯源），返回它的退出码。"""
    sys.path.insert(0, str(root / "scripts"))
    import check_artifact_manifest as a48  # noqa: E402

    return a48.main([])


def main(argv: list[str] | None = None, fetch=None, gate=None, root: Path = ROOT) -> int:
    ap = argparse.ArgumentParser(description="收口一条命令：下载 + 核 + 并清单 + A48")
    ap.add_argument("tag", nargs="?", help="形如 v1.4.9-Alpha7；省略时取 v<当前版本>")
    ap.add_argument("--dir", help="资产目录；省略时取 assets-<版本>")
    ap.add_argument("--manifest", default=str(root / "docs" / "artifacts.json"))
    ap.add_argument("--no-download", action="store_true", help="盘上没有就报错，不联网")
    ap.add_argument("--no-gate", action="store_true", help="只并清单，不跑 A48")
    a = ap.parse_args(argv)

    ver = current_version(root)
    tag = a.tag or f"v{ver}"
    if tag.lstrip("v") != ver:
        raise SystemExit(f"tag「{tag}」与当前版本「{ver}」对不上——先跑 check_versions.py")
    dirname = a.dir or f"assets-{ver}"
    d = root / dirname

    if not (d / "release.json").is_file() or not all(
            (d / n).is_file() for n in asset_table(ver)):
        if a.no_download:
            raise SystemExit(f"{dirname}/ 里缺资产或缺 release.json（--no-download 下不补）")
        download(tag, d, fetch=fetch)

    files = verify(d, ver)
    for name, plat, n, sha in files:
        print(f"  ✓ {name}  {n} B  {sha[:12]}…  [{plat}]")
    total, added = merge(Path(a.manifest), ver, tag, dirname, files)
    print(f"artifacts 现有 {total} 条（{ver} 新增 {added} 条，tag {tag}）")

    if a.no_gate:
        return 0
    return (gate or (lambda: run_gate(root)))()


if __name__ == "__main__":
    raise SystemExit(main())
