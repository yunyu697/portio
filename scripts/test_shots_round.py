#!/usr/bin/env python3
"""`shots_round.py` 的单测：不碰真清单、不跑 e2e。

造一个临时仓库（package.json + docs/shots/rounds.json + 两张真 PNG 字节），把它当 root 跑：

1. 首次并：行字段齐全（宽高按 PNG 头读）、版本从 package.json 取、清单原有的 window/scale 不动；
2. 重跑幂等：条数不变、标签不变、字节不变（可重跑是它当收口入口的前提）；
3. 盘上的图换了字节 → 老条目跟着刷新（e2e 每轮重拍，不刷新 A31 就是假红）；
4. 台账登记了、盘上没有 → 拒跑、清单零字节不变；`--allow-missing` 才降级告警；
5. 台账里的标签与清单不一致 → 拒跑（改标签是决策）；`--update-labels` 才覆盖；
6. 台账自己写坏（同一张图两条、主题非法、缺说明、不是 JSON）→ exit 2，清单不动；
7. `--check` 干净时 exit 0 且不写盘，有漂移 exit 1 并点名。

另有一条护栏：`scripts/` 下不许再出现 `merge_*_shots.py` 那种「一版一份」的一次性脚本
——这一版把三十份并成一个入口，这条断言就是不让它再长回来。
"""

from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shots_round as sr  # noqa: E402

VER = "1.4.9-Alpha7"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def png_bytes(w: int = 2360, h: int = 1380, tail: bytes = b"") -> bytes:
    """一段能过 PNG 头校验的最小字节：签名 + 长度 + IHDR 里的宽高。"""
    return PNG_MAGIC + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", w, h) + b"\x08\x06\x00" + tail


def _row(name: str, scene: str = "queue", theme: str = "light", label: str = "一条说明") -> dict:
    return {"file": name, "scene": scene, "theme": theme, "label": label, "round": "alpha6"}


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "docs" / "shots").mkdir(parents=True)
        (self.root / "package.json").write_text(json.dumps({"version": VER}), encoding="utf-8")
        self.dir = self.root / "docs" / "shots"
        self.man = self.dir / "manifest.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # ---- 造现场 ----
    def put_png(self, name: str, blob: bytes | None = None) -> None:
        (self.dir / name).write_bytes(blob if blob is not None else png_bytes())

    def put_data(self, rows: list) -> None:
        (self.dir / "rounds.json").write_text(
            json.dumps({"shots": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def put_manifest(self, shots: list, extra: dict | None = None) -> None:
        doc = {"version": "1.4.8-Alpha4", "generated": "2026-12-01T00:00:00+08:00",
               "window": [1180, 690], "scale": 2, "shots": shots}
        doc.update(extra or {})
        self.man.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def run_main(self, *args: str) -> int:
        return sr.main(list(args), root=self.root)

    def manifest(self) -> dict:
        return json.loads(self.man.read_text(encoding="utf-8"))


class Merge(Base):
    def test_first_merge_fills_fields_and_keeps_frame(self) -> None:
        self.put_png("portio-light-queue.png", png_bytes(2360, 1380, b"x" * 40))
        self.put_data([_row("portio-light-queue.png")])
        self.put_manifest([])
        self.assertEqual(self.run_main(), 0)
        doc = self.manifest()
        self.assertEqual(doc["version"], VER)          # 版本只从 package.json 取
        self.assertEqual(doc["window"], [1180, 690])   # 出图口径不被并清单改掉
        self.assertEqual(doc["scale"], 2)
        self.assertTrue(doc["generated"].endswith("+08:00"))
        self.assertEqual(len(doc["shots"]), 1)
        row = doc["shots"][0]
        self.assertEqual((row["scene"], row["theme"], row["label"]), ("queue", "light", "一条说明"))
        self.assertEqual((row["width"], row["height"]), (2360, 1380))
        self.assertEqual(row["bytes"], (self.dir / "portio-light-queue.png").stat().st_size)

    def test_rerun_is_noop(self) -> None:
        self.put_png("portio-light-queue.png")
        self.put_data([_row("portio-light-queue.png")])
        self.put_manifest([], extra={"window": [1180, 690], "scale": 2})
        self.assertEqual(self.run_main(), 0)
        first = self.manifest()
        self.assertEqual(self.run_main(), 0)
        second = self.manifest()
        self.assertEqual(len(second["shots"]), len(first["shots"]))
        self.assertEqual(second["shots"], first["shots"])

    def test_keeps_ui_when_file_unchanged_drops_it_when_reshot(self) -> None:
        """界面指纹归拍图脚本：图没换要原样带过；图换了绝不能带旧的（那会让 A31 假绿）。

        2026-12-27 现场：并台账时把 `ui` 整个丢了，53 张老证据变成「没有界面指纹」，A31 判红。
        """
        blob = png_bytes(tail=b"a" * 10)
        self.put_png("portio-light-queue.png", blob)
        self.put_data([_row("portio-light-queue.png")])
        self.put_manifest([{
            "file": "portio-light-queue.png", "scene": "queue", "theme": "light",
            "label": "一条说明", "width": 2360, "height": 1380, "bytes": len(blob),
            "ui": "d5b776fa7935aae8", "takenAt": "2026-12-27T10:00:00+08:00",
        }])
        self.assertEqual(self.run_main(), 0)
        row = self.manifest()["shots"][0]
        self.assertEqual(row["ui"], "d5b776fa7935aae8")
        self.assertEqual(row["takenAt"], "2026-12-27T10:00:00+08:00")
        self.put_png("portio-light-queue.png", png_bytes(tail=b"b" * 99))  # 真重拍了
        self.assertEqual(self.run_main(), 0)
        self.assertNotIn("ui", self.manifest()["shots"][0])

    def test_bytes_refresh_on_replaced_file(self) -> None:
        self.put_png("portio-light-queue.png", png_bytes(tail=b"a" * 10))
        self.put_data([_row("portio-light-queue.png")])
        self.put_manifest([])
        self.assertEqual(self.run_main(), 0)
        before = self.manifest()["shots"][0]["bytes"]
        self.put_png("portio-light-queue.png", png_bytes(tail=b"b" * 99))
        self.assertEqual(self.run_main(), 0)
        after = self.manifest()["shots"][0]["bytes"]
        self.assertGreater(after, before)

    def test_missing_file_blocks_whole_batch(self) -> None:
        self.put_png("portio-light-queue.png")
        self.put_data([_row("portio-light-queue.png"), _row("portio-dark-queue.png", theme="dark")])
        self.put_manifest([])
        raw = self.man.read_bytes()
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.man.read_bytes(), raw)   # 一张缺就整批不写
        self.assertEqual(self.run_main("--allow-missing"), 0)
        self.assertEqual(len(self.manifest()["shots"]), 1)

    def test_label_drift_needs_explicit_flag(self) -> None:
        self.put_png("portio-light-queue.png")
        self.put_data([_row("portio-light-queue.png", label="新说明")])
        self.put_manifest([{"file": "portio-light-queue.png", "scene": "queue", "theme": "light",
                            "label": "旧说明", "width": 2360, "height": 1380, "bytes": 1}])
        raw = self.man.read_bytes()
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.man.read_bytes(), raw)
        self.assertEqual(self.run_main("--update-labels"), 0)
        self.assertEqual(self.manifest()["shots"][0]["label"], "新说明")

    def test_non_png_is_rejected(self) -> None:
        self.put_png("portio-light-queue.png", b"\xff\xd8\xff\xe0not a png at all")
        self.put_data([_row("portio-light-queue.png")])
        self.put_manifest([])
        raw = self.man.read_bytes()
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.man.read_bytes(), raw)


