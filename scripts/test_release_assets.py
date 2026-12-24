#!/usr/bin/env python3
"""`release_assets.py` 的单测：不联网、不碰真清单。

造一个临时仓库目录（package.json + docs/artifacts.json + assets-<版本>/ 四份假资产 +
release.json），把它当 root 跑，核四件事：

1. 四份对上就并进清单，字段（source=ci / tag / file / bytes / sha256 / delivered）齐全；
2. 同一 tag 重跑一次不重复记，原地替换（可重跑是这条命令能当收口入口的前提）；
3. 任何一份对不上（字节、sha256、缺文件、release.json 里没有）就整批不写，清单一个字节不变；
4. tag 与当前版本对不上、盘上没有资产又禁了下载，都直接拒跑。

另有一条护栏：`scripts/` 下不许再出现 `merge_*_artifacts.py` 那种「一版一份」的一次性脚本
——这一版把十八份并成一个入口，这条断言就是不让它再长回来。
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_assets as ra  # noqa: E402

VER = "1.4.9-Alpha7"
TAG = f"v{VER}"
DAY = "2026-12-24"


def _write_assets(root: Path, ver: str = VER, contents: dict | None = None) -> Path:
    """造一个 assets-<版本>/：四份假资产 + release.json（digest 与字节按真实内容算）。"""
    d = root / f"assets-{ver}"
    d.mkdir(parents=True, exist_ok=True)
    assets = []
    for name in ra.asset_table(ver):
        blob = (contents or {}).get(name, f"payload of {name}".encode())
        (d / name).write_bytes(blob)
        assets.append({
            "name": name,
            "size": len(blob),
            "digest": "sha256:" + hashlib.sha256(blob).hexdigest(),
            "url": f"https://api.example/assets/{name}",
        })
    (d / "release.json").write_text(
        json.dumps({"tag": TAG, "tag_name": TAG, "assets": assets}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return d


def _make_root(tmp: Path, ver: str = VER) -> Path:
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    (tmp / "package.json").write_text(json.dumps({"version": ver}), encoding="utf-8")
    (tmp / "docs" / "artifacts.json").write_text(
        json.dumps({"artifacts": []}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return tmp


def _rows(root: Path) -> list[dict]:
    return json.loads((root / "docs" / "artifacts.json").read_text(encoding="utf-8"))["artifacts"]


class ReleaseAssetsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = _make_root(Path(self._tmp.name))
        _write_assets(self.root)
        self.manifest = self.root / "docs" / "artifacts.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, argv=None, gate=None):
        return ra.main(argv if argv is not None else [TAG, "--no-gate"],
                       fetch=self._no_fetch, gate=gate, root=self.root)

    @staticmethod
    def _no_fetch(url, accept="application/vnd.github+json"):
        raise AssertionError("这条不该联网")

    def test_merge_first_time(self) -> None:
        self.assertEqual(self._run(), 0)
        rows = _rows(self.root)
        self.assertEqual(len(rows), 4)
        plats = {r["platform"] for r in rows}
        self.assertEqual(plats, set(ra.PLATFORMS))
        for r in rows:
            self.assertEqual(r["version"], VER)
            self.assertEqual(r["tag"], TAG)
            self.assertEqual(r["source"], "ci")
            self.assertEqual(r["file"], f"assets-{VER}/{r['asset']}")
            self.assertEqual(r["bytes"], len((self.root / r["file"]).read_bytes()))
            self.assertEqual(r["sha256"],
                             hashlib.sha256((self.root / r["file"]).read_bytes()).hexdigest())

    def test_merge_is_idempotent(self) -> None:
        self._run()
        self._run()
        rows = _rows(self.root)
        self.assertEqual(len(rows), 4, "同一 tag 重跑不该多记一条")
        self.assertEqual(len({(r["version"], r["platform"]) for r in rows}), 4)

    def test_corrupt_asset_keeps_manifest(self) -> None:
        before = self.manifest.read_bytes()
        target = self.root / f"assets-{VER}" / f"Portio_{VER}_amd64.deb"
        target.write_bytes(b"tampered")
        with self.assertRaises(ra.MergeError):
            self._run()
        self.assertEqual(self.manifest.read_bytes(), before, "对不上时清单一个字节都不许动")

    def test_asset_missing_from_release_meta(self) -> None:
        meta = self.root / f"assets-{VER}" / "release.json"
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["assets"] = [a for a in data["assets"]
                          if not a["name"].endswith("universal.dmg")]
        meta.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ra.MergeError):
            self._run()

    def test_asset_file_missing(self) -> None:
        (self.root / f"assets-{VER}" / f"Portio_{VER}_x64-setup.exe").unlink()
        with self.assertRaises(SystemExit):
            self._run([TAG, "--no-download", "--no-gate"])

    def test_tag_version_mismatch(self) -> None:
        with self.assertRaises(SystemExit):
            self._run(["v1.0.0-Alpha1", "--no-gate"])

    def test_download_fills_assets(self) -> None:
        ver = "1.4.9-Alpha8"
        tag = f"v{ver}"
        (self.root / "package.json").write_text(json.dumps({"version": ver}), encoding="utf-8")
        blobs = {f"Portio_{ver}_{suffix}": f"blob {suffix}".encode()
                 for suffix in ("x64-setup.exe", "universal.dmg", "amd64.deb",
                                "amd64.AppImage")}
        assets = [{"name": n, "size": len(b), "digest": "sha256:" + hashlib.sha256(b).hexdigest(),
                   "url": f"https://api.example/{n}"} for n, b in blobs.items()]

        def fake_fetch(url, accept="application/vnd.github+json"):
            if url.endswith(f"/releases/tags/{tag}"):
                return json.dumps({"tag_name": tag, "assets": assets}).encode()
            name = url.rsplit("/", 1)[-1]
            return blobs[name]

        rc = ra.main([tag, "--no-gate"], fetch=fake_fetch, root=self.root)
        self.assertEqual(rc, 0)
        for n, b in blobs.items():
            self.assertEqual((self.root / f"assets-{ver}" / n).read_bytes(), b)
        self.assertEqual(len(_rows(self.root)), 4)

    def test_gate_exit_code_passes_through(self) -> None:
        self.assertEqual(self._run([TAG], gate=lambda: 4), 4)
        self.assertEqual(self._run([TAG], gate=lambda: 0), 0)

    def test_no_one_off_merge_scripts(self) -> None:
        scripts = Path(__file__).resolve().parent
        left = sorted(p.name for p in scripts.glob("merge_*artifacts*.py"))
        self.assertEqual(left, [], "一版一份的 merge 脚本已经并进 release_assets.py，不许再长回来")


if __name__ == "__main__":
    unittest.main()
