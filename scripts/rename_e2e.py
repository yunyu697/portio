"""批量重命名（F8）真链路端到端：界面入口 → 预览 → 冲突挡住 → 落盘 → 部分成功回执。

为什么不用「点了按钮就算过」：批量改名的全部价值在"磁盘上到底变成什么"，
所以每条判据都站在 Windows 临时目录的真文件上核，不看 DOM 自证。

  R1 入口：选中三项右键，菜单里真有「批量重命名（3 项）」
  R2 序号预览：前缀 + 后缀 + 起始号 + 位数 → 三行新名一次算对
  R3 冲突挡住：正则把三项都改成同一个名字 → 三行标红、应用钮禁用、盘上一个字节没动
  R4 非法名挡住：替换里带 `/` → 标红、禁用（不靠后端顶回来才发现）
  R5 落盘：改回序号 → 应用 → 三个新名真在盘上、三个旧名真没了
  R6 取消不落盘：开了预览再取消，盘上仍然什么都没动
  R7 部分成功：直接调命令造一条"目标已存在"，回执必须 1 成 1 败，且败的那条原文件还在
  R8 互换名：a↔b 两段预挪，内容互换而不是互相覆盖

跑前把 sessions.json / credentials.json / known_hosts 按跑前字节收回。
退出码 0 = 全过；非 0 = 哪条没过看输出。
"""

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SHOTS = os.path.join(ROOT, "docs", "shots")
sys.path.insert(0, HERE)

from shots_manifest import sync_manifest_bytes  # noqa: E402
from ssh_e2e import free_port, saved_bytes, restore_bytes, wait_for  # noqa: E402
from ux_smoke import Cdp, EXE, wait_target  # noqa: E402
import files_e2e as srv  # noqa: E402  复用它的假 SFTP 服务端：本机栏要先有一条会话才打得开

SSH_PORT = 2236
CDP_PORT = 9422
TAKE_SHOTS = True   # `--no-shots` 关掉：RC 整跑只核功能，证据图由出包前单独跑一次


class App:
    def __init__(self):
        env = dict(os.environ)
        env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={CDP_PORT}"
        self.proc = subprocess.Popen([EXE], env=env)
        ws = wait_target(CDP_PORT, timeout=40)
        self.cdp = Cdp(ws)
        self.cdp.call("Page.enable")
        self.cdp.call("Runtime.enable")
        wait_for(lambda: self.cdp.eval("!!document.querySelector('#go')"), 25, "门厅 #go")

    def js(self, expr):
        return self.cdp.eval(expr)

    def shot(self, name):
        """与 shots.py 同口径 1180×690@2x；拍完自己记账（A31 认这张是不是本版拍的）。"""
        if not TAKE_SHOTS:
            return 0
        self.cdp.call("Emulation.setDeviceMetricsOverride",
                      {"width": 1180, "height": 690, "deviceScaleFactor": 2, "mobile": False})
        time.sleep(0.3)
        data = base64.b64decode(self.cdp.call("Page.captureScreenshot", {"format": "png"})["data"])
        os.makedirs(SHOTS, exist_ok=True)
        with open(os.path.join(SHOTS, name), "wb") as f:
            f.write(data)
        sync_manifest_bytes(name, len(data))
        print(f"  shot {name}  {len(data)} B")
        return len(data)

    def close(self):
        try:
            self.proc.terminate()
            self.proc.wait(timeout=8)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


def touch(dirpath, name, body):
    with open(os.path.join(dirpath, name), "w", encoding="utf-8") as f:
        f.write(body)


def names(dirpath):
    return sorted(os.listdir(dirpath))


def _make_client_key(path):
    """一把一次性 ed25519 客户端私钥：假服务器不校验，但它必须能过 OpenSSH 解析。"""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
    raw = ed25519.Ed25519PrivateKey.generate()
    with open(path, "wb") as f:
        f.write(raw.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
                                  serialization.NoEncryption()))