class DataProblems(Base):
    def test_duplicate_file_in_table(self) -> None:
        self.put_png("portio-light-queue.png")
        self.put_data([_row("portio-light-queue.png"), _row("portio-light-queue.png")])
        self.put_manifest([])
        self.assertEqual(self.run_main(), 2)

    def test_bad_theme(self) -> None:
        self.put_data([_row("portio-light-queue.png", theme="dim")])
        self.assertEqual(self.run_main(), 2)

    def test_missing_label(self) -> None:
        row = _row("portio-light-queue.png")
        row["label"] = "  "
        self.put_data([row])
        self.assertEqual(self.run_main(), 2)

    def test_not_json(self) -> None:
        (self.dir / "rounds.json").write_text("{ not json", encoding="utf-8")
        self.assertEqual(self.run_main(), 2)


class CheckMode(Base):
    def test_clean_check_does_not_write(self) -> None:
        self.put_png("portio-light-queue.png")
        self.put_data([_row("portio-light-queue.png")])
        self.put_manifest([], extra={"version": VER})
        self.assertEqual(self.run_main(), 0)
        raw = self.man.read_bytes()
        self.assertEqual(self.run_main("--check"), 0)
        self.assertEqual(self.man.read_bytes(), raw)

    def test_check_reports_drift(self) -> None:
        self.put_png("portio-light-queue.png")
        self.put_data([_row("portio-light-queue.png")])
        self.put_manifest([{"file": "portio-light-queue.png", "scene": "queue", "theme": "light",
                            "label": "一条说明", "width": 2360, "height": 1380, "bytes": 1}])
        self.assertEqual(self.run_main("--check"), 1)


class Guard(unittest.TestCase):
    def test_no_one_off_merge_scripts(self) -> None:
        """三十份 merge_*_shots.py 收成一个入口后，不许再一版一份地长回来。"""
        left = sorted(p.name for p in (Path(__file__).resolve().parent).glob("merge_*shots*.py"))
        self.assertEqual(left, [], f"又出现了每版手抄的合并脚本：{left}（标签改 docs/shots/rounds.json）")


if __name__ == "__main__":
    unittest.main()
