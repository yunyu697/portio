"""文件操作真链路端到端：1.2.6-Alpha2 的 G1 / G2 / G3。

为什么不用点按钮就算过：这三条的价值全在"后端真把文件改了"。这里在本机起一台
**真的** SSH/SFTP 服务端（真的主机密钥、真的 SFTP 子系统、真的本地文件系统），
让产品照原路径连上去，再通过界面自己的函数（doMkdir / doRename / doDelete /
editRemote / saveEditor）跑一遍，最后**站在服务端磁盘上**核对结果。

  G1 远端：新建目录 → 改名 → 删除，SFTP 侧真的出现 / 改名 / 消失
  G2 本地：同样三条，直接在 Windows 临时目录上核对
  G3 远端编辑：读进来 → 改内容 → 保存，服务端文件字节真的变了
  G12 预发布态：稳定通道按钮置灰、旁边写明原因

跑完把 sessions.json / credentials.json / known_hosts 按跑前字节收回。
退出码 0 = 全过；非 0 = 哪条没过看输出。
"""

import base64
import json
import os
import posixpath
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SHOTS = os.path.join(ROOT, "docs", "shots")
sys.path.insert(0, HERE)

import paramiko  # noqa: E402
from shots_manifest import sync_manifest_bytes  # noqa: E402
from ssh_e2e import Server, free_port, register_test_ports, wait_for  # noqa: E402
from ux_smoke import Cdp, EXE, wait_target  # noqa: E402

PORT = 2224
CDP_PORT = 9414
# 本脚本的 SSH 口必须登记：跑挂一次会在 known_hosts 留这一轮的密钥，下一轮新密钥
# 被判「指纹变了」，从此稳定红。
register_test_ports(PORT)
TAKE_SHOTS = True   # `--no-shots` 关掉：RC 整跑只核功能，证据图由出包前单独跑一次
APP_DATA = os.path.join(os.environ["APPDATA"], "io.portio.desktop")
KEEP = ("sessions.json", "credentials.json", "known_hosts")

# paramiko 的 SFTPServerInterface.open 收到的是转换后的 os.O_* 标志，
# 不是 SFTP 协议里的 SSH_FXF_*（踩过：按 SSH_FXF_* 解析导致建文件被当成只读 → No such file）


class FsHandle(paramiko.SFTPHandle):
    def stat(self):
        try:
            return paramiko.SFTPAttributes.from_stat(os.fstat(self.readfile.fileno()))
        except OSError as e:
            return paramiko.SFTPServer.convert_errno(e.errno)