def _make_host_key(path):
    import paramiko
    paramiko.RSAKey.generate(2048).write_private_key_file(path)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    json_path = ""
    global TAKE_SHOTS
    if "--json" in args:
        json_path = args[args.index("--json") + 1]
    if "--no-shots" in args:
        TAKE_SHOTS = False
    if not os.path.isfile(EXE):
        raise SystemExit(f"没有待测 exe：{EXE}")
    if not free_port(CDP_PORT):
        raise SystemExit(f"{CDP_PORT} 被占用了，先放掉再跑")

    tmp = tempfile.mkdtemp(prefix="portio-bren-")
    d = os.path.join(tmp, "files")
    os.makedirs(d)
    for i in (1, 2, 3):
        touch(d, f"p{i:02d}.log", f"body-{i}\n")

    keep = saved_bytes()
    checks = []
    app = None
    server = None
    ck = os.path.join(tmp, "client_ed25519")
    _make_client_key(ck)
    hk = os.path.join(tmp, "host1")
    _make_host_key(hk)

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
        print(("PASS " if ok else "FAIL ") + name + (f" · {detail}" if detail else ""))

    def shot_pair(stem):
        """同一状态出深潜两张：证据图按「一场景一对主题」登记，补一张缺口就补一双。"""
        if not TAKE_SHOTS:
            return
        app.js("document.documentElement.dataset.theme='light'")
        app.shot(f"portio-light-{stem}.png")
        app.js("document.documentElement.dataset.theme='dark'")
        time.sleep(0.5)
        app.shot(f"portio-dark-{stem}.png")
        app.js("document.documentElement.dataset.theme='light'")
        time.sleep(0.2)

    try:
        remote = os.path.join(tmp, "remote")
        os.makedirs(remote, exist_ok=True)
        touch(remote, "keep.txt", "r\n")
        srv.PORT = SSH_PORT
        import paramiko
        server = srv.SshServer(hk, [], paramiko.Ed25519Key(filename=ck), remote)
        app = App()
        app.js("document.documentElement.dataset.theme='light'")
        # 本机栏要靠一条活着的会话才打得开（`setMode` 在没有 `cur` 时直接返回）
        app.js(f"connect({{host:'127.0.0.1',port:{SSH_PORT},user:'demo'}},'',{json.dumps(ck)},false)")
        wait_for(lambda: app.js("(typeof S!=='undefined')?[...S.values()].filter(s=>s.t.host==='127.0.0.1'&&s.id&&s.state!=='closed').length:0"), 30, "会话打开")
        app.js("(async()=>{ await openFiles(); await ls('/'); return !!cur })()")
        wait_for(lambda: app.js("!!cur"), 20, "文件面板")
        app.js(f"setMode('local', {json.dumps(d)})")
        app.js(f"(async()=>{{ await lsLocal({json.dumps(d)}); return localCwd }})()")
        wait_for(lambda: app.js("fmode==='local' && !!localCwd"), 10, "本机栏")
        local_names = lambda: json.loads(app.js("JSON.stringify((localRows||[]).map(r=>String(r.name||'')))") or "[]")
        try:
            wait_for(lambda: len([n for n in local_names() if n.startswith("p")]) == 3, 10, "三个文件")
        except RuntimeError:
            print("  调试 · localCwd=", app.js("localCwd"),
                  "rows=", local_names(),
                  "alert=", app.js("document.getElementById('alert-msg').textContent"))
            raise
        row_order = app.js("[...(localRows||[])].filter(r=>r.name.startsWith('p')).map(r=>r.name)")
        check("R0 本机目录读到三个待改名文件", len(row_order or []) == 3, str(row_order))

        # R1 入口：选中三项后右键菜单才出「批量重命名」
        app.js("(()=>{const rs=(localRows||[]).filter(r=>r.name.startsWith('p'));"
               "const i0=localRows.indexOf(rs[0]), i2=localRows.indexOf(rs[2]);"
               "clickRow(i0,{shiftKey:false,ctrlKey:false},'local');"
               "clickRow(i2,{shiftKey:true,ctrlKey:false},'local');return picked('local').length})()")
        wait_for(lambda: app.js("picked('local').length") == 3, 5, "选中三项")
        app.js("ctxOpen(520,300, (localRows||[]).filter(r=>r.name.startsWith('p'))[1], 'local')")
        wait_for(lambda: app.js("!document.getElementById('ctxmenu').hidden"), 5, "菜单打开")
        label = app.js("document.querySelector('#ctxmenu [data-k=bren]')?.textContent||''")
        single = app.js("document.querySelectorAll('#ctxmenu [data-k=rename]').length")
        check("R1 多选时菜单出「批量重命名（3 项）」", "批量重命名（3 项）" in (label or "") and single == 1, str(label))

        # R2 序号预览
        app.js("document.querySelector('#ctxmenu [data-k=bren]').click()")
        wait_for(lambda: app.js("!document.getElementById('bren').hidden"), 5, "批量重命名弹窗")
        app.js("(()=>{const set=(id,v)=>{const el=document.getElementById(id);el.value=v;"
               "el.dispatchEvent(new Event('input'));};set('bren-pre','snap-');set('bren-suf','-v2');"
               "set('bren-start','1');set('bren-pad','3');return 'ok'})()")
        wait_for(lambda: app.js("document.querySelectorAll('#bren-list .bren-row').length") == 3, 5, "预览三行")
        preview = app.js("[...document.querySelectorAll('#bren-list .bren-row .bren-new')].map(e=>e.textContent)")
        want = {"snap-001-v2.log", "snap-002-v2.log", "snap-003-v2.log"}
        check("R2 序号预览算出三个新名", set(preview or []) == want, str(preview))
        shot_pair("bren-preview")

        # R3 冲突：三项改成同一个名字 → 标红 + 应用禁用 + 盘上没动
        app.js("(()=>{document.querySelector('#bren-mode [data-v=regex]').click();"
               "const set=(id,v)=>{const el=document.getElementById(id);el.value=v;"
               "el.dispatchEvent(new Event('input'));};"
               "set('bren-pat','^p[0-9]+\\\\.log$');set('bren-rep','same.log');return 'ok'})()")
        wait_for(lambda: app.js("document.querySelectorAll('#bren-list .bren-row.bad').length") == 3, 5, "三行标红")
        bad_n = app.js("document.querySelectorAll('#bren-list .bren-row.bad').length")
        ok_off = app.js("document.getElementById('bren-ok').disabled")
        shot_pair("bren-bad")
        check("R3 批内重名标红并关掉应用", bad_n == 3 and ok_off is True, f"bad={bad_n} disabled={ok_off}")
        check("R3 冲突阶段盘上没动", names(d) == ["p01.log", "p02.log", "p03.log"], str(names(d)))

        # R4 非法名（带 /）同样挡住
        app.js("(()=>{const el=document.getElementById('bren-rep');el.value='a/b.log';"
               "el.dispatchEvent(new Event('input'));return 'ok'})()")
        wait_for(lambda: app.js("document.querySelectorAll('#bren-list .bren-row.bad').length") == 3, 5, "非法名标红")
        why = app.js("document.querySelector('#bren-list .bren-row.bad .bren-why')?.textContent||''")
        check("R4 非法名指出原因并禁用", app.js("document.getElementById('bren-ok').disabled") is True
              and "/" in (why or ""), str(why))

        # R6 取消不落盘（先取消一次，再重开）
        app.js("document.getElementById('bren-cancel').click()")
        wait_for(lambda: app.js("document.getElementById('bren').hidden") is True, 5, "弹窗关闭")
        check("R6 取消后盘上没动", names(d) == ["p01.log", "p02.log", "p03.log"], str(names(d)))

        # R5 落盘：重开 → 序号 → 应用
        app.js("ctxOpen(520,300, (localRows||[]).filter(r=>r.name.startsWith('p'))[1], 'local')")
        wait_for(lambda: app.js("!document.getElementById('ctxmenu').hidden"), 5, "菜单再开")
        app.js("document.querySelector('#ctxmenu [data-k=bren]').click()")
        wait_for(lambda: app.js("!document.getElementById('bren').hidden"), 5, "弹窗再开")
        app.js("(()=>{document.querySelector('#bren-mode [data-v=seq]').click();"
               "const set=(id,v)=>{const el=document.getElementById(id);el.value=v;"
               "el.dispatchEvent(new Event('input'));};set('bren-pre','snap-');set('bren-suf','-v2');"
               "set('bren-start','1');set('bren-pad','3');return 'ok'})()")
        wait_for(lambda: app.js("document.getElementById('bren-ok').disabled") is False, 5, "应用可用")
        app.js("document.getElementById('bren-ok').click()")
        # 三项是一条命令里顺序落的：等「全集到齐」再断言，别拿「看见第一个新名」当落盘完成——
        # 断言与后端改名的循环并发时，读到的是只改了第一项的半路快照（--no-shots 下实测 3/5 假红）。
        R5_WANT = ["snap-001-v2.log", "snap-002-v2.log", "snap-003-v2.log"]
        wait_for(lambda: names(d) == R5_WANT, 12, "三项都落到新名")
        check("R5 三项真改名落地", names(d) == R5_WANT, str(names(d)))
        # 盘上有新名和脚注写出来是两拍：先等脚注，再读，别拿读到的空串当失败
        wait_for(lambda: "已重命名 3 项" in (app.js("document.getElementById('foot-note').textContent") or ""),
                 8, "结果脚注")
        note = app.js("document.getElementById('foot-note').textContent")
        check("R5 结果如实报项数", "已重命名 3 项" in (note or ""), str(note))

        # R7 部分成功：目标已存在 → 1 成 1 败，败的那条不动
        touch(d, "r1.txt", "r1\n")
        touch(d, "r2.txt", "r2\n")
        touch(d, "taken.txt", "keep\n")
        app.js("(async()=>{ await lsLocal(" + json.dumps(d) + "); return 1 })()")
        wait_for(lambda: "r1.txt" in names(d), 3, "造好 r1")
        app.js(f"(async()=>{{ await lsLocal({json.dumps(d)}); return localRows.length }})()")
        wait_for(lambda: app.js("(localRows||[]).some(r=>r.name==='r1.txt')"), 8, "列表含 r1")
        reply = app.js(
            "(async()=>{const d=localCwd;const j=(n)=>d+'\\\\'+n;"
            "return await call('local_rename_many',{pairs:[{from:j('r1.txt'),to:j('r1-ok.txt')},"
            "{from:j('r2.txt'),to:j('taken.txt')}]})})()")
        ok_n = (reply or {}).get("done")
        failed = (reply or {}).get("failed") or []
        check("R7 部分成功回执 1 成 1 败", ok_n == 1 and len(failed) == 1, str(reply))
        check("R7 败的那条原文件还在", os.path.isfile(os.path.join(d, "r2.txt"))
              and os.path.isfile(os.path.join(d, "taken.txt"))
              and not os.path.exists(os.path.join(d, "r2.txt.portio-tmp1")), str(names(d)))
        check("R7 成的那条真改了", os.path.isfile(os.path.join(d, "r1-ok.txt")) and not os.path.exists(os.path.join(d, "r1.txt")))
        check("R7 失败原因不是空话", bool(failed and failed[0].get("error")), str(failed))

        # R8 互换名：a↔b 必须两段预挪，内容互换而不是覆盖
        touch(d, "sw-a.txt", "AAA\n")
        touch(d, "sw-b.txt", "BBB\n")
        app.js(f"(async()=>{{ await lsLocal({json.dumps(d)}); return 1 }})()")
        wait_for(lambda: app.js("(localRows||[]).some(r=>r.name==='sw-a.txt')"), 8, "列表含 sw-a")
        reply2 = app.js(
            "(async()=>{const d=localCwd;const j=(n)=>d+'\\\\'+n;"
            "return await call('local_rename_many',{pairs:[{from:j('sw-a.txt'),to:j('sw-b.txt')},"
            "{from:j('sw-b.txt'),to:j('sw-a.txt')}]})})()")
        got_a = open(os.path.join(d, "sw-a.txt"), encoding="utf-8").read()
        got_b = open(os.path.join(d, "sw-b.txt"), encoding="utf-8").read()
        check("R8 互换名两段预挪、内容不丢", (reply2 or {}).get("done") == 2
              and got_a == "BBB\n" and got_b == "AAA\n", f"a={got_a!r} b={got_b!r}")
    except Exception:
        import traceback
        traceback.print_exc()
        checks.append(("异常中止", False, ""))
    finally:
        if app is not None:
            try:
                app.close()
            except Exception:
                pass
        if server is not None:
            try:
                server.close()
            except Exception:
                pass
        restore_bytes(keep)
        # 造的文件树自己收掉：一次留一份，跑几十次就在 %TEMP% 堆几十份（DT-2805）
        shutil.rmtree(tmp, ignore_errors=True)

    total = len(checks)
    passed = sum(1 for _, ok, _ in checks if ok)
    print(f"\n{passed}/{total} 通过")
    if json_path:
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump({"total": total, "passed": passed,
                       "checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks]},
                      f, ensure_ascii=False, indent=2)
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
