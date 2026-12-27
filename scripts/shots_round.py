#!/usr/bin/env python3
"""把证据图并进 `docs/shots/manifest.json`：一条命令顶掉每版手抄一份的 `merge_*_shots.py`。

为什么要有这一步：`shots.py` 只认识它自己那批场景，整份重写会吞掉 e2e 拍的证据图
（2026-12-07 的 Alpha9 就丢过 9 条）；而不并清单，A31 又会报「图跟清单记的对不上」。
于是每版都抄一份 merge 脚本——到 1.4.9-Alpha6 已经堆了 30 份（2,220 行），彼此只差
一张 `(文件, 场景, 主题, 说明)` 表，改错一处没有任何东西会响。

现在表和代码分开：
  - 表 = `docs/shots/rounds.json`（标签台账，一张图一条，`round` 记是哪一轮拍的）；
  - 代码 = 本脚本（upsert + 按盘上刷新字节 + 写版本号，口径只有这一份）。

三条硬约束（宁可不出清单）：
  1. 数据里一张图只许一条，登记了两次直接拒跑——两处各写一份标签正是以前标签漂移的来源。
  2. 清单里已有这条、但场景/主题/说明跟数据不一样 → 拒跑并点名；要改标签请先改数据，
     再显式加 `--update-labels`（改标签是决策，不该由「顺手重跑一遍」替人做掉）。
  3. 数据里登记了、盘上没有这张图 → 拒跑；`--allow-missing` 才降级成告警。

用法：
    python scripts/shots_round.py                  # 并一遍（标签只增不改，字节按盘上刷新）
    python scripts/shots_round.py --check          # 只核不写：数据 / 清单 / 盘上三方是否一致
    python scripts/shots_round.py --dry            # 打印会改什么，不动盘
    python scripts/shots_round.py --update-labels  # 用数据里的场景/主题/说明覆盖清单
    python scripts/shots_round.py --allow-missing  # 数据里有、盘上没有的图只告警
"""

import json
import os
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from release_assets import current_version  # noqa: E402  （版本只从 package.json 取一处）

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "docs" / "shots"
MANIFEST = SHOTS / "manifest.json"
DATA = SHOTS / "rounds.json"
THEMES = ("light", "dark")
FIELDS = ("file", "scene", "theme", "label")


class DataError(RuntimeError):
    """台账本身写坏了（重复、缺字段、主题非法）——不是盘上的图的问题。"""


class MergeError(RuntimeError):
    """清单 / 台账 / 盘上三方对不上：整批不写，别留半套。"""


def png_size(path):
    """读 PNG 的宽高与字节数；不是 PNG 就当数据坏（别把 JPEG 记成 2360×1380）。"""
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 24:
        raise DataError(f"不是 PNG：{path}")
    w, h = struct.unpack(">II", data[16:24])
    return w, h, len(data)


def load_data(path=DATA):
    """读标签台账并校验；返回 [{file, scene, theme, label, round}]（顺序即入库顺序）。"""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise DataError(f"读不到台账 {path}：{exc}") from exc
    except ValueError as exc:
        raise DataError(f"台账不是合法 JSON（{path}）：{exc}") from exc
    rows = doc.get("shots") if isinstance(doc, dict) else None
    if not isinstance(rows, list) or not rows:
        raise DataError(f"台账里没有 shots 表（{path}）")
    out, seen = [], {}
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise DataError(f"台账第 {i} 条不是对象")
        miss = [k for k in FIELDS if not isinstance(row.get(k), str) or not row[k].strip()]
        if miss:
            raise DataError(f"台账第 {i} 条缺字段：{'、'.join(miss)}（{row.get('file') or '?'}）")
        name = row["file"].strip()
        if not name.endswith(".png"):
            raise DataError(f"台账第 {i} 条不是 .png：{name}")
        if row["theme"] not in THEMES:
            raise DataError(f"台账第 {i} 条主题非法：{row['theme']}（只认 light / dark）")
        if name in seen:
            raise DataError(f"台账里同一张图登记了两次：{name}（第 {seen[name]} 条与第 {i} 条）")
        seen[name] = i
        out.append({"file": name, "scene": row["scene"].strip(), "theme": row["theme"],
                    "label": row["label"].strip(), "round": str(row.get("round") or "").strip()})
    return out