class FsIface(paramiko.SFTPServerInterface):
    """把 SFTP 直接落到一个临时根目录上：产品写什么，磁盘上就有什么。"""

    def __init__(self, server=None, root=None):
        self.server = server
        self.root = os.path.abspath(root or os.getcwd())
        self.ops = getattr(server, "fs_ops", None)
        self._log("sftp")

    def _log(self, *row):
        if self.ops is not None:
            self.ops.append(row)

    def _abs(self, path):
        p = posixpath.normpath("/" + (path or "/").lstrip("/"))
        full = os.path.abspath(os.path.join(self.root, p.lstrip("/")))
        if full != self.root and not full.startswith(self.root + os.sep):
            raise ValueError("越界路径")
        return full, p

    def canonicalize(self, path):
        return self._abs(path)[1]

    def realpath(self, path):
        return self.canonicalize(path)

    def list_folder(self, path):
        full, _ = self._abs(path)
        try:
            names = sorted(os.listdir(full))
        except OSError:
            return paramiko.SFTP_NO_SUCH_FILE
        out = []
        for name in names:
            try:
                a = paramiko.SFTPAttributes.from_stat(os.stat(os.path.join(full, name)))
            except OSError:
                continue
            a.filename = name
            out.append(a)
        return out

    def stat(self, path):
        full, _ = self._abs(path)
        try:
            return paramiko.SFTPAttributes.from_stat(os.stat(full))
        except OSError:
            return paramiko.SFTP_NO_SUCH_FILE

    def lstat(self, path):
        return self.stat(path)

    def open(self, path, flags, attr):
        full, p = self._abs(path)
        self._log("open", p, flags)
        try:
            # paramiko 传进来的是 os.O_* 标志（不是 SSH_FXF_*），按真实语义开文件
            want_write = bool(flags & (os.O_WRONLY | os.O_RDWR))
            want_read = (not (flags & os.O_WRONLY)) or bool(flags & os.O_RDWR)
            if flags & os.O_APPEND:
                mode = "ab" if not want_read else "a+b"
            elif flags & os.O_TRUNC:
                mode = "w+b" if want_read else "wb"
            elif os.path.exists(full):
                if want_write and want_read:
                    mode = "r+b"
                elif want_write:
                    mode = "wb"
                else:
                    mode = "rb"
            elif flags & os.O_CREAT:
                mode = "w+b" if want_read else "wb"
            else:
                mode = "rb"
            f = open(full, mode)
        except OSError as e:
            return paramiko.SFTPServer.convert_errno(e.errno)
        h = FsHandle(flags)
        h.filename = full
        h.readfile = f if ("r" in mode or "+" in mode) else None
        h.writefile = f if ("w" in mode or "a" in mode or "+" in mode) else None
        return h

    def remove(self, path):
        full, p = self._abs(path)
        self._log("remove", p)
        try:
            os.remove(full)
        except OSError as e:
            return paramiko.SFTPServer.convert_errno(e.errno)
        return paramiko.SFTP_OK

    def rename(self, oldpath, newpath):
        a, pa = self._abs(oldpath)
        b, pb = self._abs(newpath)
        self._log("rename", pa, pb)
        try:
            if os.path.isdir(b):
                os.rmdir(b)
            elif os.path.exists(b):
                os.remove(b)
            os.rename(a, b)
        except OSError as e:
            return paramiko.SFTPServer.convert_errno(e.errno)
        return paramiko.SFTP_OK

    def mkdir(self, path, attr):
        full, p = self._abs(path)
        self._log("mkdir", p)
        try:
            os.mkdir(full)
        except OSError as e:
            return paramiko.SFTPServer.convert_errno(e.errno)
        return paramiko.SFTP_OK

    def rmdir(self, path):
        full, p = self._abs(path)
        self._log("rmdir", p)
        try:
            os.rmdir(full)
        except OSError as e:
            return paramiko.SFTPServer.convert_errno(e.errno)
        return paramiko.SFTP_OK

    def chattr(self, path, attr):
        full, p = self._abs(path)
        self._log("chattr", p)
        try:
            if attr._flags & attr.FLAG_PERMISSIONS:
                os.chmod(full, attr.st_mode)
            # 真 openSSH 的 sftp-server 认 setstat 里的 atime/mtime；比较行一键传完靠它把时间对齐，
            # 假服务端不写这一笔，磁盘 mtime 就还是「刚刚」，重扫会把行判成反方向（DT-460）
            # paramiko 只有一个 FLAG_AMTIME（没有单独的 FLAG_MTIME），只给 mtime 时 st_atime 是 None，别覆盖它
            if attr._flags & attr.FLAG_AMTIME:
                st = os.stat(full)
                at = st.st_atime if attr.st_atime is None else attr.st_atime
                mt = st.st_mtime if attr.st_mtime is None else attr.st_mtime
                os.utime(full, (at, mt))
        except OSError as e:
            return paramiko.SFTPServer.convert_errno(e.errno)
        return paramiko.SFTP_OK


