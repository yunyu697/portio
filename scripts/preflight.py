#!/usr/bin/env python3
"""出包前置闸（人跑，也在发版链第一步）：格式漂移必须在 `tauri build` **之前**红灯。

为什么单独有这一条：`cargo fmt --check` 原本只在 RC 的 A32 里跑，而 A32 排在整份回归的
第 32 位——包早就出来了，红在包后面。1.5.6-Alpha1 因此重出了 3 次包：两次是格式漂移、
一次是前端修复，都是「出包之后才发现」，6–8 分钟一轮的构建加安装全白跑一遍。

判据只有一条：**本地 `cargo fmt` 的绿必须等于 CI 的绿，而且要早于构建**。这条不再靠
「下批记得先跑」的纪律，靠一个 8 秒就能跑完的脚本挡在 `tauri build` 前面。

不做什么：不跑 clippy（慢，且 A32 已经管），不改代码（`--fix` 才动手，且只跑 `cargo fmt --all`）。

用法：
    python scripts/preflight.py          # 只查：0 = 干净；1 = 有漂移（附需要重排的文件）
    python scripts/preflight.py --fix    # 查并就地 `cargo fmt --all`，再复查一遍

退出码：0 = 可以构建；1 = 不能构建（先按提示 `--fix`）；2 = 找不到 cargo。
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def cargo_exe() -> str:
    """cargo 的绝对路径：PATH 里没有就按 rustup 的默认装法找一次。"""
    found = shutil.which("cargo")
    if found:
        return found
    guess = Path.home() / ".cargo" / "bin" / ("cargo.exe" if sys.platform == "win32" else "cargo")
    if guess.is_file():
        return str(guess)
    return ""


def run(args: list[str]) -> tuple[int, str]:
    p = subprocess.run(args, cwd=str(ROOT), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def drifted(out: str) -> list[str]:
    """从 `cargo fmt --check` 的 diff 里摘出被点名的文件（只给文件名，不给整段 diff）。

    rustfmt 两代写法都见过：`Diff in <path> at line N:` 与 `Diff in <path>:78:`；
    Windows 上 `<path>` 还带 `\\\\?\\` 前缀与盘符冒号，这里一并剥成仓库内相对路径。
    """
    seen: list[str] = []
    for line in out.splitlines():
        s = line.strip()
        if not s.startswith("Diff in "):
            continue
        rest = s[len("Diff in "):].rstrip(":")
        if " at line " in rest:
            rest = rest.split(" at line ")[0]
        else:
            m = re.match(r"^(.*\.rs)\s*:\s*\d+$", rest)
            if m:
                rest = m.group(1)
        if rest.startswith("\\\\?\\"):
            rest = rest[4:]
        try:
            rel = Path(rest).resolve().relative_to(ROOT).as_posix()
        except (ValueError, OSError):
            rel = rest
        if rel not in seen:
            seen.append(rel)
    return seen


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    fix = "--fix" in args
    exe = cargo_exe()
    if not exe:
        print("找不到 cargo：装好 rustup 或把 cargo 放进 PATH 再跑")
        return 2

    code, out = run([exe, "fmt", "--all", "--check"])
    if code == 0:
        print("OK cargo fmt --all --check 干净，可以构建")
        return 0

    files = drifted(out)
    print("红：cargo fmt --all --check 不干净" + (f"（{len(files)} 处）" if files else ""))
    for f in files:
        print(f"  - {f}")
    if not files:
        print(out.rstrip())
    if not fix:
        print("\n先跑 `python scripts/preflight.py --fix`（等于 cargo fmt --all）再出包；"
              "现在就构建等于把返工留到包出来之后。")
        return 1

    code2, out2 = run([exe, "fmt", "--all"])
    if code2 != 0:
        print("cargo fmt --all 自己失败了：")
        print(out2.rstrip())
        return 1
    code3, out3 = run([exe, "fmt", "--all", "--check"])
    if code3 != 0:
        print("格式化之后复查仍不干净：")
        print(out3.rstrip())
        return 1
    print("已格式化并复查通过；改动落在工作区，记得跟本批一起提交")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
