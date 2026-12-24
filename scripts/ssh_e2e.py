"""会话面板的真协议端到端：本地起一台真 SSH 服务端，让界面真连上去。

为什么不是再点一遍按钮：1.2.5-RC2 的会话面板有四条连接分支（切已打开 / 私钥直连 /
记住口令 / 就地补问），此前只验到"面板能开、行能画"，一次真握手都没发生过。
7B54 到 10.0.0.220 不通，没有可用的远端，所以这里用 paramiko 在本机起一个**真的**
SSH 服务端（真的主机密钥、真的口令与公钥认证、真的 PTY + shell），让产品照原路径连：

  A 口令 + 记住口令（新建表单走 UI）→ 服务端收到 auth_password + shell，界面出会话
  B 重启后从会话面板回车打开已保存的 → 服务端再收到 auth_password（走 cred_get，不是人工输）
  C 私钥记录 + 私钥文件 → 服务端收到 auth_publickey，且公钥指纹对得上
  D 换主机密钥后再连 → 界面出指纹变更提示、服务端一次认证都不许收到；点「信任并重连」→ 真连上

边界（不许含糊）：这验的是协议与凭据链路，不是"跨网能连你的服务器"。远端网络、防火墙、
真实 sshd 的算法协商仍要在真机上验。

跑完把 sessions.json / credentials.json / known_hosts 按跑前字节收回（这三份是产品数据，
测试不许留痕）。退出码 0 = 四组全过。
"""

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
sys.path.insert(0, HERE)

import paramiko  # noqa: E402
from ux_smoke import Cdp, EXE, wait_target  # noqa: E402

PORT = 2223
CDP_PORT = 9412
UID = "demo"
PW = "demo123"
APP_DATA = os.path.join(os.environ["APPDATA"], "io.portio.desktop")


class Server(paramiko.ServerInterface):
    def __init__(self, events, allowed_key=None):
        self.events = events
        self.allowed_key = allowed_key

    def _log(self, *row):
        self.events.append((time.time(),) + row)

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_auth_password(self, username, password):
        ok = username == UID and password == PW
        self._log("auth_password", username, ok)
        return paramiko.AUTH_SUCCESSFUL if ok else paramiko.AUTH_FAILED

    def check_auth_publickey(self, username, key):
        ok = username == UID and self.allowed_key is not None and key == self.allowed_key
        self._log("auth_publickey", username, key.get_fingerprint().hex(), ok)
        return paramiko.AUTH_SUCCESSFUL if ok else paramiko.AUTH_FAILED

    def check_channel_pty_request(self, *a, **k):
        self._log("pty")
        return True

    def check_channel_shell_request(self, channel):
        self._log("shell")
        threading.Thread(target=self._pump, args=(channel,), daemon=True).start()
        return True

    def check_channel_exec_request(self, channel, command):
        self._log("exec", command.decode("utf-8", "replace"))
        channel.sendall(b"E2E-EXEC-OK\r\n")
        channel.send_exit_status(0)
        channel.close()
        return True

    @staticmethod
    def _pump(channel):
        """回显输入；收到换行再补一个提示符。

        v1.4.8-Alpha2 起补「按行回提示符」：只回显字节时，客户端敲的第二行会盖在第一行上，
        机侧截图变成一团叠字（分屏那批图就有这个毛病）。真实 shell 是回 \r\n+提示符，
        这里照做，图里才看得出是好几个来回。
        """
        try:
            channel.sendall(b"E2E-SHELL-OK\r\n$ ")
            while not channel.closed:
                data = channel.recv(1024)
                if not data:
                    break
                channel.sendall(data)
                if b"\r" in data or b"\n" in data:
                    channel.sendall(b"\r\n$ ")
        except Exception:
            pass
        finally:
            try:
                channel.close()
            except Exception:
                pass


class SftpIface(paramiko.SFTPServerInterface):
    """最小可用的 SFTP：只回答"家目录是什么、里面有什么"。

    真服务器一定有 sftp 子系统。这里不实现它，产品那条 `open_sftp()` 就会失败、
    回落到 SCP 探测，白等 8 秒——看着像产品慢，其实是假服务器缺件。
    """

    def __init__(self, server=None, root=None):
        self.server = server
        self.root = root or os.getcwd()
        ev = getattr(server, "events", None)
        if ev is not None:
            ev.append((time.time(), "sftp"))

    def _abs(self, path):
        p = posixpath.normpath("/" + (path or "/").lstrip("/"))
        return os.path.join(self.root, p.lstrip("/")), p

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