def merge(manifest, rows, out_dir, ver, stamp, update_labels=False, allow_missing=False):
    """把台账并进清单：同名就地换，没见过的追加，别的一条不动。

    返回 (新清单, 统计)。统计里 `bytes` 是「按盘上刷新了字节」的条数（含 ledger 之外的
    历史条目——e2e 每轮重拍，字节会变，不刷新 A31 就是假红）。
    """
    doc = dict(manifest or {})
    shots = [dict(r) for r in (doc.get("shots") or []) if isinstance(r, dict)]
    index = {r.get("file"): i for i, r in enumerate(shots) if r.get("file")}
    added, replaced, relabeled, missing = [], [], [], []

    for row in rows:
        path = Path(out_dir) / row["file"]
        if not path.is_file():
            missing.append(row["file"])
            continue
        w, h, n = png_size(path)
        old = shots[index[row["file"]]] if row["file"] in index else None
        if old is not None:
            same = (old.get("scene"), old.get("theme"), old.get("label")) == (
                row["scene"], row["theme"], row["label"])
            if not same and not update_labels:
                raise MergeError(
                    f"清单里 {row['file']} 的场景/主题/说明与台账不一致：\n"
                    f"    清单：{old.get('scene')} / {old.get('theme')} / {old.get('label')}\n"
                    f"    台账：{row['scene']} / {row['theme']} / {row['label']}\n"
                    "  要按台账改就加 --update-labels（改标签是决策，别让重跑替你做）")
            if not same:
                relabeled.append(row["file"])
        new = {"file": row["file"], "scene": row["scene"], "theme": row["theme"],
               "label": row["label"], "width": w, "height": h, "bytes": n}
        if old is not None:
            # 台账只说「这张图该叫什么、多大」，说不出它是哪一刻拍的：
            # 保留原时刻，否则每次并台账都会把刚拍的图抹成「没有拍摄时刻」（A31 转红）。
            if old.get("takenAt"):
                new["takenAt"] = old["takenAt"]
            # 界面指纹 `ui` 也是拍图脚本自己写的：**图没换**（字节一样）就原样带过；
            # 图换了（本轮重拍）就绝不带旧指纹——那会把刚拍的图标成上一套界面，A31 假绿。
            # 2026-12-27 实测不带 `ui`：53 张老证据被抹成「没有界面指纹」，A31 直接红。
            if old.get("ui") and old.get("bytes") == n:
                new["ui"] = old["ui"]
        if old is None:
            index[row["file"]] = len(shots)
            shots.append(new)
            added.append(row["file"])
        else:
            shots[index[row["file"]]] = new
            replaced.append(row["file"])

    if missing and not allow_missing:
        more = f" 等 {len(missing)} 张" if len(missing) > 3 else ""
        raise MergeError("台账里登记了、盘上没有这张图：" + "、".join(missing[:3]) + more
                         + "（先跑 scripts/alpha3_e2e.py；确实退役了就加 --allow-missing）")

    # 老条目：盘上还在就按实际字节重记（e2e 每轮重拍，图换了不刷新就是假绿）。
    refreshed = 0
    for row in shots:
        name = row.get("file") or ""
        path = Path(out_dir) / name
        if not name or not path.is_file():
            continue
        try:
            w, h, n = png_size(path)
        except DataError:
            continue
        if (row.get("width"), row.get("height"), row.get("bytes")) != (w, h, n):
            row["width"], row["height"], row["bytes"] = w, h, n
            refreshed += 1

    doc["version"] = ver
    doc["generated"] = stamp
    doc["shots"] = shots
    stats = {"added": added, "replaced": replaced, "relabeled": relabeled,
             "missing": missing, "refreshed": refreshed}
    return doc, stats


def write_manifest(doc, path=MANIFEST):
    """原子写：清单半截比没有清单更糟（A31 会读成「一条都没记」）。"""
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def read_manifest(path=MANIFEST):
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def check(manifest, rows, out_dir):
    """只核不写：台账每条都在清单里、三个值一致、字节与盘上一致。返回问题清单。"""
    index = {r.get("file"): r for r in (manifest.get("shots") or []) if isinstance(r, dict)}
    bad = []
    for row in rows:
        cur = index.get(row["file"])
        if cur is None:
            bad.append(f"{row['file']}：清单里没有这条（跑一遍 shots_round.py 补上）")
            continue
        if (cur.get("scene"), cur.get("theme"), cur.get("label")) != (
                row["scene"], row["theme"], row["label"]):
            bad.append(f"{row['file']}：台账与清单的标签不一致")
            continue
        path = Path(out_dir) / row["file"]
        if not path.is_file():
            bad.append(f"{row['file']}：盘上没有这张图")
            continue
        _, _, n = png_size(path)
        if cur.get("bytes") != n:
            bad.append(f"{row['file']}：清单记 {cur.get('bytes')} 字节，盘上是 {n} 字节")
    return bad


def main(argv=None, root=ROOT):
    args = list(sys.argv[1:] if argv is None else argv)
    opts = {a for a in args if a.startswith("--")}
    unknown = opts - {"--check", "--dry", "--update-labels", "--allow-missing"}
    if unknown:
        print("不认识的参数：" + "、".join(sorted(unknown)), file=sys.stderr)
        return 2
    shots_dir = Path(root) / "docs" / "shots"
    try:
        rows = load_data(shots_dir / "rounds.json")
    except DataError as exc:
        print(f"台账有问题：{exc}", file=sys.stderr)
        return 2
    doc = read_manifest(shots_dir / "manifest.json")

    if "--check" in opts:
        bad = check(doc, rows, shots_dir)
        if bad:
            print(f"台账与清单对不上（{len(bad)} 处）：")
            for line in bad[:8]:
                print("  - " + line)
            return 1
        print(f"OK 台账 {len(rows)} 条与清单、盘上三方一致（{Path(shots_dir / 'manifest.json')}）")
        return 0

    ver = current_version(Path(root))
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    try:
        new, stats = merge(doc, rows, shots_dir, ver, stamp,
                           update_labels="--update-labels" in opts,
                           allow_missing="--allow-missing" in opts)
    except (MergeError, DataError) as exc:
        print(f"没写清单：{exc}", file=sys.stderr)
        return 1

    for name in stats["missing"]:
        print(f"  ! 台账有、盘上缺：{name}")
    if "--dry" in opts:
        print(f"（dry）会写：新增 {len(stats['added'])} / 就地换 {len(stats['replaced'])} / "
              f"改标签 {len(stats['relabeled'])} / 刷新字节 {stats['refreshed']}，版本 {ver}")
        return 0
    write_manifest(new, shots_dir / "manifest.json")
    print(f"清单现有 {len(new['shots'])} 条，版本 {ver}：新增 {len(stats['added'])} 条、"
          f"就地换 {len(stats['replaced'])} 条、改标签 {len(stats['relabeled'])} 条、"
          f"按盘上刷新字节 {stats['refreshed']} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
