"""1.5.1-Alpha1 真链路端到端：诊断包导出（F13）。

判据全部落在磁盘上那个 zip 上，不看界面自己说成功：

  - 走界面那条路（测试口调的是同一个后端函数，只是绕过保存对话框）：导出一份，
    文件真的落盘、字节数跟返回的一致；
  - zip 能被标准库 `zipfile` 打开、`testzip()` 没有坏条目（每个条目的 CRC 都对）；
    —— CRC 算错的话资源管理器会说「压缩文件已损坏」，那是比不给包更糟的结果；
  - 条目就是 `portio.log` / `diag.txt` / `README.txt`，`portio.log.1` 只在盘上真有
    轮转文件时才出现——多带一个空壳等于骗人；
  - `diag.txt` 里有本版版本串、平台、日志路径，以及刚写进去的那条 `ERROR`；
    摘要只留最近若干条（口径见 `crates/app/src/diag.rs` 的 `DIAG_ERROR_LINES`）；
  - `README.txt` 说清不含密码 / 私钥，且包里确实只有这四个文件、没有任何凭据类文件；
  - 落点写不进去时给的是能读懂的错误，不是静默成功；
  - 界面上那一行改写成「已导出 … 文件名」，「在文件夹中显示」随之出现。
"""

import json
import os
import shutil
import sys
import tempfile
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import alpha3_e2e as a3  # noqa: E402
from ssh_e2e import free_port, wait_for  # noqa: E402

# CDP 端口与 alpha3（9415）/ files（9416）/ alpha4（9417）/ auth（9418）错开
CDP_PORT = 9419
a3.CDP_PORT = CDP_PORT

ERROR_LINE = "诊断包专项：这条必须进摘要"


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    json_path = args[args.index("--json") + 1] if "--json" in args else ""
    if "--no-shots" in args:
        a3.TAKE_SHOTS = False
    if not os.path.isfile(a3.EXE):
        raise SystemExit(f"没有待测 exe：{a3.EXE}")
    if not free_port(CDP_PORT):
        raise SystemExit(f"{CDP_PORT} 被占用了，先放掉再跑")

    tmp = tempfile.mkdtemp(prefix="portio-diag-")
    target = os.path.join(tmp, "Portio-diag.zip")
    checks = []
    app = None

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
        print(("PASS " if ok else "FAIL ") + name + (f" · {detail}" if detail else ""))

    def js(expr):
        return app.js(expr)

    try:
        app = a3.App()

        # ---------- 先往日志里落一条 ERROR，摘要才有东西可摘 ----------
        print("诊断包 · 准备日志")
        js(
            "core.invoke('diag_log', { level: 'error', source: 'e2e', message: "
            + json.dumps(ERROR_LINE)
            + " })"
        )
        time.sleep(0.4)
        log_path = js("(async () => (await core.invoke('diag_info', {})).path)()")
        log_dir = os.path.dirname(str(log_path))
        log_bytes = os.path.getsize(log_path) if os.path.isfile(log_path) else 0
        check("日志文件真的写进去了", log_bytes > 0, f"{log_bytes} B @ {log_path}")
        rotated = os.path.isfile(os.path.join(log_dir, "portio.log.1"))

        # ---------- 导出 ----------
        print("诊断包 · 导出")
        js("setSecGo('about', false); openSettings();")
        time.sleep(0.6)
        pack = js("(async () => await __portioAlpha10.about.packExport(" + json.dumps(target) + "))()")
        check("导出返回了落点", bool(pack and pack.get("path")), str(pack)[:160])
        on_disk = os.path.getsize(target) if os.path.isfile(target) else 0
        check("zip 真的落盘，字节数与返回一致",
              on_disk > 0 and on_disk == int((pack or {}).get("bytes") or -1),
              f"磁盘 {on_disk} B / 返回 {int((pack or {}).get('bytes') or -1)} B")

        # ---------- zip 结构 ----------
        print("诊断包 · 结构")
        names = []
        crc_ok = False
        with zipfile.ZipFile(target) as z:
            names = sorted(z.namelist())
            crc_ok = z.testzip() is None
            report = z.read("diag.txt").decode("utf-8")
            readme = z.read("README.txt").decode("utf-8")
            packed_log = z.read("portio.log")
        check("CRC 全部对得上（testzip 无坏条目）", crc_ok)
        want = sorted(["portio.log", "diag.txt", "README.txt"] + (["portio.log.1"] if rotated else []))
        check("条目就是那几份，不多不少", names == want, f"{names} vs {want}")
        check("条目里没有任何凭据类文件",
              not any(n.lower().endswith((".json", ".pem", ".key", "known_hosts")) for n in names),
              str(names))

        # ---------- diag.txt 的内容 ----------
        print("诊断包 · 说明")
        ver = str(js("(__portioAlpha10.about.info() || {}).version || ''"))
        check("diag.txt 写着本版版本串", str(ver) in report, f"{ver}")
        check("diag.txt 写出平台与架构",
              "平台：" in report and ("windows" in report or "macos" in report or "linux" in report),
              report.splitlines()[3] if len(report.splitlines()) > 3 else "")
        check("diag.txt 里有日志路径", str(log_path) in report, str(log_path))
        check("刚写的 ERROR 进了摘要", ERROR_LINE in report)
        check("摘要只列 ERROR 级", "[INFO]" not in report)

        # ---------- README 的口径 ----------
        check("README 说清不含密码与私钥", "密码" in readme and "私钥" in readme)
        check("README 说清不上传", "不上传" in readme)

        # ---------- 包里那份日志 = 磁盘上那份 ----------
        with open(log_path, "rb") as f:
            disk_log = f.read()
        check("包里的 portio.log 与磁盘上逐字节相同", packed_log == disk_log,
              f"包内 {len(packed_log)} B / 磁盘 {len(disk_log)} B")

        # ---------- 界面那一行 ----------
        print("诊断包 · 界面")
        shown = js("__portioAlpha10.about.pack()")
        note = str((shown or {}).get("note") or "")
        check("界面写的是「已导出 大小：文件名」",
              note.startswith("已导出") and "Portio-diag.zip" in note, note)
        check("「在文件夹中显示」随之出现", (shown or {}).get("open") is True, str(shown))
        if a3.TAKE_SHOTS:
            app.shot("v151a1-diagpack.png")

        # ---------- 写不进去时要报错 ----------
        print("诊断包 · 失败路径")
        bad = os.path.join(tmp, "no-such-dir", "x.zip")
        err = js(
            "(async () => { try { await __portioAlpha10.about.packExport("
            + json.dumps(bad)
            + "); return ''; } catch (e) { return String(e); } })()"
        )
        check("落点写不进去时报错，不静默成功", "写诊断包失败" in str(err), str(err)[:120])
        check("失败时没留下半份文件", not os.path.exists(bad))

        ok = sum(1 for c in checks if c[1])
        print(f"\n{ok}/{len(checks)} 通过")
        if ok != len(checks):
            for name, passed, detail in checks:
                if not passed:
                    print("  FAIL ·", name, "·", detail)
        return 0 if ok == len(checks) else 1
    finally:
        if app is not None:
            app.close()
        if json_path:
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump({"checks": [{"name": n, "ok": p, "detail": d} for n, p, d in checks]},
                          f, ensure_ascii=False, indent=2)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
