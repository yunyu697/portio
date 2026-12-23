#!/usr/bin/env python3
"""构建前的盘余门禁：盘不够就别开编，也别让「盘满了」冒充「代码坏了」。

2026-12-23 的真事：改完主题行重建，`npx tauri build` 报
`failed to build archive at ...\target\\release\\deps\\portio_app.lib: 磁盘空间不足。 (os error 112)`——
看着像代码坏在链接这一步，实际是 C 盘只剩 **0.23 GB**，而 `target\\debug` 一个目录占了 **129.92 GB**。
这类红灯最贵的地方不是修，是**误诊**：会先怀疑代码、再怀疑工具链，最后才想起来量盘。

三条判据：

1. **盘余**：`--min`（默认 8 GiB）以下直接判红，并说清差多少。**构建之前**就该红，而不是编到一半炸。
2. **该清什么**：只列三类，都是可再生的东西——`target/debug`（整目录）、`.tmp/` 里够旧的诊断日志、
   旧版本的 `assets-*`（只留最近 `--keep-assets` 版，A48 只核当前版那几条）。
3. **删法只有一种**：`--apply` 时走 `shutil.rmtree` / `os.remove`——**不可逆、不进回收站**。
   删完立刻核实「路径真的不在了」，再量一次盘，报「释放了多少」。回收站里那些构建产物正是
   这台机器被删到 0.21 GB 的原因：文件进了回收站，空间一点没回来。

退出码：0 通过 / 1 盘余不够（`--apply` 时：删完还不够也判 1） / 4 量不到（盘符解析不出来）。

用法：
    python scripts/check_disk.py                       # 只看：够不够、该清什么
    python scripts/check_disk.py --min 12              # 换个阈值
    python scripts/check_disk.py --apply               # 真删（不可逆），删完再量一次
    python scripts/check_disk.py --json                # 给门禁吃的机器可读版
    python scripts/check_disk.py --root D:\\portio --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EXIT_OK = 0
EXIT_LOW = 1
EXIT_NOTHING = 4

GIB = 1024 ** 3
DEFAULT_MIN_GB = 8.0
DEFAULT_TMP_AGE_DAYS = 3
DEFAULT_KEEP_ASSETS = 2

# assets-1.4.9-Alpha4 这种目录名里带版本；排序只认目录名里的版本号，不看修改时间
ASSETS_DIR = re.compile(r"^assets-(?P<ver>\d+\.\d+\.\d+)(?:-(?P<stage>Alpha|RC)(?P<num>\d+))?$")
STAGE_ORDER = {"Alpha": 0, "RC": 1, None: 2}


class Item:
    """一条待清的东西：路径、类型、体积、为什么该清。"""

    __slots__ = ("path", "kind", "bytes", "files", "why")

    def __init__(self, path: Path, kind: str, size: int, files: int, why: str):
        self.path = path
        self.kind = kind          # "dir" / "file"
        self.bytes = size
        self.files = files
        self.why = why

    def as_dict(self) -> dict:
        return {
            "path": str(self.path),
            "kind": self.kind,
            "bytes": self.bytes,
            "files": self.files,
            "why": self.why,
        }


def human(n: int) -> str:
    if n >= GIB:
        return f"{n / GIB:.2f} GB"
    if n >= 1024 ** 2:
        return f"{n / 1024 ** 2:.1f} MB"
    return f"{n / 1024:.0f} KB"


def dir_size(path: Path) -> tuple[int, int]:
    """(字节数, 文件数)。

    体积按**唯一文件**算：cargo 会把最终产物从 `deps/` 硬链接一份到 profile 根
    （`target/release/portio-app.exe` 与 `deps/portio_app-<hash>.exe` 是同一块数据），
    逐个文件累加会把同一块数据数两遍。2026-12-23 实测 `target/release` 逻辑合计 6.67 GB、
    其中硬链接重复计入 **1.56 GB**——报「可清 7 GB」却只回来 2 GB 就是这么来的。
    量不动就算了：量错一次不该把门禁判红。
    """
    total = 0
    count = 0
    seen: set[tuple[int, int]] = set()
    for cur, _dirs, files in os.walk(path, onerror=lambda _e: None):
        for name in files:
            p = os.path.join(cur, name)
            try:
                st = os.stat(p)
            except OSError:
                continue
            count += 1
            if st.st_nlink > 1:
                key = (st.st_dev, st.st_ino)
                if key in seen:
                    continue
                seen.add(key)
            total += st.st_size
    return total, count


def free_bytes(anchor: Path) -> int | None:
    """量这个路径所在盘的剩余字节；量不到返回 None（不拿 0 冒充）。"""
    probe = anchor
    while not probe.exists():
        if probe.parent == probe:
            return None
        probe = probe.parent
    try:
        return shutil.disk_usage(str(probe)).free
    except OSError:
        return None


def asset_version(name: str) -> tuple | None:
    """"assets-1.4.9-Alpha4" → (1,4,9,0,4) 这样的排序键；名字不合规返回 None。"""
    m = ASSETS_DIR.match(name)
    if not m:
        return None
    parts = [int(x) for x in m.group("ver").split(".")]
    stage = m.group("stage")
    num = int(m.group("num") or 0)
    return (parts[0], parts[1], parts[2], STAGE_ORDER[stage], num)


def collect(root: Path, *, tmp_age_days: int = DEFAULT_TMP_AGE_DAYS,
            keep_assets: int = DEFAULT_KEEP_ASSETS) -> list[Item]:
    """列出该清什么。只认三类可再生的东西，别的目录一概不碰。"""
    items: list[Item] = []

    debug = root / "target" / "debug"
    if debug.is_dir():
        size, files = dir_size(debug)
        items.append(Item(debug, "dir", size, files,
                          "debug 构建产物：编一次攒一次，109 万文件那种规模，删了 cargo 自己会重编"))

    tmp = root / ".tmp"
    if tmp.is_dir():
        cut = time.time() - tmp_age_days * 86400
        for entry in sorted(tmp.iterdir()):
            try:
                mtime = entry.stat().st_mtime
            except OSError:
                continue
            if mtime >= cut:
                continue
            if entry.is_dir():
                size, files = dir_size(entry)
                items.append(Item(entry, "dir", size, files, f".tmp 诊断目录，{tmp_age_days} 天没动过"))
            else:
                try:
                    size = entry.stat().st_size
                except OSError:
                    continue
                items.append(Item(entry, "file", size, 1, f".tmp 诊断日志，{tmp_age_days} 天没动过"))

    kept: list[str] = []
    assets = [p for p in root.iterdir() if p.is_dir() and asset_version(p.name)]
    assets.sort(key=lambda p: asset_version(p.name))
    for old in assets[:-keep_assets] if keep_assets > 0 else []:
        size, files = dir_size(old)
        items.append(Item(old, "dir", size, files,
                          f"旧版交付资产（留最近 {keep_assets} 版就够，A48 只核当前版那几条）"))
    kept = [p.name for p in (assets[-keep_assets:] if keep_assets > 0 else [])]
    if kept:
        items.append(Item(Path("(保留)"), "keep", 0, 0, "、".join(kept)))
    return items


def apply(items: list[Item]) -> tuple[list[Item], list[tuple[Path, str]]]:
    """真删。不可逆：目录走 shutil.rmtree、文件走 os.remove，都不进回收站。

    删完逐条核一次「路径真的不在了」——没删掉的要点名返回，不许一声不响当删过了。
    """
    done: list[Item] = []
    failed: list[tuple[Path, str]] = []
    for item in items:
        if item.kind == "keep":
            continue
        try:
            if item.kind == "dir":
                shutil.rmtree(item.path)
            else:
                os.remove(item.path)
        except FileNotFoundError:
            done.append(item)          # 本来就不在了，按已清算
            continue
        except OSError as e:
            failed.append((item.path, str(e)))
            continue
        if item.path.exists():
            failed.append((item.path, "删完还在"))
            continue
        done.append(item)
    return done, failed


def report(items: list[Item], free: int | None, min_gb: float) -> dict:
    total = sum(i.bytes for i in items if i.kind != "keep")
    payload = {
        "free_bytes": free,
        "free_gb": None if free is None else round(free / GIB, 2),
        "min_gb": min_gb,
        "enough": None if free is None else free >= min_gb * GIB,
        "reclaimable_bytes": total,
        "items": [i.as_dict() for i in items],
    }
    return payload


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="构建前的盘余门禁与清理清单")
    ap.add_argument("--root", default=None, help="仓库根目录（默认按脚本位置推断）")
    ap.add_argument("--min", dest="min_gb", type=float, default=DEFAULT_MIN_GB,
                    help=f"盘余下限，单位 GB（默认 {DEFAULT_MIN_GB}）")
    ap.add_argument("--tmp-age", type=int, default=DEFAULT_TMP_AGE_DAYS,
                    help=f".tmp 里多久没动过算旧（天，默认 {DEFAULT_TMP_AGE_DAYS}）")
    ap.add_argument("--keep-assets", type=int, default=DEFAULT_KEEP_ASSETS,
                    help=f"assets-* 留最近几版（默认 {DEFAULT_KEEP_ASSETS}）")
    ap.add_argument("--apply", action="store_true", help="真删（不可逆、不进回收站）")
    ap.add_argument("--dry-run", action="store_true", help="只列清单（--apply 的反面，写明这句话）")
    ap.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve() if args.root else ROOT
    free_before = free_bytes(root)
    if free_before is None:
        print(f"不知道 {root} 在哪块盘上，量不到剩余空间：这一条按未验算，不冒充通过")
        return EXIT_NOTHING

    items = collect(root, tmp_age_days=args.tmp_age, keep_assets=args.keep_assets)
    payload = report(items, free_before, args.min_gb)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        deletable = [i for i in items if i.kind != "keep"]
        if deletable:
            print(f"可清：{human(payload['reclaimable_bytes'])} / {sum(i.files for i in deletable)} 个文件")
            for i in deletable:
                print(f"  - {i.path}  ({human(i.bytes)}, {i.files} 个文件)  {i.why}")
        else:
            print("可清：没有该清的东西")
        for i in items:
            if i.kind == "keep":
                print(f"  保留：{i.why}")
        # 结论放最后一行：门禁读的就是最后一行
        print(f"结论：盘余 {human(free_before)}（下限 {args.min_gb:g} GB），"
              + ("够" if payload["enough"] else
                 f"**不够**，还差 {human(int(args.min_gb * GIB - free_before))}"))

    if not args.apply or args.dry_run:
        if payload["enough"]:
            return EXIT_OK
        return EXIT_LOW

    deletable = [i for i in items if i.kind != "keep"]
    done, failed = apply(deletable)
    freed = sum(i.bytes for i in done)
    free_after = free_bytes(root)
    if not args.json:
        print("-" * 72)
        print(f"删了 {len(done)} 项，{human(freed)}（不可逆，没进回收站）")
        for path, why in failed:
            print(f"  没删掉：{path} —— {why}")
        if free_after is not None:
            delta = free_after - free_before
            print(f"盘余：{human(free_before)} → {human(free_after)}（实测释放 {human(delta)}）")
            # 计了多少、真回来多少，是两件事：差得多说明同时有别的东西在写盘，
            # 或者清单里那份体积数不准（硬链接已去重，再对不上就是前者）。
            if freed > 64 * 1024 * 1024 and delta < freed * 0.8:
                print(f"  注意：清单算的是 {human(freed)}，实测只回来 {human(delta)}——"
                      f"差额要么是同时有进程在写盘，要么是盘上还有别的东西在长")
    if failed:
        return EXIT_LOW
    if free_after is None:
        return EXIT_NOTHING
    return EXIT_OK if free_after >= args.min_gb * GIB else EXIT_LOW


if __name__ == "__main__":
    sys.exit(main())