class SshServer:
    def __init__(self, key_path, events, allowed_key, sftp_root):
        self.key = paramiko.RSAKey(filename=key_path)
        self.events = events
        self.allowed_key = allowed_key
        self.sftp_root = sftp_root
        self.fs_ops = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", PORT))
        self.sock.listen(8)
        self.stop_flag = False
        self.transports = []
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        self.sock.settimeout(0.5)
        while not self.stop_flag:
            try:
                client, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle, args=(client,), daemon=True).start()

    def _handle(self, client):
        t = None
        try:
            t = paramiko.Transport(client)
            self.transports.append(t)
            t.add_server_key(self.key)
            t.set_subsystem_handler("sftp", paramiko.SFTPServer, FsIface, self.sftp_root)
            srv = Server(self.events, self.allowed_key)
            srv.fs_ops = self.fs_ops
            t.start_server(server=srv)
            while t.is_active() and not self.stop_flag:
                time.sleep(0.2)
        except Exception:
            pass
        finally:
            if t is not None:
                try:
                    t.close()
                except Exception:
                    pass

    def close(self):
        self.stop_flag = True
        try:
            self.sock.close()
        except Exception:
            pass
        for t in list(self.transports):
            try:
                t.close()
            except Exception:
                pass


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
        """顺手留证据：与 shots.py 同口径 1180×690@2x，直接进 docs/shots。"""
        if not TAKE_SHOTS:
            return 0
        self.cdp.call("Emulation.setDeviceMetricsOverride",
                      {"width": 1180, "height": 690, "deviceScaleFactor": 2, "mobile": False})
        time.sleep(0.3)
        data = base64.b64decode(self.cdp.call("Page.captureScreenshot", {"format": "png"})["data"])
        os.makedirs(SHOTS, exist_ok=True)
        with open(os.path.join(SHOTS, name), "wb") as f:
            f.write(data)
        sync_manifest_bytes(name, len(data))  # 谁写图谁记账：A31 要看这张是不是本版拍的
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


def saved_bytes():
    keep = {}
    for name in KEEP:
        p = os.path.join(APP_DATA, name)
        if os.path.isfile(p):
            with open(p, "rb") as f:
                keep[name] = f.read()
    return keep