class SshServer:
    def __init__(self, key_path, events, allowed_key=None, sftp_root=None):
        self.key = paramiko.RSAKey(filename=key_path)
        self.events = events
        self.allowed_key = allowed_key
        self.sftp_root = sftp_root
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", PORT))
        self.sock.listen(8)
        self.stop_flag = False
        self.transports = []
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        self.sock.settimeout(0.5)
        while not self.stop_flag:
            try:
                client, _addr = self.sock.accept()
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
            t.set_subsystem_handler("sftp", paramiko.SFTPServer, SftpIface, self.sftp_root)
            t.start_server(server=Server(self.events, self.allowed_key))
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

    def drop_clients(self):
        """只掐已建立的连接、监听照留：验「掉线自动重连」就得让对面重连得上。

        与 close() 的区别是要刻意保住 self.sock 与 stop_flag——那是整个服务器的生死。
        """
        for t in list(self.transports):
            try:
                t.close()
            except Exception:
                pass
        self.transports.clear()

    def close(self):
        self.stop_flag = True
        try:
            self.sock.close()
        except Exception:
            pass
        try:
            self.thread.join(timeout=3)
        except Exception:
            pass
        for t in list(self.transports):
            try:
                t.close()
            except Exception:
                pass
        self.transports.clear()
        # Windows 上 SO_REUSEADDR 会让新旧监听同时占住同一个端口，谁接到连接说不准，
        # 于是"换了主机密钥"就成了随机现象。收尾必须确认端口真的空出来了。
        end = time.time() + 5
        while time.time() < end and not free_port(PORT):
            time.sleep(0.1)


def free_port(port):
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def wait_for(fn, timeout, label):
    end = time.time() + timeout
    while time.time() < end:
        try:
            v = fn()
            if v:
                return v
        except Exception:
            pass
        time.sleep(0.25)
    raise RuntimeError(f"{timeout}s 内没等到：{label}")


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

    def key(self, key_name, vk):
        for kind in ("rawKeyDown", "keyUp"):
            self.cdp.call("Input.dispatchKeyEvent", {
                "type": kind, "key": key_name, "code": key_name,
                "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk,
            })
        time.sleep(0.35)

    def open_panel(self):
        self.cdp.click("#btn-sessions")
        wait_for(lambda: self.cdp.eval("!document.querySelector('#palette').hidden"), 4, "会话面板打开")

    def close(self):
        try:
            self.proc.terminate()
            self.proc.wait(timeout=8)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


# e2e 自己用的回环口：垫片与 mock 服务器每一轮都现生成主机密钥，端口却是固定的
# （2223 是 ssh_e2e 自己的 mock，2224 是 files_e2e，2225–2231 是 alpha3_e2e 的主机 /
# SCP / 垫片，2235–2236 是 alpha4_e2e）。**新脚本开新端口就在这里登记**，或调
# register_test_ports()——漏登记的下场是：跑挂一次就把那一轮的密钥留在 known_hosts 里，
# 下一轮新密钥被判「这台机器指纹变了」，脚本从此稳定红（2026-12-24 A67 实测，
# 2235 不在名单里，连跑两次都是「30s 内没等到：两台会话」）。
LOOPBACK_TEST_PORTS = [2223, 2224, 2225, 2226, 2227, 2228, 2229, 2230, 2231, 2235, 2236]


def register_test_ports(*ports):
    """脚本自己把用到的回环口登记进来（幂等），scrub 只清登记过的口。"""
    for port in ports:
        if port not in LOOPBACK_TEST_PORTS:
            LOOPBACK_TEST_PORTS.append(int(port))


def scrub_loopback_hosts():
    """把回环测试口在 known_hosts 里的残留行清掉，并返回清完的字节当基线。

    这两个口上的「主机」是每轮现起、密钥每轮新生成的 mock 服务器：上一次跑挂了没走
    收尾还原，就会把那一轮的密钥留在产品的 known_hosts 里，下一次连接直接被
    HOSTKEY_CHANGED 拦下——测试自己的脏数据变成「这台机器指纹变了」。
    只清 127.0.0.1 / localhost 且端口在我们这几个测试口上的行，真机记录一行不动。
    """
    p = os.path.join(APP_DATA, "known_hosts")
    if not os.path.isfile(p):
        return
    with open(p, "rb") as f:
        raw = f.read()
    lines = raw.decode("utf-8", "replace").splitlines(True)
    bad = set()
    for port in LOOPBACK_TEST_PORTS:
        bad |= {"127.0.0.1:%d" % port, "localhost:%d" % port, "[127.0.0.1]:%d" % port}
    keep = [ln for ln in lines
            if not any(ln.split(" ", 1)[0].strip() == host for host in bad)]
    if len(keep) != len(lines):
        with open(p, "wb") as f:
            f.write("".join(keep).encode("utf-8"))


def saved_bytes():
    scrub_loopback_hosts()
    keep = {}
    for name in ("sessions.json", "credentials.json", "known_hosts"):
        p = os.path.join(APP_DATA, name)
        if os.path.isfile(p):
            with open(p, "rb") as f:
                keep[name] = f.read()
    return keep