def restore_bytes(keep):
    for name in KEEP:
        p = os.path.join(APP_DATA, name)
        if name in keep:
            with open(p, "wb") as f:
                f.write(keep[name])
        elif os.path.isfile(p):
            os.remove(p)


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
    for port in (PORT, CDP_PORT):
        if not free_port(port):
            raise SystemExit(f"{port} 被占用了，先放掉再跑")

    tmp = tempfile.mkdtemp(prefix="portio-files-")
    root = os.path.join(tmp, "remote")
    ldir = os.path.join(tmp, "local")
    os.makedirs(root)
    os.makedirs(ldir)
    with open(os.path.join(root, "a.txt"), "w", encoding="utf-8") as f:
        f.write("hello\n")
    os.makedirs(os.path.join(root, "sub"))
    with open(os.path.join(root, "sub", "inner.txt"), "w", encoding="utf-8") as f:
        f.write("inner\n")

    k1 = os.path.join(tmp, "host1")
    ck = os.path.join(tmp, "client_ed25519")
    paramiko.RSAKey.generate(2048).write_private_key_file(k1)
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    raw = ed25519.Ed25519PrivateKey.generate()
    with open(ck, "wb") as f:
        f.write(raw.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.OpenSSH,
            serialization.NoEncryption(),
        ))
    cli_key = paramiko.Ed25519Key(filename=ck)

    keep = saved_bytes()
    checks = []
    events, ops = [], []
    server = None
    app = None

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
        print(("PASS " if ok else "FAIL ") + name + (f" · {detail}" if detail else ""))

    try:
        server = SshServer(k1, events, cli_key, root)
        server.fs_ops = ops
        app = App()

        # 直接走产品自己的 connect()：私钥认证 → 真会话
        app.js(f"connect({{host:'127.0.0.1',port:{PORT},user:'demo'}},'',{json.dumps(ck)},false)")
        wait_for(lambda: app.js("(typeof S!=='undefined')?[...S.values()].filter(s=>s.t.host==='127.0.0.1'&&s.id&&s.state!=='closed').length:0"), 30, "会话打开")
        app.js("(async()=>{ await openFiles(); await ls('/'); return cur.rows.length })()")
        wait_for(lambda: app.js("(cur&&cur.rows)?cur.rows.length:0"), 10, "远端列表")
        names = app.js("(cur.rows||[]).map(r=>r.name)")
        check("远端列表读到真目录", "a.txt" in names and "sub" in names, str(names))

        # 证据图 1/4：文件栏（行尾「更多」入口）+ 右键菜单
        app.js("document.documentElement.dataset.theme='light'")
        app.shot("portio-light-files.png")
        app.js("(()=>{const r=(cur.rows||[]).find(x=>x.name==='a.txt');ctxOpen(520,300,r)})()")
        time.sleep(0.2)
        app.shot("portio-light-files-menu.png")
        app.js("ctxClose()")

        # G1-1 新建目录：走界面自己的 doMkdir + 输入框
        app.js("doMkdir()")
        wait_for(lambda: app.js("!document.getElementById('namebox').hidden"), 5, "新建弹窗")
        app.js("document.getElementById('name-input').value='newdir';"
               "document.getElementById('name-form').requestSubmit(); 'ok'")
        wait_for(lambda: os.path.isdir(os.path.join(root, "newdir")), 12, "服务端出现 newdir")
        check("G1 远端新建目录", os.path.isdir(os.path.join(root, "newdir")))
        wait_for(lambda: "newdir" in app.js("(cur.rows||[]).map(r=>r.name)"), 8, "列表出现 newdir")

        # G1-2 改名：a.txt → b.txt
        app.js("(()=>{const i=(cur.rows||[]).findIndex(r=>r.name==='a.txt');"
               "clickRow(i,{shiftKey:false,ctrlKey:false});doRename(cur.rows[i]);return i})()")
        wait_for(lambda: app.js("!document.getElementById('namebox').hidden"), 5, "改名弹窗")
        app.js("document.getElementById('name-input').value='b.txt';"
               "document.getElementById('name-form').requestSubmit(); 'ok'")
        wait_for(lambda: os.path.isfile(os.path.join(root, "b.txt")), 12, "服务端出现 b.txt")
        check("G1 远端重命名", os.path.isfile(os.path.join(root, "b.txt")) and not os.path.exists(os.path.join(root, "a.txt")))

        # G3 编辑：双击同一文件 → 读进来 → 改内容 → 保存
        app.js("window.__edq={rows:(cur.rows||[]).map(r=>r.name),err:''}; 'ok'")
        app.js("(async()=>{const r=(cur.rows||[]).find(x=>x.name==='b.txt');"
               "try{await editRemote(r)}catch(e){window.__edq.err=String(e)}})()")
        # 60s 是等待上限、不是判据放松：编辑器必须真开、内容必须真对上。整份 RC 跑到这一步时
        # 这台机只剩 1.x GB 可用、WebView2 起得慢，25s 会偶发「没等到」而单跑 3 次全绿。
        # 真没等到时把现场摊开：行里有几个名字、提示条写了什么、editRemote 抛没抛——分得清
        # 是「列表里没这个文件」「后端读取报错」还是「IPC 挂住」，别只留一句「没等到」。
        try:
            wait_for(lambda: app.js("!document.getElementById('edit').hidden"), 60, "编辑器打开")
        except Exception as e:
            dump = app.js("JSON.stringify({rows:window.__edq&&window.__edq.rows,"
                          "err:window.__edq&&window.__edq.err,"
                          "alert:document.getElementById('alert-msg').textContent,"
                          "hidden:document.getElementById('edit').hidden,"
                          "cur:(cur&&cur.rows)?cur.rows.length:null})")
            # 这一步只是「读远端文件并开编辑框」，无副作用，所以允许整份重问一次；保存、删除、
            # 覆盖那几步一律不重试（重试会把「写没写成」变成谜）。这台机 15.9 GB 在整份 RC
            # 后段只剩不到 1 GB 可用，实测 10 次里会有 1～2 次这步 60 s 没开而重问就开了。
            print(f"  ! 编辑器第一次没开（{e}）现场：{dump}；重问一次")
            app.js("(async()=>{const r=(cur.rows||[]).find(x=>x.name==='b.txt');"
                   "try{await editRemote(r)}catch(e){window.__edq.err=String(e)}})()")
            wait_for(lambda: app.js("!document.getElementById('edit').hidden"), 60, "编辑器打开（重问）")
        app.js("(()=>{const t=document.getElementById('edit-text');"
               "t.value='hello from alpha2\\n';t.dispatchEvent(new Event('input'));return 'ok'})()")
        app.shot("portio-light-editor.png")
        app.js("document.getElementById('edit-save').click(); 'ok'")
        wait_for(lambda: open(os.path.join(root, "b.txt"), encoding="utf-8").read().startswith("hello from alpha2"), 15, "服务端内容已改")
        got = open(os.path.join(root, "b.txt"), encoding="utf-8").read()
        check("G3 远端编辑回传", got == "hello from alpha2\n", repr(got))
        wait_for(lambda: app.js("document.getElementById('edit').hidden"), 8, "编辑器关闭")

        # G1-3 删除：先删目录 sub，再删文件 b.txt
        app.js("(()=>{const i=(cur.rows||[]).findIndex(r=>r.name==='sub');"
               "doDelete([cur.rows[i]]);return i})()")
        wait_for(lambda: app.js("!document.getElementById('confirm').hidden"), 5, "删除确认")
        app.js("document.getElementById('cf-ok').click(); 'ok'")
        wait_for(lambda: not os.path.exists(os.path.join(root, "sub")), 12, "服务端 sub 已删")
        check("G1 远端删除目录", not os.path.exists(os.path.join(root, "sub")))

        app.js("(()=>{const i=(cur.rows||[]).findIndex(r=>r.name==='b.txt');"
               "doDelete([cur.rows[i]]);return i})()")
        wait_for(lambda: app.js("!document.getElementById('confirm').hidden"), 5, "删除确认 2")
        app.js("document.getElementById('cf-ok').click(); 'ok'")
        wait_for(lambda: not os.path.exists(os.path.join(root, "b.txt")), 12, "服务端 b.txt 已删")
        check("G1 远端删除文件", not os.path.exists(os.path.join(root, "b.txt")))

        # G2 本地：切到本机栏，指向临时目录，同样三条
        app.js("setMode('local')")
        wait_for(lambda: app.js("fmode==='local' && !!localCwd"), 5, "本机栏")
        app.js(f"(async()=>{{ await lsLocal({json.dumps(ldir)}); return localCwd }})()")
        wait_for(lambda: os.path.abspath(app.js("localCwd") or "") == os.path.abspath(ldir), 8, "本机目录")
        app.shot("portio-light-local.png")

        app.js("doMkdir()")
        wait_for(lambda: app.js("!document.getElementById('namebox').hidden"), 5, "本地新建弹窗")
        app.js("document.getElementById('name-input').value='ldir1';"
               "document.getElementById('name-form').requestSubmit(); 'ok'")
        wait_for(lambda: os.path.isdir(os.path.join(ldir, "ldir1")), 10, "本地出现 ldir1")
        check("G2 本地新建目录", os.path.isdir(os.path.join(ldir, "ldir1")))

        app.js("(()=>{const i=(localRows||[]).findIndex(r=>r.name==='ldir1');"
               "clickRow(i,{shiftKey:false,ctrlKey:false});doRename(localRows[i]);return i})()")
        wait_for(lambda: app.js("!document.getElementById('namebox').hidden"), 15, "本地改名弹窗")
        app.js("document.getElementById('name-input').value='ldir2';"
               "document.getElementById('name-form').requestSubmit(); 'ok'")
        wait_for(lambda: os.path.isdir(os.path.join(ldir, "ldir2")) and not os.path.exists(os.path.join(ldir, "ldir1")),
                 10, "本地改名完成（ldir2 在、ldir1 没）")
        check("G2 本地重命名", os.path.isdir(os.path.join(ldir, "ldir2")) and not os.path.exists(os.path.join(ldir, "ldir1")),
              f"ldir2={os.path.isdir(os.path.join(ldir, 'ldir2'))} ldir1={os.path.exists(os.path.join(ldir, 'ldir1'))} "
              f"dir={sorted(os.listdir(ldir))}")

        app.js("(()=>{const i=(localRows||[]).findIndex(r=>r.name==='ldir2');"
               "doDelete([localRows[i]]);return i})()")
        wait_for(lambda: app.js("!document.getElementById('confirm').hidden"), 5, "本地删除确认")
        app.js("document.getElementById('cf-ok').click(); 'ok'")
        wait_for(lambda: not os.path.exists(os.path.join(ldir, "ldir2")), 10, "本地 ldir2 已删")
        check("G2 本地删除", not os.path.exists(os.path.join(ldir, "ldir2")))

        # G5 大目录：分页 / 列头排序 / 文件名筛选 / 目录大小（1.5.3 批 3）
        # 远端造 450 个文件 + 1 个子目录：首屏只该给 200 行、总量要如实报，
        # 排序与筛选都必须发生在列举里（后端 shape_items），不在 DOM 里搬。
        big = os.path.join(root, "big")
        os.makedirs(os.path.join(big, "nested"))
        with open(os.path.join(big, "nested", "one.bin"), "wb") as f:
            f.write(b"x" * 2048)
        for i in range(450):
            name = f"f{i:03d}.log" if i % 3 == 0 else f"f{i:03d}.txt"
            with open(os.path.join(big, name), "wb") as f:
                f.write(b"y" * (100 + i))
        total_big = 451
        # 上一步把面板切到了本机栏；单栏时只画 fmode 那一栏，读远端列头前必须先切回来
        app.js("setMode('remote')")
        wait_for(lambda: app.js("fmode==='remote'"), 5, "切回远端栏")
        app.js("(async()=>{ await ls('/big'); return cur.total })()")
        wait_for(lambda: app.js("cur&&cur.cwd==='/big'&&(cur.rows||[]).length"), 15, "大目录列表")
        # 首屏可以先给一页、剩下的后台接着读；「共 N 项」只在读完时才算数
        wait_for(lambda: app.js("cur&&!cur.partial"), 20, "大目录读完")
        got_rows = app.js("(cur.rows||[]).length")
        got_total = app.js("cur.total")
        check("G5 首屏只取一页", got_rows == 200 and got_total == total_big, f"rows={got_rows} total={got_total}")
        head = app.js("document.getElementById('fcount-r').textContent")
        check("G5 列头报总量与已显示", "共 451 项" in (head or "") and "已显示 200" in (head or ""), str(head))
        # 还没读完时不能报「共 N 项」——那个 N 只是已读到的条数
        # 直接改 cur.partial 再画，命中过「改的那一毫秒里 cur 被计时器换掉」的抖动；
        # 这里把 cur 整个换成一个 partial=true 的同形对象，画完再换回来——
        # 判的还是 paintHead 的同一句契约（partial 时必须说「已载入 … 载入中」），但不跟实时状态抢。
        head_mid = app.js("(()=>{const save=cur;"
                          "cur={cwd:save.cwd,total:451,rows:save.rows,hidden:0,partial:true,id:save.id};"
                          "paintHead('remote');"
                          "const t=document.getElementById('fcount-r').textContent;"
                          "cur=save;paintHead('remote');return t})()")
        check("T23 读完前报「已载入 … 载入中」",
              "已载入" in (head_mid or "") and "载入中" in (head_mid or "") and "共" not in (head_mid or ""),
              str(head_mid))

        app.js("(()=>{const el=document.getElementById('files');el.scrollTop=el.scrollHeight;return el.scrollTop})()")
        wait_for(lambda: app.js("(cur.rows||[]).length>200"), 15, "滚动追加第二页")
        page2 = app.js("(cur.rows||[]).length")
        check("G5 滚到底追加下一页", page2 == 400, f"rows={page2}")

        # 排序：按大小升序时组内递增、目录恒在最前；再点一次翻成降序
        app.js("sortBy('size','remote')")
        # 排序要等这一批读回来再排（只排已读那一截会把还没读到的子目录排到页外），
        # 所以等的是「这一页回来了」而不是「点完这一下」；行数按实际读回的一批判，不写死 200
        wait_for(lambda: app.js("flt.remote.sort==='size'&&!cur.loading&&!cur.partial&&!cur.viewPending"
                                "&&(cur.rows||[]).length>1&&(cur.rows[0]||{}).is_dir"), 20, "按大小排序")
        dirs_first = app.js("(()=>{const rs=cur.rows||[];"
                            "return rs.length>1 && rs[0].is_dir && rs.filter(r=>r.is_dir).length===1})()")
        sizes = app.js("(cur.rows||[]).filter(r=>!r.is_dir).slice(0,5).map(r=>r.size)")
        check("G5 目录恒在前、组内按大小升序", dirs_first is True and sizes == sorted(sizes), f"dirs={dirs_first} sizes={sizes}")
        arrow = app.js("document.querySelector('#fhead-r .fh[data-sort=size]').dataset.dir")
        check("G5 列头亮当前档并给方向", arrow == "asc", str(arrow))

        app.js("sortBy('size','remote')")
        # 「点了列头」不等于「列表已经拿回降序那一批」：要等列头箭头真翻过来、而且行也真到了再读
        # （换视角这一瞬列表会先清空、列头翻箭头，只看箭头会读到空数组）
        wait_for(lambda: app.js("(document.querySelector('#fhead-r .fh[data-sort=size]')||{}).dataset?.dir==='desc'"
                                "&&!cur.loading&&!cur.partial&&!cur.viewPending&&(cur.rows||[]).length>1"), 12, "翻成降序")
        sizes_d = app.js("(cur.rows||[]).filter(r=>!r.is_dir).slice(0,5).map(r=>r.size)")
        arrow2 = app.js("document.querySelector('#fhead-r .fh[data-sort=size]').dataset.dir")
        check("G5 同档再点翻成降序", sizes_d == sorted(sizes_d, reverse=True) and arrow2 == "desc", f"sizes={sizes_d} dir={arrow2}")

        # 筛名：子串档只留命中，计数写进筛选行
        app.js("dlgHidden('file-find')?findOpen():'open'")   # 筛选行不开着就没有计数可读
        wait_for(lambda: app.js("!document.getElementById('file-find').hidden"), 5, "筛选行打开")
        app.js("(()=>{const q=document.getElementById('ff-q');q.value='f00';"
               "q.dispatchEvent(new Event('input'));return 'ok'})()")
        # 等的是「命中集已经算完」：f00 在 /big 里是 10 条。原来只等 total<451，
        # 会把读到一半那一刻的前缀也算数（那时 total=2），读出来的命中数就是假的。
        wait_for(lambda: app.js("flt.remote.q==='f00'&&cur.total===10&&!cur.partial"), 15, "子串筛选生效")
        hit = app.js("cur.total")
        all_hit = app.js("(cur.rows||[]).every(r=>r.name.indexOf('f00')>=0)")
        cnt = app.js("document.getElementById('ff-count').textContent")
        check("G5 子串筛选命中集正确", all_hit is True and hit == 10, f"total={hit} text={cnt}")
        check("G5 筛选行写明命中数与范围", "命中 10 项" in (cnt or "") and "仅当前层" in (cnt or ""), str(cnt))

        # 正则写错要说清，不许静默当没命中
        app.js("(()=>{document.getElementById('ff-mode').click();return flt.remote.mode})()")
        wait_for(lambda: app.js("flt.remote.mode==='regex'"), 8, "切到正则档")
        app.js("(()=>{const q=document.getElementById('ff-q');q.value='[unclosed';"
               "q.dispatchEvent(new Event('input'));return 'ok'})()")
        wait_for(lambda: app.js("(document.getElementById('ff-count').textContent||'').indexOf('正则写错了')>=0"), 15, "正则报错")
        bad = app.js("document.getElementById('ff-count').textContent")
        bad_cls = app.js("document.getElementById('ff-count').classList.contains('bad')")
        check("G5 正则写错当场报错", "正则写错了" in (bad or "") and bad_cls is True, str(bad))

        # 关筛选：条件清空、列表回到全量。等它读完再排一次——首屏那一页是按「读到哪排到哪」给的，
        # 读完前子目录可能还没读进来，拿那一刻的行去点右键会点空。
        app.js("findClose()")
        wait_for(lambda: app.js("flt.remote.q===''&&cur.total===451&&!cur.partial"
                                "&&(cur.rows||[]).some(x=>x.name==='nested')"), 20, "关筛选回到全量")
        check("G5 关筛选复位", app.js("cur.total") == 451 and app.js("flt.remote.q") == "")

        # 目录大小：右键菜单里的入口 + 后端真走子树 + 结论落在行上
        app.js("(()=>{const r=(cur.rows||[]).find(x=>x.name==='nested');"
               "ctxOpen(520,300,r);return [...document.querySelectorAll('#ctxmenu button')].map(b=>b.textContent).join('|')})()")
        menu = app.js("[...document.querySelectorAll('#ctxmenu button')].map(b=>b.textContent.trim()).join('|')")
        check("G5 右键有统计目录大小", "统计目录大小" in (menu or ""), str(menu)[:120])
        app.js("ctxRun('dirsize',(cur.rows||[]).find(x=>x.name==='nested'))")
        wait_for(lambda: app.js("(dz.get('/big/nested')||{}).text||''"), 20, "目录大小返回")
        dz_text = app.js("dz.get('/big/nested').text")
        dz_title = app.js("dz.get('/big/nested').title")
        cell = app.js("(()=>{const i=(cur.rows||[]).findIndex(r=>r.name==='nested');"
                      "const li=document.querySelector('#files li[data-idx=\"'+i+'\"] .f-size');"
                      "return li?li.textContent:''})()")
        check("G5 目录大小算到子树", "1 个文件" in (dz_title or "") and "2.0K" in (dz_title or ""), f"{dz_text} · {dz_title}")
        check("G5 目录大小落在行上", bool(cell) and cell == dz_text, f"cell={cell} want={dz_text}")
        app.shot("portio-light-files-dirsize.png")

        # 双栏：两列各带自己的列头与数量，排序与筛选互不串台
        app.js("applyDual(true,false)")
        wait_for(lambda: app.js("dual===true&&!document.getElementById('fhead-l').hidden"), 8, "切到双栏")
        both = app.js("['fhead-l','fhead-r'].every(id=>{const e=document.getElementById(id);"
                      "return !!e&&!!e.offsetParent&&e.querySelectorAll('.fh').length===3})")
        check("G5 双栏两列各带列头", both is True, str(both))
        app.js("applyDual(false,false)")
        wait_for(lambda: app.js("dual===false"), 8, "切回单栏")

        # G12 预发布态：稳定通道置灰 + 说明
        app.js("openSettings()")
        wait_for(lambda: app.js("!document.getElementById('settings').hidden"), 5, "设置面板")
        stable_disabled = app.js("document.querySelector('#u-channel [data-v=\"stable\"]').disabled")
        hint = app.js("(()=>{const h=document.getElementById('u-hint');return h.hidden?'':h.textContent})()")
        check("G12 稳定通道置灰并说明", stable_disabled is True and "预发布" in (hint or ""), f"disabled={stable_disabled} hint={hint}")
        app.shot("portio-light-update.png")

        # 真 SFTP 动作留痕：后端确实发过 mkdir / rename / open-write / remove
        rows = " ".join(o[0] for o in ops)
        check("后端走的是 SFTP 真动作", all(k in rows for k in ("mkdir", "rename", "open", "remove")), rows[:160])
    except Exception:
        traceback.print_exc()
        try:
            if app:
                print("alert =", app.js(
                    "(()=>{const a=document.getElementById('alert');"
                    "return a&&!a.hidden?a.innerText.replace(/\\s+/g,' ').slice(0,300):''})()"))
                print("sessions =", app.js(
                    "(typeof S!=='undefined')?[...S.values()].map(s=>[s.id,s.state,s.t&&s.t.host]):'noS'"))
        except Exception as e:
            print("diag failed:", e)
        print("events =", events[-8:])
        print("ops =", ops[-8:])
        check("执行未抛异常", False)
    finally:
        if app:
            app.close()
        if server:
            server.close()
        restore_bytes(keep)
        time.sleep(0.6)
        shutil.rmtree(tmp, ignore_errors=True)

    bad = [c for c in checks if not c[1]]
    print(f"\n{len(checks) - len(bad)}/{len(checks)} 通过")
    if json_path:
        # 与 alpha3_e2e 同一个 JSON 形状：rc.py 的 A66 直接读它，不用再解析 stdout。
        payload = {"passed": len(checks) - len(bad), "total": len(checks),
                   "checks": [{"name": n, "ok": bool(ok), "detail": d, "group": "files"}
                              for n, ok, d in checks]}
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return 0 if checks and not bad else 1


if __name__ == "__main__":
    sys.exit(main())