def restore_bytes(keep):
    for name in ("sessions.json", "credentials.json", "known_hosts"):
        p = os.path.join(APP_DATA, name)
        if name in keep:
            with open(p, "wb") as f:
                f.write(keep[name])
        elif os.path.isfile(p):
            os.remove(p)


def sessions_open(cdp):
    return cdp.eval(
        "(typeof S!=='undefined')?[...S.values()].filter(s=>s.t.host==='127.0.0.1'&&s.state!=='closed').length:0"
    )


def main():
    if not os.path.isfile(EXE):
        raise SystemExit(f"没有待测 exe：{EXE}")
    if not free_port(PORT):
        raise SystemExit(f"{PORT} 被占用了，先放掉再跑")
    if not free_port(CDP_PORT):
        raise SystemExit(f"{CDP_PORT} 被占用了，先放掉再跑")

    tmp = tempfile.mkdtemp(prefix="portio-she2e-")
    k1 = os.path.join(tmp, "host1")
    k2 = os.path.join(tmp, "host2")
    ck = os.path.join(tmp, "client_ed25519")
    paramiko.RSAKey.generate(2048).write_private_key_file(k1)
    paramiko.RSAKey.generate(2048).write_private_key_file(k2)
    cli_key = paramiko.Ed25519Key.generate() if hasattr(paramiko.Ed25519Key, "generate") else None
    if cli_key is None:
        from cryptography.hazmat.primitives.asymmetric import ed25519
        from cryptography.hazmat.primitives import serialization
        raw = ed25519.Ed25519PrivateKey.generate()
        with open(ck, "wb") as f:
            f.write(raw.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.OpenSSH,
                serialization.NoEncryption(),
            ))
        cli_key = paramiko.Ed25519Key(filename=ck)
    else:
        cli_key.write_private_key_file(ck)

    keep = saved_bytes()
    checks = []
    events = []
    server = None
    app = None

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}  {detail}")

    def since(mark, *kinds):
        return [e for e in events[mark:] if not kinds or e[1] in kinds]

    try:
        # ---------- A：口令 + 记住口令，新建表单真连 ----------
        print("A 口令 + 记住口令（新建表单）")
        server = SshServer(k1, events, allowed_key=cli_key, sftp_root=tmp)
        app = App()
        app.cdp.click("#btn-new")
        wait_for(lambda: app.cdp.eval("!document.querySelector('#conn').hidden"), 4, "新建连接表单")
        app.cdp.eval("document.querySelector('#c-name').value='e2e-pw'")
        app.cdp.eval("document.querySelector('#c-user').value='demo'")
        app.cdp.eval("document.querySelector('#c-host').value='127.0.0.1'")
        app.cdp.eval(f"document.querySelector('#c-port').value='{PORT}'")
        app.cdp.eval(f"document.querySelector('#c-pass').value='{PW}'")
        app.cdp.eval("document.querySelector('#c-keep-pass').checked=true")
        m = len(events)
        app.cdp.click("#c-save")
        wait_for(lambda: sessions_open(app.cdp), 25, "A 会话建立")
        ev = since(m)
        check("A 服务端收到口令认证", any(e[1] == "auth_password" and e[3] for e in ev), str(ev[:4]))
        check("A 服务端收到 PTY + shell", any(e[1] == "shell" for e in ev), "")
        check("A 界面出现该会话且无错误提示",
              not app.cdp.eval("!document.querySelector('#alert').hidden"), "")
        # 关掉这个会话，让 B 从"已保存"里真开
        app.cdp.eval("[...S.values()].forEach(s=>{if(s.t.host==='127.0.0.1')closeSession(s)})")
        time.sleep(0.6)
        check("A 关标签后会话归零", sessions_open(app.cdp) == 0, "")
        app.close()
        app = None

        # ---------- B：重启后从会话面板回车，走记住口令 ----------
        print("B 重启 → 会话面板回车打开已保存（记住口令）")
        app = App()
        app.open_panel()
        rows = wait_for(lambda: app.cdp.eval("palRows.length") or None, 8, "已保存列表渲染")
        check("B 面板列出已保存的机器", rows >= 1, f"rows={rows}")
        app.cdp.eval("(()=>{const q=document.querySelector('#p-q');q.value='127.0.0.1';q.dispatchEvent(new Event('input'));q.focus()})()")
        wait_for(lambda: app.cdp.eval("palRows.length") == 1, 5, "搜索命中 1")
        check("B 搜得到刚存的那台", app.cdp.eval("palRows.length") == 1, f"命中 {app.cdp.eval('palRows.length')}")
        m = len(events)
        app.key("Enter", 13)
        wait_for(lambda: sessions_open(app.cdp), 25, "B 会话建立")
        ev = since(m)
        check("B 用已存口令认证成功", any(e[1] == "auth_password" and e[3] for e in ev), str(ev[:4]))
        check("B 没有弹补全框（口令真来自凭据库）",
              app.cdp.eval("document.querySelector('#ask').hidden"), "")
        app.cdp.eval("[...S.values()].forEach(s=>{if(s.t.host==='127.0.0.1')closeSession(s)})")
        time.sleep(0.5)

        # ---------- C：私钥记录 ----------
        print("C 私钥认证（auth=key + 私钥文件）")
        app.cdp.click("#btn-new")
        wait_for(lambda: app.cdp.eval("!document.querySelector('#conn').hidden"), 4, "新建连接表单")
        app.cdp.eval("document.querySelector('#c-name').value='e2e-key'")
        app.cdp.eval("document.querySelector('#c-user').value='demo'")
        app.cdp.eval("document.querySelector('#c-host').value='127.0.0.1'")
        app.cdp.eval(f"document.querySelector('#c-port').value='{PORT}'")
        app.cdp.eval("document.querySelector('#c-auth').querySelector('[data-v=key]').click()")
        app.cdp.eval("document.querySelector('#c-key').value=" + json.dumps(ck))
        m = len(events)
        app.cdp.click("#c-save")
        wait_for(lambda: sessions_open(app.cdp), 25, "C 会话建立")
        ev = since(m)
        check("C 服务端收到公钥认证且指纹对得上",
              any(e[1] == "auth_publickey" and e[4] for e in ev), str(ev[:4]))
        check("C 没退回口令认证", not any(e[1] == "auth_password" for e in ev), "")
        app.cdp.eval("[...S.values()].forEach(s=>{if(s.t.host==='127.0.0.1')closeSession(s)})")
        time.sleep(0.5)
        app.close()
        app = None

        # ---------- D：换主机密钥 → 提示 → 信任并重连 ----------
        print("D 主机密钥变更 → 提示 → 信任并重连")
        server.close()
        server = SshServer(k2, events, allowed_key=cli_key, sftp_root=tmp)
        app = App()
        app.open_panel()
        wait_for(lambda: app.cdp.eval("palRows.length") or None, 8, "已保存列表渲染")
        app.cdp.eval("(()=>{const q=document.querySelector('#p-q');q.value='127.0.0.1';q.dispatchEvent(new Event('input'));q.focus()})()")
        wait_for(lambda: app.cdp.eval("palRows.length") == 1, 5, "搜索命中 1")
        m = len(events)
        app.key("Enter", 13)
        try:
            wait_for(lambda: app.cdp.eval("!document.querySelector('#alert').hidden"), 20, "指纹变更提示")
        except RuntimeError:
            print("  debug toast:", app.cdp.eval("document.querySelector('#toast')?.innerText || ''"))
            print("  debug tip:", app.cdp.eval("document.querySelector('#tip')?.innerText || ''"))
            print("  debug events:", events[m:])
            print("  debug known:", app.cdp.eval("(async()=>{try{return JSON.stringify(await call('hosts_list'))}catch(e){return String(e)}})()"))
            raise
        txt = app.cdp.eval("document.querySelector('#alert-msg').innerText")
        facts = app.cdp.eval("document.querySelectorAll('#alert-facts dd').length")
        labels = app.cdp.eval("[...document.querySelectorAll('#alert-facts dt')].map(e=>e.innerText).join(',')")
        check("D 提示说清主机密钥变了", "密钥" in txt and "变" in txt, txt[:40])
        check("D 就地给出旧/新指纹两行", facts >= 2 and "旧指纹" in labels and "新指纹" in labels, f"dt={labels}")
        check("D 这一次一次认证都没发生", not since(m, "auth_password", "auth_publickey"), "")
        # 动作钮得真能被鼠标点中（RC2 里它曾被复制钮的清理逻辑拖崩，点了没反应）
        check("D 动作钮在条内可点", app.cdp.hit_ok("#alert-act"), "")
        m = len(events)
        app.cdp.click("#alert-act")
        wait_for(lambda: sessions_open(app.cdp), 25, "D 信任后重连")
        ev = since(m)
        check("D 信任后真连上（同一台）",
              any(e[1] in ("auth_password", "auth_publickey") and e[-1] for e in ev), str(ev[:4]))
        app.close()
        app = None
    except Exception as exc:
        check("整条链路跑完", False, f"{type(exc).__name__}: {exc}")
        traceback.print_exc()
    finally:
        if app:
            app.close()
        if server:
            server.close()
        restore_bytes(keep)
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _n, o, _d in checks if o)
    print("-" * 72)
    print(f"{ok}/{len(checks)} 通过")
    if ok != len(checks):
        for name, o, detail in checks:
            if not o:
                print(f"  FAIL {name}  {detail}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
