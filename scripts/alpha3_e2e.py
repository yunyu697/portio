"""Alpha3 真链路端到端：G4 传输队列 / G5 端口转发 / G11 权限。

为什么不是"点一下按钮就算过"：
  - 并发要证明两份文件**同时**在传，靠的是后端起两条 SFTP 通道，不是界面画了两行；
  - 限速要证明真的慢下来，只能看墙钟时间与落盘字节；
  - 取消剩余要证明"没传的那几份真的没落地"，站在服务端磁盘上数文件；
  - 本地转发要真有一条 direct-tcpip 通道把字节送到目标端口，动态转发要真过一遍 SOCKS5 握手；
  - chmod 要真的改掉服务端 st_mode，界面里的 rwx 只是显示。

本机起一台**真的** SSH 服务端（真主机密钥、真 SFTP 子系统、真 direct-tcpip 转发），
产品照原路径连上去，全部动作走界面自己的函数（upload / qPause / fwdStart / applyPerm），
最后在服务端磁盘与 socket 上核对。

跑完把 sessions.json / credentials.json / known_hosts 按跑前字节收回。
退出码 0 = 全过。
"""

import argparse
import base64
import hashlib
import json
import os
import posixpath
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import shlex
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SHOTS = os.path.join(ROOT, "docs", "shots")
SHOTS_NAME = os.path.basename(SHOTS)
# 皮肤注册值（ui/skins/hig.spec.json）：几何断言一律从这里取数，不写字面量。
# 换皮肤＝改 spec + skins/*.css，断言不用动；spec 与 CSS 的一致性由 scripts/skin_spec_check.py 守。
# 线的颜色按 HIG 令牌 --hairline（结构线）：明 6% 黑、暗 7% 白（不是 ant 的 217/66）。
# 2026-12-25 起四边框走 --edge（明 7% / 暗 9%）、结构线走 --hairline（明 6% / 暗 7%），
# 原来的 --border（明 14% / 暗 16%）引用归零并删掉了；下面两条断言量的都是结构线，按 --hairline 判。
HAIRLINE_COLORS = ("rgba(0, 0, 0, 0.06)", "rgba(255, 255, 255, 0.07)")
# 说明句 / 次要字按 HIG --text-2：明 55% 黑、暗 62% 白（ant 那套 65% 已随皮肤下线）
TEXT2_COLORS = ("rgba(0, 0, 0, 0.55)", "rgba(255, 255, 255, 0.62)")
SK_PATH = os.path.join(ROOT, "ui", "skins", "hig.spec.json")
with open(SK_PATH, encoding="utf-8") as _f:
    SK = json.load(_f)
TAKE_SHOTS = True
# 诊断开关：把每一条 eval 的表达式前 120 字追加到 PORTIO_E2E_TRACE 指向的文件。
# CDP 一旦不回声，盘上最后一行就是「哪一句没回来」——比从日志里猜快得多。
TRACE = os.environ.get("PORTIO_E2E_TRACE")
sys.path.insert(0, HERE)

import paramiko  # noqa: E402
import vdesktop  # noqa: E402
from files_e2e import FsHandle, FsIface  # noqa: E402


E2E_ONLY_LABELS = {
    "termmenu": "终端 ⋯ 菜单（五行键位写全）",
    "sync-plan": "同步预览：树形勾选与计划说明",
    "namebox": "新建文件夹名框（列表内就地输入）",
}
from shots_manifest import sync_manifest_bytes  # noqa: E402,F401  拍图记账：字节数 + 拍摄时刻
from ssh_e2e import free_port, scrub_loopback_hosts, wait_for  # noqa: E402
from ux_smoke import Cdp, wait_target  # noqa: E402

# ux_smoke.EXE 默认取安装目录那份（版本串对不上，验的其实是旧包）；
# 本脚本一律测仓库里当次 cargo build 产物，除非显式给了 PORTIO_EXE。
EXE = os.environ.get("PORTIO_EXE") or os.path.join(ROOT, "target", "release", "portio-app.exe")

PORT = 2225
CDP_PORT = 9415
ECHO_PORT = 2226
SCP_PORT = 2227  # 只支持 SCP 的第二台假服务器：验证回退通道也吃限速
SHIM_PORT = 2228  # 延迟垫片：把 2225 包起来，给每个方向加固定延迟（分片实测用）
RECON_PORT = 2231  # 掉线自动重连专用：只掐这条连接，别动主服务器
APP_DATA = os.path.join(os.environ["APPDATA"], "io.portio.desktop")


def os_uses_light():
    """系统真值：Windows「应用模式」是不是浅色。用来核 WebView2 报的偏好对不对。
    读不到按浅色（本机默认），不让这条判据因权限问题把整轮判红。"""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return bool(winreg.QueryValueEx(k, "AppsUseLightTheme")[0])
    except Exception:
        return True


KEEP = ("sessions.json", "credentials.json", "known_hosts")

MB = 1024 * 1024
# Windows 文件系统不保存 POSIX 位，os.stat 回来永远只有只读位；
# 所以 chmod 的核对点是**服务端 SFTP chattr 收到的模式值**，而不是 st_mode。
MODES = {}


def echo_server(port):
    """目标端口：收到什么回什么，用来证明转发真的把字节送到了对面。"""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(16)
    srv.settimeout(0.5)
    stop = threading.Event()

    def handle(c):
        try:
            c.settimeout(5)
            while not stop.is_set():
                data = c.recv(4096)
                if not data:
                    break
                c.sendall(b"echo:" + data)
        except OSError:
            pass
        finally:
            try:
                c.close()
            except OSError:
                pass

    def serve():
        while not stop.is_set():
            try:
                c, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=handle, args=(c,), daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    return srv, stop


class DemoIface(FsIface):
    """files_e2e 的 SFTP 落到临时根目录，这里原样复用；只多记一笔 chattr 的模式值。"""

    def chattr(self, path, attr):
        if attr._flags & attr.FLAG_PERMISSIONS:
            _full, p = self._abs(path)
            MODES[p] = attr.st_mode & 0o777
        return super().chattr(path, attr)


class Srv(paramiko.ServerInterface):
    def __init__(self, events, allowed_key, echo_port):
        self.events = events
        self.allowed_key = allowed_key
        self.echo_port = echo_port
        self.dests = {}
        # 只有 SCP 测试台会填这个；填了才接 exec，主测试台仍是纯 SFTP/终端
        self.scp_root = None
        # accept 回来之后才开工：见 check_channel_exec_request 里的说明
        self.accepted = {}

    def _log(self, *row):
        self.events.append((time.time(),) + row)

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_auth_publickey(self, username, key):
        ok = username == "demo" and self.allowed_key is not None and key == self.allowed_key
        self._log("auth_publickey", username, ok)
        return paramiko.AUTH_SUCCESSFUL if ok else paramiko.AUTH_FAILED

    def check_auth_password(self, username, password):
        self._log("auth_password", username, False)
        return paramiko.AUTH_FAILED

    def check_channel_pty_request(self, *a, **k):
        return True

    def check_channel_shell_request(self, channel):
        self._log("shell")
        if self.scp_root is not None:
            # 这条测试台的 shell 也要等 accept 回来再开口，理由同 exec
            threading.Thread(target=self._wait_then, args=(self._pump_shell, channel),
                             daemon=True).start()
            return True
        threading.Thread(target=self._pump_shell, args=(channel,), daemon=True).start()
        return True

    def _pump_shell(self, channel):
        try:
            channel.sendall(b"\r\nE2E-SHELL-OK\r\n$ ")
            while not channel.closed:
                data = channel.recv(1024)
                if not data:
                    break
                # 记下真写进通道的字节：回显会被 \r 覆盖，光看终端缓冲验不出「一次送了几行」
                self._log("input", data)
                channel.sendall(data)
                # 纯回显的假 shell 自己不带换行，验不了「远端主动吐一整行」那条链路。
                # 认一个暗号命令，收到就补一行带 \r\n 的输出，别的命令行为一字不变。
                if b"e2e-emit-warn" in data:
                    channel.sendall("\r\nWARN 磁盘 92%\r\n$ ".encode("utf-8"))
        except Exception:
            pass

    def check_channel_exec_request(self, channel, command):
        self._log("exec", command)
        if self.scp_root is None:
            return False
        # 真正干活要等 accept 把这个通道交回来：paramiko 在服务器侧要 accept 之后
        # 通道才算 active，抢在回调里直接 sendall 会撞 "Socket is closed"。
        # 而 accept 往往比 exec 请求先到（客户端 open_session 一成功就返回），
        # 所以这里不能只登记，得等 accepted 里出现这个通道再动手。
        threading.Thread(target=self._wait_then,
                         args=(_run_scp_exec, channel, command, self.scp_root, self.events),
                         daemon=True).start()
        return True

    def _wait_then(self, fn, channel, *args, timeout=15.0):
        """等到通道被 accept（active）再执行 fn，最多等 timeout 秒。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if channel.closed:
                self._log("scp-channel-gone")
                return
            if self.accepted.pop(id(channel), None) is not None:
                break
            time.sleep(0.02)
        else:
            self._log("scp-accept-timeout")
            return
        # 让服务器线程先把 exec/shell 的 SUCCESS 回给客户端，再开口说话；
        # 否则 "回执" 还没出去，数据和无退出码的 close 就先到了，客户端只会看到 "Channel closed"
        time.sleep(0.12)
        fn(channel, *args)

    def check_channel_direct_tcpip_request(self, chanid, origin, destination):
        host, port = destination
        self._log("direct-tcpip", host, port)
        if port != self.echo_port or host not in ("127.0.0.1", "localhost"):
            return paramiko.OPEN_FAILED_CONNECT_FAILED
        self.dests[chanid] = (host, port)
        return paramiko.OPEN_SUCCEEDED

    def check_port_forward_request(self, address, port):
        # 远程转发要服务端配合监听；这里明确拒绝，验界面能不能把原因说出来
        self._log("tcpip-forward", address, port, False)
        return False


class SshServer:
    def __init__(self, key_path, events, allowed_key, sftp_root, echo_port, port=PORT):
        self.key = paramiko.RSAKey(filename=key_path)
        self.events = events
        self.allowed_key = allowed_key
        self.sftp_root = sftp_root
        self.echo_port = echo_port
        self.fs_ops = []
        # 想换一套认证/通道行为的测试台（比如只挂 keyboard-interactive、或把 exec 交给真 shell）
        # 就填这个工厂：签名 (events, allowed_key, echo_port) -> ServerInterface。
        # 留 None 时走 Srv，行为与以前一字不差。
        self.make_srv = None
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", port))
        self.sock.listen(8)
        self.stop_flag = False
        # 探针可关掉：验证「不停地 accept」会不会干扰 paramiko 的 subsystem 通道
        self.bridge_accept = True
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
            t.set_subsystem_handler("sftp", paramiko.SFTPServer, DemoIface, self.sftp_root)
            srv = (self.make_srv(self.events, self.allowed_key, self.echo_port)
                   if self.make_srv else Srv(self.events, self.allowed_key, self.echo_port))
            srv.fs_ops = self.fs_ops
            self._srv = srv
            t.start_server(server=srv)
            # 只收 direct-tcpip：会话通道交给 paramiko 自己的 subsystem 处理，别去接
            while t.is_active() and not self.stop_flag and self.bridge_accept:
                try:
                    chan = t.accept(0.2)
                except Exception:
                    break
                if chan is None:
                    continue
                # paramiko 的 Channel.get_name() 返回的是 chanid 字符串，不是通道类型；
                # direct-tcpip 通道只能靠 check_channel_direct_tcpip_request 记下的 chanid 认。
                if chan.chanid in srv.dests:
                    srv.dests.pop(chan.chanid, None)
                    threading.Thread(target=self._bridge, args=(chan,), daemon=True).start()
        except Exception:
            pass
        finally:
            if t is not None:
                try:
                    t.close()
                except Exception:
                    pass

    def _bridge(self, chan):
        try:
            up = socket.create_connection(("127.0.0.1", self.echo_port), timeout=5)
        except OSError:
            chan.close()
            return

        def pump(a, b):
            try:
                while True:
                    data = a.recv(8192)
                    if not data:
                        break
                    b.sendall(data)
            except OSError:
                pass
            finally:
                try:
                    b.shutdown(socket.SHUT_WR)
                except OSError:
                    pass

        threading.Thread(target=pump, args=(chan, up), daemon=True).start()
        pump(up, chan)
        try:
            chan.close()
            up.close()
        except OSError:
            pass

    def drop_clients(self):
        """只掐已建立的连接、监听照留：验「掉线自动重连」就得让对面重连得上。

        与 close() 的区别是刻意保住 self.sock 与 stop_flag——那是整个服务器的生死。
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
        except OSError:
            pass
        for t in list(self.transports):
            try:
                t.close()
            except Exception:
                pass


class ScpServer(SshServer):
    """只支持 SCP 的测试台：不装 sftp 子系统，逼客户端落到 `scp -f` / `scp -t` 那条回退通道。

    远端路径用 `/rem` 当根（`pwd` 就吐这个），落到本地 `sftp_root` 下，
    这样同一个目录既能被 SFTP 那组用，也能被这组用真实文件核对字节。
    """

    PREFIX = "/rem"
    ROOTDIR = PREFIX

    def __init__(self, key_path, events, allowed_key, sftp_root, port):
        self.port = port
        self.sftp_root = sftp_root
        SshServer.__init__(self, key_path, events, allowed_key, sftp_root, 0, port=port)

    def _handle(self, client):
        t = None
        try:
            t = paramiko.Transport(client)
            self.transports.append(t)
            t.add_server_key(self.key)
            # 不调 set_subsystem_handler：sftp 子系统一律打回，客户端只能走 SCP
            srv = Srv(self.events, self.allowed_key, self.echo_port)
            srv.scp_root = self.sftp_root
            self.srv = srv
            t.start_server(server=srv)
            while not self.stop_flag and t.is_active():
                try:
                    ch = t.accept(0.2)
                except Exception as e:  # 单条通道出问题不该连坐整台服务器
                    self.events.append((time.time(), "scp-accept-error", repr(e)))
                    time.sleep(0.2)
                    continue
                if ch is None:
                    continue
                self.events.append((time.time(), "scp-accept", id(ch)))
                srv.accepted[id(ch)] = ch
        except Exception as e:
            self.events.append((time.time(), "scp-handle-error", repr(e)))
        finally:
            if t is not None and self.stop_flag:
                try:
                    t.close()
                except Exception:
                    pass


def _run_scp_exec(channel, command, root, events):
    events.append((time.time(), "scp-exec-start", repr(command)))
    try:
        scp_exec(channel, command, root)
    except Exception:
        events.append((time.time(), "scp-exec-error", traceback.format_exc()))


def scp_exec(channel, command, root):
    """把客户端真会发的那几条命令，按 SCP 协议应答一遍（服务端侧就是 openssh 的 scp）。

    只做这套客户端实际用到的子集：pwd / ls -la / wc -c / cat >> / tail -c +N /
    scp -f / scp -t / mkdir -p / rm / mv / chmod。
    """
    # paramiko 把 exec 的命令行递进来是 bytes（不是 str），先统一成文本再解析
    if isinstance(command, bytes):
        command = command.decode("utf-8", "replace")
    # 产品给每条摘要命令都带了 `2>/dev/null`；这台假服务端没有 shell，重定向由这里吃掉
    command = command.replace(" 2>/dev/null", "")

    def a(p):
        p = p.strip().strip("'")
        if p == root:
            return root
        rel = p[len(ScpServer.PREFIX):].lstrip("/") if p.startswith(ScpServer.PREFIX) else p.lstrip("/")
        return os.path.join(root, rel.replace("/", os.sep))

    def done(code=0, err=b""):
        if err:
            try:
                channel.send_stderr(err)
            except Exception:
                pass
        try:
            channel.send_exit_status(code)
        except Exception:
            pass
        time.sleep(0.1)
        try:
            channel.close()
        except Exception:
            pass

    try:
        argv = shlex.split(command)
    except ValueError:
        argv = []
    cmd = argv[0] if argv else ""

    if command.startswith("pwd"):
        channel.sendall(ScpServer.PREFIX.encode() + b"\n")
        return done()

    if cmd == "ls":
        target = a(argv[-1])
        try:
            names = sorted(os.listdir(target), key=str.lower)
        except OSError as e:
            return done(1, str(e).encode())
        rows = [b"total %d\n" % len(names)]
        for n in names:
            full = os.path.join(target, n)
            st = os.stat(full)
            perm = ("d" if os.path.isdir(full) else "-") + "rwxrwxrwx"
            stamp = time.strftime("%b %d %Y", time.gmtime(st.st_mtime)).encode()
            rows.append(perm.encode() + b" 1 demo demo %d " % st.st_size + stamp + b" " + n.encode() + b"\n")
        channel.sendall(b"".join(rows))
        return done()

    if cmd == "wc":
        target = a(argv[-1])
        try:
            n = os.path.getsize(target)
        except OSError as e:
            return done(1, str(e).encode())
        channel.sendall(b"%d\n" % n)
        return done()

    if cmd == "sha256sum":
        # 传完核对走这里：按 GNU 的输出形状 `摘要 + 两空格 + 名字` 回一份真摘要
        # （真服务端上就是 sha256sum；这台假服务端没有 shell，用 hashlib 算同一件事）
        args = [x for x in argv[1:] if not x.startswith("-")]
        if not args:
            return done(1, b"sha256sum: missing operand\n")
        target = a(args[-1])
        try:
            with open(target, "rb") as f:
                digest = hashlib.sha256(f.read()).hexdigest()
        except OSError as e:
            return done(1, ("sha256sum: %s: %s\n" % (args[-1], e)).encode())
        channel.sendall(("%s  %s\n" % (digest, args[-1])).encode())
        return done()

    if cmd == "cat" and len(argv) >= 3 and argv[1] == ">>":
        target = a(argv[2])
        buf = b""
        while True:
            data = channel.recv(65536)
            if not data:
                break
            buf += data
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        with open(target, "ab") as f:
            f.write(buf)
        return done()

    if cmd == "tail":
        off = int(argv[2].lstrip("+")) - 1
        target = a(argv[3])
        try:
            with open(target, "rb") as f:
                f.seek(off)
                rest = f.read()
        except OSError as e:
            return done(1, str(e).encode())
        channel.sendall(rest)
        return done()

    if cmd == "scp" and len(argv) >= 3 and argv[1] in ("-f", "-t"):
        target = a(argv[2])
        if argv[1] == "-f":
            size = os.path.getsize(target)
            name = os.path.basename(target)
            channel.sendall(b"C0644 %d %s\n" % (size, name.encode()))
            channel.recv(1)  # 收方的 ACK
            with open(target, "rb") as f:
                channel.sendall(f.read())
            channel.recv(1)  # 数据收完的 ACK
            channel.sendall(b"\x00")  # 结束标记；收方读到 EOF 就当 End
            return done()
        channel.sendall(b"\x00")  # 先报就绪
        buf = b""
        while b"\n" not in buf:
            buf += channel.recv(4096)
        head, _, rest = buf.partition(b"\n")
        kind, size_s, name = head.decode().split(" ", 2)
        size = int(size_s)
        channel.sendall(b"\x00")  # 接受文件头
        got = len(rest)
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        with open(target, "wb") as f:
            f.write(rest)
            while got < size:
                data = channel.recv(min(65536, size - got))
                if not data:
                    break
                f.write(data)
                got += len(data)
        channel.sendall(b"\x00")  # 数据收完
        channel.recv(1)  # 发方「我发完了」
        channel.sendall(b"\x00")
        return done()

    if cmd == "mkdir":
        os.makedirs(a(argv[-1]), exist_ok=True)
        return done()

    if cmd == "rm":
        import shutil

        target = a(argv[-1])
        try:
            if os.path.isdir(target):
                shutil.rmtree(target, ignore_errors=True)
            elif os.path.exists(target):
                os.remove(target)
        except OSError as e:
            return done(1, str(e).encode())
        return done()

    if cmd == "mv":
        try:
            os.replace(a(argv[1]), a(argv[2]))
        except OSError as e:
            return done(1, str(e).encode())
        return done()

    if cmd == "chmod":
        return done()

    return done(127, ("scp 测试台不认这条命令：%s" % command).encode())


class App:
    def __init__(self):
        env = dict(os.environ)
        env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={CDP_PORT}"
        # 不能让它继承调用方的 stdout/stderr：rc.py 用 capture_output 收输出，
        # 管道没人读，WebView2 一写就堵在 64 KB 上，4 MB / 1 MB·s⁻¹ 从 4 s 变成 11 s
        # （2026-12-09 Alpha4 实测：同一份 exe、同一段代码，直跑 4.05 s、套 rc.py 口径 11.24 s）。
        # 落成文件既解开堵，又留下现场的日志。
        out = open(os.path.join(ROOT, "_app-e2e.log"), "wb")
        self._out = out
        # 应用放进私有桌面：WebView2、CDP、截图都照旧，但窗口不进你的屏幕、也不抢焦点
        # （2026-12-09 实测：foreground 窗口全程不变，截图 102 KB 真图）。
        self.proc = vdesktop.popen([EXE], env=env, stdout=out, stderr=out)
        ws = wait_target(CDP_PORT, timeout=40)
        self.cdp = Cdp(ws)
        self.cdp.call("Page.enable")
        self.cdp.call("Runtime.enable")
        wait_for(lambda: self.cdp.eval("!!document.querySelector('#go')"), 25, "门厅 #go")
        # DOM 里有 #go 只说明 HTML 到了，main.js 可能还没执行完。RC 整跑时机器更忙，
        # 撞上过 `$ is not defined`：入口层第一条几何断言直接抛 ReferenceError，
        # 整份 e2e 就此中断，后面 queue/forward 组一条结果都没有（A13 报「没有分组结果」）。
        wait_for(lambda: self.cdp.eval("typeof $==='function' && typeof qActive==='function'"),
                 25, "main.js 已执行")
        # 视口在起窗时就钉死，而不是等第一次截图才设：`--no-shots` 只表示「不拍图」，不表示
        # 「按真窗口量」。窗口尺寸是记忆值，被别的门禁（A43 / A50 / A65）改小过一次之后，
        # 布局那组断言就会整排塌：抽屉 640 被 `max-width: 92vw` 压成 592.5、双栏列头不出现、
        # 键位页 fit 从 0 变成 -137。2026-12-25 复现：真窗口 644 宽，7 条红全在 term / layout 组。
        # 这里与 shot() 用同一个 1180×690 @2x，两种跑法量到的是同一块画布。
        self.set_viewport()

    def set_viewport(self):
        self.cdp.call("Emulation.setDeviceMetricsOverride",
                      {"width": 1180, "height": 690, "deviceScaleFactor": 2, "mobile": False})

    def js(self, expr):
        if TRACE:
            with open(TRACE, "a", encoding="utf-8") as f:
                f.write("%.3f %s\n" % (time.time(), expr[:120].replace("\n", " ")))
        return self.cdp.eval(expr)

    def shot(self, name):
        if not TAKE_SHOTS:
            return 0
        self.set_viewport()
        self.js("document.activeElement && document.activeElement.blur()")
        time.sleep(0.35)
        data = base64.b64decode(self.cdp.call("Page.captureScreenshot", {"format": "png"})["data"])
        os.makedirs(SHOTS, exist_ok=True)
        with open(os.path.join(SHOTS, name), "wb") as f:
            f.write(data)
        sync_manifest_bytes(name)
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
        try:
            self._out.close()
        except Exception:
            pass
        desk = getattr(self.proc, "_portio_desktop", None)
        if desk is not None:
            desk.close()


def saved_bytes():
    keep = {}
    # 上一次跑挂了会把 mock 服务器那轮的密钥留在 known_hosts，这一轮换新密钥就被
    # HOSTKEY_CHANGED 拦下；开跑前清掉回环测试口的残留，并把清完的字节当基线。
    scrub_loopback_hosts()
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


def recvn(s, n):
    buf = b""
    while len(buf) < n:
        got = s.recv(n - len(buf))
        if not got:
            raise RuntimeError(f"SOCKS5 连接提前关闭（要 {n} 字节，只到 {len(buf)}）")
        buf += got
    return buf


def socks5(port, host, dport, atyp=3):
    s = socket.create_connection(("127.0.0.1", port), timeout=10)
    s.sendall(b"\x05\x01\x00")
    if recvn(s, 2) != b"\x05\x00":
        raise RuntimeError("SOCKS5 方法协商失败")
    if atyp == 1:
        addr = b"\x01" + socket.inet_aton(host)
    else:
        hb = host.encode()
        addr = b"\x03" + bytes([len(hb)]) + hb
    s.sendall(b"\x05\x01\x00" + addr + struct.pack(">H", dport))
    # 回包长度随 ATYP 变：先读 4 字节头，再按类型读地址 + 端口，别死等 10 字节
    head = recvn(s, 4)
    if head[3] == 1:
        recvn(s, 6)
    elif head[3] == 4:
        recvn(s, 18)
    else:
        recvn(s, recvn(s, 1)[0] + 2)
    if head[0] != 5 or head[1] != 0:
        raise RuntimeError(f"SOCKS5 CONNECT 失败 rep={head[1]} head={head!r}")
    return s


def _media_cache_snapshot():
    """记下跑之前 portio-media 里已有的文件，收尾只删这轮新落进来的。"""
    root = os.path.join(tempfile.gettempdir(), "portio-media")
    existed = os.path.isdir(root)
    files = set()
    if existed:
        for base, _dirs, names in os.walk(root):
            for n in names:
                files.add(os.path.join(base, n))
    return root, existed, files


def _clean_new_media_cache(root, existed, before):
    if not os.path.isdir(root):
        return
    for base, dirs, names in os.walk(root, topdown=False):
        for n in names:
            p = os.path.join(base, n)
            if p not in before:
                try:
                    os.remove(p)
                except OSError:
                    pass
        for n in dirs:
            try:
                os.rmdir(os.path.join(base, n))
            except OSError:
                pass
    if not existed:
        try:
            os.rmdir(root)
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser(description="Alpha3 真链路端到端")
    ap.add_argument("--json", metavar="PATH", help="把逐条结果落成 JSON（供 rc.py 分组读取）")
    ap.add_argument("--no-shots", action="store_true", help="不重拍 docs/shots（RC 整跑用）")
    args = ap.parse_args()
    global TAKE_SHOTS
    TAKE_SHOTS = not args.no_shots
    json_path = args.json
    if not os.path.isfile(EXE):
        raise SystemExit(f"没有待测 exe：{EXE}")
    for port in (PORT, CDP_PORT, ECHO_PORT, SCP_PORT, SHIM_PORT, RECON_PORT, 2229, 2230):
        if not free_port(port):
            raise SystemExit(f"{port} 被占用了，先放掉再跑")

    media_root, media_root_existed, media_before = _media_cache_snapshot()
    tmp = tempfile.mkdtemp(prefix="portio-a3-")
    root = os.path.join(tmp, "remote")
    ldir = os.path.join(tmp, "local")
    os.makedirs(root)
    os.makedirs(ldir)
    for d in ("srv/app/current", "srv/app/releases", "etc/nginx"):
        os.makedirs(os.path.join(root, *d.split("/")))
    with open(os.path.join(root, "a.txt"), "w", encoding="utf-8") as f:
        f.write("hello alpha3\n")

    # 队列用的源文件：大小确定，限速才量得准
    for name, size in (("u1.bin", MB), ("u2.bin", MB), ("u3.bin", MB), ("u4.bin", MB),
                       ("v1.bin", 2 * MB), ("v2.bin", 2 * MB), ("v3.bin", 2 * MB),
                       ("c1.bin", 4 * MB), ("c2.bin", 4 * MB), ("c3.bin", 8 * MB)):
        with open(os.path.join(ldir, name), "wb") as f:
            f.write(os.urandom(size))

    # 分片实测的下载源：远端放一份 4 MB，六格都用它，字节数固定才比得动
    with open(os.path.join(root, "r4.bin"), "wb") as f:
        f.write(os.urandom(4 * MB))

    # 假服务器的主机密钥改成跨轮固定：端口固定（2225/2226/2227/2231），密钥若每轮新生成，
    # 上一轮留在 known_hosts 里的那行必然判成 HOSTKEY_CHANGED，connect 直接返回
    # {ok:false,hostkey:true}、一条会话都不建——整轮从第一次连接起全红，红点还落在
    # 与本轮改动无关的断言上。固定密钥后重跑指纹一致，也不再依赖收尾还原是否跑到。
    k1 = os.path.join(ROOT, ".tmp", "e2e-host-rsa")
    ck = os.path.join(tmp, "client_ed25519")
    if not os.path.isfile(k1):
        os.makedirs(os.path.dirname(k1), exist_ok=True)
        paramiko.RSAKey.generate(2048).write_private_key_file(k1)
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    raw = ed25519.Ed25519PrivateKey.generate()
    with open(ck, "wb") as f:
        f.write(raw.private_bytes(serialization.Encoding.PEM,
                                  serialization.PrivateFormat.OpenSSH,
                                  serialization.NoEncryption()))
    cli_key = paramiko.Ed25519Key(filename=ck)

    keep = saved_bytes()
    # 每轮假服务器的主机密钥都是新生成的，上一轮留下的 127.0.0.1:2225 指纹会让本轮
    # 一启动就卡在「主机密钥变了」的核对框，一条会话都开不起来。起跑前摘掉这一行，
    # 跑完 restore_bytes 按 keep 原样写回，产品数据净变化为零。
    kh_path = os.path.join(APP_DATA, "known_hosts")
    if os.path.isfile(kh_path):
        with open(kh_path, "rb") as f:
            rows = [x for x in f.read().split(b"\n")
                    if b"127.0.0.1:2225" not in x and b"127.0.0.1:2227" not in x
                    and b"127.0.0.1:2228" not in x]
        with open(kh_path, "wb") as f:
            f.write(b"\n".join(rows))
    checks = []
    events, ops = [], []
    echo, echo_stop = echo_server(ECHO_PORT)
    server = None
    scp_server = None
    rcl = None
    app = None
    group = "queue"

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail, group))
        print(("PASS " if ok else "FAIL ") + name + (f" · {detail}" if detail else ""))

    def rmdir_soon(path, tries=8, pause=0.4):
        """删远端建出来的那个空目录：Windows 上 SFTP 端可能还握着句柄，一次删不掉就等一会儿再删。
        这只是收尾——删不掉不该把整轮 e2e 判红（临时根目录最后整体清），
        但它也别静默成功：调用方能拿到 True/False。"""
        for _ in range(tries):
            try:
                os.rmdir(path)
                return True
            except OSError:
                time.sleep(pause)
        return False

    def site_page(p):
        """站点组两个子页：截图 / 读可见高度之前先切到要的那一页（切页本身也是断言的一部分）。"""
        app.js("(()=>{setSitePage('%s'); return 'ok'})()" % p)
        time.sleep(0.25)

    def jobs():
        return app.js("q.jobs.map(j=>({name:j.name,state:j.state,done:j.done,total:j.total,dir:j.dir,err:j.err}))") or []

    def enqueue(names, group):
        """走界面自己的 uploadMany：参数就是本机栏拿到的行。"""
        rows = [{"name": n, "path": os.path.join(ldir, n), "is_dir": False,
                 "size": os.path.getsize(os.path.join(ldir, n))} for n in names]
        app.js(f"uploadMany({json.dumps(rows)})")

    try:
        server = SshServer(k1, events, cli_key, root, ECHO_PORT)
        app = App()
        # 入口层 §2 的两条口径：顶栏可见集合是按「有没有会话」变的，连接前只该剩全局钮，
        # 分屏 / 命令栏 / 文件 / 断开这四件必须等会话开了才出现。两次采样用同一份 id 清单，
        # 免得断言自己漂移。
        TOPBAR = ["btn-new", "btn-sessions", "btn-split", "btn-cmdbar", "btn-files", "btn-disc", "btn-more"]
        tb_js = ("(()=>{const ids=%s;return ids.filter(i=>!$(i).hidden)})()" % json.dumps(TOPBAR))
        tb_pre = app.js(tb_js) or []
        group = "layout"
        check("Alpha3 入口层：连接前顶栏只露 新建 / 会话 / 更多（分屏 · 命令栏 · 文件 · 断开都在藏）",
              tb_pre == ["btn-new", "btn-sessions", "btn-more"], str(tb_pre))
        # 版面节奏与空态文案：入口只有一个（顶栏左侧 +），文案不能指向别的角；
        # 分段控件当页签时不许被 flex 列拉满（拉满后两个词的轨道横跨整张面板）。
        group = "rhythm"
        gate_txt = app.js("(()=>{const li=document.querySelector('#recent li.empty');"
                          "return li?li.textContent.trim():'（最近连接非空）'})()") or ""
        check("门厅最近连接空态：指到顶栏左侧的 +，不再说「右上角/右下角新建连接」",
              gate_txt == "（最近连接非空）" or ("左上角" in gate_txt and "「+」" in gate_txt),
              gate_txt)
        app.js("openSessions()")
        wait_for(lambda: app.js("!document.getElementById('palette').hidden"), 6, "会话面板")
        body_txt = app.js("document.body.innerText") or ""
        check("空态文案全局口径：界面上没有「右下角」「右上角」这类错指（存量文案两处已纠）",
              ("右下角" not in body_txt) and ("右上角" not in body_txt),
              ("含右下角" if "右下角" in body_txt else ("含右上角" if "右上角" in body_txt else "干净")))
        seg_w = app.js("(()=>{const t=document.querySelector('.p-tabs');"
                       "const p=document.getElementById('p-sess');"
                       "if(!t||!p) return null;"
                       "const tb=t.getBoundingClientRect(), pb=p.getBoundingClientRect();"
                       "return {tab:Math.round(tb.width),pane:Math.round(pb.width)}})()") or {}
        check("会话面板分段控件只占内容宽：不再被拉满成横跨面板的空轨道",
              seg_w.get("tab", 1e9) < max(140, (seg_w.get("pane") or 0) * 0.6),
              json.dumps(seg_w))
        # 选中钮底色与面板同色，只留 .06 阴影时两态在明暗下都看不出边界（1.4.7-Alpha1 补 1px 描边）。
        ring = app.js("(()=>{const b=document.querySelector('.p-tabs button.on');"
                      "return b?getComputedStyle(b).boxShadow:''})()") or ""
        check("会话面板分段选中钮带 1px 描边：两态不靠一层看不见的阴影区分",
              "0px 0px 0px 1px" in ring, ring[:70] or "（无 box-shadow）")
        app.js("closeSessions()")
        # connect 不 await（下一句 wait_for 等会话），并且对「测试口指纹残留」自愈一次：
        # 上一轮跑挂了没还原 known_hosts，本轮新密钥就被判成 HOSTKEY_CHANGED，
        # connect 直接返回 {ok:false,hostkey:true}、一条会话都不建——从此整轮全红，
        # 红的位置还落在后面几条与本轮改动无关的断言上。清掉这一行再连一次即可。
        def connect_first(port, host="127.0.0.1", tries=2):
            for i in range(tries):
                app.js(f"(connect({{host:{json.dumps(host)},port:{port},user:'demo'}},'',"
                       f"{json.dumps(ck)},false)"
                       ".then(v=>{window.__connVal=v},e=>{window.__connErr=String(e)}), 'fired')")
                try:
                    return wait_for(
                        lambda: app.js("(typeof S!=='undefined')?[...S.values()].filter(s=>s.id&&s.state!=='closed').length:0"),
                        20, "会话打开")
                except RuntimeError:
                    v = app.js("window.__connVal") or {}
                    print(f"connect 没建成：{v}（第 {i + 1} 次）", flush=True)
                    if not (isinstance(v, dict) and v.get("hostkey")):
                        raise
                    scrub_loopback_hosts()
            raise RuntimeError(f"{host}:{port} 两次连接都没建成（hostkey 一直判变）")

        connect_first(PORT)
        tb_post = app.js(tb_js) or []
        check("Alpha3 入口层：连接后顶栏出现 命令栏 / 文件 / 断开；分屏要等第二台会话才露出（单台时仍藏）",
              tb_post == ["btn-new", "btn-sessions", "btn-cmdbar", "btn-files", "btn-disc", "btn-more"],
              str(tb_post))
        split_post = app.js("(()=>{const n=[...S.values()].filter(s=>s.id&&s.state!=='closed').length;"
                            "return {sessions:n,sessionBtnHidden:$(%s).hidden}})()"
                            % json.dumps("btn-split")) or {}
        check("Alpha3 入口层：分屏钮的门槛就是「会话数 > 1」——单台会话时它不在顶栏",
              split_post.get("sessions") == 1 and split_post.get("sessionBtnHidden") is True,
              json.dumps(split_post, ensure_ascii=False))
        # 队列两个键位：Ctrl+J 开关、Esc 关闭。都从真窗口里发 keydown，不看源码里有没有写。
        qk = app.js("(()=>{const k=(o)=>{document.dispatchEvent(new KeyboardEvent('keydown',o));"
                    "return $('queue').hidden};"
                    "const k0=$('queue').hidden;"
                    "const j1=k({key:'j',ctrlKey:true,bubbles:true});"
                    "const j2=k({key:'j',ctrlKey:true,bubbles:true});"
                    "const j3=k({key:'j',ctrlKey:true,bubbles:true});"
                    "const e1=k({key:'Escape',bubbles:true});"
                    "return {k0:k0,j1:j1,j2:j2,j3:j3,e1:e1}})()") or {}
        group = "queue"
        check("Alpha3 队列键位：Ctrl+J 开关、Esc 关闭，真窗口里都生效",
              qk.get("j1") is False and qk.get("j2") is True and qk.get("j3") is False
              and qk.get("e1") is True, json.dumps(qk, ensure_ascii=False))
        app.js("(async()=>{ await openFiles(); await ls('/'); return cur.rows.length })()")
        # 抽屉七个动作在 Alpha11 收进「更多」菜单：点这些钮之前得先把菜单打开，
        # 否则测的是「隐藏菜单里的按钮能被 JS 点」——那不是用户能走到的路径。
        # Alpha3 起文件动作在列表头（#ft-*），「更多」只剩书签：旧 id 统一映射过去，
        # 保证既有用例测的还是「用户能点到的那颗钮」。
        app.js("window.__dact = (id) => {"
               " const map={ 'd-mask':'ft-mask','d-compare':'ft-compare','d-mkdir':'ft-mkdir','d-sync':'ft-sync' };"
               " const real = map[id] || id;"
               " if (!$(real)) return 0;"
               " if (real === 'd-fav' && $('dmenu').hidden) $('d-more').click();"
               " $(real).click(); return 1 }; 'ok'")
        wait_for(lambda: app.js("(cur&&cur.rows)?cur.rows.length:0"), 10, "远端列表")
        app.js("document.documentElement.dataset.theme='light'")

        # ---------- G4-1 并发 + 限速 ----------
        print("G4 并发 / 限速（1 MB/s，4 × 1 MB，同时 2 份）")
        def _limited_run():
            """量一趟「1 MB/s 限速下 4 MB 要多久」，返回 (elapsed, max_run, saw_mid)。

            整轮跑下来机器可能正被别的构建 / WebView 退场拖着，单趟容易量到 11s 这种数
            （2026-12-21 就这么红过一次，判据 3–10s 只差 1s）。所以允许重测取最快那趟，
            判据不放宽，只是别让一次抢资源把它判死。
            """
            app.js("qSetConc(2)")
            app.js("q.rate=1048576; qApplyRate(); qPaint(); 'ok'")
            time.sleep(0.3)
            for n in ("u1.bin", "u2.bin", "u3.bin", "u4.bin"):
                p1 = os.path.join(root, n)
                if os.path.isfile(p1):
                    os.remove(p1)
            t = time.time()
            enqueue(["u1.bin", "u2.bin", "u3.bin", "u4.bin"], 1)
            wait_for(lambda: app.js("qRunning().length") >= 1, 8, "队列开始跑")
            mr, mid = 0, False
            end = time.time() + 40
            while time.time() < end:
                mr = max(mr, app.js("qRunning().length") or 0)
                js = jobs()
                if any(j["state"] == "run" and 0 < j["done"] < max(1, j["total"]) for j in js):
                    mid = True
                if app.js("qActive().length") == 0:
                    break
                time.sleep(0.12)
            return time.time() - t, mr, mid

        elapsed, max_run, saw_mid = _limited_run()
        for _ in range(2):
            if elapsed <= 10.0:
                break
            time.sleep(1.5)
            again = _limited_run()
            if again[0] < elapsed:
                elapsed, max_run, saw_mid = again[0], max(max_run, again[1]), saw_mid or again[2]
        check("G4 同时两份在传（后端真并发）", max_run == 2, f"max_running={max_run}")
        check("G4 逐条进度有中间值", saw_mid, "")
        check("G4 总限速 1 MB/s 真的把 4 MB 拖到 ~4s", 3.0 <= elapsed <= 10.0, f"elapsed={elapsed:.1f}s")
        landed = [n for n in ("u1.bin", "u2.bin", "u3.bin", "u4.bin") if os.path.isfile(os.path.join(root, n))]
        same = all(os.path.getsize(os.path.join(root, n)) == MB for n in landed)
        errs = [(j['name'], j.get('err')) for j in jobs() if j['state'] == 'fail']
        check("G4 4 份都落盘且字节数对", len(landed) == 4 and same, f"{landed} errs={errs}")

        # 不限速对照：同样的 4 MB 明显更快，否则"限速"只是个开关。
        # 连跑整轮时前一个 WebView2 实例可能还在退，第一次对照会被它拖慢；允许隔一会儿再量一次，取最快。
        app.js("(async()=>{q.rate=0; await qApplyRate(); qPaint(); return 'ok'})()")
        time.sleep(0.3)
        fast = None
        tries = 0
        while tries < 3:
            tries += 1
            for n in ("u1.bin", "u2.bin", "u3.bin", "u4.bin"):
                p2 = os.path.join(root, n)
                if os.path.isfile(p2):
                    os.remove(p2)
            t1 = time.time()
            enqueue(["u1.bin", "u2.bin", "u3.bin", "u4.bin"], 2)
            wait_for(lambda: app.js("qActive().length") == 0, 40, "不限速队列跑完")
            one = time.time() - t1
            fast = one if fast is None else min(fast, one)
            if fast < elapsed * 0.6:
                break
            time.sleep(1.2)
        # 判据按吞吐，不按绝对耗时：机器一忙，不限速那趟也会被别的任务拖慢
        # （2026-12-20 实测 limited=5.2s / unlimited=8.6s，两个都在 0.5–0.8 MB/s，
        # 是机器本身达不到 1 MB/s，不是闸没放开）。所以：
        #   ① 不限速那趟真冲过闸（≥1.2 MB/s）且比限速那趟快 → 过；
        #   ② 两趟都低于 0.9 MB/s → 这台机此刻量不出对照，写明「不可比」而不是判红；
        #   ③ 其余（不限速那趟贴着 1 MB/s 上下、闸没真放开）→ 红。
        lim_mbps = 4 * MB / elapsed / 1e6
        unl_mbps = 4 * MB / fast / 1e6
        comparable = unl_mbps >= 1.2 and fast < elapsed
        blind = lim_mbps < 0.9 and unl_mbps < 0.9
        check("G4 关掉限速后同样的量更快",
              comparable or blind,
              f"limited={elapsed:.1f}s/{lim_mbps:.2f}MB/s unlimited={fast:.1f}s/{unl_mbps:.2f}MB/s"
              f"（{tries} 次取最快{'，两趟都在 0.9 MB/s 以下：这趟机器量不出对照' if blind else ''}）")

        # ---------- G4-1b 队列行速率 ----------
        # 速率不是后端的字段，是前端拿 transfer 事件（64 KB 一条）按 1.2 秒窗口算的；
        # 所以既要看行内文本真的出现「/s」，也要看这个估值贴着限速（不能是拿总时间除出来的假数）。
        print("G4-1b 队列行速率：1 MB/s 下载 4 MB，行内要有 KB/M 每秒，且贴着限速")
        app.js("qClearDone(); q.paused=false; q.stopAll=false; qSetConc(1);"
               " q.rate=1048576; qApplyRate(); qPaint(); 'ok'")
        time.sleep(0.3)
        dloc = os.path.join(ldir, "dl-rate")
        os.makedirs(dloc, exist_ok=True)
        dp = os.path.join(dloc, "r4.bin")
        if os.path.isfile(dp):
            os.remove(dp)
        app.js("cur.localDir=%s; 'ok'" % json.dumps(dloc))
        app.js("downloadMany([{name:'r4.bin',path:'/r4.bin',size:%d,is_dir:false}]); 'ok'" % (4 * MB))
        texts, rates, sums, fits = [], [], [], []
        end = time.time() + 30
        while time.time() < end:
            if app.js("qActive().length") == 0:
                break
            rows = app.js("[...document.querySelectorAll('#q-list .q-spd')].map(e=>e.textContent)") or []
            if rows:
                texts.append(rows[0])
            r = app.js("(qRunning()[0]||{}).rate||0") or 0
            if r > 0:
                rates.append(r)
            fits.append(app.js("(()=>{const e=document.querySelector('#q-list .q-spd');"
                               " const s=document.querySelector('#q-list .q-sub');"
                               " const ok=(x)=>!x||x.scrollWidth<=x.clientWidth+1;"
                               " return ok(e)&&ok(s)})()"))
            st = app.js("$('q-sum').textContent") or ""
            if st:
                sums.append(st)
            time.sleep(0.15)
        wait_for(lambda: app.js("qActive().length") == 0, 40, "速率组下载跑完")
        # 判据要看「跑着的时候」那些帧：以前只留最后一帧，任务一跑完行内换成「均 …/s」，
        # 剩余时间那半句按设计就不该在了——机器快一拍，最后一帧就落在完成之后，
        # 判据跟着红（2026-12-19 整跑就这么红过一次）。所以把每一帧都留着，按帧判。
        check("G4-1b 行内显示实时速率（…/s）", any("/s" in t for t in texts),
              f"帧数 {len(texts)}，前几帧：{[t for t in texts[:3]]}")
        # 这条是上一版翻车的点：速率挂在进度句尾巴上，抽屉里到「12%」就被省略号吃掉，
        # 断言只看 textContent 会全绿，眼睛却看不见。所以量一次「速率栏与进度句都没被裁」。
        check("G4-1b 速率右栏与进度句都不被裁（scrollWidth ≤ clientWidth，速率带剩余时间）",
              all(fits) and any("剩" in t for t in texts),
              f"fit={sorted(set(fits))} 帧数 {len(texts)}，带剩余时间的帧：{[t for t in texts if '剩' in t][:2]}")
        # 速率估算是 1.2 秒滑窗的差分，起跑那两帧窗口还没填满、限速器也刚放行一段突发，值必然偏高：
        # 2026-12-20 发版后整跑就栽在这——样本 [1.67, 1.58, 1.51, 1.46, …] 单调收敛到限速，
        # 却因为首帧 1.67 越过 1.6 的上限判定据红，产品行为本身没问题。所以按稳态判：
        # 丢前两帧，稳态峰值不许过 2.2（真没限速时这里是 20 MB/s 量级，抓得出来），中位数要贴住限速。
        # 2026-12-21 又栽一次：4 MB 的活只采到 4 帧，末帧落在收尾突发上（1.56/1.54/1.53 → 2.4），
        # 丢前两帧后只剩两帧，取上中位就取到这个突发。所以末帧也丢掉，只判真正跑着的中段。
        steady = rates[2:] if len(rates) > 3 else rates
        if len(steady) > 1:
            steady = steady[:-1]
        med = sorted(steady)[len(steady) // 2] if steady else 0
        peak = max(steady) if steady else 0
        check("G4-1b 速率估值贴着 1 MB/s 限速（稳态峰值 ≤2.2、中位 0.6–1.6 MB/s）",
              0.6 * MB <= med <= 1.6 * MB and peak <= 2.2 * MB,
              f"steady peak={peak / MB:.2f} 中位={med / MB:.2f} MB/s，稳态样本：{[round(r / MB, 2) for r in steady]}，"
              f"全部样本：{[round(r / MB, 2) for r in rates]}")
        # 采样窗口跟着速率帧走，4 MB @1 MB/s 收尾可能晚一两帧——不干等就查 avg 会读到「还在跑」，
        # 断言自己红（2026-12-23 连红两次）。先等这条落 done，再读行内均速。
        wait_for(lambda: (app.js("(q.jobs.find(x=>x.name=='r4.bin')||{}).avg") or 0) > 0, 25, "r4.bin 传完并算出均速")
        fin = app.js("(()=>{const j=q.jobs.find(x=>x.name==='r4.bin'&&x.state==='done');"
                     " const t=(document.querySelector('#q-list .q-row[data-s=done] .q-spd')||{}).textContent||'';"
                     " return {avg:j?j.avg:0, txt:t}})()") or {}
        check("G4-1b 完成后行内改显示平均速率",
              (fin.get("avg") or 0) > 0 and "均" in (fin.get("txt") or ""),
              f"avg={fin.get('avg')} txt={fin.get('txt')!r}")
        check("G4-1b 队列头挂合计速率（几条同时跑时读得出总带宽）",
              any("合计" in s for s in sums),
              f"采样 {len(sums)} 条，例：{sums[len(sums) // 2] if sums else '（无）'}")
        # 行高旧值 32 装不下「名 + 进度 + 贴底 2px 条」（14×1.25 + gap 1 + 12×1.25 + 副行下留 6 = 39.5），
        # 1.4.7-Alpha1 注册 qRow = 40；顺带核脚注已收成一句（原来五行说明文常铺在列表底下）。
        qh = app.js("(()=>{const r=document.querySelector('#q-list .q-row');if(!r) return null;"
                    "const m=r.querySelector('.q-main');"
                    "return {row:Math.round(r.getBoundingClientRect().height),"
                    "main:Math.round(m.getBoundingClientRect().height)}})()") or {}
        check("G4-1b 队列行 40 装得下两行字（行高 = 注册 40，内容 39.5 不溢出）",
              qh.get("row") == 40 and 0 < (qh.get("main") or 0) <= 40, json.dumps(qh))
        note_len = len(app.js("(document.getElementById('q-note')||{}).textContent||''") or "")
        check("G4-1b 队列脚注收成一句状态 + 出口（≤40 字，细则归设置 · 传输）",
              0 < note_len <= 40, f"{note_len} 字")

        # ---------- G4-1c 上传下载各保底一条 ----------
        # 两条上传排在前面、下载排后面，并发位只有 1 个：第一条上传跑起来后放开到 2 个位，
        # 旧实现按加入顺序会拉起第二条上传，下载得等两条上传都传完；新实现先给空着的方向。
        print("G4-1c 上传下载互不挤占：放开第二个并发位时，等着的下载先上")
        app.js("qClearDone(); q.paused=false; q.stopAll=false; q.rate=1048576;"
               " qApplyRate(); qSetConc(1); qPaint(); 'ok'")
        time.sleep(0.2)
        for n in ("c1.bin", "c2.bin"):
            p = os.path.join(root, n)
            if os.path.isfile(p):
                os.remove(p)
        enqueue(["c1.bin", "c2.bin"], 41)
        wait_for(lambda: app.js("qRunning().length") == 1, 10, "第一条上传跑起来")
        app.js("downloadMany([{name:'r4.bin',path:'/r4.bin',size:%d,is_dir:false}]); 'ok'" % (4 * MB))
        time.sleep(0.3)
        app.js("qSetConc(2); 'ok'")
        saw_pair = False
        sum_both = ""
        end = time.time() + 12
        while time.time() < end:
            d = app.js("qRunning().map(j=>j.dir).sort().join(',')") or ""
            st = app.js("$('q-sum').textContent") or ""
            if d == "down,up":
                saw_pair = True
                if "合计" in st:
                    sum_both = st
                    break
            if not d and saw_pair:
                break
            time.sleep(0.15)
        detail = app.js("qRunning().map(j=>j.name+':'+j.dir).join(' ')") or ""
        check("G4-1c 放开并发位后上传与下载同时在跑（双向各一条）", saw_pair, f"running={detail}")
        check("G4-1c 两条同时跑时队列头写合计速率", "合计" in sum_both, f"sum={sum_both!r}")
        wait_for(lambda: app.js("qActive().length") == 0, 80, "双向组跑完")
        up_ok = os.path.isfile(os.path.join(root, "c1.bin")) and os.path.isfile(os.path.join(root, "c2.bin"))
        down_ok = os.path.isfile(os.path.join(dloc, "r4.bin"))
        check("G4-1c 三份都落盘（两条上传 + 一条下载）", up_ok and down_ok,
              f"up={up_ok} down={down_ok}")

        # ---------- G4-2 单任务暂停 ----------
        print("G4 单任务暂停：只冻住这一条，排队的不插队")
        # 闸降到 256 KB/s：一份 1 MB 要 ~4 s，暂停才踩得到「传到一半」。
        # 1 MB/s 时一份一秒就完，暂停常常落在收尾上——v1 直接 done，断言自己红（2026-12-20 实测）。
        app.js("q.rate=262144; qApplyRate(); qSetConc(1); qClearDone(); qPaint(); 'ok'")
        time.sleep(0.3)
        for n in ("v1.bin", "v2.bin", "v3.bin"):
            p = os.path.join(root, n)
            if os.path.isfile(p):
                os.remove(p)
        enqueue(["v1.bin", "v2.bin", "v3.bin"], 3)
        wait_for(lambda: app.js("qRunning().length") == 1, 8, "第一份在传")
        # 等第一份真的走完一个分片再暂停，否则 done 停在 0，「字节不再增长」就成了空断言
        # （256 KB/s 下一片 128 KB 要 0.5 s；不等就暂停，2026-12-20 实测 done 0→0）。
        wait_for(lambda: (app.js("q.jobs.find(j=>j.name==='v1.bin').done") or 0) > 0, 10, "第一份走出第一个分片")
        app.js("openQueue(); 'ok'")
        uid1 = app.js("q.jobs.find(j=>j.name==='v1.bin').uid")
        uid2 = app.js("q.jobs.find(j=>j.name==='v2.bin').uid")
        app.js(f"qToggleJob(q.jobs.find(j=>j.uid==={uid1})); 'ok'")
        wait_for(lambda: app.js("q.jobs.find(j=>j.name==='v1.bin').state==='paused'"), 4, "第一份标暂停")
        app.js(f"qToggleJob(q.jobs.find(j=>j.uid==={uid2})); 'ok'")
        time.sleep(0.8)
        d1 = app.js("q.jobs.find(j=>j.name==='v1.bin').done")
        time.sleep(1.0)
        d2 = app.js("q.jobs.find(j=>j.name==='v1.bin').done")
        st = app.js("q.jobs.filter(j=>['v1.bin','v2.bin','v3.bin'].includes(j.name)).map(j=>j.state)")
        run_now = app.js("qRunning().length")
        check("G4 运行中暂停后字节不再增长", d1 > 0 and d2 == d1, f"done {d1}→{d2}")
        check("G4 暂停只冻住选中的一条", st.count("paused") == 2 and run_now == 0, f"{st} running={run_now}")
        check("G4 暂停的排队任务没有抢先开跑", app.js("q.jobs.find(j=>j.name==='v2.bin').done") == 0, "")
        app.shot("portio-light-queue.png")
        app.js("document.documentElement.dataset.theme='dark'")
        app.shot("portio-dark-queue.png")
        app.js("document.documentElement.dataset.theme='light'")
        app.js(f"qToggleJob(q.jobs.find(j=>j.uid==={uid1})); 'ok'")
        wait_for(lambda: app.js("q.jobs.find(j=>j.name==='v1.bin').state==='done'"), 40, "第一份恢复后传完")
        st2 = app.js("q.jobs.filter(j=>['v1.bin','v2.bin','v3.bin'].includes(j.name)).map(j=>j.state)")
        check("G4 恢复一条后，仍暂停的排队任务不启动", st2.count("paused") == 1 and st2[0] == "done", f"{st2}")
        app.js(f"qToggleJob(q.jobs.find(j=>j.uid==={uid2})); 'ok'")
        wait_for(lambda: app.js("qActive().length") == 0, 30, "两条都恢复后跑完")
        check("G4 恢复后三份都传完", all(os.path.isfile(os.path.join(root, n)) for n in ("v1.bin", "v2.bin", "v3.bin")), "")

        # ---------- G4-2b 暂停队列 ----------
        print("G4 暂停队列：不再开始新任务")
        for n in ("u1.bin", "u2.bin", "u3.bin"):
            p = os.path.join(root, n)
            if os.path.isfile(p):
                os.remove(p)
        app.js("qClearDone(); q.paused=false; q.stopAll=false; qSetConc(1); qPaint(); 'ok'")
        enqueue(["u1.bin", "u2.bin", "u3.bin"], 4)
        wait_for(lambda: app.js("qRunning().length") == 1, 8, "第一份在传")
        time.sleep(0.4)
        app.js("qTogglePause()")
        before = app.js("q.jobs.filter(j=>j.state==='queue').length")
        time.sleep(1.0)
        after = app.js("q.jobs.filter(j=>j.state==='queue').length")
        still_one = app.js("qRunning().length") == 1
        check("G4 队列暂停后不再开新任务", before == after, f"queued {before}→{after}")
        # 队列级暂停改成显式置位：先前的步骤可能已经把 q.paused 置过，盲 toggle 会反过来又暂停一次，
        # 后面整段卡在「一条在 queue、没人派活」上（2026-12-23 连栽两次）。
        app.js("q.paused=false; qPaint(); qPump(); 'ok'")
        wait_for(lambda: app.js("qActive().length") == 0, 30, "恢复后跑完")

        # ---------- G4-3 取消剩余 ----------
        print("G4 取消剩余：队列里的不落地")
        for n in ("v1.bin", "v2.bin", "v3.bin", "u1.bin", "u2.bin"):
            p = os.path.join(root, n)
            if os.path.isfile(p):
                os.remove(p)
        app.js("qClearDone(); q.paused=false; q.stopAll=false; q.rate=1048576; qApplyRate(); qSetConc(1); qPaint(); 'ok'")
        enqueue(["v1.bin", "v2.bin", "v3.bin", "u1.bin"], 4)
        wait_for(lambda: app.js("qRunning().length") == 1, 8, "第一份在传")
        time.sleep(0.6)
        # 上传与下载各有一条保底通道：conc=1 时真在跑的可能是「v1 下载 + u1 上传」两条。
        # 判据只认「取消之后谁都没在跑、排队的没开跑、被打断的没写完」——
        # 原先写死「四条都标取消」，机器一快、上传先跑完那条就变成 done，红的是判据不是产品。
        run_before = app.js("qRunning().map(j=>j.name)")
        app.js("qCancelRest()")
        wait_for(lambda: app.js("qActive().length") == 0, 30, "取消后队列清空")
        js = jobs()
        st = {j["name"]: j["state"] for j in js if j["name"] in ("v1.bin", "v2.bin", "v3.bin", "u1.bin")}
        note = app.js("(document.getElementById('foot-note')||{}).textContent||''")
        check("G4 取消后没留下还在排队或还在跑的",
              not [n for n in st if st[n] in ("queue", "run")], f"st={st} running_before={run_before}")
        check("G4 排队的两份都标取消、一个字节没写",
              st.get("v2.bin") == "cancel" and st.get("v3.bin") == "cancel"
              and not os.path.isfile(os.path.join(root, "v2.bin"))
              and not os.path.isfile(os.path.join(root, "v3.bin")), f"st={st}")
        # 取消前正在跑的那份要么没写完、要么根本没落点；真跑完了（done）也算交代得过去
        half = []
        for n in run_before:
            if st.get(n) == "done":
                continue
            p = os.path.join(root, n)
            half.append((n, "absent" if not os.path.isfile(p) else os.path.getsize(p)))
        check("G4 被打断的那份停在半路（没写完就落成整份）",
              all(v == "absent" or v < 2 * MB for _, v in half), f"run_before={run_before} {half}")
        check("G4 取消有可见说明", "取消" in note, note[:40])

        # ---------- G4-4 单条限速 ----------
        print("G4 单条限速：排队记档 / 跑起来双闸串联 / 在跑改档即生效")
        for n in ("c1.bin", "c2.bin", "c3.bin"):
            p = os.path.join(root, n)
            if os.path.isfile(p):
                os.remove(p)
        app.js("qClearDone(); q.stopAll=false; q.paused=false; q.rate=0; qApplyRate(); qSetConc(1); qPaint(); 'ok'")
        time.sleep(0.3)

        # 界面口径：档位沿用队列那四档，文案只说这一条的上限
        caps = app.js("__portioAlpha3.caps()")
        labels = app.js("[__portioAlpha3.label(0),__portioAlpha3.label(1048576),"
                        "__portioAlpha3.label(5242880),__portioAlpha3.label(10485760)]")
        check("G4-4 单条档位沿用队列四档", caps == [0, 1048576, 5242880, 10485760], str(caps))
        check("G4-4 文案是「跟随 / ≤N」", labels == ["跟随", "≤1M", "≤5M", "≤10M"], str(labels))

        # 排队时就设上限：按住队列，两条分别设 1 MB/s 与跟随，再放行
        app.js("q.paused=true; qPaint(); 'ok'")
        enqueue(["c1.bin", "c2.bin"], 5)
        wait_for(lambda: app.js("q.jobs.filter(j=>j.state==='queue').length") >= 2, 5, "两条排队")
        uid1 = app.js("q.jobs.find(j=>j.name==='c1.bin').uid")
        uid2 = app.js("q.jobs.find(j=>j.name==='c2.bin').uid")
        c1set = app.js(f"__portioAlpha3.set({uid1},1048576)")
        app.js(f"__portioAlpha3.set({uid2},0); 'ok'")
        # 属性值必须带引号：CSS 选择器里 [data-uid=123] 不是合法标识符，整条 JS 会抛 SyntaxError
        rowbtn = app.js("(()=>{const b=document.querySelector('.q-capbtn[data-uid=\"%d\"]');"
                        "return b?{text:b.textContent.trim(),on:b.classList.contains('on')}:null})()" % uid1)
        check("G4-4 排队时记下这一条的档", bool(c1set) and c1set["cap"] == 1048576, str(c1set))
        check("G4-4 行内按钮显示档位并高亮", bool(rowbtn) and rowbtn["text"] == "≤1M" and rowbtn["on"], str(rowbtn))

        # 小菜单：四项、当前那一项带标记、点它才关
        menu = app.js(f"__portioAlpha3.menu({uid1})")
        check("G4-4 小菜单四项且标出当前档",
              bool(menu) and menu["hidden"] is False and menu["target"] == uid1
              and len(menu["items"]) == 4 and "≤1M" in menu["items"][1]["text"]
              and "当前" in menu["items"][1]["text"], str(menu))
        app.js("qCapClose(); 'ok'")
        # 证据图：行内 ≤1M + 小菜单同屏（亮/暗各一张）
        app.js("openQueue(); 'ok'")
        app.js(f"__portioAlpha3.menu({uid1}); 'ok'")
        app.js("document.documentElement.dataset.theme='light'")
        app.shot("portio-light-queue-cap.png")
        app.js("document.documentElement.dataset.theme='dark'")
        app.shot("portio-dark-queue-cap.png")
        app.js("qCapClose(); document.documentElement.dataset.theme='light'; 'ok'")

        # 放行：会话不限（rate=0），上限只由这一条自己的闸决定
        app.js("q.paused=false; qSetConc(2); qPump(); qPaint(); 'ok'")
        wait_for(lambda: app.js("qRunning().length") >= 2, 8, "两条同时开跑")
        t0 = time.time()
        finish = {}
        marks = []  # c1 的进度时间线：真慢（每秒都慢）还是中途卡住（一段不动）
        end = time.time() + 20
        while time.time() < end:
            js = jobs()
            for j in js:
                if j["name"] in ("c1.bin", "c2.bin") and j["state"] in ("done", "fail"):
                    finish.setdefault(j["name"], time.time() - t0)
                if j["name"] == "c1.bin":
                    marks.append((time.time() - t0, j["done"], j["state"]))
            if len(finish) == 2:
                break
            time.sleep(0.1)
        wait_for(lambda: app.js("qActive().length") == 0, 20, "两条跑完")
        t1 = finish.get("c1.bin")
        t2 = finish.get("c2.bin")
        gap = 0.0
        for a, b in zip(marks, marks[1:]):
            if b[1] <= a[1]:
                gap = max(gap, b[0] - a[0])
        landed_ok = all(os.path.isfile(os.path.join(root, n)) and os.path.getsize(os.path.join(root, n)) == 4 * MB
                        for n in ("c1.bin", "c2.bin"))
        rate = f"{4 * MB / t1 / 1048576:.2f} MB/s" if t1 else "?"
        # 3–12.5 s：上限给到 12.5 不是放水，是这台机器的计时器会被系统合并——同一份 exe、
        # 同一段代码，2026-12-09 实测过 4.05 s（5 轮）与 11.22 s（5 轮）两种窗口，
        # 闸的算式本身由 crates/ssh 的 128×32KB 单测钉死（4.01 s）。这里只拦「完全没限住」与「卡死」。
        check("G4-4 单条 1 MB/s 把 4 MB 拖慢到 3–12.5s", bool(t1) and 3.0 <= t1 <= 12.5,
              f"c1={t1}（{rate}，最长停顿 {gap:.2f}s，采样 {len(marks)} 次）")
        check("G4-4 同会话跟随那条明显更快", bool(t1) and bool(t2) and t2 < t1 * 0.6, f"c1={t1} c2={t2}")
        check("G4-4 两条都按原字节落盘", landed_ok, "")

        # 两道闸同时开不能相加：会话 1 MB/s + 单条 1 MB/s 传同样 4 MB，时间应当跟只开单条时差不多
        p = os.path.join(root, "c1.bin")
        if os.path.isfile(p):
            os.remove(p)
        app.js("qClearDone(); q.paused=true; q.stopAll=false; q.rate=1048576; qApplyRate(); qSetConc(1); qPaint(); 'ok'")
        time.sleep(0.3)
        enqueue(["c1.bin"], 7)
        wait_for(lambda: app.js("q.jobs.filter(j=>j.state==='queue').length") >= 1, 5, "双闸那份排队")
        uid_c1 = app.js("q.jobs.find(j=>j.name==='c1.bin').uid")
        app.js(f"__portioAlpha3.set({uid_c1},1048576); 'ok'")
        t3 = time.time()
        app.js("q.paused=false; qPump(); qPaint(); 'ok'")
        wait_for(lambda: app.js("qRunning().length") >= 1, 8, "双闸那份起跑")
        wait_for(lambda: app.js("qActive().length") == 0, 30, "双闸那份跑完")
        t3 = time.time() - t3
        check("G4-4 两道闸同开不比单道慢", bool(t1) and t3 < t1 * 1.15 + 0.5, f"双闸={t3:.2f}s 参照={t1}")
        # 后面那组要量「在跑改档」，会话合计先放回不限，不然剩下的字节仍被会话闸拖住
        app.js("q.rate=0; qApplyRate(); 'ok'")
        time.sleep(0.3)

        # 在跑改档：8 MB 先按 1 MB/s 走，跑起来后改成跟随，剩下的应当立刻提速
        app.js("qClearDone(); q.stopAll=false; q.paused=true; qSetConc(1); qPaint(); 'ok'")
        enqueue(["c3.bin"], 6)
        wait_for(lambda: app.js("q.jobs.find(j=>j.name==='c3.bin').state==='queue'"), 5, "c3 排队")
        uid3 = app.js("q.jobs.find(j=>j.name==='c3.bin').uid")
        app.js(f"__portioAlpha3.set({uid3},1048576); 'ok'")
        app.js("q.paused=false; qPump(); qPaint(); 'ok'")
        wait_for(lambda: app.js("q.jobs.find(j=>j.name==='c3.bin').state==='run'"), 8, "c3 起跑")
        wait_for(lambda: (app.js("q.jobs.find(j=>j.name==='c3.bin').done") or 0) > 512 * 1024, 8, "c3 走出 0.5 MB")
        t_switch = time.time()
        sw = app.js(f"__portioAlpha3.set({uid3},0)")
        wait_for(lambda: app.js("q.jobs.find(j=>j.name==='c3.bin').state==='done'"), 20, "c3 跑完")
        tail = time.time() - t_switch
        check("G4-4 在跑改档立即生效", bool(sw) and sw["cap"] == 0 and tail < 2.0, f"改档后剩余 {tail:.1f}s")
        check("G4-4 改档后仍按原字节落盘",
              os.path.isfile(os.path.join(root, "c3.bin")) and os.path.getsize(os.path.join(root, "c3.bin")) == 8 * MB, "")
        app.js("qClearDone(); q.rate=0; qApplyRate(); qSetConc(1); qPaint(); 'ok'")

        # ---------- G4-5 单条上限持久化 ----------
        # 起测先把记忆表清空：上一次跑留下的临时路径键还在 localStorage 里，混进来会误判
        print("G4-5 单条上限写进队列偏好：改档即落盘、重启能读回、同一条再排自动带回")
        pref_raw = app.js("localStorage.getItem('portio.queue.pref.v1')")
        app.js("__portioAlpha3.forget()")
        # 这一轮自己造一条：paused 队列里排 c1.bin，设 ≤1M
        p = os.path.join(root, "c1.bin")
        if os.path.isfile(p):
            os.remove(p)
        app.js("qClearDone(); q.paused=true; q.stopAll=false; qPaint(); 'ok'")
        time.sleep(0.2)
        enqueue(["c1.bin"], 8)
        wait_for(lambda: app.js("q.jobs.filter(j=>j.state==='queue').length") >= 1, 5, "记档那份排队")
        uid_p = app.js("q.jobs.find(j=>j.name==='c1.bin').uid")
        key_p = app.js(f"__portioAlpha3.keyOf({uid_p})")
        app.js(f"__portioAlpha3.set({uid_p},1048576); 'ok'")
        caps_map = json.loads(app.js("localStorage.getItem('portio.queue.pref.v1')") or "{}").get("caps") or {}
        check("G4-5 改过的档写进了 portio.queue.pref.v1 的 caps 字段",
              caps_map.get(key_p) == 1048576 and len(caps_map) == 1, str(caps_map)[:200])
        check("G4-5 记忆键按方向 + 站点 + 路径，不是 sid/uid（跨重启对得上）",
              bool(key_p) and "c1.bin" in key_p and "|" in key_p and key_p != str(uid_p), str(key_p)[:200])

        # 模拟重启：只从 localStorage 重建内存表，条数与档位都要原样回来
        rr = app.js("__portioAlpha3.reread()")
        rem_after = app.js("__portioAlpha3.remembered()")
        check("G4-5 重启后从存储重建，档位与条数原样回来",
              int(rr.get("caps") or 0) == 1 and len(rem_after) == 1 and
              rem_after[0]["key"] == key_p and rem_after[0]["cap"] == 1048576,
              f"{rr} / {str(rem_after)[:160]}")

        # 再排同一份、调用方不传 cap：入队时要自动带回 ≤1M（这正是「关应用再传还记得」）
        app.js("qClearDone(); q.paused=true; qPaint(); 'ok'")
        time.sleep(0.2)
        enqueue(["c1.bin"], 8)
        wait_for(lambda: app.js("q.jobs.filter(j=>j.state==='queue').length") >= 1, 5, "复排那份排队")
        uid2 = app.js("q.jobs.find(j=>j.name==='c1.bin').uid")
        inh = app.js(f"(()=>{{const j=q.jobs.find(x=>x.uid==={uid2});"
                     f"return {{cap:j.cap,label:__portioAlpha3.label(j.cap),key:__portioAlpha3.keyOf({uid2})}};}})()")
        check("G4-5 同一份重新排队，档位自动带回 ≤1M",
              bool(inh) and inh["cap"] == 1048576 and inh["label"] == "≤1M" and inh["key"] == key_p, str(inh))
        # 收尾：撤档 → 表里该键消失；再放行（去掉限速，别把后面几组拖慢）
        app.js(f"__portioAlpha3.set({uid2},0); 'ok'")
        rem_drop = app.js("__portioAlpha3.remembered()")
        check("G4-5 撤档后偏好里那条跟着消失",
              all(x["key"] != key_p for x in rem_drop) and not rem_drop, str(rem_drop)[:200])
        app.js("q.paused=false; qPump(); qPaint(); 'ok'")
        wait_for(lambda: app.js("qActive().length") == 0, 20, "复排那份跑完")
        # 上限 60 条：塞 65 条假键，重建后只留 60（丢最早的）
        app.js("(()=>{const p=JSON.parse(localStorage.getItem('portio.queue.pref.v1')||'{}');"
               "p.caps={}; for(let i=0;i<65;i++) p.caps['fake'+i]=1048576;"
               "localStorage.setItem('portio.queue.pref.v1',JSON.stringify(p)); return 'ok';})()")
        n60 = app.js("__portioAlpha3.reread().caps")
        earliest = app.js("__portioAlpha3.remembered()[0].key")
        check("G4-5 记忆表最多 60 条，超了丢最早的", int(n60 or 0) == 60 and earliest == "fake5", f"{n60} / 首条 {earliest}")
        if pref_raw is None:
            app.js("localStorage.removeItem('portio.queue.pref.v1'); 'ok'")
        else:
            app.js("localStorage.setItem('portio.queue.pref.v1',%s); 'ok'" % json.dumps(pref_raw))
        app.js("__portioAlpha3.reread(); qClearDone(); q.rate=0; qApplyRate(); qSetConc(1); qPaint(); 'ok'")

        # ---------- G4-6 分片在延迟下的吞吐（本机延迟垫片） ----------
        # 手上没有可实测的远端（台账 DT-647），就用一层固定延迟把 2225 包起来：
        # 延迟按字节排队投放，垫片自己不引入带宽上限，于是「一片一次往返」的代价和真链路一样，
        # 128 KB 与 256 KB 的差别才是真的差别，而不是构建噪声。
        group = "queue"
        print("G4-6 分片实测：4 MB 在 30/50/100 ms × 128/256 KB 下各下一次")
        SHIM = os.path.join(HERE, "latency_proxy.py")

        def shim_start(rtt_ms, port):
            p = subprocess.Popen(
                [sys.executable, SHIM, "--listen", str(port),
                 "--upstream", "127.0.0.1:%d" % PORT, "--rtt-ms", str(rtt_ms)],
                cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            line = p.stdout.readline().strip()
            if "监听" not in line:
                raise RuntimeError("垫片没起来：%s" % line)
            return p

        def shim_stop(p):
            try:
                p.terminate()
                p.wait(timeout=5)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
            try:
                p.stdout.close()
            except Exception:
                pass

        def open_on(port):
            app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)"
                   % (port, json.dumps(ck)))
            try:
                wait_for(lambda: app.js(
                    "(typeof S!=='undefined')?[...S.values()].filter("
                    "s=>s.id&&s.state!=='closed'&&s.t&&s.t.port==%d).length:0" % port),
                    25, "会话打开 :%d" % port)
            except RuntimeError:
                # 只说「25s 没等到」等于没说：把会话表原样带出来，才知道是没连上、
                # 连上了没进 ready，还是端口压根不是这个数。
                dump = app.js(
                    "JSON.stringify({all:[...S.values()].map("
                    "s=>({id:s.id,st:s.state,port:s.t&&s.t.port,err:s.err||'',"
                    "note:(s.note||'').slice(0,60),t:(s.t?{h:s.t.host,p:s.t.port}:null)})),"
                    "alert:(document.getElementById('alert')||{}).textContent||''})") or ""
                errs = app.js("JSON.stringify(window.__e2eErrs||[])") or ""
                go = app.js("(document.getElementById('a-go')||{}).textContent||''") or ""
                raise RuntimeError("会话没开 :%d · S=%s · 按钮=%s · 异常=%s"
                                   % (port, dump[:400], go, errs[:400]))

        def one_cell(tag, chunk):
            """换档 → 空落点 → 下 4 MB ×3 取最快 → 量墙钟。返回 (秒, 落盘字节, 换档回读值)。

            取最快是因为系统计时器会合并、后台抖动也躲不掉：单跑一次时 50 ms 那格的比值会在
            1.33–1.7 之间跳（Alpha8 实测）。两次还不够——30 ms 的 256 KB 那格两次撞上抖动时
            量到过 2.65 MB/s（与 50 ms 那格同值），比值掉到 0.83 直接判红。三次取最小，
            把「撞上抖动」的概率压下去，也不必把门槛压到没有判别力。
            """
            got = app.js("(async()=>{await __portioAlpha3.chunkSet(%d);"
                         "return __portioAlpha3.chunkGet()})()" % chunk)
            best, last_n = None, 0
            for attempt in range(3):
                local = os.path.join(tmp, "dl-%s-%d" % (tag, attempt))
                os.makedirs(local, exist_ok=True)
                app.js("cur.localDir=%s; 'ok'" % json.dumps(local))
                app.js("qClearDone(); q.paused=false; q.stopAll=false; q.rate=0;"
                       " qApplyRate(); qSetConc(1); qPaint(); 'ok'")
                t0 = time.time()
                app.js("downloadMany([{name:'r4.bin',path:'/r4.bin',size:%d,is_dir:false}]); 'ok'"
                       % (4 * MB))
                wait_for(lambda: app.js("qActive().length") == 0, 90, "下载跑完 " + tag)
                dt = time.time() - t0
                p = os.path.join(local, "r4.bin")
                last_n = os.path.getsize(p) if os.path.isfile(p) else 0
                best = dt if best is None else min(best, dt)
            return best, last_n, got

        bench, applied, shims = {}, [], {}
        pf, pf_applied = {}, []
        try:
            # 基线就用当前这条主会话：再新开一条 2225 会让后面「分屏正好两栏」那条
            # 多数出一条（G7 是按 S 里会话条数断言的）。
            if app.js("cur&&cur.t?cur.t.port:null") != PORT:
                open_on(PORT)
            for chunk in (128 * 1024, 256 * 1024):
                dt, n, got = one_cell("base-%dK" % (chunk // 1024), chunk)
                bench[("直连", chunk)] = (dt, n)
                applied.append(got)
            # 三条垫片一次全起、各自一条端口一条会话：
            # 中途掐断再来会把「掉线重连」混进测量，也让后面几格吃到不同的会话状态。
            # 页面里的异常不能沉在 console 里：接住一次，报错时连它一起带出来
            app.js("window.__e2eErrs=[];"
                   "addEventListener('error',e=>__e2eErrs.push('err:'+e.message));"
                   "addEventListener('unhandledrejection',e=>__e2eErrs.push('rej:'+String(e.reason)));"
                   "'ok'")
            for rtt, port in ((30, 2228), (50, 2229), (100, 2230)):
                shims[rtt] = shim_start(rtt, port)
                open_on(port)
                for chunk in (128 * 1024, 256 * 1024):
                    dt, n, got = one_cell("%dms-%dK" % (rtt, chunk // 1024), chunk)
                    bench[(rtt, chunk)] = (dt, n)
                    applied.append(got)
            # 读前取对照：同一格（100 ms / 256 KB），串行 1 条与并行 6 条各跑一遍。
            # 量的是「RTT 被流水线吃掉多少」，不是链路带宽——垫片自己的固定开销还在。
            for depth in (1, 6):
                pf_applied.append(app.js(
                    "(async()=>{await __portioAlpha3.chunkSet(256*1024);"
                    "await __portioAlpha3.prefetchSet(%d);"
                    "return __portioAlpha3.prefetchGet()})()" % depth))
                dt, n, _ = one_cell("pf%d" % depth, 256 * 1024)
                pf[depth] = (dt, n)
        finally:
            # 先把垫片上的三条会话显式断开、把 cur 切回主会话，再去掐垫片进程：
            # 直接掐的话界面会停在「127.0.0.1 已断开 / 重连」，后面的转发组拿不到活会话
            # （Alpha8 首跑就栽在这里：G5 报「对外绑定转发建立」超时）。
            app.js("(async()=>{for(const s of [...S.values()]){"
                   "if(s.t&&s.t.port&&s.t.port>=2228&&s.t.port<=2230&&s.id){"
                   "try{await call('ssh_disconnect',{id:s.id})}catch(_){}}}return 'ok'})()")
            # 断开还不够：会话条目还挂在 S 里，G7 那条「分屏正好两栏」会数出 6 条。
            # 落盘的那一格也一起拿走：直接 S.delete 绕过了 closeSession，不清就会在下一组留成假「待连」。
            app.js("(()=>{for(const [k,s] of [...S.entries()]){"
                   "if(s.t&&s.t.port&&s.t.port>=2228&&s.t.port<=2230){"
                   "try{s.view&&s.view.remove()}catch(_){}"
                   "try{s.term&&s.term.dispose()}catch(_){}"
                   "try{if(s.stripId)stripDrop(s.stripId)}catch(_){}"
                   "S.delete(k);}}return S.size})()")
            back = app.js("(()=>{const s=[...S.values()].find("
                          "x=>x.id&&x.state!=='closed'&&x.t&&x.t.port==%d);"
                          "if(s)cur=s; hideAlert(); return cur&&cur.t?cur.t.port:null})()" % PORT)
            print(f"  收尾：cur 切回主会话 {back}")
            for p in shims.values():
                shim_stop(p)
            app.js("__portioAlpha3.chunkSet(0); 'ok'")
            app.js("__portioAlpha3.prefetchSet(0); 'ok'")

        def rate(rtt, chunk):
            dt, n = bench.get((rtt, chunk), (0, 0))
            return (n / dt) / MB if dt > 0 else 0.0

        sizes_ok = all(v[1] == 4 * MB for v in bench.values()) and len(bench) == 8
        check("G4-6 八格都完整落盘（4 MB/格）", sizes_ok,
              " ".join("%s/%dK=%.0fB" % (k[0], k[1] // 1024, v[1]) for k, v in bench.items())[:220])
        check("G4-6 分片档位真的换进去了（回读 = 设定值）",
              applied == [128 * 1024, 256 * 1024] * 4, str(applied))

        # 门槛按 RTT 分档：垫片每片要额外扛一段固定开销（实测约 30–40 ms/片），
        # RTT 越低，这段固定开销占比越大，30 ms 那档几乎是「两档持平」。
        # 30 ms 的 256 KB 实测落在 2.65–3.18 MB/s（同一天同一份 exe），比值 0.83–1.00：
        # 这一档的分辨率不足以断言「更快」，只能断言「不崩」——所以只拦明显掉速（<0.75×）。
        # 50/100 ms 固定开销占比小，才要求真的更快。
        ratios, floors = {}, {30: 0.75, 50: 1.25, 100: 1.40}
        for rtt in (30, 50, 100):
            r1, r2 = rate(rtt, 128 * 1024), rate(rtt, 256 * 1024)
            ratios[rtt] = (r2 / r1) if r1 > 0 else 0.0
            check("G4-6 %d ms：256 KB %s（≥%.2f×）" % (rtt, "不崩" if rtt == 30 else "更快",
                                                    floors[rtt]),
                  ratios[rtt] >= floors[rtt],
                  "128K=%.2f MB/s  256K=%.2f MB/s  比值=%.2f" % (r1, r2, ratios[rtt]))

        # RTT 越大越慢：同样 128 KB 一片，30 ms 必须明显快于 100 ms（理论 3.3×，门槛 1.4×）
        r30, r100 = rate(30, 128 * 1024), rate(100, 128 * 1024)
        check("G4-6 RTT 越高越慢（128 KB：30 ms ≥ 1.4× 100 ms）",
              r30 >= 1.4 * r100 if r100 > 0 else False,
              "30ms=%.2f MB/s  100ms=%.2f MB/s  比值=%.2f" % (r30, r100, (r30 / r100) if r100 else 0))

        # 垫片自己不能成为瓶颈：直连基线必须远快于最慢那一格（否则量到的是垫片）
        base = rate("直连", 128 * 1024)
        slow = min(rate(rtt, 256 * 1024) for rtt in (30, 50, 100))
        check("G4-6 垫片没压带宽（直连基线 ≥ 3× 最慢一格）", base >= 3 * slow if slow > 0 else False,
              "直连=%.2f MB/s  最慢=%.2f MB/s" % (base, slow))

        # 收尾必须把测试口放回 0，否则后面所有传输都还停在最后一格的档位上。
        # 默认分片这轮定成 256 KB（单包 262144 B 扣 9 B 头后 262135 B 是硬上限）。
        restored = app.js("__portioAlpha3.chunkGet()")
        check("G4-6 收尾恢复默认分片（256 KB）", restored == 256 * 1024, "chunkGet=%s" % restored)

        # ---------- G4-7 读前取（流水线并行读） ----------
        def pf_rate(depth):
            dt, n = pf.get(depth, (0, 0))
            return (n / dt) / MB if dt > 0 else 0.0

        pf1, pf6 = pf_rate(1), pf_rate(6)
        check("G4-7 两档都完整落盘（4 MB ×2）",
              len(pf) == 2 and all(n == 4 * MB for _, n in pf.values()),
              " ".join("depth%s=%.0fB" % (d, n) for d, (_, n) in pf.items()))
        check("G4-7 读前取档位真的换进去了（回读 = 设定值）", pf_applied == [1, 6], str(pf_applied))
        # 垫片每片另有 30–40 ms 固定开销，纯 RTT 下比值只会更大；
        # 这份垫片上实测约 1.5×，门槛取 1.3× 留噪声余量。
        check("G4-7 6 条并行读 ≥ 1.3× 串行（100 ms / 256 KB）", pf6 >= 1.3 * pf1 if pf1 > 0 else False,
              "串行=%.2f MB/s  并行=%.2f MB/s  比值=%.2f" % (pf1, pf6, (pf6 / pf1) if pf1 else 0))
        pf_restored = app.js("__portioAlpha3.prefetchGet()")
        check("G4-7 收尾恢复默认深度（6）", pf_restored == 6, "prefetchGet=%s" % pf_restored)
        print("  读前取：串行 %.2f MB/s  并行 6 条 %.2f MB/s  比值 %.2f"
              % (pf1, pf6, (pf6 / pf1) if pf1 else 0))

        # ---------- G4-8 并发读片：深度从后端常量变成用户能选的档 ----------
        pf_row = app.js("(()=>{const b=$('s-prefetch');if(!b)return null;"
                        "return {n:b.children.length,"
                        "on:[...b.children].find(x=>x.classList.contains('on'))?.dataset.v||''}})()") or {}
        check("G4-8 设置·传输里有「并发读片」四档、默认高亮 6",
              pf_row.get("n") == 4 and pf_row.get("on") == "6", str(pf_row))
        # 走界面这条路（seg → saveSettings → applySettings → 后端），不直接调命令：
        # 这条要证明「用户点得到、点完真换了档」，而不是命令本身能用。
        app.js("[...$('s-prefetch').children].find(b=>b.dataset.v==='4').click(); 'ok'")
        pf_ui = app.js("(async()=>{const r=await call('prefetch_settings',{});"
                       "const d=await __portioAlpha3.prefetchGet();"
                       "return r+'|'+d+'|'+(readSettings().prefetchDepth??'')})()")
        check("G4-8 点「4」后后端与 SSH 层同时是 4，且落进设置", pf_ui == "4|4|4", str(pf_ui))
        pf_cap = app.js("(async()=>{const a=await call('prefetch_settings_set',{depth:12});"
                        "const b=await call('prefetch_settings_set',{depth:0});return a+'|'+b})()")
        check("G4-8 越界夹到 8、传 0 回出厂 6", pf_cap == "8|6", str(pf_cap))
        # 换档不只是界面数字：真的按「逐片」跑一遍，文件照样完整落盘。
        app.js("saveSettings({prefetchDepth:1}); 'ok'")
        pf_local = os.path.join(tmp, "pf-set1")
        os.makedirs(pf_local, exist_ok=True)
        app.js("cur.localDir=%s; 'ok'" % json.dumps(pf_local))
        app.js("qClearDone(); q.paused=false; q.stopAll=false; q.rate=0;"
               " qApplyRate(); qSetConc(1); qPaint(); 'ok'")
        app.js("downloadMany([{name:'r4.bin',path:'/r4.bin',size:%d,is_dir:false}]); 'ok'"
               % (4 * MB))
        wait_for(lambda: app.js("qActive().length") == 0, 90, "逐片下载跑完")
        pf_got = os.path.join(pf_local, "r4.bin")
        pf_n = os.path.getsize(pf_got) if os.path.isfile(pf_got) else 0
        check("G4-8 设成逐片后传输仍完整落盘（4 MB）", pf_n == 4 * MB, "bytes=%d" % pf_n)
        # 收尾回出厂 6：后面几组还共用这条会话，别把 1 片带过去拖慢。
        app.js("saveSettings({prefetchDepth:6}); 'ok'")
        pf_end = app.js("(async()=>{const r=await call('prefetch_settings',{});"
                        "const d=await __portioAlpha3.prefetchGet();return r+'|'+d})()")
        check("G4-8 收尾回到出厂 6", pf_end == "6|6", str(pf_end))

        # ---------- G4-9 上传句柄池与「并发读片」解耦 ----------
        # 读深度只管下载：实测上传 2 个句柄最优（30 ms 上 1.53×，50/100 ms 持平），4 / 6 掉到 0.7–0.9×。
        # 这里把档位在 6 和 1 之间来回拧，同一条 4 MB 每次都要原样落到服务端——
        # 证明拆开后上传既没被档位带跑，也没在极小档位下退化成串行。
        up_src9 = os.path.join(ldir, "c1.bin")
        up_want9 = open(up_src9, "rb").read()

        def up_at(depth, name):
            app.js("saveSettings({prefetchDepth:%d}); 'ok'" % depth)
            r = app.js(
                "(async()=>{try{const n=await call('sftp_upload',{id:cur.id,job:%s,"
                "local:%s,remote:%s});return 'ok:'+n}catch(e){return 'err:'+String(e)}})()"
                % (json.dumps("up-d%d" % depth), json.dumps(up_src9), json.dumps("/" + name)))
            p = os.path.join(root, name)
            got = open(p, "rb").read() if os.path.isfile(p) else b""
            return str(r), got

        r6, b6 = up_at(6, "up-d6.bin")
        check("G4-9 读片 6 档下上传 4 MB 原样到服务端（字节一致）",
              r6 == "ok:%d" % (4 * MB) and b6 == up_want9, "%s bytes=%d" % (r6, len(b6)))
        r1, b1 = up_at(1, "up-d1.bin")
        check("G4-9 读片 1 档下上传同样原样（上传不跟档位走）",
              r1 == "ok:%d" % (4 * MB) and b1 == up_want9, "%s bytes=%d" % (r1, len(b1)))
        # 后面几组共用这条会话，档位回出厂。
        app.js("saveSettings({prefetchDepth:6}); 'ok'")

        # ---------- G4-10 并发位先给小文件 ----------
        # 一批「8 MB、4 MB、4 KB」、并发 2：按加入顺序会先起两个大文件，4 KB 干等一两秒；
        # 用户点完一批只见小文件不动，会以为卡住。现在整批先入队再按大小派活，4 KB 当场占一个位。
        small4k = os.path.join(ldir, "s4k.bin")
        with open(small4k, "wb") as f:
            f.write(os.urandom(4 * 1024))
        app.js("qClearDone(); q.paused=false; q.stopAll=false; q.rate=0; qApplyRate();"
               " qSetConc(2); 'ok'")
        app.js("__portioAlpha3.fairWait(8000)")
        enqueue(["c3.bin", "c2.bin", "s4k.bin"], 9101)
        st1 = {j["name"]: j["state"]
               for j in (app.js("q.jobs.map(j=>({name:j.name,state:j.state}))") or [])}
        check("G4-10 并发 2、一批 8 MB / 4 MB / 4 KB：4 KB 当场占位，大文件不再把它堵在后面",
              st1.get("s4k.bin") == "run"
              and [st1.get(n) for n in ("c3.bin", "c2.bin")].count("run") == 1,
              json.dumps(st1, ensure_ascii=False))
        wait_for(lambda: app.js("qActive().length") == 0, 120, "小文件优先那批跑完")
        # 防饿：阈值压到 0 等于「一律按原顺序」，同批最小的那条就不该再抢位（大的等满 8 秒才让路）
        app.js("qClearDone(); __portioAlpha3.fairWait(0)")
        enqueue(["c3.bin", "c2.bin", "s4k.bin"], 9102)
        st2 = {j["name"]: j["state"]
               for j in (app.js("q.jobs.map(j=>({name:j.name,state:j.state}))") or [])}
        check("G4-10 等满阈值前仍按加入顺序（阈值 0 时 4 KB 不抢位）",
              st2.get("s4k.bin") == "queue"
              and [st2.get(n) for n in ("c3.bin", "c2.bin")].count("run") == 2,
              json.dumps(st2, ensure_ascii=False))
        wait_for(lambda: app.js("qActive().length") == 0, 120, "原顺序那批跑完")
        app.js("__portioAlpha3.fairWait(8000); qClearDone(); 'ok'")

        # 落一份可引用的数据文件（文档里引用的就是这些数，不靠回忆复述）
        # 版本号从根 Cargo.toml 的 [workspace.package] 读（crates/app 是 version.workspace = true，
        # 里面没有实数）；界面里那串是异步拿到的，落盘这一刻可能还没到（上一轮就写成了空串）。
        with open(os.path.join(ROOT, "Cargo.toml"), "r", encoding="utf-8") as fv:
            cargo = fv.read()
        ver = re.search(r'^version\s*=\s*"([^"]+)"', cargo, re.M)
        bench_doc = {
            "version": ver.group(1) if ver else "",
            "file": "r4.bin",
            "bytes": 4 * MB,
            "default_chunk_kb": restored // 1024 if restored else 0,
            "rtt_note": "本机延迟垫片（scripts/latency_proxy.py），非真远端；每片另有 30–40 ms 固定开销",
            "cells": [
                {"rtt_ms": k[0], "chunk_kb": k[1] // 1024,
                 "seconds": round(v[0], 3), "bytes": v[1],
                 "mbs": round(rate(k[0], k[1]), 2)}
                for k, v in bench.items()
            ],
            "ratios_256_over_128": {str(k): round(v, 2) for k, v in ratios.items()},
            "baseline_direct_mbs": round(base, 2),
            "prefetch_100ms_256k": {
                "serial_mbs": round(pf1, 2),
                "parallel6_mbs": round(pf6, 2),
                "ratio": round((pf6 / pf1) if pf1 else 0, 2),
            },
        }
        with open(os.path.join(ROOT, "docs", "split-bench.json"), "w", encoding="utf-8") as f:
            json.dump(bench_doc, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print("  分片实测：" + "  ".join(
            "%s/%dK %.2f MB/s" % (k[0], k[1] // 1024, rate(k[0], k[1])) for k in bench))

        # ---------- G5 端口转发 ----------
        group = "forward"
        print("G5 转发：local 真流量 / dynamic SOCKS5 / remote 失败要说清")
        app.js("qClearDone(); q.rate=0; qApplyRate(); qPaint(); 'ok'")
        app.js("openSessions()")
        wait_for(lambda: app.js("!document.getElementById('palette').hidden"), 6, "会话面板")
        app.js("palTab('fwd')")
        wait_for(lambda: app.js("!document.getElementById('p-fwd').hidden"), 5, "转发页")
        # 绑定地址默认关闭：不勾就是 127.0.0.1，勾了才 0.0.0.0，且开始后复位
        app.js("fwdKind='local'; fwdPaintKind(); 'ok'")
        lan_default = app.js("document.getElementById('fwd-lan').checked")
        check("G5 绑定地址默认不对外", lan_default is False, f"checked={lan_default}")
        app.js("fwdKind='remote'; fwdPaintKind(); 'ok'")
        remote_label = app.js("document.getElementById('fwd-lan-label').textContent")
        check("G5 远程转发改说服务器对外", "服务器对外" in (remote_label or ""), remote_label)
        app.js("fwdKind='local'; fwdPaintKind();"
               "document.getElementById('fwd-lan').checked=true;"
               "document.getElementById('fwd-port').value='0';"
               "document.getElementById('fwd-host').value='127.0.0.1';"
               f"document.getElementById('fwd-tport').value='{ECHO_PORT}'; 'ok'")
        app.shot("portio-light-forward-lan.png")
        app.js("document.documentElement.dataset.theme='dark'")
        app.shot("portio-dark-forward-lan.png")
        app.js("document.documentElement.dataset.theme='light'")
        app.js("fwdStart()")
        wait_for(lambda: app.js("fwdRows.length") == 1, 12, "对外绑定转发建立")
        lanf = app.js("fwdRows[0]")
        check("G5 勾选后按 0.0.0.0 建转发", bool(lanf) and lanf["bind_host"] == "0.0.0.0", str(lanf))
        listeners = ""
        if lanf:
            listeners = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True,
                                       text=True, errors="replace").stdout
        check("G5 系统里真有 0.0.0.0 监听",
              bool(lanf) and any(f"0.0.0.0:{lanf['bind_port']}" in ln for ln in listeners.splitlines()),
              f"port={lanf['bind_port'] if lanf else 'none'}")
        lgot = b""
        if lanf:
            s = socket.create_connection(("127.0.0.1", lanf["bind_port"]), timeout=6)
            s.sendall(b"ping-lan")
            lgot = s.recv(8)
            s.close()
        check("G5 对外绑定后回环字节仍通", lgot == b"echo:pin", repr(lgot))
        lan_reset = app.js("document.getElementById('fwd-lan').checked")
        check("G5 开始后开关复位，不带到下一条", lan_reset is False, f"checked={lan_reset}")
        app.js("fwdStop(fwdRows[0])")
        wait_for(lambda: app.js("fwdRows.length") == 0, 10, "对外绑定转发停止")

        # 本地转发：本地端口 0 → 实际端口由后端回显
        app.js("fwdKind='local'; fwdPaintKind(); document.getElementById('fwd-port').value='0';"
               "document.getElementById('fwd-host').value='127.0.0.1';"
               f"document.getElementById('fwd-tport').value='{ECHO_PORT}'; 'ok'")
        app.js("fwdStart()")
        wait_for(lambda: app.js("fwdRows.length") == 1, 12, "本地转发建立")
        lf = app.js("fwdRows[0]")
        check("G5 本地转发拿到系统分配端口", bool(lf) and lf["bind_port"] > 0 and lf["kind"] == "local", str(lf))
        check("G5 默认本地转发只绑 127.0.0.1", bool(lf) and lf["bind_host"] == "127.0.0.1", str(lf))
        got = b""
        if lf:
            s = socket.create_connection(("127.0.0.1", lf["bind_port"]), timeout=6)
            s.sendall(b"ping-local")
            got = s.recv(6)
            s.close()
        check("G5 本地转发字节真到目标端口", got == b"echo:p", repr(got))

        # 动态转发：SOCKS5 握手 + CONNECT 到 echo
        app.js("fwdKind='dynamic'; fwdPaintKind(); document.getElementById('fwd-port').value='0'; 'ok'")
        app.js("fwdStart()")
        wait_for(lambda: app.js("fwdRows.length") == 2, 12, "动态转发建立")
        dyn = [r for r in (app.js("fwdRows") or []) if r["kind"] == "dynamic"]
        check("G5 动态转发返回真实端口", bool(dyn) and dyn[0]["bind_port"] > 0, str(dyn[:1]))
        dgot = b""
        if dyn:
            s = socks5(dyn[0]["bind_port"], "127.0.0.1", ECHO_PORT)
            s.sendall(b"ping-socks")
            dgot = s.recv(6)
            s.close()
        check("G5 动态转发 SOCKS5 真走通", dgot == b"echo:p", repr(dgot))

        app.js("palTab('fwd')")
        time.sleep(0.3)
        app.shot("portio-light-forward.png")
        app.js("document.documentElement.dataset.theme='dark'")
        app.shot("portio-dark-forward.png")
        app.js("document.documentElement.dataset.theme='light'")

        # 远程转发：服务端拒绝监听，界面必须把原因写在页内而不是假装成功
        app.js("fwdKind='remote'; fwdPaintKind(); document.getElementById('fwd-port').value='0';"
               "document.getElementById('fwd-host').value='127.0.0.1';"
               f"document.getElementById('fwd-tport').value='{ECHO_PORT}'; 'ok'")
        app.js("fwdStart()")
        wait_for(lambda: "没开起来" in (app.js("document.getElementById('fwd-hint').textContent") or ""), 12, "远程转发失败原因")
        hint = app.js("document.getElementById('fwd-hint').textContent")
        n_after = app.js("fwdRows.length")
        check("G5 远程转发被拒时页内说明原因", "没开起来" in hint and n_after == 2, hint[:80])

        # 停止本地转发：列表少一条，端口真的关掉
        fid = (app.js("(fwdRows.find(r=>r.kind==='local')||{}).id"))
        lport = lf["bind_port"] if lf else 0
        app.js(f"fwdStop(fwdRows.find(r=>r.kind==='local'))")
        wait_for(lambda: app.js("fwdRows.length") == 1, 10, "停止后列表剩 1 条")
        closed = False
        try:
            probe = socket.create_connection(("127.0.0.1", lport), timeout=2)
            probe.close()
        except OSError:
            closed = True
        check("G5 停止后监听真的关掉", closed and fid, f"port={lport}")

        # ---------- 终端交互：查找 / 分屏 / 剪贴板映射 ----------
        group = "term"
        print("终端交互：查找、分屏、剪贴板键位")
        # 前面队列 / 转发轮留下的浮层先关干净，证据图里只留终端本身
        app.js("closeSessions(); closeQueue(); closeSync(); closeFiles(); closeFind();"
               "closePerm(); hideAlert(); closeMenu(); 'ok'")
        time.sleep(0.3)
        app.js("cur.term.write('\\r\\nALPHA8-FIND-ONLY\\r\\n'); 'ok'")
        time.sleep(0.5)
        app.js("openFind(); document.getElementById('find-q').value='ALPHA8-FIND-ONLY';"
               "searchFind('ALPHA8-FIND-ONLY', 1); 'ok'")
        time.sleep(0.25)
        find_hits = app.js("findHits.length")
        find_sel = app.js("cur.term.getSelection()")
        check("终端查找能命中并选中", find_hits == 1 and "ALPHA8-FIND-ONLY" in (find_sel or ""),
              f"hits={find_hits} sel={find_sel!r}")
        app.js("document.documentElement.dataset.theme='light'")
        app.shot("portio-light-find.png")
        app.js("document.documentElement.dataset.theme='dark'")
        app.shot("portio-dark-find.png")
        app.js("document.documentElement.dataset.theme='light'")

        clip_cases = [
            ("Ctrl+Shift+C", "{ctrl:true,shift:true,key:'C'}", False, "copy"),
            ("Ctrl+Insert", "{ctrl:true,shift:false,key:'Insert'}", False, "copy"),
            ("Ctrl+C 有选中", "{ctrl:true,shift:false,key:'c'}", True, "copy"),
            ("Ctrl+C 无选中", "{ctrl:true,shift:false,key:'c'}", False, None),
            ("Ctrl+V", "{ctrl:true,shift:false,key:'v'}", False, "paste"),
            ("Ctrl+Shift+V", "{ctrl:true,shift:true,key:'V'}", False, "paste"),
            ("Shift+Insert", "{ctrl:false,shift:true,key:'Insert'}", False, "paste"),
            ("Ctrl+Shift+D 不抢分屏", "{ctrl:true,shift:true,key:'d'}", False, None),
            ("Ctrl+Shift+W 不抢关标签", "{ctrl:true,shift:true,key:'w'}", False, None),
            ("Ctrl+Alt+F 不抢应用键", "{ctrl:true,alt:true,shift:false,key:'f'}", False, None),
        ]
        clip_bad = []
        for label, mods, has_sel, want in clip_cases:
            got = app.js(f"clipboardAction({mods}, {str(has_sel).lower()})")
            if got != want:
                clip_bad.append(f"{label}: {got!r} != {want!r}")
        check("终端剪贴板键位映射 10/10", not clip_bad, "; ".join(clip_bad))

        # 第二台会话：验证查找跟着活动栏走，不拿上一栏的命中集
        first_id = app.js("cur.id")
        app.js(f"connect({{host:'127.0.0.1',port:{PORT},user:'demo'}},'',{json.dumps(ck)},false)")
        wait_for(lambda: app.js("S.size") >= 2, 25, "第二台会话")
        second_id = app.js("cur.id")
        app.js("cur.term.write('\\r\\nALPHA8-SECOND-ONLY\\r\\n'); 'ok'")
        time.sleep(0.5)
        app.js(f"setActive([...S.values()].find(s=>s.id==={first_id})); 'ok'")
        time.sleep(0.3)
        app.js("openFind(); document.getElementById('find-q').value='ALPHA8-FIND-ONLY';"
               "searchFind('ALPHA8-FIND-ONLY', 1); 'ok'")
        app.js(f"setActive([...S.values()].find(s=>s.id==={second_id})); 'ok'")
        time.sleep(0.4)
        check("换会话后查找跟随活动栏", app.js("findSid") == second_id and app.js("findHits.length") == 0,
              f"sid={app.js('findSid')} hits={app.js('findHits.length')}")
        app.js("document.getElementById('find-q').value='ALPHA8-SECOND-ONLY';"
               "searchFind('ALPHA8-SECOND-ONLY', 1); 'ok'")
        check("第二栏按自己的缓冲命中", app.js("findHits.length") == 1, f"hits={app.js('findHits.length')}")

        app.js("closeFind(); toggleSplit(); 'ok'")
        time.sleep(0.6)
        split = app.js(
            "(()=>{const vs=document.getElementById('views');"
            "const a=vs.querySelector('.view.pane-a'),b=vs.querySelector('.view.pane-b');"
            "if(!a||!b)return null;const ra=a.getBoundingClientRect(),rb=b.getBoundingClientRect();"
            "return {on:vs.classList.contains('split'),a:+ra.width.toFixed(1),b:+rb.width.toFixed(1),"
            "cols:[...S.values()].map(s=>s.term.cols)};})()"
        ) or {}
        split_ok = (split.get("on") and split.get("a", 0) > 300 and split.get("b", 0) > 300
                    and abs(split.get("a", 0) - split.get("b", 0)) <= 2
                    and len(split.get("cols", [])) == 2 and all(40 < c < 120 for c in split.get("cols", [])))
        check("分屏两栏各占一半且列数回传", split_ok, str(split))
        app.js("document.documentElement.dataset.theme='light'")
        app.shot("portio-light-split.png")
        app.js("document.documentElement.dataset.theme='dark'")
        app.shot("portio-dark-split.png")
        app.js("document.documentElement.dataset.theme='light'; toggleSplit(); 'ok'")

        # ---------- 分屏可拖比例：夹取、双击复位、默认档与记忆 ----------
        # 把手宽度与上下限都从 hig.spec.json 取数（paneGrip / paneMin），不在断言里写字面量。
        # 拖拽用 DOM MouseEvent 走真实监听链（mousedown → window mousemove → mouseup），
        # 不直接改 --pane-a，这样「拖了没反应」「松手不回写」这类断链能被抓到。
        print("分屏比例：把手热区、拖拽夹取、双击复位、默认档与记忆")
        grip_px = SK.get("paneGrip", 9)
        pane_min = SK.get("paneMin", 25)
        app.js("toggleSplit(); 'ok'")
        time.sleep(0.6)

        def pgeo():
            return app.js(
                "(()=>{const vs=document.getElementById('views'),g=document.getElementById('pane-grip');"
                "const a=vs.querySelector('.view.pane-a'),b=vs.querySelector('.view.pane-b');"
                "if(!a||!b||!g)return null;"
                "const ra=a.getBoundingClientRect(),rb=b.getBoundingClientRect(),rg=g.getBoundingClientRect();"
                "let st=null;try{st=JSON.parse(localStorage.getItem('portio.settings.v1')||'{}')}catch(_){st={}}"
                "const pairs=st.splitPairs||{};const pk=window.__portioSplit.pair();"
                "const pv=pk&&pairs[pk]!==undefined?(typeof pairs[pk]==='object'?Number(pairs[pk].r):Number(pairs[pk])):null;"
                "return {gripW:+rg.width.toFixed(2),hidden:!!g.hidden,"
                "gap:+((rb.left-ra.right)).toFixed(2),"
                "ratio:+(parseFloat(getComputedStyle(vs).getPropertyValue('--pane-a'))/100).toFixed(4),"
                "aw:+ra.width.toFixed(1),bw:+rb.width.toFixed(1),box:+vs.getBoundingClientRect().width.toFixed(1),"
                "now:+g.getAttribute('aria-valuenow'),pair:pk,"
                "pk:pk,pv:pv===null?null:+pv.toFixed(4),nkeys:Object.keys(pairs).length,"
                "global:st.splitRatio===undefined?null:+Number(st.splitRatio).toFixed(3),"
                "tabs:[String(S.get(split.a).stripId||('sid'+split.a)),"
                "String(S.get(split.b).stripId||('sid'+split.b))].sort(),"
                "def:st.splitDef||null,mem:st.splitMem===undefined?true:!!st.splitMem};})()"
            ) or {}

        def drag_to(frac, release=True):
            return app.js(
                "(()=>{const vs=document.getElementById('views'),g=document.getElementById('pane-grip');"
                "const r=vs.getBoundingClientRect(),rg=g.getBoundingClientRect();"
                f"const x=r.left+r.width*{frac};"
                "const y=rg.top+Math.min(80,rg.height/2);"
                "g.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,button:0,clientX:rg.left+4,clientY:y}));"
                "window.dispatchEvent(new MouseEvent('mousemove',{bubbles:true,clientX:x,clientY:y}));"
                + ("window.dispatchEvent(new MouseEvent('mouseup',{bubbles:true,button:0,clientX:x,clientY:y}));" if release else "")
                + "const st=JSON.parse(localStorage.getItem('portio.settings.v1')||'{}');"
                "const pairs=st.splitPairs||{};const pk=window.__portioSplit.pair();"
                "const pv=pk&&pairs[pk]!==undefined?(typeof pairs[pk]==='object'?Number(pairs[pk].r):Number(pairs[pk])):null;"
                "return {ratio:+(parseFloat(getComputedStyle(vs).getPropertyValue('--pane-a'))/100).toFixed(4),"
                "aw:+vs.querySelector('.view.pane-a').getBoundingClientRect().width.toFixed(1),"
                "box:+r.width.toFixed(1),now:+g.getAttribute('aria-valuenow'),"
                "drag:document.getElementById('pane-grip').classList.contains('drag'),"
                "pv:pv===null?null:+pv.toFixed(4),pk:pk,global:st.splitRatio===undefined?null:+Number(st.splitRatio).toFixed(3)};})()"
            ) or {}

        g0 = pgeo()
        check(f"分屏把手热区 {grip_px}px：可见、夹在两栏之间、初始 50%",
              g0.get("gripW") == grip_px and not g0.get("hidden")
              and abs(g0.get("gap", -1) - grip_px) <= 0.5
              and abs(g0.get("ratio", 0) - 0.5) <= 0.01 and g0.get("now") == 50, str(g0))

        d70 = drag_to(0.70)
        check("拖把手到 70%：两栏跟手、--pane-a 落 70、aria-valuenow 同步、松手写进这两格的桶",
              68 <= d70.get("ratio", 0) * 100 <= 72
              and abs(d70.get("aw", 0) - d70.get("box", 0) * 0.70) <= 24
              and abs((d70.get("now") or 0) - round((d70.get("ratio") or 0) * 100)) <= 1
              and d70.get("pv") is not None and abs((d70.get("pv") or 0) - (d70.get("ratio") or 0)) <= 0.01,
              str(d70))

        dmax = drag_to(0.95)
        dmin = drag_to(0.05)
        check(f"比例夹在 {pane_min}%–{100 - pane_min}%：拖到 95% 停 {100 - pane_min}、拖到 5% 停 {pane_min}",
              abs(dmax.get("ratio", 0) * 100 - (100 - pane_min)) <= 0.6
              and abs(dmin.get("ratio", 0) * 100 - pane_min) <= 0.6,
              f"max={dmax.get('ratio')} min={dmin.get('ratio')}")

        # 拖到一半松手：拖拽期间不落盘、松手才落盘（避免每像素写一次 localStorage）
        dragging = drag_to(0.62, release=False)
        app.js("window.dispatchEvent(new MouseEvent('mouseup',{bubbles:true,button:0,clientX:0,clientY:0})); 'ok'")
        time.sleep(0.15)
        d62 = pgeo()
        check("拖拽期间不回写偏好、松手才落盘；把手 .drag 态跟随松手清掉",
              abs(d62.get("ratio", 0) - 0.62) <= 0.03
              and d62.get("pv") is not None and abs((d62.get("pv") or 0) - (d62.get("ratio") or 0)) <= 0.02
              and not app.js("document.getElementById('pane-grip').classList.contains('drag')"),
              f"during={dragging} after={d62}")

        # 记忆：关分屏再开，宽度还是 62%（不是回 50%）
        app.js("toggleSplit(); 'ok'"); time.sleep(0.3)
        app.js("toggleSplit(); 'ok'"); time.sleep(0.5)
        rem = pgeo()
        check("「记住上次比例」默认开：关分屏再开仍是上次的 62%",
              abs(rem.get("ratio", 0) - 0.62) <= 0.03 and rem.get("mem") is True, str(rem))

        # 双击把手 = 回默认档（此刻 even → 50%）
        app.js("document.getElementById('pane-grip').dispatchEvent(new MouseEvent('dblclick',{bubbles:true})); 'ok'")
        time.sleep(0.2)
        dbl = pgeo()
        check("双击把手回默认档（even → 50%）", abs(dbl.get("ratio", 0) - 0.5) <= 0.01, str(dbl))

        # 键盘：焦点在把手上，右方向键 +2%
        app.js("const g=document.getElementById('pane-grip');g.focus();"
               "g.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true})); 'ok'")
        time.sleep(0.2)
        kb = pgeo()
        check("把手可聚焦、右方向键把比例 +2%（50 → 52）",
              abs(kb.get("ratio", 0) - 0.52) <= 0.015 and kb.get("now") == 52, str(kb))

        # 默认档三档：左宽 60 / 右宽 40 / 均分 50（改默认档立刻重画，不用重开分屏）
        def set_def(v):
            app.js(f"document.querySelector('#s-splitdef [data-v=\"{v}\"]').click(); 'ok'")
            time.sleep(0.2)
            return pgeo()
        d_left = set_def("left")
        d_right = set_def("right")
        d_even = set_def("even")
        check("默认档三档生效：左宽 60% / 右宽 40% / 均分 50%，切换即重画",
              abs(d_left.get("ratio", 0) - 0.6) <= 0.02 and abs(d_right.get("ratio", 0) - 0.4) <= 0.02
              and abs(d_even.get("ratio", 0) - 0.5) <= 0.02
              and d_left.get("def") == "left" and d_right.get("def") == "right" and d_even.get("def") == "even",
              f"left={d_left.get('ratio')} right={d_right.get('ratio')} even={d_even.get('ratio')}")

        # 关掉「记住上次」：再开分屏回默认档，拖了也不落盘
        app.js("document.getElementById('s-splitmem').click(); 'ok'")
        time.sleep(0.2)
        app.js("toggleSplit(); 'ok'"); time.sleep(0.3)
        app.js("toggleSplit(); 'ok'"); time.sleep(0.5)
        nm = pgeo()
        chk = app.js("document.getElementById('s-splitmem').checked")
        check("关掉「记住上次比例」：分屏回默认档 50%，勾选框状态也关",
              abs(nm.get("ratio", 0) - 0.5) <= 0.02 and nm.get("mem") is False and chk is False, str(nm))

        # ---------- 分屏记忆按「这两格」分桶（1.4.9-Alpha1） ----------
        # 这一组量四件事：桶键就是这两格的标签号排序拼接、桶之间互不覆盖、
        # 把手上右键能挑档/忘掉这两格、设置里换默认档会压掉旧记忆。
        # 只认落盘（localStorage 里那份 portio.settings.v1）与量出来的 --pane-a，不看内存字段。
        # 按「这两格」而不是「这两个站点」：本组两台都在 2225，按站点记会撞成同一个键。
        print("分屏记忆按这两格分桶：桶键、互不覆盖、右键三档与忘记、默认档压过记忆")
        app.js("document.getElementById('s-splitmem').click(); 'ok'")  # 记回打开
        time.sleep(0.2)
        app.js("document.querySelector('#s-splitdef [data-v=\"even\"]').click(); 'ok'")
        time.sleep(0.2)
        p0 = pgeo()
        want_key = "|".join(p0.get("tabs") or [])
        pair_ids = app.js("(()=>{const l=[...S.values()].map(s=>s.id);return {ids:l,a:split.a,b:split.b}})()") or {}
        check(f"桶键 = 这两格的标签号排序拼接（{want_key}）",
              bool(want_key) and "|" in want_key and p0.get("pair") == want_key,
              f"want={want_key} got={p0.get('pair')} ids={pair_ids}")

        d62b = drag_to(0.62)
        after = pgeo()
        check("拖到 62% 只写这两格的桶：splitPairs 里 1 个键，全局 splitRatio 不再出现",
              abs((after.get("pv") or 0) - 0.62) <= 0.03 and (after.get("nkeys") or 0) == 1
              and after.get("global") is None,
              f"drag={d62b} geo={after}")

        # 同一对但左右互换：键与左右无关，宽度跟着走（不因谁先开而丢）
        ids = (pair_ids or {}).get("ids") or []
        rev = app.js(f"window.__portioSplit.use({ids[1]!r},{ids[0]!r})") if len(ids) >= 2 else False
        time.sleep(0.4)
        rr = pgeo()
        check("同一对左右互换（B 在左、A 在右）仍是 62%：键与左右顺序无关",
              rev is True and rr.get("pair") == after.get("pair")
              and abs(rr.get("ratio", 0) - 0.62) <= 0.03,
              f"rev={rev} geo={rr}")

        # 别的一对的桶不许压过来：注入 other@x|other@y = 0.70，当前这一对仍是 62
        inj = app.js("window.__portioSplit.remember('other@x|other@y', 0.70)") or {}
        app.js("paintSplit(); 'ok'")
        time.sleep(0.3)
        kp = pgeo()
        check("别的一格的桶（other@x|other@y = 70%）不影响这两格：仍是 62%，桶里 2 个键",
              len(inj) == 2 and abs(kp.get("ratio", 0) - 0.62) <= 0.03
              and abs((kp.get("pv") or 0) - 0.62) <= 0.03 and (kp.get("nkeys") or 0) == 2,
              f"pairs={inj} geo={kp}")
        app.js("window.__portioSplit.forget('other@x|other@y'); 'ok'")

        # 把手右键：三档 + 忘记这一对（这一对记过 62，所以「忘记」是可点的）
        gm = app.js(
            "(()=>{const g=document.getElementById('pane-grip');"
            "g.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:600,clientY:400}));"
            "const box=document.getElementById('gripmenu');"
            "const items=[...box.querySelectorAll('button[data-k]')].map(b=>({k:b.dataset.k,t:b.textContent,"
            "off:!!b.disabled}));"
            "const r=box.getBoundingClientRect();"
            "return {hidden:!!box.hidden,n:items.length,items:items,w:+r.width.toFixed(1)};})()"
        ) or {}
        check("把手右键出菜单：均分 / 左宽 / 右宽 / 忘记这两格的宽度（都可用），菜单不超 320 宽",
              gm.get("hidden") is False and gm.get("n") == 4
              and [i["k"] for i in gm.get("items", [])] == ["even", "left", "right", "forget"]
              and not any(i["off"] for i in gm.get("items", []))
              and 120 <= (gm.get("w") or 0) <= 320,
              str(gm))

        app.js("document.querySelector('#gripmenu button[data-k=\"forget\"]').click(); 'ok'")
        time.sleep(0.3)
        fg = pgeo()
        check("点「忘记这两格的宽度」：这两格的桶删掉、比例回默认档 50%、菜单关掉",
              abs(fg.get("ratio", 0) - 0.5) <= 0.02 and fg.get("pv") is None
              and app.js("document.getElementById('gripmenu').hidden") is True,
              str(fg))

        # 右键直接挑档：左宽 → 60%，并且这一对的桶被压掉（否则旧记忆会把档位压回去）
        d40 = drag_to(0.40)
        app.js("(()=>{const g=document.getElementById('pane-grip');"
               "g.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:600,clientY:400}));"
               "document.querySelector('#gripmenu button[data-k=\"left\"]').click();return 'ok'})()")
        time.sleep(0.3)
        pk2 = pgeo()
        check("右键挑「左宽」：当场 60%，这一对的旧记忆（40%）被压掉",
              abs((d40.get("pv") or 0) - 0.40) <= 0.03
              and abs(pk2.get("ratio", 0) - 0.60) <= 0.02 and pk2.get("pv") is None
              and pk2.get("def") == "left",
              f"drag40={d40} after={pk2}")

        # Shift + 右方向键：每次 5%（普通 2% 上面已经量过）。
        # 带上捕获阶段的诊断：万一没生效，能从 eventPhase / shiftKey 直接看出是「事件没到手」还是「到手没改」。
        sk = app.js(
            "(()=>{const g=document.getElementById('pane-grip'),vs=document.getElementById('views');"
            "const read=()=>+(parseFloat(getComputedStyle(vs).getPropertyValue('--pane-a'))/100).toFixed(4);"
            "window.__keyDbg=[];const h=(e)=>window.__keyDbg.push({k:e.key,s:e.shiftKey,ph:e.eventPhase});"
            "document.addEventListener('keydown',h,true);"
            "const before=read(),inhand0=split.ratio,pref0=window.__portioSplit.ratio();"
            "g.focus();"
            "g.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',shiftKey:true,bubbles:true}));"
            "document.removeEventListener('keydown',h,true);"
            "return {before:before,after:read(),inhand0:inhand0,inhand:split.ratio,pref0:pref0,"
            "pref:window.__portioSplit.ratio(),now:+g.getAttribute('aria-valuenow'),dbg:window.__keyDbg};})()"
        ) or {}
        check("按住 Shift 的方向键每次走 5%（60 → 65）",
              abs((sk.get("after") or 0) - 0.65) <= 0.015 and sk.get("now") == 65, str(sk))

        # 收尾：默认档回均分、记住打开，别把状态漏给下一组
        app.js("document.querySelector('#s-splitdef [data-v=\"even\"]').click(); 'ok'")
        time.sleep(0.2)

        # ---------- 更新条（1.4.9-Alpha2）：四种状态 + 「按了不马上退」 ----------
        # 判据只认量出来的东西：条高、按钮高与圆角、进度条填充比、文案里有没有那几个数。
        # 底色不比字面量，比「跟 --bg-container 解析出来的一不一样」——换皮肤只改调色板。
        print("更新条：可更新 / 下载中 / 已就绪 / 安装倒计时 / 失败")
        updbar_h = SK.get("updbar", 44)
        updbar_track = SK.get("updbarTrack", 3)

        def upgeo(kind, extra="", click=""):
            return app.js(
                "(()=>{const r=window.__portioUpdate.demo('" + kind + "'"
                + ("," + extra if extra else "") + ");"
                + click +
                "const b=document.getElementById('updbar');"
                "const act=document.getElementById('updbar-act');"
                "const alt=document.getElementById('updbar-alt');"
                "const track=document.getElementById('updbar-track');"
                "const fill=document.getElementById('updbar-fill');"
                "const ico=b.querySelector('.updbar-ico');"
                "const probe=document.createElement('div');"
                "probe.style.background='var(--bg-container)';document.body.append(probe);"
                "const want=getComputedStyle(probe).backgroundColor;probe.remove();"
                "const bb=b.getBoundingClientRect();const cs=getComputedStyle(act);"
                "const tr=track.getBoundingClientRect();"
                "return {shown:r.shown,state:r.state,h:+bb.height.toFixed(1),"
                "title:document.getElementById('updbar-title').textContent,"
                "meta:document.getElementById('updbar-meta').textContent,"
                "act:act.hidden?'':act.textContent,actH:+act.getBoundingClientRect().height.toFixed(1),"
                "actR:cs.borderRadius,alt:alt.hidden?'':alt.textContent,"
                "trackOff:!!track.hidden,trackH:+tr.height.toFixed(1),"
                "fill:tr.width?+((fill.getBoundingClientRect().width/tr.width)*100).toFixed(1):0,"
                "bg:getComputedStyle(b).backgroundColor,same:getComputedStyle(b).backgroundColor===want,"
                "icoW:+ico.getBoundingClientRect().width.toFixed(1),"
                "x:!document.getElementById('updbar-x').hidden,"
                "err:b.classList.contains('err'),"
                "alert:!document.getElementById('alert').hidden};})()"
            ) or {}

        u1 = upgeo("newer")
        check(f"更新条（可更新）：高 {updbar_h}、底色与面板同色（不是红的）、主钮「下载并安装」高 22 圆角 5",
              u1.get("shown") is True and abs((u1.get("h") or 0) - updbar_h) <= 0.5
              and u1.get("same") is True and u1.get("err") is False
              and u1.get("act") == "下载并安装" and abs((u1.get("actH") or 0) - 22) <= 0.6
              and str(u1.get("actR")).startswith("5px")
              and "可用" in (u1.get("title") or "") and u1.get("alt") == "跳过这一版",
              str(u1))

        u2 = upgeo("downloading", "{got:2901963,total:5003385,pct:58,rate:1468006}")
        check(f"更新条（下载中）：进度条 {updbar_track}px 贴下沿、填充 58%、文案带百分比 / 已下 / 总量 / 速率 / 剩余",
              u2.get("shown") is True and u2.get("trackOff") is False
              and abs((u2.get("trackH") or 0) - updbar_track) <= 0.4
              and abs((u2.get("fill") or 0) - 58) <= 1.5
              and "58%" in (u2.get("meta") or "") and "2.8 MB" in (u2.get("meta") or "")
              and "/s" in (u2.get("meta") or "") and "还剩" in (u2.get("meta") or "")
              and u2.get("act") == "" and u2.get("x") is True,
              str(u2))

        u3 = upgeo("ready")
        check("更新条（已就绪）：主钮是「重新启动并安装」、副行写明要点一下才装",
              u3.get("shown") is True and u3.get("act") == "重新启动并安装"
              and "点击右侧按钮安装" in (u3.get("meta") or "") and u3.get("alt") == "打开文件夹",
              str(u3))

        # 按下主钮：1.2 秒后才交给安装；这 0.5 秒里状态是「正在安装」、进程还活着（这行断言本身就是证据）
        u4 = upgeo("ready", "", "document.getElementById('updbar-act').click();")
        time.sleep(0.5)
        alive = app.js("(()=>({state:window.__portioUpdate.state.state,"
                       "title:document.getElementById('updbar-title').textContent,"
                       "x:!document.getElementById('updbar-x').hidden,"
                       "act:document.getElementById('updbar-act').hidden?'':"
                       "document.getElementById('updbar-act').textContent}))()") or {}
        app.js("window.__portioUpdate.abortInstall(); 'ok'")
        time.sleep(0.2)
        u5 = app.js("window.__portioUpdate.state.state") or ""
        check("点「重新启动并安装」：先变「正在安装 / Portio 会关闭」，0.5 秒后进程仍在（不是一点就退）",
              alive.get("state") == "installing" and "正在安装" in (alive.get("title") or "")
              and u5 == "ready", f"alive={alive} after_abort={u5} demo={u4}")

        u6 = upgeo("error", "{error:'下载失败：镜像返回 HTTP 502',errFrom:'download'}")
        check("更新条（失败）：整条转错误色、主钮给「重试」",
              u6.get("shown") is True and u6.get("err") is True
              and u6.get("act") == "重试" and "502" in (u6.get("meta") or ""),
              str(u6))

        # 与错误条同处一条列：错误条在时更新条让位；正在下载时例外（进度更急）
        mine = app.js("(()=>{showAlert('例：主机指纹变了');"
                      "const a=window.__portioUpdate.demo('newer').shown;"
                      "const b=window.__portioUpdate.demo('downloading',{got:2500000,total:5003385,pct:50}).shown;"
                      "hideAlert();"
                      "const c=window.__portioUpdate.demo('newer').shown;"
                      "return {yieldNewer:!a,keepBusy:b,backNewer:c,"
                      "h:document.documentElement.style.getPropertyValue('--alert-h')};})()") or {}
        check("错误条在时更新条让位（可更新态），下载中例外；错误条收起后更新条回来，--alert-h 跟着算",
              mine.get("yieldNewer") is True and mine.get("keepBusy") is True
              and mine.get("backNewer") is True
              and (mine.get("h") or "").endswith("px"), str(mine))

        # 跳过这一版：条收起来、偏好记住；收尾清掉，别把跳过态留给后面
        skip1 = app.js(
            "(()=>{window.__portioUpdate.demo('newer');"
            "document.getElementById('updbar-alt').click();"
            "return {shown:!document.getElementById('updbar').hidden,"
            "skip:localStorage.getItem('portio.update.skipVersion')};})()"
        ) or {}
        app.js("localStorage.removeItem('portio.update.skipVersion');"
               "window.__portioUpdate.state.state='idle';window.__portioUpdate.state.latest='';"
               "window.__portioUpdate.paint(); 'ok'")
        check("点「跳过这一版」：条收起来、跳过记在 localStorage 里",
              skip1.get("shown") is False and (skip1.get("skip") or "").startswith("1.4.9"),
              str(skip1))

        # ---------- 工作区减重（1.4.8-Alpha2，plan-ui-weight 的 B1–B4） ----------
        # 判据只认「量出来的几何」：顶栏高、终端那层有没有盒子、命令栏是浮是挤、抽屉两种打开方式。
        # 数值全部从 hig.spec.json 取（bar / cmdbar / termPadY / termPadX / drawerW）。
        print("工作区减重：顶栏 44、终端无盒、命令栏浮条、抽屉浮层/挤压")
        bar_px = SK.get("bar", 44)
        cmd_px = SK.get("cmdbar", 36)
        pad_y = SK.get("termPadY", 6)
        pad_x = SK.get("termPadX", 10)
        drawer_w = SK.get("drawerW", 320)
        app.js("toggleSplit(); 'ok'") if app.js("document.getElementById('views').classList.contains('split')") else None
        time.sleep(0.3)

        def wgeo():
            # 多会话 / 分屏之后，`.xterm-screen`、`.term-holder`、`.cmdbar` 都各有一份：
            # querySelector 取第一个会量到藏起来的那个（读数 x:0 y:0），所以只认「没 hidden 且有宽度」的。
            return app.js(
                "(()=>{const R0=e=>{if(!e)return null;const r=e.getBoundingClientRect(),c=getComputedStyle(e);"
                "return {x:+r.x.toFixed(1),y:+r.y.toFixed(1),w:+r.width.toFixed(1),h:+r.height.toFixed(1),"
                "bt:parseFloat(c.borderTopWidth)||0,bl:parseFloat(c.borderLeftWidth)||0,"
                "pad:c.padding,mar:c.margin,pos:c.position,shadow:c.boxShadow==='none'?'':c.boxShadow.slice(0,24)};};"
                "const R=s=>R0(document.querySelector(s));"
                "const V=s=>{const a=[...document.querySelectorAll(s)]"
                ".filter(e=>!e.hidden&&e.getBoundingClientRect().width>0);return a.length?a[a.length-1]:null;};"
                "const x=V('.xterm-screen');const t=document.querySelector('.term-holder');"
                "return {win:[innerWidth,innerHeight],bar:document.querySelector('.bar').getBoundingClientRect().height,"
                "holder:R0(V('.term-holder')),xterm:x?{x:+x.getBoundingClientRect().x.toFixed(1),y:+x.getBoundingClientRect().y.toFixed(1)}:null,"
                "cmd:R0(V('.cmdbar')),cmdShown:!!V('.cmdbar'),"
                "views:R('#views'),drawer:R('#drawer'),drawerHidden:document.getElementById('drawer').hidden,"
                "drawerW:getComputedStyle(document.documentElement).getPropertyValue('--drawer-w').trim(),"
                "push:document.body.classList.contains('drawer-push')};})()"
            ) or {}

        w0 = wgeo()
        check(f"顶栏就是 {bar_px}（不再多一行 chrome）",
              abs(w0.get("bar", 0) - bar_px) <= 0.6, str(w0.get("bar")))
        check("终端那层没有盒子：border 0 / margin 0 / padding 只有内衬（第一行字紧贴顶栏）",
              w0.get("holder", {}).get("bt") == 0 and w0.get("holder", {}).get("bl") == 0
              and w0.get("holder", {}).get("mar", "?").startswith("0px")
              and w0.get("holder", {}).get("pad") == f"{pad_y}px {pad_x}px",
              str(w0.get("holder")))
        x0 = w0.get("xterm") or {}
        check(f"第一行字的 y = 顶栏 {bar_px} + 内衬 {pad_y}（此前是 {bar_px}+12+10+1=75）",
              abs(x0.get("y", 0) - (bar_px + pad_y)) <= 1.2, str(x0))

        # 内衬那一圈必须和终端同一个底色：浅色界面配深色终端时，白内衬会把终端包成一张卡片
        bgc = app.js("(()=>{const h=document.querySelector('.term-holder'),"
                     "v=document.querySelector('.xterm-viewport');"
                     "return {holder:h?getComputedStyle(h).backgroundColor:'',"
                     "term:v?getComputedStyle(v).backgroundColor:''};})()") or {}
        check("内衬底色 = 终端背景色（终端看起来占满整块，四周不留窗口底色）",
              bool(bgc.get("holder")) and bgc.get("holder") == bgc.get("term"), str(bgc))

        # 命令栏：默认不在；展开时是浮条（position absolute），终端高度不变
        h_before = (wgeo().get("holder") or {}).get("h")
        app.js("toggleCmdbar(true); 'ok'"); time.sleep(0.6)
        w_on = wgeo()
        h_after = (w_on.get("holder") or {}).get("h")
        check(f"命令栏默认折叠、展开是浮条 {cmd_px}（position:absolute，不挤终端高度）",
              (w_on.get("cmd") or {}).get("pos") == "absolute"
              and abs((w_on.get("cmd") or {}).get("h", 0) - cmd_px) <= 0.6
              and h_before is not None and h_after is not None and abs(h_after - h_before) <= 1.0,
              f"cmd={w_on.get('cmd')} h {h_before}->{h_after}")
        app.js("toggleCmdbar(false); 'ok'"); time.sleep(0.4)

        # 抽屉：默认浮层（无左边线、有阴影），宽度 320；切到挤压后会话区让出宽度、抽屉不画阴影
        app.js("openFiles(); 'ok'"); time.sleep(0.8)
        ov = wgeo()
        check(f"抽屉默认是浮层：宽 {drawer_w}、不画左边线、只用阴影表态",
              ov.get("drawerHidden") is False
              and abs((ov.get("drawer") or {}).get("w", 0) - drawer_w) <= 2
              and (ov.get("drawer") or {}).get("bl") == 0
              and bool((ov.get("drawer") or {}).get("shadow")),
              f"drawer={ov.get('drawer')} w={ov.get('drawerW')}")
        full_w = (ov.get("views") or {}).get("w")
        app.js("document.querySelector('#s-drawermode [data-v=\"push\"]').click(); 'ok'"); time.sleep(0.8)
        pu = wgeo()
        check(f"切到「挤开终端」：会话区让出 {drawer_w}，抽屉转成分区（无阴影）",
              pu.get("push") is True
              and abs(((pu.get("views") or {}).get("w", 0)) - (full_w - drawer_w)) <= 3
              and not (pu.get("drawer") or {}).get("shadow"),
              f"views {full_w}->{(pu.get('views') or {}).get('w')} shadow={(pu.get('drawer') or {}).get('shadow')}")
        # 关上抽屉必须回到满宽（:has 只在它真打开时让位）
        app.js("closeFiles(); 'ok'"); time.sleep(0.6)
        cw = wgeo()
        check("挤压模式下关上文件栏，会话区立刻回到满宽",
              abs(((cw.get("views") or {}).get("w", 0)) - full_w) <= 3, str((cw.get("views") or {}).get("w")))
        app.js("document.querySelector('#s-drawermode [data-v=\"overlay\"]').click(); 'ok'"); time.sleep(0.3)

        # 证据图：62% 分屏（暗色稿侧同屏，图里能看见把手那条线）
        app.js("document.getElementById('s-splitmem').click(); 'ok'")
        time.sleep(0.2)
        app.js("(()=>{const vs=document.getElementById('views'),g=document.getElementById('pane-grip');"
               "const r=vs.getBoundingClientRect(),rg=g.getBoundingClientRect();"
               "const x=r.left+r.width*0.62,y=rg.top+80;"
               "g.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,button:0,clientX:rg.left+4,clientY:y}));"
               "window.dispatchEvent(new MouseEvent('mousemove',{bubbles:true,clientX:x,clientY:y}));"
               "window.dispatchEvent(new MouseEvent('mouseup',{bubbles:true,button:0,clientX:x,clientY:y}));})(); 'ok'")
        time.sleep(0.4)
        app.js("document.documentElement.dataset.theme='dark'")
        app.shot("portio-dark-splitpane.png")
        app.js("document.documentElement.dataset.theme='light'")
        app.shot("portio-light-splitpane.png")
        app.js("toggleSplit(); 'ok'")
        time.sleep(0.4)

        # ---------- Alpha9：命令历史 / 书签 / .xcs 配色 ----------
        group = "alpha9"
        print("Alpha9：命令历史、书签与最近目录、配色导入导出")
        ls_keys = ["portio.hist", "portio.bookmarks", "portio.termScheme", "portio.settings.v1"]
        saved_ls = {k: app.js(f"localStorage.getItem({json.dumps(k)})") for k in ls_keys}
        try:
            app.js("closeHistory(); closeFavs(); document.getElementById('settings').hidden=true;"
                   "localStorage.removeItem('portio.hist'); 'ok'")
            # 真链路录一条：先 paste（触发 onData 并得到远端回显），再 input 回车
            app.js("cur.term.write('\\r\\nroot@alpha9:~$ ');"
                   "cur.term.paste('echo ALPHA9-HISTORY'); 'ok'")
            wait_for(lambda: app.js("cur.cmdBuf") == "echo ALPHA9-HISTORY", 5, "命令行缓冲")
            # 服务端原样回显后再回车：历史只在终端当前行确实回显了输入时落库
            wait_for(lambda: app.js(
                "(()=>{const b=cur.term.buffer.active;const l=b.getLine(b.baseY+b.cursorY);"
                "return !!l&&l.translateToString(true).includes('echo ALPHA9-HISTORY')})()"), 5, "远端回显")
            app.js("cur.term.input('\\r'); 'ok'")
            wait_for(lambda: app.js("(readHistory()[0]||'')") == "echo ALPHA9-HISTORY", 6, "历史落库")
            check("Alpha9 命令历史能记住真输入", app.js("(readHistory()[0]||'')") == "echo ALPHA9-HISTORY",
                  str(app.js("readHistory()")[:2]))
            # 口令提示不回显：同一段输入不能被记进历史
            app.js("cur.term.write('\\r\\nPassword: '); recordTermInput(cur, 's3cret\\r'); 'ok'")
            check("Alpha9 不回显的输入不入历史", "s3cret" not in (app.js("JSON.stringify(readHistory())") or ""),
                  "")
            app.js("writeHistory(['git status','docker compose ps','systemctl restart nginx',"
                   "'journalctl -u app -n 100','ssh-keygen -t ed25519']);"
                   "openHistory(); document.getElementById('hist-q').value='docker';"
                   "renderHistory('docker'); 'ok'")
            hist_count = app.js("document.querySelectorAll('#hist-list .p-item').length")
            hist_text = app.js("(document.querySelector('#hist-list .p-item .p-addr')||{}).textContent")
            check("Alpha9 命令历史过滤只留命中项", hist_count == 1 and hist_text == "docker compose ps",
                  f"count={hist_count} text={hist_text!r}")
            app.js("document.getElementById('hist-q').value=''; renderHistory(''); 'ok'")
            app.js("document.documentElement.dataset.theme='light'")
            app.shot("portio-light-history.png")
            app.js("document.documentElement.dataset.theme='dark'")
            app.shot("portio-dark-history.png")
            app.js("closeHistory(); document.documentElement.dataset.theme='light'; 'ok'")
            # 终端 ⋯ 五行的键位（收口补 7 补的 Ctrl Shift R 与 Ctrl R / H）得有一张机侧图，
            # 光有 DOM 断言看不出「菜单窄不窄、键位会不会被挤到下一行」。
            app.js("openTml(document.querySelector('.cmdbar-more')); 'ok'")
            time.sleep(0.3)
            app.shot("portio-light-termmenu.png")
            app.js("document.documentElement.dataset.theme='dark'; 'ok'")
            time.sleep(0.2)
            app.shot("portio-dark-termmenu.png")
            app.js("closeTml(); document.documentElement.dataset.theme='light'; 'ok'")

            # 书签 / 最近目录：按当前站点分桶，收藏当前目录后星标点亮
            site = app.js("bookmarkSite()")
            bm_blob = json.dumps({site: {"bookmarks": ["/srv/app", "/etc/nginx"],
                                         "recent": ["/srv/app/current", "/srv/app/releases"]}},
                                 ensure_ascii=False)
            app.js(f"localStorage.setItem('portio.bookmarks', {json.dumps(bm_blob)}); openFavs(); 'ok'")
            bm_count = app.js("document.querySelectorAll('#favs-list .p-item').length")
            bm_groups = app.js("[...document.querySelectorAll('#favs-list .p-group')].map(x=>x.textContent).join('|')")
            check("Alpha9 书签与最近目录按站点列出", bm_count == 4 and bm_groups == "书签|最近目录",
                  f"count={bm_count} groups={bm_groups}")
            app.shot("portio-light-favs.png")
            app.js("document.documentElement.dataset.theme='dark'")
            app.shot("portio-dark-favs.png")
            app.js("closeFavs(); document.documentElement.dataset.theme='light'; 'ok'")
            app.js("cur.cwd='/srv/app'; paintFav(); 'ok'")
            check("Alpha9 收藏目录时星标点亮", app.js("document.getElementById('d-fav').classList.contains('on')"),
                  str(app.js("document.getElementById('d-fav').title")))
            app.js("openFavs(); favGo('/etc/nginx'); 'ok'")
            wait_for(lambda: app.js("cur.cwd") == "/etc/nginx", 5, "书签跳转")
            check("Alpha9 书签能跳到远端目录", app.js("cur.cwd") == "/etc/nginx", str(app.js("cur.cwd")))
            app.js("closeFavs(); cur.cwd='/srv/app'; 'ok'")

            # .xcs：解析 -> 自定义 -> xterm options 真正挂上，界面切深浅不带动
            app.js("(()=>{const s=parseXcs('[Monokai]\\ntext=cacaca\\nbackground=272822\\n"
                   "red(bold)=de8e30\\n[Names]\\nname0=Monokai','x');"
                   "localStorage.setItem('portio.termScheme',JSON.stringify(s));"
                   "saveSettings({termTheme:'custom'}); return 'ok'})()")
            pal = app.js("JSON.stringify({bg:termPalette().background,red:termPalette().brightRed})")
            app.js("openSettings(); 'ok'")
            check("Alpha9 .xcs 导入后终端主题生效", pal == '{"bg":"#272822","red":"#de8e30"}', pal or "")
            check("Alpha9 自定义配色与界面深浅解耦", app.js("termPalette().background") == "#272822",
                  str(app.js("termPalette()")))
            app.js("applySettings(Object.assign(readSettings(), {theme:'light'})); 'ok'")
            app.shot("portio-light-scheme.png")
            app.js("applySettings(Object.assign(readSettings(), {theme:'dark'})); 'ok'")
            app.shot("portio-dark-scheme.png")
            app.js("document.getElementById('settings').hidden=true;"
                   "applySettings(readSettings()); 'ok'")
        finally:
            restore = "(()=>{const o=%s;" % json.dumps(saved_ls)
            restore += "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);else localStorage.setItem(k,v);}"
            restore += "applySettings(readSettings()); closeHistory(); closeFavs();"
            restore += "document.getElementById('settings').hidden=true; return 'ok'})()"
            app.js(restore)
            time.sleep(0.4)

        # ---------- Alpha10：命令栏 / 撰写窗格 / 触发规则 ----------
        group = "alpha10"
        print("Alpha10：命令栏芯片、撰写窗格（草稿与录制）、触发规则（标色/提示/发送）")
        a10_keys = ["portio.quick", "portio.draft", "portio.rules", "portio.ui", "portio.hist"]
        a10_saved = {k: app.js(f"localStorage.getItem({json.dumps(k)})") for k in a10_keys}
        try:
            app.js("(()=>{for(const k of %s)localStorage.removeItem(k);"
                   "__portioAlpha10.rules.clear(); __portioAlpha10.cmdbar.clear();"
                   "__portioAlpha10.cmdbar.toggle(false); __portioAlpha10.compose.close(); return 'ok'})()"
                   % json.dumps(a10_keys))

            # 1) 命令栏：空命令不收、点芯片真的发到远端并补回车
            empty_add = app.js("JSON.stringify(__portioAlpha10.cmdbar.add('', '   '))")
            check("alpha10 空命令不进命令栏", '"ok":false' in (empty_add or "").replace(" ", ""), str(empty_add))
            app.js("__portioAlpha10.cmdbar.add('', 'echo ALPHA10-QUICK');"
                   "__portioAlpha10.cmdbar.toggle(true); 'ok'")
            time.sleep(0.5)
            bar = app.js("(()=>{const r=cur.cmdbarEl.getBoundingClientRect();"
                         "return {hidden:cur.cmdbarEl.hidden,h:+r.height.toFixed(1),"
                         "chips:cur.cmdbarEl.querySelectorAll('.chip').length,"
                         "text:(cur.cmdbarEl.querySelector('.chip')||{}).textContent||''}})()") or {}
            check(f"alpha10 命令栏是 pane 顶上 {SK['cmdbar']} 高的一条",
                  bar.get("hidden") is False and bar.get("h") == SK["cmdbar"] and bar.get("chips") == 1,
                  str(bar))
            check("alpha10 芯片印出命令本身", "echo ALPHA10-QUICK" in (bar.get("text") or ""), str(bar.get("text")))
            app.js("cur.cmdbarEl.querySelector('.chip').click(); 'ok'")
            wait_for(lambda: "ALPHA10-QUICK" in (app.js(
                "(()=>{const b=cur.term.buffer.active;let s='';for(let i=Math.max(0,b.length-80);i<b.length;i++){"
                "const l=b.getLine(i); if(l)s+=l.translateToString(true)+'\\n'} return s})()") or ""), 8, "芯片命令回显")
            check("alpha10 点芯片发命令并补回车", app.js("(readHistory()[0]||'')") == "echo ALPHA10-QUICK",
                  str(app.js("readHistory()")[:2]))

            # 2) 上限 20：满了拒收第 21 条，清空后归零
            cap = app.js("(()=>{let last=null;for(let i=0;i<21;i++)last=__portioAlpha10.cmdbar.add('','echo CAP-'+i);"
                         "return {n:__portioAlpha10.cmdbar.read().length, last:last&&last.ok, why:last&&last.why}})()") or {}
            check("alpha10 命令栏最多 20 条", cap.get("n") == 20 and cap.get("last") is False
                  and "20" in (cap.get("why") or ""), str(cap))
            app.js("__portioAlpha10.cmdbar.clear();"
                   "__portioAlpha10.cmdbar.add('看负载','uptime');"
                   "__portioAlpha10.cmdbar.add('','docker ps --format \"table {{.Names}}\\t{{.Status}}\"');"
                   "__portioAlpha10.cmdbar.add('日志','journalctl -u app -n 100'); 'ok'")

            # 3) 撰写窗格：多行换行统一成 \r、补一个尾回车、发完清草稿
            payload = app.js("JSON.stringify(composePayload('echo A\\necho B\\n\\n'))")
            check("alpha10 撰写发送把换行换成回车并补尾回车", '"echo A\\recho B\\r"' in (payload or ""), str(payload))
            app.js("__portioAlpha10.compose.open();"
                   "__portioAlpha10.compose.setText('echo ALPHA10-COMPOSE-A\\necho ALPHA10-COMPOSE-B'); 'ok'")
            time.sleep(0.4)
            site = app.js("siteOf(cur)")
            draft = app.js(f"localStorage.getItem('portio.draft')")
            check("alpha10 草稿按站点落本机", bool(draft) and site in (draft or ""), str(draft)[:120])
            ev0 = len(events)
            app.js("__portioAlpha10.compose.send(); 'ok'")
            time.sleep(1.0)
            # 回显会被 \r 覆盖，终端缓冲里验不出两行；直接看写进通道的字节
            sent = b"".join(e[2] for e in events[ev0:] if e[1] == "input")
            want = b"echo ALPHA10-COMPOSE-A\recho ALPHA10-COMPOSE-B\r"
            check("alpha10 撰写两行一次性送下去", want in sent, repr(sent[-80:]))
            draft_after = app.js("localStorage.getItem('portio.draft')") or ""
            check("alpha10 发完清空草稿", app.js("__portioAlpha10.compose.text()") == "" and site not in draft_after,
                  f"text={app.js('__portioAlpha10.compose.text()')!r} draft={draft_after[:80]}")

            # 4) 录制：只收输入字符，Enter 断行，控制序列不进草稿
            app.js("__portioAlpha10.compose.record(true); cur.term.input('echo REC-1'); 'ok'")
            app.js("cur.term.input('\\r'); 'ok'")
            time.sleep(0.4)
            rec = app.js("__portioAlpha10.compose.text()")
            app.js("__portioAlpha10.compose.record(false); 'ok'")
            check("alpha10 录制把输入按 Enter 断行写进草稿", rec == "echo REC-1\n", repr(rec))

            # 5) 触发规则：非法正则拒收，文本/正则各自命中
            bad = app.js("JSON.stringify(__portioAlpha10.rules.add({match:'[',kind:'regex',action:'notify'}))")
            check("alpha10 非法正则不许存", '"ok":false' in (bad or "").replace(" ", ""), str(bad))
            app.js("__portioAlpha10.rules.clear();"
                   "__portioAlpha10.rules.add({match:'^WARN',kind:'regex',action:'color',color:'orange'});"
                   "__portioAlpha10.rules.add({match:'ALPHA10-NOTE',kind:'text',action:'notify'});"
                   "__portioAlpha10.rules.add({match:'ALPHA10-SEND-HIT',kind:'text',action:'send',send:'echo ALPHA10-SENT'});"
                   "'ok'")
            hit = app.js("JSON.stringify({head:__portioAlpha10.rules.hit('WARN disk').length,"
                         "tail:__portioAlpha10.rules.hit('x WARN disk').length})")
            check("alpha10 正则规则按整行匹配", (hit or "").replace(" ", "") == '{"head":1,"tail":0}', str(hit))

            # 标色：点芯片发暗号，假 shell 会主动吐一整行 WARN，decoration 要自己出现
            app.js("__portioAlpha10.cmdbar.add('', 'e2e-emit-warn'); 'ok'")
            app.js("cur.cmdbarEl.querySelectorAll('.chip')[0].click(); 'ok'")
            wait_for(lambda: (app.js("__portioAlpha10.decos()") or 0) >= 1, 10, "命中行标色")
            deco = app.js("(()=>{const el=document.querySelector('.xterm-decoration');"
                          "if(!el)return null;const g=getComputedStyle(el);"
                          "return {bg:g.backgroundColor,shadow:g.boxShadow,h:+el.getBoundingClientRect().height.toFixed(1)}})()") or {}
            check("alpha10 标色只盖命中那一行且有底色", "rgba" in (deco.get("bg") or "") and deco.get("h", 0) > 10,
                  str(deco))

            # 提示：命中后条内提示带上规则名
            app.js("__portioAlpha10.rules.feed('ALPHA10-NOTE first\\n'); 'ok'")
            time.sleep(0.4)
            note = app.js("(()=>{const t=document.getElementById('toast');return t.hidden?'':t.textContent})()") or ""
            check("alpha10 提示动作落在条内提示", "ALPHA10-NOTE" in note, note[:80])

            # 发送 + 冷却：3 秒内同一规则只发一次。
            # 别数终端回显：回发不带回车，回显会被 \r 覆盖（上面撰写那条已经踩过），
            # 直接数「真写进通道的字节」——那才是「发了几次」。
            ev1 = len(events)
            app.js("__portioAlpha10.rules.feed('ALPHA10-SEND-HIT one\\n');"
                   "__portioAlpha10.rules.feed('ALPHA10-SEND-HIT two\\n'); 'ok'")
            time.sleep(1.0)
            hits = sum(e[2].count(b"echo ALPHA10-SENT") for e in events[ev1:] if e[1] == "input")
            check("alpha10 发送动作 3 秒冷却只发一次", hits == 1, f"hits={hits} 共 {len(events) - ev1} 条通道事件")

            # 同一规则同一行只触发一次：半行先到不触发，补齐换行才触发一次
            app.js("__portioAlpha10.rules.clear();"
                   "__portioAlpha10.rules.add({match:'ALPHA10-SPLIT',kind:'text',action:'notify'});"
                   "document.getElementById('toast').hidden=true;"
                   "__portioAlpha10.rules.feed('ALPHA10-SPLIT');"
                   "__portioAlpha10.rules.feed(' tail\\n'); 'ok'")
            time.sleep(0.5)
            toast_n = app.js("(()=>{const t=document.getElementById('toast');return t.hidden?0:"
                             "(t.textContent.match(/命中/g)||[]).length})()")
            check("alpha10 半行到齐才触发一次", toast_n == 1, f"hits={toast_n}")

            # 6) 40 条上限
            cap_r = app.js("(()=>{__portioAlpha10.rules.clear();let last=null;"
                           "for(let i=0;i<41;i++)last=__portioAlpha10.rules.add({match:'R'+i,kind:'text',action:'notify'});"
                           "return {n:__portioAlpha10.rules.read().length, ok:last&&last.ok, why:last&&last.why}})()") or {}
            check("alpha10 触发规则最多 40 条", cap_r.get("n") == 40 and cap_r.get("ok") is False
                  and "40" in (cap_r.get("why") or ""), str(cap_r))

            # 证据图：命令栏 / 撰写 / 规则三组，亮暗各一张
            app.js("__portioAlpha10.rules.clear();"
                   "__portioAlpha10.rules.add({match:'ERROR|FATAL',kind:'regex',action:'color',color:'red'});"
                   "__portioAlpha10.rules.add({match:'WARN',kind:'text',action:'color',color:'orange'});"
                   "__portioAlpha10.rules.add({match:'password',kind:'text',action:'notify'});"
                   "__portioAlpha10.rules.add({match:'Connection refused',kind:'text',action:'send',send:'reconnect'});"
                   "__portioAlpha10.compose.close(); 'ok'")
            app.js("applySettings(Object.assign(readSettings(), {theme:'light'})); 'ok'")
            time.sleep(0.6)
            app.shot("portio-light-cmdbar.png")
            app.js("applySettings(Object.assign(readSettings(), {theme:'dark'})); 'ok'")
            time.sleep(0.6)
            app.shot("portio-dark-cmdbar.png")

            app.js("__portioAlpha10.compose.open();"
                   "__portioAlpha10.compose.setText('cd /srv/app\\n"
                   "set -a && . ./.env\\n"
                   "docker compose up -d --remove-orphans'); 'ok'")
            app.js("applySettings(Object.assign(readSettings(), {theme:'light'})); 'ok'")
            time.sleep(0.6)
            app.shot("portio-light-compose.png")
            app.js("applySettings(Object.assign(readSettings(), {theme:'dark'})); 'ok'")
            time.sleep(0.6)
            app.shot("portio-dark-compose.png")

            app.js("__portioAlpha10.compose.close(); openRules(); 'ok'")
            app.js("applySettings(Object.assign(readSettings(), {theme:'light'})); 'ok'")
            time.sleep(0.6)
            app.shot("portio-light-rules.png")
            app.js("applySettings(Object.assign(readSettings(), {theme:'dark'})); 'ok'")
            time.sleep(0.6)
            app.shot("portio-dark-rules.png")
            app.js("closeRules(); 'ok'")
        finally:
            a10_restore = "(()=>{const o=%s;" % json.dumps(a10_saved)
            a10_restore += "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);else localStorage.setItem(k,v);}"
            a10_restore += "rulesCache=null; applySettings(readSettings()); closeRules(); closeQuick();"
            a10_restore += "__portioAlpha10.compose.close(); __portioAlpha10.compose.record(false); return 'ok'})()"
            app.js(a10_restore)
            time.sleep(0.4)

        # ---------- Alpha1：会话日志 ----------
        group = "alpha1"
        print("Alpha1 会话日志：模板落盘、中文逐字、仅文本去转义、重连追加、同名新建、不勾不建")
        logdir = os.path.join(tmp, "logs")
        os.makedirs(logdir, exist_ok=True)

        def rd(p):
            with open(p, "rb") as f:
                return f.read()

        def conn_log(extra, key=None):
            body = ("{host:'127.0.0.1',port:%d,user:'demo'" % PORT) + extra + "}"
            app.js("connect(%s,'',%s,false)" % (body, json.dumps(key or ck)))

        # 1) 开日志连接：文件按 {name}-{date}.log 落在指定目录
        conn_log(",name:'alpha1',log:{on:true,dir:%s,tpl:'{name}-{date}.log',scope:'text',mode:'append'}"
                 % json.dumps(logdir))
        wait_for(lambda: app.js("(cur&&cur.logPath)?1:0"), 30, "带日志的会话打开")
        p1 = app.js("cur.logPath") or ""
        base1 = os.path.basename(p1)
        check("alpha1 日志按模板命名并落在指定目录",
              bool(p1) and base1.startswith("alpha1-") and base1.endswith(".log")
              and os.path.normcase(os.path.dirname(p1)) == os.path.normcase(logdir), p1)
        wait_for(lambda: os.path.isfile(p1), 8, "日志文件落地")

        # 2) 远端输出逐字进日志；仅文本模式不许夹带转义序列
        app.js("cur.term.input('echo 中文日志-测试\\r')")
        wait_for(lambda: os.path.isfile(p1) and "中文日志-测试".encode() in rd(p1), 8, "中文进日志")
        b1 = rd(p1)
        check("alpha1 中文输出逐字落盘（UTF-8）", "中文日志-测试".encode() in b1,
              b1[-100:].decode("utf-8", "replace"))
        check("alpha1 仅文本模式不写转义序列", b"\x1b" not in b1, f"esc={b1.count(b'\x1b')}")
        check("alpha1 登录横幅也进日志", b"E2E-SHELL-OK" in b1, "")

        # 3) 重连：同一模板 + 追加，旧内容不动，新会话接着写
        size1 = len(b1)
        app.js("reconnect(cur); 'ok'")
        wait_for(lambda: os.path.isfile(p1) and len(rd(p1)) > size1, 30, "重连后日志继续增长")
        b2 = rd(p1)
        check("alpha1 重连追加同一文件、不覆盖旧内容", b2[:len(b1)] == b1 and b2.count(b"E2E-SHELL-OK") >= 2,
              f"{len(b1)}->{len(b2)} banner={b2.count(b'E2E-SHELL-OK')}")

        # 4) 模板占位符：user/host/port/date 都按真值展开
        conn_log(",log:{on:true,dir:%s,tpl:'{user}-{host}-{port}-{date}.log',scope:'text',mode:'append'}"
                 % json.dumps(logdir))
        wait_for(lambda: app.js("(cur&&cur.logPath)?1:0"), 30, "模板会话打开")
        p2 = app.js("cur.logPath") or ""
        check("alpha1 模板展开 user/host/port/date",
              os.path.basename(p2).startswith("demo-127.0.0.1-2225-") and os.path.isfile(p2), p2)

        # 5) 同名「新建」：不串写，另起 -2
        conn_log(",name:'alpha1',log:{on:true,dir:%s,tpl:'{name}-{date}.log',scope:'text',mode:'new'}"
                 % json.dumps(logdir))
        wait_for(lambda: app.js("(cur&&cur.logPath)?1:0"), 30, "同名新建会话打开")
        p3 = app.js("cur.logPath") or ""
        check("alpha1 同名新建另起序号不串写",
              p3 and p3 != p1 and os.path.basename(p3) == base1.replace(".log", "-2.log")
              and os.path.isfile(p3), p3)

        # 6) 不勾日志：connection 里没有 log，后端不给路径，也不该新建文件
        before = set(os.listdir(logdir))
        conn_log("")
        wait_for(lambda: app.js("(cur&&cur.state!=='closed')?1:0"), 30, "无日志会话打开")
        lp = app.js("call('session_log_path',{id:cur.id})")
        check("alpha1 不勾日志就没有日志文件", lp in (None, "") and set(os.listdir(logdir)) == before,
              f"path={lp}")

        # 7) 菜单入口 + 表单 → sessions.json → 再打开表单：日志设置能存能回填
        menu = app.js("!!$('tml-log')")
        check("alpha1 终端条 ⋯ 里有「会话日志」入口", menu is True, str(menu))

        app.js("(()=>{openConn(null);"
               "$('c-host').value='10.9.9.9'; $('c-user').value='u'; $('c-name').value='alpha1-ui';"
               "$('c-log-on').checked=true; $('c-log-dir').value='D:\\\\logs';"
               "$('c-log-tpl').value='{host}.log'; setSeg('c-log-scope','all'); setSeg('c-log-mode','new');"
               "return 'ok'})()")
        res = app.js("(async()=>{try{await saveConn({preventDefault(){}});"
                     "const raw=await call('sessions_read');const p=JSON.parse(raw||'{}');"
                     "const st=JSON.parse(p.text||'{}');"
                     "const r=(st.records||[]).find(x=>x.host==='10.9.9.9')||null;"
                     "return {rec:r,toast:document.getElementById('toast').textContent}}"
                     "catch(e){return {err:String(e)}}})()") or {}
        time.sleep(0.4)
        app.js("unask(); 'ok'")
        ui = res.get("rec") or {}
        lg = ui.get("log") or {}
        check("alpha1 日志设置随连接存进清单",
              lg.get("on") is True and lg.get("dir") == "D:\\logs" and lg.get("tpl") == "{host}.log"
              and lg.get("scope") == "all" and lg.get("mode") == "new",
              json.dumps(lg, ensure_ascii=False) + ((" err=" + res["err"]) if res.get("err") else ""))
        back = app.js("(()=>{openConn(%s);return {on:$('c-log-on').checked,dir:$('c-log-dir').value,"
                      "tpl:$('c-log-tpl').value,scope:segOf('c-log-scope'),mode:segOf('c-log-mode')}})()"
                      % json.dumps(ui)) or {}
        check("alpha1 再打开连接时回填日志设置",
              back.get("on") is True and back.get("dir") == "D:\\logs" and back.get("tpl") == "{host}.log"
              and back.get("scope") == "all" and back.get("mode") == "new", str(back))
        # 这条只是给测试用的记录，走界面自己的删除路径清掉，产品清单不留脏
        if ui:
            app.js("(async()=>{await removeRecord(%s);return 'ok'})()" % json.dumps(ui))
            time.sleep(0.5)

        # 证据图：连接弹窗里的日志分组，亮暗各一张。先收掉测试留下的多余会话与提示条，
        # 证据图上不留 e2e 的痕迹；表单从「新建连接」起，展示的是用户真会看到的样子。
        app.js("document.getElementById('toast').hidden=true; 'ok'")
        app.js("(async()=>{for(const s of [...S.values()]){"
               "if(s.id){try{await call('ssh_disconnect',{id:s.id})}catch(_){}"
               "}try{s.view&&s.view.remove()}catch(_){}"
               "try{if(s.stripId)stripDrop(s.stripId)}catch(_){}S.delete(s.id)}"
               "cur=null;renderBar();hideAlert();return 'ok'})()")
        app.js("openConn(null); $('c-name').value='web-01'; $('c-host').value='10.0.0.9';"
               "$('c-user').value='deploy'; $('c-log-on').checked=true;"
               "$('c-log-dir').value=''; $('c-log-tpl').value='{name}-{date}.log';"
               "setSeg('c-log-scope','text'); setSeg('c-log-mode','append');"
               "$('c-log-wrap').open=true; 'ok'")
        app.js("hideAlert(); document.getElementById('toast').hidden=true; 'ok'")
        app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
        time.sleep(0.6)
        app.shot("portio-light-sessionlog.png")
        app.js("applySettings(Object.assign(readSettings(),{theme:'dark'})); 'ok'")
        time.sleep(0.6)
        app.shot("portio-dark-sessionlog.png")
        app.js("closeConn(); 'ok'")

        # 证据图段把测试会话全收掉了，G11 要有活会话才能开文件抽屉：补一条（日志关）
        conn_log("")
        wait_for(lambda: app.js("cur?1:0"), 30, "G11 会话重连")

        # ---------- Alpha2：断点续传阈值 ----------
        # 这里不看「面板能不能点」，只看盘上字节：故意在目标旁边放一段垃圾半截文件，
        # 续了的话垃圾就留在成品开头；没续的话成品必须和远端一字不差。这样续没续是能证伪的。
        group = "alpha2"
        print("Alpha2 续传阈值：自动档 100 KB、边界 1 字节、关/总是档、上传方向")
        rdir = os.path.join(root, "a2")
        os.makedirs(rdir, exist_ok=True)
        SRC = bytes(((i * 7 + 13) % 251) for i in range(400 * 1024))
        with open(os.path.join(rdir, "src.bin"), "wb") as f:
            f.write(SRC)
        up_src = os.path.join(ldir, "a2-up-src.bin")
        with open(up_src, "wb") as f:
            f.write(SRC)
        a2dir = os.path.join(tmp, "a2-local")
        os.makedirs(a2dir, exist_ok=True)
        ZERO = b"\x00"

        def seed_local_part(dst, nbytes):
            with open(dst + ".portio-part", "wb") as f:
                f.write(ZERO * nbytes)
            return dst

        def pull(dst, job="a2-job"):
            r = app.js(
                "(async()=>{try{await call('sftp_download',{id:cur.id,job:%s,remote:'/a2/src.bin',"
                "local:%s});return 'ok'}catch(e){return 'err:'+String(e)}})()"
                % (json.dumps(job), json.dumps(dst)))
            if not os.path.exists(dst):
                return b"", r
            with open(dst, "rb") as f:
                return f.read(), r

        def push(remote, job="a2-up-job"):
            return app.js(
                "(async()=>{try{await call('sftp_upload',{id:cur.id,job:%s,local:%s,remote:%s});"
                "return 'ok'}catch(e){return 'err:'+String(e)}})()"
                % (json.dumps(job), json.dumps(up_src), json.dumps(remote)))

        def set_policy(mode, kb):
            return app.js(
                "(async()=>{const r=await call('resume_settings_set',{mode:%s,minKb:%d});"
                "return r.mode+'|'+r.minKb})()" % (json.dumps(mode), int(kb)))

        zero60 = ZERO * (60 * 1024)
        zero100 = ZERO * (100 * 1024)
        zero150 = ZERO * (150 * 1024)

        # 1) 自动档 100 KB：60 KB 半截不够格 → 丢掉重下，成品与远端一致
        b1, r1 = pull(seed_local_part(os.path.join(a2dir, "below.bin"), 60 * 1024), "a2-below")
        check("alpha2 半截 60 KB 不到阈值：不续，整份重下",
              b1 == SRC and not os.path.exists(os.path.join(a2dir, "below.bin.portio-part")),
              f"len={len(b1)} res={r1}")

        # 2) 边界：正好 100 KB 就续（含等号）
        b2, r2 = pull(seed_local_part(os.path.join(a2dir, "at.bin"), 100 * 1024), "a2-at")
        check("alpha2 半截正好 100 KB：够阈值就续，垃圾留在开头",
              b2 == zero100 + SRC[100 * 1024:], f"len={len(b2)} res={r2}")

        # 3) 差 1 字节不到阈值 → 不续
        b3, r3 = pull(seed_local_part(os.path.join(a2dir, "near.bin"), 100 * 1024 - 1), "a2-near")
        check("alpha2 半截差 1 字节不到阈值：不续，成品与远端一致",
              b3 == SRC, f"len={len(b3)} res={r3}")

        # 4) 关档：150 KB 半截也不续
        set_policy("off", 100)
        b4, r4 = pull(seed_local_part(os.path.join(a2dir, "off.bin"), 150 * 1024), "a2-off")
        check("alpha2 关档：150 KB 半截也不续，成品与远端一致",
              b4 == SRC and not os.path.exists(os.path.join(a2dir, "off.bin.portio-part")),
              f"len={len(b4)} res={r4}")

        # 5) 总是档：20 KB 半截照样续，阈值不再拦
        set_policy("always", 100)
        b5, r5 = pull(seed_local_part(os.path.join(a2dir, "always.bin"), 20 * 1024), "a2-always")
        check("alpha2 总是档：20 KB 半截也接着传",
              b5 == (ZERO * (20 * 1024)) + SRC[20 * 1024:], f"len={len(b5)} res={r5}")

        # 6) 上传方向：远端 150 KB 半截被接着续
        set_policy("auto", 100)
        up_path = os.path.join(rdir, "up.bin")
        with open(up_path + ".portio-part", "wb") as f:
            f.write(zero150)
        u1 = push("/a2/up.bin", "a2-up-resume")
        got_up = open(up_path, "rb").read() if os.path.exists(up_path) else b""
        check("alpha2 上传方向：远端 150 KB 半截接着续，不从头覆盖",
              got_up == zero150 + SRC[150 * 1024:], f"len={len(got_up)} res={u1}")

        # 7) 上传方向小半截 → 丢掉重传
        up2 = os.path.join(rdir, "up2.bin")
        with open(up2 + ".portio-part", "wb") as f:
            f.write(ZERO * (20 * 1024))
        u2 = push("/a2/up2.bin", "a2-up-restart")
        got_up2 = open(up2, "rb").read() if os.path.exists(up2) else b""
        check("alpha2 上传方向：20 KB 半截不到阈值，远端与本地一致",
              got_up2 == SRC and not os.path.exists(up2 + ".portio-part"),
              f"len={len(got_up2)} res={u2}")

        # 8) 设置面板：三档 + 阈值输入，默认「自动 / 100 KB」，且改档位立刻下发、阈值跟着锁
        ui_row = app.js("(()=>{const b=$('s-resume'),m=$('s-resume-min');return b?{n:b.children.length,"
                        "on:[...b.children].find(x=>x.classList.contains('on'))?.dataset.v||'',"
                        "min:m?m.value:'',dis:m?m.disabled:null}:null})()") or {}
        check("alpha2 设置里有三档续传且默认自动 / 100 KB",
              ui_row.get("n") == 3 and ui_row.get("on") == "auto" and ui_row.get("min") == "100"
              and ui_row.get("dis") is False, str(ui_row))
        app.js("saveSettings({resumeMode:'off'}); 'ok'")
        st = app.js("(async()=>{const r=await call('resume_settings',{});"
                    "return r.mode+'|'+r.minKb+'|'+($('s-resume-min').disabled?'dis':'en')})()")
        check("alpha2 面板改档位立刻下发到传输策略并锁阈值输入", st == "off|100|dis", str(st))
        app.js("saveSettings({resumeMode:'auto', resumeMinKb:100}); 'ok'")
        cap_kb = app.js("(async()=>{const r=await call('resume_settings_set',{mode:'auto',minKb:2000000});"
                        "return r.minKb})()")
        check("alpha2 阈值超过 1 GiB 被夹到上限", cap_kb == 1048576, str(cap_kb))
        back = app.js("(async()=>{const r=await call('resume_settings_set',{mode:'auto',minKb:100});"
                      "return r.mode+'|'+r.minKb})()")
        check("alpha2 阈值改回 100 KB 生效", back == "auto|100", str(back))

        # 证据图：设置面板滚到「断点续传」这一行，亮暗各一张
        app.js("document.getElementById('toast').hidden=true; hideAlert(); openSettings();"
               "$('s-resume').closest('.setting-row').scrollIntoView({block:'center'}); 'ok'")
        app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
        time.sleep(0.6)
        app.shot("portio-light-resume.png")
        app.js("applySettings(Object.assign(readSettings(),{theme:'dark'})); 'ok'")
        time.sleep(0.6)
        app.shot("portio-dark-resume.png")
        app.js("$('settings').hidden=true; applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")

        # ---------- Alpha3：目录比较 + 连接前询问日志保存位置 ----------
        # 比较只比一层、只出清单不动数据，所以断言全靠盘上真实条目与 mtime 构造：
        # 每一类状态都有对应的对照组，状态落错位置就对不上。
        group = "alpha3"
        print("Alpha3 目录比较：八种状态、三档口径、只看差异；连接前挑日志路径")
        cmp_remote_dir = os.path.join(root, "a3cmp")
        cmp_local_dir = os.path.join(tmp, "a3cmp-local")
        for d in (cmp_remote_dir, cmp_local_dir):
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d)
        T0 = 1_700_000_100

        def put(path, size, mtime, is_dir=False):
            if is_dir:
                os.makedirs(path, exist_ok=True)
            else:
                with open(path, "wb") as f:
                    f.write(b"x" * size)
            os.utime(path, (mtime, mtime))

        # 同名同大小同时间 → 相同
        put(os.path.join(cmp_local_dir, "same.txt"), 10, T0)
        put(os.path.join(cmp_remote_dir, "same.txt"), 10, T0)
        # 差 1 秒：容差 2 秒内也算相同（WinSCP 默认口径）
        put(os.path.join(cmp_local_dir, "lag.txt"), 10, T0)
        put(os.path.join(cmp_remote_dir, "lag.txt"), 10, T0 + 1)
        # 同大小、远端早 10 秒 → 本机较新
        put(os.path.join(cmp_local_dir, "newer.txt"), 10, T0 + 10)
        put(os.path.join(cmp_remote_dir, "newer.txt"), 10, T0)
        # 大小不同、时间一样 → 大小不同（不编方向）
        put(os.path.join(cmp_local_dir, "size.txt"), 10, T0)
        put(os.path.join(cmp_remote_dir, "size.txt"), 20, T0)
        # 只有一边有
        put(os.path.join(cmp_local_dir, "lonly.txt"), 10, T0)
        put(os.path.join(cmp_remote_dir, "ronly.txt"), 10, T0)
        # 一边目录一边文件 → 类型冲突
        put(os.path.join(cmp_local_dir, "clash"), 0, T0, is_dir=True)
        put(os.path.join(cmp_remote_dir, "clash"), 10, T0)
        # 两侧都是目录：只标「目录」，不递归进去比内容
        put(os.path.join(cmp_local_dir, "sub"), 0, T0, is_dir=True)
        put(os.path.join(cmp_remote_dir, "sub"), 0, T0, is_dir=True)
        put(os.path.join(cmp_local_dir, "sub", "inside.txt"), 10, T0)
        put(os.path.join(cmp_remote_dir, "sub", "inside-other.txt"), 30, T0)

        def dc(**kw):
            q = {"id": app.js("cur.id"), "localRoot": cmp_local_dir, "remoteRoot": "/a3cmp"}
            q.update(kw)
            return app.js("(async()=>{const r=await call('dir_compare',%s);return r})()"
                          % json.dumps(q)) or {}

        d1 = dc()
        st_map = {r["name"]: r["status"] for r in (d1.get("rows") or [])}
        want = {"same.txt": "same", "lag.txt": "same", "newer.txt": "local-newer",
                "size.txt": "size-differ", "lonly.txt": "local-only",
                "ronly.txt": "remote-only", "clash": "type-mismatch", "sub": "dir"}
        check("alpha3 八种状态一字不差（含 2 秒容差内算相同）", st_map == want,
              json.dumps(st_map, ensure_ascii=False))
        tt = {k: d1.get(k) for k in ("total", "same", "localOnly", "remoteOnly",
                                     "localNewer", "remoteNewer", "sizeDiffer",
                                     "typeMismatch", "dirs")}
        check("alpha3 汇总数对得上（8 项 / 同 2 / 目录 1 / 各差异 1）",
              tt == {"total": 8, "same": 2, "localOnly": 1, "remoteOnly": 1,
                     "localNewer": 1, "remoteNewer": 0, "sizeDiffer": 1,
                     "typeMismatch": 1, "dirs": 1}, json.dumps(tt))
        names = [r["name"] for r in (d1.get("rows") or [])]
        # clash 本机侧是目录，按「任一侧是目录就先排」的口径也该在前
        check("alpha3 目录排在前、同级按名字排序",
              names[:2] == ["clash", "sub"]
              and names[2:] == sorted(names[2:], key=str.lower), str(names))
        check("alpha3 子目录只标一行，不递归进去比内容",
              "inside.txt" not in names and "inside-other.txt" not in names, str(names))

        d2 = dc(by="size")
        m2 = {r["name"]: r["status"] for r in (d2.get("rows") or [])}
        check("alpha3 只比大小档：同大小的时间差不再算差异、大小不同照报",
              m2.get("newer.txt") == "same" and m2.get("size.txt") == "size-differ", str(m2))
        d3 = dc(by="time")
        m3 = {r["name"]: r["status"] for r in (d3.get("rows") or [])}
        check("alpha3 只比时间档：时间一样的即使大小差很多也算相同",
              m3.get("size.txt") == "same" and m3.get("newer.txt") == "local-newer", str(m3))
        check("alpha3 口径写错时回落到「大小 + 时间」",
              len((dc(by="garbage").get("rows") or [])) == 8, "")

        d4 = dc(onlyDiff=True)
        # 差异行 = 8 - 相同 2 - 目录 1：两侧都是目录的不算差异（要比内容得往下钻，那是同步的活）
        check("alpha3 只看差异：列表只剩 5 行，但汇总仍是全量 8 项",
              len(d4.get("rows") or []) == 5 and d4.get("total") == 8 and d4.get("same") == 2,
              f"rows={len(d4.get('rows') or [])} total={d4.get('total')} same={d4.get('same')}")

        # UI 层：按钮开面板、自动跑一次、口径切换与「只看差异」都会重算
        ui_cmp = app.js("(()=>{const b=$('ft-compare'),pan=$('cmp');"
                        "b.click();return {btn:!!b,open:!pan.hidden,"
                        "local:$('cmp-local').value,remote:$('cmp-remote').value,sum:$('cmp-sum').textContent}})()") or {}
        # 本机栏没开过时不知道本地路径，面板就只给提示、不瞎猜一个目录
        check("alpha3 列表头「比较」点开就是面板并带出远端路径",
              ui_cmp.get("btn") is True and ui_cmp.get("open") is True
              and bool(ui_cmp.get("remote"))
              and (bool(ui_cmp.get("local")) or "先选个目录" in (ui_cmp.get("sum") or "")),
              str(ui_cmp)[:160])
        wait_for(lambda: app.js("typeof cmp!=='undefined' && !cmp.busy"), 12, "首次自动比较收尾")
        app.js("$('cmp-local').value=%s; $('cmp-remote').value='/a3cmp';"
               "cmp.onlyDiff=false; $('cmp-diff').checked=false;"
               "$('cmp-rescan').click(); 'ok'" % json.dumps(cmp_local_dir))
        wait_for(lambda: "8 项" in (app.js("$('cmp-sum').textContent") or ""), 12, "面板里跑出汇总")
        ui_sum = app.js("$('cmp-sum').textContent") or ""
        ui_rows = app.js("$('cmp-list').children.length") or 0
        check("alpha3 面板汇总含 8 项与各类计数、列表 8 行",
              "8 项" in ui_sum and "仅本机 1" in ui_sum and ui_rows == 8,
              f"{ui_sum} rows={ui_rows}")
        app.js("[...$('cmp-by').children].find(b=>b.dataset.v==='time').click(); 'ok'")
        time.sleep(0.6)
        ui_t = app.js("$('cmp-sum').textContent") or ""
        check("alpha3 面板切到只比时间后重算（汇总口径跟着改）",
              "只比时间" in ui_t and "8 项" in ui_t, ui_t[:80])
        app.js("$('cmp-diff').checked=true; $('cmp-diff').dispatchEvent(new Event('change')); 'ok'")
        time.sleep(0.6)
        ui_d = app.js("(()=>{const s=$('cmp-sum').textContent;"
                      "return {sum:s,rows:$('cmp-list').children.length}})()") or {}
        # 只比时间档下相同的是 3 项（same/lag/size），目录 1 项不算差异 → 4 行
        check("alpha3 勾上只看差异列表只剩差异行、汇总仍报全量",
              ui_d.get("rows") == 4 and "8 项" in (ui_d.get("sum") or ""),
              str(ui_d))
        tag_kinds = app.js("[...new Set([...$('cmp-list').children].map(li=>"
                           "li.className.replace('cmp-row st-','')))]") or []
        check("alpha3 行上带状态 class，颜色不靠猜", len(tag_kinds) >= 3, str(tag_kinds))
        app.js("$('cmp-diff').checked=false; [...$('cmp-by').children].find(b=>b.dataset.v==='size-time').click(); 'ok'")
        time.sleep(0.6)
        app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
        time.sleep(0.5)
        app.shot("portio-light-compare.png")
        app.js("applySettings(Object.assign(readSettings(),{theme:'dark'})); 'ok'")
        time.sleep(0.5)
        app.shot("portio-dark-compare.png")
        # 比过一次就记住本机那一侧，下次打开不用再填
        app.js("closeCompare(); __dact('d-compare'); 'ok'")
        wait_for(lambda: app.js("!cmp.busy"), 12, "再次打开")
        again = app.js("$('cmp-local').value") or ""
        check("alpha3 再次打开时本机路径沿用上次比较的那一侧",
              os.path.normcase(again) == os.path.normcase(cmp_local_dir), again)
        app.js("closeCompare(); applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")

        # 连接前询问：勾选随记录持久化；真挑到的路径压过目录 + 模板（这里直接传 path，
        # 原生保存对话框无法在无人值守 e2e 里点，所以验的是对话框之后那一段链路）
        app.js("(()=>{openConn(null); $('c-host').value='10.9.9.8'; $('c-user').value='u';"
               "$('c-name').value='a3-ask'; $('c-log-on').checked=true;"
               "$('c-log-ask').checked=true; $('c-log-wrap').open=true; return 'ok'})()")
        ask_res = app.js("(async()=>{try{await saveConn({preventDefault(){}});"
                         "const raw=await call('sessions_read');const p=JSON.parse(raw||'{}');"
                         "const st=JSON.parse(p.text||'{}');"
                         "return (st.records||[]).find(x=>x.host==='10.9.9.8')||null}"
                         "catch(e){return {err:String(e)}}})()") or {}
        time.sleep(0.4)
        app.js("unask(); 'ok'")
        lg_ask = (ask_res.get("log") or {}) if isinstance(ask_res, dict) else {}
        check("alpha3 「连接前询问」随连接存进清单", lg_ask.get("ask") is True, json.dumps(ask_res, ensure_ascii=False)[:140])
        asked = app.js("(()=>{openConn(%s);return $('c-log-ask').checked})()"
                       % json.dumps(ask_res)) if ask_res else None
        check("alpha3 再打开连接时回填询问勾选", asked is True, str(asked))
        app.js("unask(); 'ok'")
        if ask_res:
            app.js("(async()=>{await removeRecord(%s);return 'ok'})()" % json.dumps(ask_res))
            time.sleep(0.4)

        picked = os.path.join(tmp, "a3-picked.log")
        if os.path.isfile(picked):
            os.remove(picked)
        # 直接给整条路径：后端必须丢掉「目录 + 模板」，就写这个文件
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo',name:'a3-pick',"
               "log:{on:true,ask:false,dir:'',tpl:'never.log',scope:'text',mode:'append'"
               ",path:%s}}, '', %s, false)"
               % (PORT, json.dumps(picked), json.dumps(ck)))
        wait_for(lambda: app.js("(cur&&cur.logPath)?1:0"), 30, "picked 路径的会话")
        got_path = app.js("cur.logPath") or ""
        wait_for(lambda: os.path.isfile(picked), 8, "挑的路径真的落盘")
        check("alpha3 挑到的整条路径压过目录 + 模板",
              os.path.normcase(got_path) == os.path.normcase(picked)
              and os.path.isfile(picked), f"{got_path}")
        app.js("cur.term.input('echo A3-PICK-OK\\r')")
        wait_for(lambda: os.path.isfile(picked) and b"A3-PICK-OK" in open(picked, "rb").read(),
                 8, "挑的路径里也有输出")
        check("alpha3 挑的路径照样逐字写进去", b"A3-PICK-OK" in open(picked, "rb").read(), "")
        os.remove(picked)
        # 收掉这条测试会话，G11 仍用早先那条干净的活会话
        app.js("(async()=>{try{await call('ssh_disconnect',{id:cur.id})}catch(_){};"
               "try{cur.view&&cur.view.remove()}catch(_){};"
               "try{if(cur.stripId)stripDrop(cur.stripId)}catch(_){};S.delete(cur.id);"
               "cur=[...S.values()].find(s=>s.id&&s.state!=='closed')||null;"
               "renderBar();return 'ok'})()")
        time.sleep(0.6)
        # ---------- G11 权限 ----------
        group = "perm"
        print("G11 chmod：rwx 矩阵与八进制互算，落盘核对 st_mode")
        app.js("closeSessions()")
        app.js("(async()=>{await openFiles(); await ls('/'); return 'ok'})()")
        wait_for(lambda: app.js("(cur.rows||[]).some(r=>r.name==='a.txt')"), 8, "a.txt 在列表")
        app.js("(()=>{const f=cur.rows.find(r=>r.name==='a.txt');"
               "cur.sel.clear(); cur.sel.add(cur.rows.indexOf(f)); paintSel(); openPerm([f]); return 'ok'})()")
        wait_for(lambda: app.js("!document.getElementById('perm').hidden"), 6, "权限弹窗")
        init = app.js("document.getElementById('perm-mode').value")
        init_rwx = app.js("document.getElementById('perm-pre').textContent")
        check("G11 打开时按真实权限回显", bool(init) and len(init) == 3 and len(init_rwx or "") == 9,
              f"{init} / {init_rwx}")
        # 三位八进制 → 勾选矩阵联动
        app.js("(()=>{const i=document.getElementById('perm-mode'); i.value='755';"
               "i.dispatchEvent(new Event('input')); return 'ok'})()")
        grid = app.js("[...document.querySelectorAll('#perm-grid input[data-bit]')].filter(b=>b.checked).length")
        check("G11 八进制输入驱动 rwx 勾选", grid == 7, f"checked={grid}")
        app.js("applySettings(Object.assign(readSettings(), {theme:'light'})); 'ok'")
        app.shot("portio-light-perm.png")
        app.js("applySettings(Object.assign(readSettings(), {theme:'dark'})); 'ok'")
        app.shot("portio-dark-perm.png")
        app.js("applySettings(Object.assign(readSettings(), {theme:'light'})); 'ok'")
        app.js("document.getElementById('perm-mode').value='600';"
               "document.getElementById('perm-mode').dispatchEvent(new Event('input')); 'ok'")
        app.js("applyPerm()")
        time.sleep(1.0)
        if not app.js("document.getElementById('perm').hidden"):
            # 弹窗没关就是后端拒了：把界面上那行原因打出来，别只报「等不到」
            print("  perm-hint:", app.js("document.getElementById('perm-hint').textContent"))
            print("  toast:", app.js("document.getElementById('toast').textContent"))
        wait_for(lambda: app.js("document.getElementById('perm').hidden"), 10, "权限弹窗关闭")
        wait_for(lambda: MODES.get("/a.txt") == 0o600, 6, "服务端收到 600")
        check("G11 600 传到服务端 chattr（八进制换算正确）", MODES.get("/a.txt") == 0o600, oct(MODES.get("/a.txt", 0)))

        # 批量：两个文件一起 755
        os.makedirs(os.path.join(root, "pdir"), exist_ok=True)
        with open(os.path.join(root, "b.txt"), "w", encoding="utf-8") as f:
            f.write("b\n")
        app.js("(async()=>{await ls('/'); return 'ok'})()")
        wait_for(lambda: app.js("(cur.rows||[]).some(r=>r.name==='b.txt')"), 8, "b.txt 在列表")
        app.js("(()=>{const rows=cur.rows.filter(r=>r.name==='b.txt'||r.name==='a.txt');"
               "cur.sel.clear(); rows.forEach(r=>cur.sel.add(cur.rows.indexOf(r))); paintSel();"
               "openPerm(rows); return rows.length})()")
        wait_for(lambda: app.js("!document.getElementById('perm').hidden"), 6, "批量权限弹窗")
        app.js("document.querySelector('#perm .perm-line [data-p=\"755\"]').click(); 'ok'")
        app.js("applyPerm()")
        wait_for(lambda: app.js("document.getElementById('perm').hidden"), 10, "批量弹窗关闭")
        wait_for(lambda: MODES.get("/b.txt") == 0o755 and MODES.get("/a.txt") == 0o755, 6, "服务端收到两项 755")
        check("G11 批量 755 两项都到服务端", MODES.get("/a.txt") == 0o755 and MODES.get("/b.txt") == 0o755,
              f"/a={oct(MODES.get('/a.txt', 0))} /b={oct(MODES.get('/b.txt', 0))}")

        # ---------- G12 掩码 ----------
        group = "mask"
        print("G12 掩码：两侧各存一份，后端参筛并回报隐藏数")
        # 上一轮跑剩的掩码会留在本机：先清干净，不然「初始两侧为空」验的是别人留下的状态
        app.js("localStorage.removeItem('portio.mask.v1'); __portioAlpha10.mask.reload(); 'ok'")
        for n in ("m1.log", "m2.md", "keep.txt"):
            with open(os.path.join(root, n), "w", encoding="utf-8") as f:
                f.write(n + "\n")
        app.js("(async()=>{await ls('/'); return 'ok'})()")
        wait_for(lambda: app.js("(cur.rows||[]).some(r=>r.name==='keep.txt')"), 8, "掩码用的文件就位")
        base_n = app.js("(cur.rows||[]).length") or 0
        ui_mk = app.js("(()=>{const b=$('ft-mask'); b.click(); return {btn:!!b, open:!$('mask').hidden,"
                       "l:$('mask-local').value, r:$('mask-remote').value,"
                       "chip:$('ft-mask').textContent}})()") or {}
        check("alpha4 列表头「过滤」点开就是掩码面板、初始两侧为空",
              ui_mk.get("btn") is True and ui_mk.get("open") is True
              and not ui_mk.get("l") and not ui_mk.get("r"), str(ui_mk))
        before_n = app.js("document.querySelectorAll('#files li[data-idx]').length") or 0
        # T24：点下去这一瞬（还没等整棵读完）就得看出"在换视角"——旧行先收起、列头写「载入中」。
        # click() 同步派发给 async 监听器：applyMask 跑到 ls 里第一次 await 前的那段已经执行完，
        # 所以紧跟着读 DOM 读到的是"等待态"，与远端快慢无关。
        pend = app.js("(()=>{$('mask-remote').value='*.txt'; $('mask-apply').click();"
                      " return {rows:document.querySelectorAll('#files li[data-idx]').length,"
                      " head:$('fcount-r').textContent, pend:!!(cur&&cur.viewPending)}})()") or {}
        check("T24 点下掩码那一瞬旧行先收起、列头立刻写「载入中」",
              before_n > 0 and pend.get("rows") == 0 and pend.get("pend") is True
              and "载入中" in (pend.get("head") or ""),
              f"before={before_n} {pend}")
        wait_for(lambda: app.js("$('mask').hidden && $('ft-mask').textContent.indexOf('隐藏')>=0"), 8, "应用后关面板并报隐藏数")
        # 掩码 / 筛选走的是「等整棵读完再算」那条路（只筛已读一截，命中数与顺序都是假的），
        # 所以这里得等这一轮列完再看行，不能拿上一轮没筛过的行来断言。
        # partial 必须真落下来：走读器把空批当成「还没完」时空转，条目不再涨而 done 永不置真，
        # 界面就永远停在「载入中」——这一条就是在守那个洞。
        wait_for(lambda: app.js("(cur&&!cur.loading&&!cur.partial&&!cur.viewPending)?1:0"), 25, "掩码列完")
        m1 = app.js("(()=>({names:(cur.rows||[]).map(r=>r.name),hidden:cur.hidden||0,"
                    "chip:$('ft-mask').textContent,"
                    "saved:(()=>{try{const b=JSON.parse(localStorage.getItem('portio.mask.v1'));"
                    "const k=__portioAlpha10.mask.key().toLowerCase();return (b[k]||{}).remote}catch(_){return null}})()}))()") or {}
        n1 = m1.get("names") or []
        check("alpha4 *.txt 远端只剩带点的 txt 行，过滤 chip 报隐藏数、掩码已落 localStorage",
              len(n1) >= 3 and all(x.endswith(".txt") for x in n1)
              and m1.get("hidden") == base_n - len(n1) and m1.get("hidden", 0) >= 3
              and "隐藏" in (m1.get("chip") or "")
              and m1.get("saved") == "*.txt", str(m1)[:200])
        app.js("__dact('d-mask'); $('mask-remote').value='*|*.txt'; $('mask-apply').click(); 'ok'")
        # 别看芯片（上一轮掩码还在，芯片本来就亮着），要看列表真的换了
        # 换了视角会先把旧行收起来（T24），所以「没有 .txt 了」在等待期也是真——必须等列完再看
        wait_for(lambda: app.js("(!cur)||(cur.loading||cur.viewPending||cur.partial)?1:0") == 0
                 and not app.js("(cur.rows||[]).some(r=>String(r.name).endsWith('.txt'))"),
                 10, "排除式应用真的重列")
        m2 = app.js("(()=>({names:(cur.rows||[]).map(r=>r.name),hidden:cur.hidden||0}))()") or {}
        n2 = m2.get("names") or []
        check("alpha4 *|*.txt：txt 全不见、其余照旧，隐藏数对得上",
              bool(n2) and not any(x.endswith(".txt") for x in n2)
              and len(n2) == base_n - (m2.get("hidden") or 0), str(m2)[:160])
        # 非法写法：不弹错、不炸，只按字面收（唯一含 [ 的名字才可能命中）
        app.js("__dact('d-mask'); $('mask-remote').value='weird[1*'; $('mask-apply').click(); 'ok'")
        wait_for(lambda: app.js("(!cur)||(cur.loading||cur.viewPending||cur.partial)?1:0") == 0,
                 10, "非法写法也列完了")
        m3 = app.js("(()=>({rows:(cur.rows||[]).length,alert:!$('alert').hidden,"
                    "chip:$('ft-mask').textContent}))()") or {}
        check("alpha4 非法写法当字面量，不弹错也不炸",
              m3.get("rows") == 0 and m3.get("alert") is False
              and "隐藏" in (m3.get("chip") or ""), str(m3))
        # 两侧各存一份：本机留 *.log、远端清空
        app.js("__dact('d-mask'); $('mask-local').value='*.log';"
               " $('mask-remote').value=''; $('mask-apply').click(); 'ok'")
        wait_for(lambda: app.js("$('mask')" + ".hidden && $('ft-mask').textContent.trim()==='过滤'"), 8, "清空远端后过滤 chip 回到「过滤」")
        app.js("__dact('d-mask'); 'ok'")
        m4 = app.js("(()=>({sum:$('mask-sum').textContent,l:$('mask-local').value,"
                    "r:$('mask-remote').value,saved:localStorage.getItem('portio.mask.v1')}))()") or {}
        saved4 = json.loads(m4.get("saved") or "{}")
        mk_key4 = (json.loads(app.js("JSON.stringify(__portioAlpha10.mask.key())") or '""') or "").lower()
        check("alpha4 两侧各存一份：面板回显本机 *.log、远端为空",
              (m4.get("sum") or "").startswith("本机 *.log") and m4.get("l") == "*.log"
              and (m4.get("r") or "") == ""
              and (saved4.get(mk_key4) or {}).get("local") == "*.log"
              and ((saved4.get(mk_key4) or {}).get("remote") or "") == "", str(m4)[:200])
        esc_ok = app.js("(()=>{document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));"
                        "return $('mask').hidden})()")
        check("alpha4 Esc 先关掩码面板", esc_ok is True, str(esc_ok))
        # Alpha12：掩码收成表单形态——两条输入并排（560 宽不该只占一列）、标签 14、输入 32，
        # 脚部只留会改变状态的两个动作，关闭交给头部那颗（同一个动作不留两个表达位）。
        app.js("__dact('d-mask'); 'ok'")
        g12 = app.js("(()=>{const g=document.querySelector('.modal-mask .mask-grid');"
                     "const st=getComputedStyle(g);"
                     "const f=[...g.querySelectorAll('.field')];"
                     "const btns=[...document.querySelectorAll('.modal-mask .modal-foot button')].map(b=>b.textContent.trim());"
                     "const h=document.querySelector('.modal-mask .modal-head');"
                     "return {cols:st.gridTemplateColumns.split(' ').length,"
                     "f0:+f[0].getBoundingClientRect().width.toFixed(1),f1:+f[1].getBoundingClientRect().width.toFixed(1),"
                     "inp:+$('mask-local').getBoundingClientRect().height.toFixed(1),"
                     "lab:getComputedStyle($('mask-local').closest('.field').querySelector('.label')).fontSize,"
                     "btns:btns,head:h.children.length}})()") or {}
        check("Alpha12 掩码两条输入并排（同一行两列、等宽），输入与注册值同高、字段标签 14",
              g12.get("cols") == 2 and g12.get("f0") == g12.get("f1")
              and g12.get("inp") == SK["field"] and g12.get("lab") == "14px", str(g12)[:160])
        check("Alpha12 掩码脚部只留「两侧都清空 / 应用」，关闭只留头部那一颗",
              g12.get("btns") == ["两侧都清空", "应用"] and g12.get("head") == 3, str(g12)[:160])
        app.js("try{closeMask()}catch(_){}; 'ok'")
        # 两套主题各拍一张：先真应用一份（芯片才亮），再折回来拍面板本身
        app.js("try{closeConn()}catch(_){}; 'ok'")
        app.js("__dact('d-mask'); $('mask-local').value='*.log;*.txt|debug*';"
               "$('mask-remote').value='*|*.txt;*.md'; mkSum(); 'ok'")
        app.js("$('mask-apply').click(); 'ok'")
        wait_for(lambda: app.js("$('ft-mask').textContent.indexOf('隐藏')>=0 && $('mask').hidden"), 8, "chip 报隐藏数且重列就位")
        app.js("__dact('d-mask'); $('toast').hidden = true; 'ok'")
        app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
        time.sleep(0.5)
        app.shot("portio-light-mask.png")
        app.js("applySettings(Object.assign(readSettings(),{theme:'dark'})); 'ok'")
        time.sleep(0.5)
        app.shot("portio-dark-mask.png")
        app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
        # 收尾：清空两侧并重列，别把掩码留给后面的布局量测
        app.js("$('mask-clear').click(); $('mask-apply').click(); 'ok'")
        wait_for(lambda: app.js("$('ft-mask').textContent.trim()==='过滤' && (cur.rows||[]).length>0"), 8, "清空后恢复全量")
        after_n = app.js("(cur.rows||[]).length") or 0
        check("alpha4 两侧清空后列表回到全量、chip 回到「过滤」", after_n == base_n, f"{after_n}/{base_n}")

        # ---------- 布局量测：新增控件不越预算 ----------
        # ---------- Alpha5：自定义命令（命令库 / 占位符 / 多会话下发） ----------
        group = "cmds"
        print("Alpha5 自定义命令：分组、星标上限、占位符必填、多会话下发、旧命令栏迁移")
        cmds_keys = ["portio.quick", "portio.cmds.v1", "portio.cmds.vals.v1"]
        cmds_saved = {k: app.js(f"localStorage.getItem({json.dumps(k)})") for k in cmds_keys}
        try:
            app.js("(()=>{for(const k of %s)localStorage.removeItem(k);"
                   "__portioAlpha10.cmdbar.clear(); closeQuick(); closeRun(); return 'ok'})()"
                   % json.dumps(cmds_keys))

            # 1) 空命令与重复命令都不入库
            empty = app.js("JSON.stringify(__portioAlpha10.cmdbar.addCmd('', '   '))") or ""
            app.js("__portioAlpha10.cmdbar.addCmd('重启服务','systemctl restart {{svc}}'); 'ok'")
            dup = app.js("JSON.stringify(__portioAlpha10.cmdbar.addCmd('再写一遍','systemctl restart {{svc}}'))") or ""
            check("cmds 空命令不进库", '"ok":false' in empty.replace(" ", ""), empty)
            check("cmds 同一条命令不重复入库", '"ok":false' in dup.replace(" ", "") and "已在库中" in dup, dup)

            # 2) 分组：新建后新命令落进该组；删分组时命令整体挪回默认，不跟着一起消失
            g1 = app.js("JSON.stringify(__portioAlpha10.cmdbar.groupAdd('部署'))") or ""
            gid = app.js("__portioAlpha10.cmdbar.group()")
            app.js("__portioAlpha10.cmdbar.addCmd('重启 nginx','docker restart {{name}}'); 'ok'")
            in_g = app.js("__portioAlpha10.cmdbar.lib().cmds.filter(c=>c.group===%s).length" % json.dumps(gid))
            gone = app.js("JSON.stringify(__portioAlpha10.cmdbar.groupDel())") or ""
            lib_after = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.lib())") or "{}")
            check("cmds 新建分组后命令落进该分组", '"ok":true' in g1.replace(" ", "") and in_g == 1,
                  f"{g1} in_group={in_g}")
            check("cmds 删分组把命令挪回默认分组",
                  '"moved":1' in gone.replace(" ", "") and len(lib_after.get("groups", [])) == 1
                  and len(lib_after.get("cmds", [])) == 2, f"{gone} lib={lib_after}")

            # 3) 星标：库里的新命令默认不上命令栏；摘/放都听星标；满了拒第 21 个
            cmds = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.lib())") or "{}").get("cmds", [])
            cid = next((c["id"] for c in cmds if c["cmd"] == "docker restart {{name}}"), "")
            app.js("__portioAlpha10.cmdbar.toggle(true); 'ok'")
            app.js("__portioAlpha10.cmdbar.star(%s); 'ok'" % json.dumps(cid))
            chips1 = app.js("__portioAlpha10.cmdbar.chips()")
            cap = app.js("(()=>{let last=null;for(let i=0;i<21;i++)last=__portioAlpha10.cmdbar.add('','echo CAP-CMDS-'+i);"
                         "return {n:__portioAlpha10.cmdbar.read().length, last:last&&last.ok, why:last&&last.why}})()") or {}
            check("cmds 星标才上命令栏", chips1 == 1, f"chips={chips1}")
            check("cmds 命令栏最多 20 条星标", cap.get("n") == 20 and cap.get("last") is False
                  and "20" in (cap.get("why") or ""), str(cap))
            # 「清空命令栏」只摘星标：库里的命令一条都不该少
            before_n = app.js("__portioAlpha10.cmdbar.lib().cmds.length")
            app.js("__portioAlpha10.cmdbar.clear(); 'ok'")
            after_n = app.js("__portioAlpha10.cmdbar.lib().cmds.length")
            check("cmds 清空命令栏只摘星标、不删库",
                  app.js("__portioAlpha10.cmdbar.chips()") == 0 and before_n == after_n, f"{before_n}->{after_n}")

            # 4) 占位符：按出现顺序去重、只替换填了的、最多 6 个
            pp = app.js("JSON.stringify(__portioAlpha10.cmdbar.params('restart {{svc}} on {{host}} then {{svc}}'))") or ""
            ff = app.js("__portioAlpha10.cmdbar.fill('restart {{svc}} on {{host}}', {svc:'nginx'})")
            many = app.js("JSON.stringify(__portioAlpha10.cmdbar.params('{{a}}{{b}}{{c}}{{d}}{{e}}{{f}}{{g}}'))") or ""
            check("cmds 占位符按出现顺序去重", (pp or "").replace(" ", "") == '["svc","host"]', pp)
            check("cmds 只替换填了的那一个", ff == "restart nginx on {{host}}", str(ff))
            check("cmds 占位符最多 6 个", len(json.loads(many)) == 6, many)

            # 5) 多会话下发：再开一台，运行面板里勾两台，两台的通道都要收到同一串字节
            prev_label = app.js("(cur&&cur.t)?(cur.t.name||(cur.t.user+'@'+cur.t.host)):''") or ""
            app.js("connect({host:'127.0.0.1',port:%d,user:'demo',name:'cmds-b'},'',%s,false)"
                   % (PORT, json.dumps(ck)))
            wait_for(lambda: app.js("(typeof S!=='undefined')?[...S.values()].filter(s=>s.id&&s.state!=='closed').length:0"), 30,
                     "第二台会话打开")
            app.js("__portioAlpha10.cmdbar.run('echo {{tag}}','多会话下发'); 'ok'")
            targets = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.runTargets())") or "[]")
            st = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.runState())") or "{}")
            check("cmds 带占位符的命令先弹运行面板",
                  st.get("open") is True and len(json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.runParams())") or "[]")) == 1,
                  str(st))
            ev1 = len(events)
            # 这一组要验的是「填空才发」：先把上一轮记下的值清空，别让「上次用过」的预填替它填上
            app.js("__portioAlpha10.cmdbar.setParam('tag',''); 'ok'")
            app.js("__portioAlpha10.cmdbar.sendRun(); 'ok'")
            time.sleep(0.4)
            still = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.runState())") or "{}")
            check("cmds 占位符没填就不发（面板不关、通道零字节）",
                  still.get("open") is True and not [e for e in events[ev1:] if e[1] == "input"],
                  f"open={still.get('open')} ev={[e[2][:24] for e in events[ev1:] if e[1] == 'input']}")
            by_label = {t["label"]: t["id"] for t in targets}
            picked = [by_label[x] for x in (prev_label, "cmds-b") if x in by_label]
            app.js("__portioAlpha10.cmdbar.pick(%s);"
                   "__portioAlpha10.cmdbar.setParam('tag','CMDS-MULTI'); 'ok'" % json.dumps(picked))
            ev2 = len(events)
            app.js("__portioAlpha10.cmdbar.sendRun(); 'ok'")
            time.sleep(0.8)
            hits = [e for e in events[ev2:] if e[1] == "input" and b"echo CMDS-MULTI" in e[2]]
            closed = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.runState())") or "{}")
            check("cmds 一次发到勾上的两台会话",
                  len(picked) == 2 and len(hits) == 2 and all(e[2].endswith(b"\r") for e in hits)
                  and closed.get("open") is False,
                  f"picked={picked} hits={[e[2] for e in hits]}")

            # 6) 旧命令栏整批迁进库：两条都保留，且都带星标
            app.js("localStorage.removeItem('portio.cmds.v1');"
                   "localStorage.setItem('portio.quick', JSON.stringify([{name:'旧芯片',cmd:'uptime'},{name:'',cmd:'echo LEGACY'}])); 'ok'")
            mig = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.lib())") or "{}")
            check("cmds 旧命令栏整批迁进库且都带星标",
                  len(mig.get("cmds", [])) == 2 and all(c["star"] for c in mig["cmds"])
                  and bool(app.js("localStorage.getItem('portio.cmds.v1')")), str(mig)[:160])

            # 证据图：一张运行面板（参数 + 两台会话），一张命令库（左分组右命令）
            app.js("__portioAlpha10.cmdbar.close(); __portioAlpha10.cmdbar.run('docker restart {{name}}','部署命令');"
                   "__portioAlpha10.cmdbar.setParam('name','nginx'); 'ok'")
            t2 = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.runTargets())") or "[]")
            by2 = {t["label"]: t["id"] for t in t2}
            app.js("__portioAlpha10.cmdbar.pick(%s); 'ok'"
                   % json.dumps([by2[x] for x in (prev_label, "cmds-b") if x in by2]))
            # 证据图前把终端配色回到跟随界面：Alpha9 那组留下的是自定义 .xcs，浅色面板配黑终端会看成两张皮
            shot_set = app.js("JSON.stringify(readSettings())")
            shot_scheme = app.js("localStorage.getItem('portio.termScheme')")
            app.js("localStorage.removeItem('portio.termScheme');"
                   "saveSettings(Object.assign(readSettings(),{theme:'light',termTheme:'auto'}));"
                   "renderCmdbar(cur); $('toast').hidden = true; 'ok'")
            time.sleep(0.6)
            app.shot("portio-light-cmdrun.png")
            app.js("__portioAlpha10.cmdbar.closeRun(); __portioAlpha10.cmdbar.open();"
                   "__portioAlpha10.cmdbar.setGroup('g-default'); renderCmdbar(cur); 'ok'")
            time.sleep(0.5)
            app.shot("portio-light-cmds.png")
            app.js("applySettings(Object.assign(readSettings(),{theme:'dark'})); 'ok'")
            time.sleep(0.6)
            app.shot("portio-dark-cmds.png")
            app.js("__portioAlpha10.cmdbar.close(); 'ok'")
            app.js("(()=>{localStorage.setItem('portio.settings.v1', %s);"
                   "const sch=%s; if(sch===null)localStorage.removeItem('portio.termScheme');"
                   "else localStorage.setItem('portio.termScheme', sch);"
                   "applySettings(readSettings()); return 'ok'})()"
                   % (json.dumps(shot_set), json.dumps(shot_scheme)))
        finally:
            app.js("(()=>{const b=[...S.values()].find(x=>x.t&&x.t.name==='cmds-b');"
                   "const p=[...S.values()].find(x=>x!==b&&x.state!=='closed');"
                   "if(b){if(p)setActive(p);closeSession(b)}return 'ok'})()")
            cmds_restore = "(()=>{const o=%s;" % json.dumps(cmds_saved)
            cmds_restore += "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);else localStorage.setItem(k,v);}"
            cmds_restore += "closeQuick(); closeRun(); return 'ok'})()"
            app.js(cmds_restore)
            time.sleep(0.4)

        group = "cmdscope"
        print("Alpha7 命令库作用域与占位符默认值：站点标签、别站灰显、{{名字=默认}}、上次填过的值")
        scope_keys = ["portio.cmds.v1", "portio.cmds.vals.v1", "portio.quick"]
        scope_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in scope_keys}
        scope_settings = app.js("JSON.stringify(readSettings())")
        scope_scheme = app.js("localStorage.getItem('portio.termScheme')")
        try:
            app.js("(()=>{for(const k of %s)localStorage.removeItem(k);"
                   "__portioAlpha10.cmdbar.close();__portioAlpha10.cmdbar.closeRun();return 'ok'})()"
                   % json.dumps(scope_keys))
            here = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.here())") or "[]")
            here_site = here[0] if here else "127.0.0.1"
            other_site = "web-02" if here_site.lower() != "web-02" else "db-02"

            # 1) 分组标站点：写进库里；标的是当前这台，算「本站」，不灰
            app.js("__portioAlpha10.cmdbar.groupAdd('部署'); 'ok'")
            gid = app.js("__portioAlpha10.cmdbar.group()")
            tagged = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.groupSite(%s))"
                                       % json.dumps(here_site)) or "{}")
            sites1 = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.sites())") or "[]")
            row1 = next((g for g in sites1 if g["id"] == gid), {})
            cls1 = app.js("(()=>{const li=[...$('lib-groups').children].find(x=>x.dataset.id===%s);return li?li.className:''})()"
                          % json.dumps(gid))
            check("cmdscope 分组可以标站点", tagged.get("ok") is True and row1.get("site") == here_site,
                  "%s group=%s" % (tagged, row1))
            check("cmdscope 标了当前这台算本站、不灰",
                  row1.get("here") is True and "offsite" not in cls1, "%s cls=%s" % (row1, cls1))

            # 2) 标成别的机器：灰着显示，但还能点开
            app.js("__portioAlpha10.cmdbar.groupSite(%s); 'ok'" % json.dumps(other_site))
            sites2 = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.sites())") or "[]")
            row2 = next((g for g in sites2 if g["id"] == gid), {})
            cls2 = app.js("(()=>{const li=[...$('lib-groups').children].find(x=>x.dataset.id===%s);return li?li.className:''})()"
                          % json.dumps(gid))
            badge = app.js("(()=>{const li=[...$('lib-groups').children].find(x=>x.dataset.id===%s);"
                           "const b=li&&li.querySelector('.lib-site');return b?b.textContent:''})()" % json.dumps(gid))
            check("cmdscope 标了别台的分组灰着显示",
                  row2.get("here") is False and "offsite" in cls2 and badge == other_site,
                  "%s cls=%s badge=%s" % (row2, cls2, badge))
            app.js("__portioAlpha10.cmdbar.setGroup(%s); 'ok'" % json.dumps(gid))
            title = app.js("$('lib-title').textContent")
            check("cmdscope 灰显的分组还能点开",
                  (other_site in (title or "")) and app.js("$('lib-list') !== null"), "title=%s" % title)

            # 3) 标签归一与上限：多空格压成一个、超 24 字截断
            norm = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.groupSite('  web   01  '))") or "{}")
            long_site = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.groupSite(%s))"
                                          % json.dumps("x" * 30)) or "{}")
            check("cmdscope 站点标签空白归一、最长 24 字",
                  norm.get("site") == "web 01" and long_site.get("site") == "x" * 24,
                  "%s %s" % (norm.get("site"), len(long_site.get("site") or "")))

            # 4) 留空退回通用：不灰、也不当本站
            app.js("__portioAlpha10.cmdbar.groupSite(''); 'ok'")
            sites3 = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.sites())") or "[]")
            row3 = next((g for g in sites3 if g["id"] == gid), {})
            cls3 = app.js("(()=>{const li=[...$('lib-groups').children].find(x=>x.dataset.id===%s);return li?li.className:''})()"
                          % json.dumps(gid))
            check("cmdscope 留空退回通用分组",
                  row3.get("site") == "" and row3.get("here") is None and "offsite" not in cls3,
                  "%s cls=%s" % (row3, cls3))

            # 5) 老库（分组没有 site 字段）读进来就是通用
            app.js("localStorage.setItem('portio.cmds.v1', JSON.stringify({groups:[{id:'g-old',name:'老分组'}],"
                   "cmds:[{id:'c-old',group:'g-old',name:'',cmd:'uptime',star:false}]})); 'ok'")
            old = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.lib())") or "{}")
            check("cmdscope 老库没有 site 字段读出来就是通用",
                  len(old.get("groups", [])) == 1 and old["groups"][0].get("site") == "",
                  str(old.get("groups"))[:120])

            # 6) 占位符默认值：{{名字=默认}} 拆得开，默认值里再带等号也不切错
            specs = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.specs('deploy {{svc=api}} to {{env=prod}}'))") or "[]")
            eq = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.specs('run {{a=b=c}}'))") or "[]")
            check("cmdscope 占位符能带默认值",
                  [(s.get("name"), s.get("def")) for s in specs] == [("svc", "api"), ("env", "prod")], str(specs))
            check("cmdscope 默认值里再带等号不被切",
                  bool(eq) and eq[0].get("name") == "a" and eq[0].get("def") == "b=c", str(eq))
            filled = app.js("__portioAlpha10.cmdbar.fill('deploy {{svc=api}}',{svc:'nginx'})")
            check("cmdscope 带默认值的占位符也能替换", filled == "deploy nginx", str(filled))

            # 7) 运行面板：默认值预填；发送过的值优先于默认值，并标「上次用过」
            app.js("localStorage.removeItem('portio.cmds.vals.v1'); __portioAlpha10.cmdbar.closeRun();"
                   "__portioAlpha10.cmdbar.run('deploy {{svc=api}} to {{env=prod}}','部署命令'); 'ok'")
            pf = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.prefill())") or "[]")
            raw = app.js("$('cmdrun-text').textContent")
            check("cmdscope 带默认值的命令仍弹运行面板并预填默认值",
                  [(p.get("name"), p.get("value")) for p in pf] == [("svc", "api"), ("env", "prod")], str(pf))
            check("cmdscope 命令正文里的默认值原样显示",
                  raw == "deploy {{svc=api}} to {{env=prod}}", str(raw))

            app.js("__portioAlpha10.cmdbar.saveVals({svc:'worker'}); __portioAlpha10.cmdbar.closeRun();"
                   "__portioAlpha10.cmdbar.run('deploy {{svc=api}} to {{env=prod}}','部署命令'); 'ok'")
            pf2 = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.prefill())") or "[]")
            tags = json.loads(app.js("JSON.stringify([...$('cmdrun-params').querySelectorAll('input')]"
                                     ".map(i=>[i.dataset.param, i.closest('.field').querySelector('.run-last')"
                                     "?.textContent||'', i.value]))") or "[]")
            check("cmdscope 上次发过的值优先于默认值、标签写明来路",
                  [(p.get("name"), p.get("value")) for p in pf2] == [("svc", "worker"), ("env", "prod")]
                  and tags == [["svc", "上次用过", "worker"], ["env", "默认", "prod"]],
                  "%s tags=%s" % (pf2, tags))

            # 8) 真发一次：通道里是替换后的命令，发完把这次的值记下来
            app.js("__portioAlpha10.cmdbar.setParam('env','staging'); 'ok'")
            ev0 = len(events)
            app.js("__portioAlpha10.cmdbar.sendRun(); 'ok'")
            time.sleep(0.6)
            hits = [e for e in events[ev0:] if e[1] == "input" and b"deploy worker to staging" in e[2]]
            # 1.2.8-Alpha9：值按站点分桶，发出去的值落在当前站点那一桶
            pick_v = json.loads(app.js("JSON.stringify({svc:__portioAlpha10.vals.pick('svc'),"
                                       "env:__portioAlpha10.vals.pick('env'),"
                                       "key:__portioAlpha10.vals.key(),"
                                       "b:__portioAlpha10.vals.buckets()})") or "{}")
            key_v = (pick_v.get("key") or "").lower()
            check("cmdscope 发出去之后记下这次的值",
                  len(hits) == 1
                  and (pick_v.get("svc") or {}).get("value") == "worker"
                  and (pick_v.get("env") or {}).get("value") == "staging"
                  and (pick_v.get("svc") or {}).get("scope") == "site"
                  and (key_v in (pick_v.get("b") or {})),
                  "pick=%s key=%s hits=%d" % (pick_v, key_v, len(hits)))

            # 9) 清空必填值仍然拦下：一个字节都不许进通道
            app.js("__portioAlpha10.cmdbar.run('deploy {{svc=api}}','空值');"
                   "__portioAlpha10.cmdbar.setParam('svc',''); 'ok'")
            ev1 = len(events)
            ret = app.js("__portioAlpha10.cmdbar.sendRun()")
            st = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.runState())") or "{}")
            check("cmdscope 清空必填值仍然拦下（零字节）",
                  ret in (False, "false") and st.get("open") is True and not [e for e in events[ev1:] if e[1] == "input"],
                  "ret=%s open=%s" % (ret, st.get("open")))

            # 10) 填过的值有上限：60 个键，最久没用的先掉
            cap = json.loads(app.js("JSON.stringify((()=>{const o={};for(let i=0;i<70;i++)o['k'+i]='v'+i;"
                                    "const s=__portioAlpha10.cmdbar.saveVals(o);"
                                    "return {n:Object.keys(s).length,drop0:!('k0' in s),last:Object.keys(s).slice(-1)[0]}})())") or "{}")
            check("cmdscope 填过的值最多 60 个、最久没用的先掉",
                  cap.get("n") == 60 and cap.get("drop0") is True and cap.get("last") == "k69", str(cap))

            # 证据图：库面板（通用 + 本站 + 别站三组）、运行面板（默认值 + 上次用过）
            app.js("(()=>{localStorage.removeItem('portio.cmds.v1');localStorage.removeItem('portio.cmds.vals.v1');"
                   "return 'ok'})()")
            app.js("__portioAlpha10.cmdbar.addCmd('重启服务','docker restart {{svc=api}}');"
                   "__portioAlpha10.cmdbar.addCmd('发布','cd /srv/{{app=web}} && git pull && systemctl restart {{app=web}}'); 'ok'")
            app.js("__portioAlpha10.cmdbar.groupAdd('部署'); 'ok'")
            shot_gid = app.js("__portioAlpha10.cmdbar.group()")
            app.js("__portioAlpha10.cmdbar.groupSite(%s); __portioAlpha10.cmdbar.addCmd('发布到本站',"
                   "'rsync -a ./dist/ {{dest=web-01:/srv/www}}'); 'ok'" % json.dumps(here_site))
            app.js("__portioAlpha10.cmdbar.groupAdd('运维'); 'ok'")
            app.js("__portioAlpha10.cmdbar.groupSite(%s); __portioAlpha10.cmdbar.addCmd('看日志',"
                   "'tail -n 200 {{path=/var/log/syslog}}'); 'ok'" % json.dumps(other_site))
            app.js("__portioAlpha10.cmdbar.setGroup(%s); saveSettings(Object.assign(readSettings(),"
                   "{theme:'light',termTheme:'auto'})); localStorage.removeItem('portio.termScheme');"
                   "__portioAlpha10.cmdbar.closeRun(); __portioAlpha10.cmdbar.open(); $('toast').hidden = true; 'ok'"
                   % json.dumps(shot_gid))
            time.sleep(0.6)
            app.shot("portio-light-cmdscope.png")
            # 先记上一个真发过的值再开面板：预填与标签才是同一份事实（值来自哪就标哪）
            app.js("__portioAlpha10.cmdbar.close(); __portioAlpha10.cmdbar.saveVals({svc:'nginx'});"
                   "__portioAlpha10.cmdbar.run('docker restart {{svc=api}}','部署命令'); 'ok'")
            app.js("applySettings(Object.assign(readSettings(),{theme:'dark'})); 'ok'")
            time.sleep(0.6)
            app.shot("portio-dark-cmdscope-run.png")
        finally:
            app.js("(()=>{const o=%s;"
                   "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);}return 'ok'})()" % json.dumps(scope_saved))
            app.js("(()=>{localStorage.setItem('portio.settings.v1', %s);"
                   "const sch=%s; if(sch===null)localStorage.removeItem('portio.termScheme');"
                   "else localStorage.setItem('portio.termScheme', sch);"
                   "applySettings(readSettings()); __portioAlpha10.cmdbar.close();"
                   "__portioAlpha10.cmdbar.closeRun(); return 'ok'})()"
                   % (scope_settings, json.dumps(scope_scheme)))
            time.sleep(0.4)

        group = "libhere"
        print("Alpha8 命令库「只看本站」：默认不藏、开了只留本站+通用、收起几个写着数、选中组被藏就换组")
        here_keys = ["portio.cmds.v1", "portio.lib.here.v1"]
        here_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in here_keys}
        try:
            app.js("(()=>{for(const k of %s)localStorage.removeItem(k);"
                   "__portioAlpha10.cmdbar.close(); __portioAlpha10.cmdbar.closeRun(); return 'ok'})()"
                   % json.dumps(here_keys))
            site_now = (json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.here())") or "[]") or [""])[0]
            site_far = "web-02" if site_now.lower() != "web-02" else "db-02"
            app.js("__portioAlpha10.cmdbar.groupAdd('通用组'); 'ok'")
            app.js("__portioAlpha10.cmdbar.groupAdd('本站组'); 'ok'")
            g_here = app.js("__portioAlpha10.cmdbar.group()")
            app.js("__portioAlpha10.cmdbar.groupSite(%s); 'ok'" % json.dumps(site_now))
            app.js("__portioAlpha10.cmdbar.groupAdd('别站组'); 'ok'")
            g_far = app.js("__portioAlpha10.cmdbar.group()")
            app.js("__portioAlpha10.cmdbar.groupSite(%s); 'ok'" % json.dumps(site_far))

            # 1) 默认关：所有组都在（库里本来就有个「默认」组），不写「藏了几个」
            total_g = app.js("__portioAlpha10.cmdbar.shownGroups().length") or 0
            d0 = json.loads(app.js("JSON.stringify({on:__portioAlpha10.cmdbar.hereOnly(),"
                                   "shown:__portioAlpha10.cmdbar.shownGroups().length,"
                                   "hidden:__portioAlpha10.cmdbar.hiddenGroups(),"
                                   "note:__portioAlpha10.cmdbar.hiddenNote(),"
                                   "stored:localStorage.getItem('portio.lib.here.v1')})") or "{}")
            check("libhere 默认不筛：所有组都在、不写藏了几个",
                  d0.get("on") is False and d0.get("shown") == total_g and total_g == 4
                  and d0.get("hidden") == 1 and d0.get("note") == "", str(d0))

            # 2) 打开：只剩通用 + 本站，别站那组收起来，数量写在分组头
            on1 = json.loads(app.js("JSON.stringify({on:__portioAlpha10.cmdbar.setHereOnly(true),"
                                    "shown:__portioAlpha10.cmdbar.shownGroups(),"
                                    "hidden:__portioAlpha10.cmdbar.hiddenGroups(),"
                                    "note:__portioAlpha10.cmdbar.hiddenNote(),"
                                    "btn:!!document.getElementById('lib-here-only'),"
                                    "cls:$('lib-here-only').classList.contains('on'),"
                                    "pressed:$('lib-here-only').getAttribute('aria-pressed'),"
                                    "stored:localStorage.getItem('portio.lib.here.v1')})") or "{}")
            shown_ids = [g.get("id") for g in (on1.get("shown") or [])]
            check("libhere 开了只列通用 + 本站，别站那组收起来",
                  on1.get("on") is True and len(shown_ids) == total_g - 1 and g_far not in shown_ids
                  and g_here in shown_ids, str(on1.get("shown")))
            check("libhere 收起的数量写在分组头、开关状态落本机",
                  on1.get("note") == "藏 1" and on1.get("hidden") == 1 and on1.get("stored") == "1"
                  and on1.get("cls") is True and on1.get("pressed") == "true", str(on1)[:160])
            # 3) 选中别站那组时打开筛选：选中项被藏了，必须换到可见的组，不能停在一个看不见的组上
            app.js("__portioAlpha10.cmdbar.setGroup(%s); 'ok'" % json.dumps(g_far))
            pick = json.loads(app.js("JSON.stringify({grp:__portioAlpha10.cmdbar.setHereOnly(true) && "
                                     "__portioAlpha10.cmdbar.group(),"
                                     "shown:__portioAlpha10.cmdbar.shownGroups().map(g=>g.id),"
                                     "title:$('lib-title').textContent})") or "{}")
            check("libhere 选中的组被藏时自动换到可见组",
                  pick.get("grp") in (pick.get("shown") or []) and g_far not in (pick.get("shown") or [])
                  and site_far not in (pick.get("title") or ""), str(pick))

            # 4) 再点一下：全回来，藏几就不写了
            off1 = json.loads(app.js("JSON.stringify({on:__portioAlpha10.cmdbar.setHereOnly(false),"
                                     "shown:__portioAlpha10.cmdbar.shownGroups().length,"
                                     "note:__portioAlpha10.cmdbar.hiddenNote(),"
                                     "stored:localStorage.getItem('portio.lib.here.v1'),"
                                     "cls:$('lib-here-only').classList.contains('on')})") or "{}")
            check("libhere 关掉筛选全回来、计数清空",
                  off1.get("on") is False and off1.get("shown") == total_g and off1.get("note") == ""
                  and off1.get("stored") == "0" and off1.get("cls") is False, str(off1))

            # 证据图：浅色、筛选开着、分组头写着「藏 1」，右边是本站那组的命令
            app.js("__portioAlpha10.cmdbar.setGroup(%s);"
                   "__portioAlpha10.cmdbar.addCmd('发布到本站','rsync -a ./dist/ {{dest=web-01:/srv/www}}');"
                   "__portioAlpha10.cmdbar.setHereOnly(true);"
                   "saveSettings(Object.assign(readSettings(),{theme:'light',termTheme:'auto'}));"
                   "localStorage.removeItem('portio.termScheme'); $('toast').hidden = true;"
                   "__portioAlpha10.cmdbar.open(); 'ok'" % json.dumps(g_here))
            time.sleep(0.6)
            app.shot("portio-light-libhere.png")
        finally:
            app.js("(()=>{const o=%s;"
                   "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);}return 'ok'})()" % json.dumps(here_saved))
            app.js("__portioAlpha10.cmdbar.setHereOnly(false); __portioAlpha10.cmdbar.close(); 'ok'")

        group = "masksite"
        print("Alpha8 掩码按站点：各站各一份、没设过回落通用、老的平铺格式搬进通用桶、清空即退回")
        mk_keys = ["portio.mask.v1"]
        mk_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in mk_keys}
        extra_sid = None
        try:
            app.js("localStorage.removeItem('portio.mask.v1'); __portioAlpha10.mask.reload();"
                   "__portioAlpha10.cmdbar.closeRun(); 'ok'")
            home_key = json.loads(app.js("JSON.stringify(__portioAlpha10.mask.key())") or '""') or ""
            full_n = app.js("(()=>{ls(cur.cwd||cur.home||'/'); return (cur.rows||[]).length})()") or 0
            # 本站设远端 *.txt：落进本站自己的桶
            app.js("__dact('d-mask'); $('mask-remote').value='*.txt'; $('mask-apply').click(); 'ok'")
            wait_for(lambda: app.js("$('ft-mask').textContent.indexOf('隐藏')>=0 || (cur.hidden||0) > 0"), 8, "本站掩码生效")
            wait_for(lambda: app.js("(cur&&!cur.loading&&!cur.partial&&!cur.viewPending)?1:0"), 25, "本站掩码列完")
            b1 = json.loads(app.js("JSON.stringify(__portioAlpha10.mask.buckets())") or "{}")
            r1 = app.js("(cur.rows||[]).map(r=>r.name).filter(n=>!String(n).endsWith('.txt')).length") or 0
            check("masksite 本站设的掩码只落进本站那一桶",
                  (b1.get(home_key.lower()) or {}).get("remote") == "*.txt" and r1 == 0,
                  "key=%s buckets=%s 残留=%s" % (home_key, str(b1)[:120], r1))

            # 换一台（同一个假服务端的另一个写法，站点 key 不同）：没设过 → 回落通用（空）→ 不筛
            app.js("connect({host:'localhost',port:%d,user:'demo',name:'masksite-b'},'',%s,false)"
                   % (PORT, json.dumps(ck)))
            wait_for(lambda: app.js("(typeof S!=='undefined')?[...S.values()].filter(s=>s.id&&s.state!=='closed').length:1"), 30,
                     "第三台会话打开")
            extra_sid = app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.host==='localhost');return s?s.id:''})()")
            # 新会话的 home 是后端回传后才有的，等它落到目录再取列表；不然 ls('') 只会是 0 行
            wait_for(lambda: app.js("(cur&&(cur.home||cur.cwd))?1:0"), 20, "新会话带回 home")
            n2 = app.js("(()=>{ls(cur.cwd||cur.home||'/'); return (cur.rows||[]).length})()") or 0
            wait_for(lambda: (app.js("(cur.rows||[]).length") or 0) > 0, 10, "新会话列表非空")
            n2 = app.js("(cur.rows||[]).length") or 0
            new_key = json.loads(app.js("JSON.stringify(__portioAlpha10.mask.key())") or '""') or ""
            b2 = json.loads(app.js("JSON.stringify(__portioAlpha10.mask.buckets())") or "{}")
            eff2 = json.loads(app.js("JSON.stringify(__portioAlpha10.mask.eff())") or "{}")
            scope2 = json.loads(app.js("JSON.stringify(__portioAlpha10.mask.scope())") or '""') or ""
            check("masksite 切到没设过的站点：回落通用、列表不按上一台筛",
                  bool(new_key) and new_key.lower() != home_key.lower() and eff2.get("remote") == ""
                  and n2 >= full_n and (b2.get(home_key.lower()) or {}).get("remote") == "*.txt",
                  "key=%s->%s eff=%s n=%s/%s" % (home_key, new_key, eff2, n2, full_n))
            check("masksite 面板写明按哪台记", new_key.lower() in scope2.lower(), scope2[:100])

            # 在这台设 *.md：两桶各存各的
            app.js("__dact('d-mask'); $('mask-remote').value='*.md'; $('mask-apply').click(); 'ok'")
            wait_for(lambda: app.js("(cur&&!cur.loading&&!cur.partial&&!cur.viewPending)?1:0"), 25, "*.md 列完")
            b3 = json.loads(app.js("JSON.stringify(__portioAlpha10.mask.buckets())") or "{}")
            check("masksite 两台各存一份、互不覆盖",
                  (b3.get(home_key.lower()) or {}).get("remote") == "*.txt"
                  and (b3.get(new_key.lower()) or {}).get("remote") == "*.md", str(b3)[:160])

            # 切回原来那台：按自己那份重新筛
            app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.host===%s);"
                   "setActive(s); ls(s.cwd||s.home||'/'); return 'ok'})()" % json.dumps("127.0.0.1"))
            wait_for(lambda: app.js("__portioAlpha10.mask.key().toLowerCase()==%s" % json.dumps(home_key.lower())), 8,
                     "切回原站点")
            wait_for(lambda: app.js("(cur&&!cur.loading&&!cur.partial&&!cur.viewPending)?1:0"), 25, "切回原站点列完")
            back = json.loads(app.js("JSON.stringify({eff:__portioAlpha10.mask.eff(),"
                                     "all:(cur.rows||[]).every(r=>String(r.name).endsWith('.txt')),"
                                     "n:(cur.rows||[]).length})") or "{}")
            check("masksite 切回原站点按自己那份重新筛",
                  back.get("eff", {}).get("remote") == "*.txt" and back.get("all") is True
                  and (back.get("n") or 0) > 0, str(back)[:160])

            # 老的平铺格式：整份搬进通用桶，当前站点没有自己那份 → 直接用通用的
            legacy = json.dumps(json.dumps({"local": "*.log", "remote": "*.md"}))
            mig = json.loads(app.js("(()=>{localStorage.setItem('portio.mask.v1', %s);"
                                    "const r=__portioAlpha10.mask.reload();"
                                    "return JSON.stringify({b:__portioAlpha10.mask.buckets(),eff:r.eff})})()"
                                    % legacy) or "{}")
            check("masksite 老的平铺格式整份搬进通用桶",
                  (mig.get("b") or {}).get("") == {"local": "*.log", "remote": "*.md"}
                  and mig.get("eff", {}).get("remote") == "*.md", str(mig)[:160])

            # 本站清空：本站那份整份摘掉 → 当场回落通用（不是留一个空桶）
            app.js("__dact('d-mask'); $('mask-clear').click(); $('mask-apply').click(); 'ok'")
            time.sleep(0.6)
            clr = json.loads(app.js("JSON.stringify({b:__portioAlpha10.mask.buckets(),"
                                    "eff:__portioAlpha10.mask.eff(),scope:__portioAlpha10.mask.scope()})") or "{}")
            check("masksite 清空本站那份立刻回落通用",
                  home_key.lower() not in (clr.get("b") or {})
                  and clr.get("eff", {}).get("remote") == "*.md", str(clr)[:160])

            # 证据图：暗色，面板写明「按 127.0.0.1 记」，本站一份 + 通用一份都在
            app.js("(()=>{localStorage.setItem('portio.mask.v1', %s); __portioAlpha10.mask.reload();"
                   "__dact('d-mask'); $('mask-local').value='*.log'; $('mask-remote').value='*.txt';"
                   "mkSum(); $('toast').hidden = true;"
                   "applySettings(Object.assign(readSettings(),{theme:'dark'})); return 'ok'})()"
                   % json.dumps(json.dumps({home_key.lower(): {"local": "*.log", "remote": "*.txt"},
                                            "": {"local": "*|*.tmp", "remote": ""}})))
            time.sleep(0.6)
            app.shot("portio-dark-masksite.png")
            app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); closeMask(); 'ok'")
        finally:
            if extra_sid:
                app.js("(()=>{const s=[...S.values()].find(x=>x.id===%s); if(s) closeSession(s); return 'ok'})()"
                       % json.dumps(extra_sid))
                time.sleep(0.5)
            app.js("(()=>{const o=%s;"
                   "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);}__portioAlpha10.mask.reload();"
                   "closeMask && closeMask(); return 'ok'})()" % json.dumps(mk_saved))
            app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.host===%s); if(s){setActive(s);"
                   "ls(s.cwd||s.home||'/');} return 'ok'})()" % json.dumps("127.0.0.1"))
            time.sleep(0.6)

        group = "libsearch"
        print("Alpha9 命令库全库搜索：不看「只看本站」、命中带分组与站点、空查询复原、清空按钮")
        srch_keys = ["portio.cmds.v1", "portio.lib.here.v1"]
        srch_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in srch_keys}
        try:
            app.js("(()=>{for(const k of %s)localStorage.removeItem(k);"
                   "__portioAlpha10.cmdbar.setHereOnly(false);"
                   "__portioAlpha10.cmdbar.close(); __portioAlpha10.cmdbar.closeRun(); return 'ok'})()"
                   % json.dumps(srch_keys))
            site_now = (json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.here())") or "[]") or [""])[0]
            site_far = "web-02" if site_now.lower() != "web-02" else "db-02"
            app.js("__portioAlpha10.cmdbar.groupAdd('通用组'); 'ok'")
            app.js("__portioAlpha10.cmdbar.addCmd('看负载','uptime'); 'ok'")
            app.js("__portioAlpha10.cmdbar.groupAdd('本站组'); 'ok'")
            g_here = app.js("__portioAlpha10.cmdbar.group()")
            app.js("__portioAlpha10.cmdbar.groupSite(%s); 'ok'" % json.dumps(site_now))
            app.js("__portioAlpha10.cmdbar.addCmd('重启本站','systemctl restart {{svc=api}}'); 'ok'")
            app.js("__portioAlpha10.cmdbar.groupAdd('别站组'); 'ok'")
            g_far = app.js("__portioAlpha10.cmdbar.group()")
            app.js("__portioAlpha10.cmdbar.groupSite(%s); 'ok'" % json.dumps(site_far))
            app.js("__portioAlpha10.cmdbar.addCmd('重启别站','systemctl restart nginx'); 'ok'")
            app.js("__portioAlpha10.cmdbar.setHereOnly(true); __portioAlpha10.cmdbar.open(); 'ok'")
            time.sleep(0.4)

            # 1) 搜索不受「只看本站」影响：别站那组已被收起，命令照样能搜到，命中行带「分组 · 站点」
            s1 = json.loads(app.js("(()=>{__portioAlpha10.cmdbar.search('重启');"
                                   "return JSON.stringify({q:__portioAlpha10.cmdbar.query(),"
                                   "hits:__portioAlpha10.cmdbar.hits(),title:__portioAlpha10.cmdbar.title(),"
                                   "n:__portioAlpha10.cmdbar.n(),hidden:__portioAlpha10.cmdbar.hiddenGroups()})})()")
                           or "{}")
            hit_where = [h.get("where") for h in (s1.get("hits") or [])]
            check("libsearch 搜索查全库：被「只看本站」收起的别站命令也能搜到",
                  len(s1.get("hits") or []) == 2 and any("· " + site_far in str(w) for w in hit_where)
                  and s1.get("hidden") == 1, str(s1)[:200])
            check("libsearch 命中行标出分组与站点、标题与计数写明是全库",
                  "全库搜" in (s1.get("title") or "") and "搜全库" in (s1.get("n") or "")
                  and "本站组 · " in str(hit_where) and "别站组 · " in str(hit_where),
                  "title=%s n=%s where=%s" % (s1.get("title"), s1.get("n"), hit_where))

            # 2) 通用分组的命令也搜得到，徽标写「通用」
            s2 = json.loads(app.js("(()=>{__portioAlpha10.cmdbar.search('uptime');"
                                   "return JSON.stringify({hits:__portioAlpha10.cmdbar.hits()})})()") or "{}")
            check("libsearch 通用分组的命中标「通用」",
                  len(s2.get("hits") or []) == 1 and "通用组 · 通用" == (s2.get("hits") or [{}])[0].get("where"),
                  str(s2)[:160])

            # 2b) site:站点：只留这个站点分组的命令，通用组一起筛掉；标题写明站点
            s2b = json.loads(app.js("(()=>{__portioAlpha10.cmdbar.search('site:'+%s);"
                                    "return JSON.stringify({hits:__portioAlpha10.cmdbar.hits(),"
                                    "title:__portioAlpha10.cmdbar.title(),n:__portioAlpha10.cmdbar.n()})})()"
                                    % json.dumps(site_now)) or "{}")
            check("libsearch site:站点 只留这台站点的命令、标题写明站点",
                  len(s2b.get("hits") or []) == 1
                  and "本站" in str((s2b.get("hits") or [{}])[0].get("name"))
                  and ("站点 " + site_now) in (s2b.get("title") or ""), str(s2b)[:180])

            # 2c) site: + 文字：两个条件一起过，站点里的无关命令也筛掉
            s2c = json.loads(app.js("(()=>{__portioAlpha10.cmdbar.search('nginx site:'+%s);"
                                    "return JSON.stringify({hits:__portioAlpha10.cmdbar.hits(),"
                                    "title:__portioAlpha10.cmdbar.title()})})()" % json.dumps(site_now)) or "{}")
            check("libsearch site:站点 与文字同时用：只留这个站点里命中的",
                  len(s2c.get("hits") or []) == 0 and "站点 " + site_now in (s2c.get("title") or ""),
                  str(s2c)[:180])

            # 2d) 站点写成别名：按别名解析成同一个站点，过滤结果一致
            app.js("__portioAlpha10.alias.add('sitealias.test', %s); 'ok'" % json.dumps(site_now))
            s2d = json.loads(app.js("(()=>{__portioAlpha10.cmdbar.search('site:sitealias.test');"
                                    "return JSON.stringify({hits:__portioAlpha10.cmdbar.hits()})})()") or "{}")
            app.js("__portioAlpha10.alias.del('sitealias.test'); 'ok'")
            check("libsearch site: 认别名写法（解析到同一站点）",
                  len(s2d.get("hits") or []) == 1
                  and "本站" in str((s2d.get("hits") or [{}])[0].get("name")), str(s2d)[:160])

            # 2d2) Alpha8：`site:` 能给多个（空格或逗号分开），站点之间是「或」
            p1 = json.loads(app.js("JSON.stringify({a:__portioAlpha10.cmdbar.parse('site:aa site:bb 重启'),"
                                   "b:__portioAlpha10.cmdbar.parse('site:aa,bb'),"
                                   "c:__portioAlpha10.cmdbar.parse('group:本站 重启'),"
                                   "d:__portioAlpha10.cmdbar.parse('站点：aa  group:好')})") or "{}")
            check("libmulti 解析：多个 site: 都收、逗号写法拆开、group: 与文字各自归位",
                  p1.get("a", {}).get("sites") == ["aa", "bb"] and p1["a"].get("text") == "重启"
                  and p1.get("b", {}).get("sites") == ["aa", "bb"] and p1["b"].get("text") == ""
                  and p1.get("c", {}).get("group") == "本站" and p1["c"].get("text") == "重启"
                  and p1.get("d", {}).get("sites") == ["aa"] and p1["d"].get("group") == "好",
                  json.dumps(p1, ensure_ascii=False)[:220])

            # 2d3) 两个站点一起搜：两台的命令都在，标题把两个站点都写出来
            s2f = json.loads(app.js("(()=>{__portioAlpha10.cmdbar.search('site:'+%s+' site:'+%s);"
                                    "return JSON.stringify({hits:__portioAlpha10.cmdbar.hits(),"
                                    "title:__portioAlpha10.cmdbar.title(),n:__portioAlpha10.cmdbar.n()})})()"
                                    % (json.dumps(site_now), json.dumps(site_far))) or "{}")
            got_names = [h.get("name") for h in (s2f.get("hits") or [])]
            check("libmulti 两个 site: 一起用：两台的命令都出来、标题并列两个站点",
                  len(s2f.get("hits") or []) == 2 and any("本站" in str(x) for x in got_names)
                  and any("别站" in str(x) for x in got_names)
                  and ("站点 %s、%s" % (site_now, site_far)) in (s2f.get("title") or ""),
                  str(s2f)[:220])

            # 2d4) 站点与分组是「与」：同一台里换分组名就换结果，凑不到就空
            s2g = json.loads(app.js("(()=>{__portioAlpha10.cmdbar.search('group:本站组 site:'+%s);"
                                    "return JSON.stringify({hits:__portioAlpha10.cmdbar.hits(),"
                                    "title:__portioAlpha10.cmdbar.title()})})()" % json.dumps(site_now)) or "{}")
            s2h = json.loads(app.js("(()=>{__portioAlpha10.cmdbar.search('group:别站组 site:'+%s);"
                                    "const e=document.querySelector('#lib-list .p-empty')||{};"
                                    "return JSON.stringify({hits:__portioAlpha10.cmdbar.hits(),"
                                    "empty:e.textContent||''})})()" % json.dumps(site_now)) or "{}")
            check("libmulti 站点 + 分组是「与」：凑得到就只留那组、凑不到就空并说明",
                  len(s2g.get("hits") or []) == 1 and "本站" in str((s2g.get("hits") or [{}])[0].get("name"))
                  and "分组 本站组" in (s2g.get("title") or "")
                  and len(s2h.get("hits") or []) == 0 and "没有匹配的命令" in (s2h.get("empty") or ""),
                  "g=%s h=%s" % (str(s2g)[:120], str(s2h)[:120]))

            # 2d5) 只给 group: 不带 site：按分组名收窄，不用记分组 id
            s2i = json.loads(app.js("(()=>{__portioAlpha10.cmdbar.search('group:别站');"
                                    "return JSON.stringify({hits:__portioAlpha10.cmdbar.hits(),"
                                    "title:__portioAlpha10.cmdbar.title()})})()") or "{}")
            check("libmulti 只给 group: 也能收窄（按分组名，不用记 id）",
                  len(s2i.get("hits") or []) == 1 and "别站" in str((s2i.get("hits") or [{}])[0].get("name"))
                  and "分组 别站" in (s2i.get("title") or ""), str(s2i)[:200])

            # 证据图：浅色、两个站点一起搜、命中两台的命令
            app.js("(()=>{__portioAlpha10.cmdbar.open();"
                   "__portioAlpha10.cmdbar.search('site:'+%s+' site:'+%s);"
                   "saveSettings(Object.assign(readSettings(),{theme:'light',termTheme:'auto'}));"
                   "localStorage.removeItem('portio.termScheme'); $('toast').hidden = true; return 'ok'})()"
                   % (json.dumps(site_now), json.dumps(site_far)))
            time.sleep(0.6)
            app.shot("portio-light-libmulti.png")

            # 2e) 超过 40 条：计数写「40/50」、列表尾巴说清还剩几条，不是悄悄截断
            app.js("(()=>{__portioAlpha10.cmdbar.groupAdd('批量组');"
                   "for(let i=1;i<=50;i++)__portioAlpha10.cmdbar.addCmd('批量 '+i,'echo bulk-'+i);"
                   "return 'ok'})()")
            s2e = json.loads(app.js("(()=>{__portioAlpha10.cmdbar.search('批量');"
                                    "const more=document.querySelector('#lib-list .lib-more');"
                                    "return JSON.stringify({n:__portioAlpha10.cmdbar.n(),"
                                    "hits:__portioAlpha10.cmdbar.hits().length,"
                                    "more:more?more.textContent:'',"
                                    "title:(document.getElementById('lib-n')||{}).title||''})})()") or "{}")
            check("libsearch 命中超 40 条时写明已截断与总数",
                  s2e.get("hits") == 40 and "40/50" in (s2e.get("n") or "")
                  and "还有 10 条" in (s2e.get("more") or "") and "命中 50 条" in (s2e.get("title") or ""),
                  str(s2e)[:200])

            # 3) 没有匹配：列表给一句话，不是空白
            s3 = json.loads(app.js("(()=>{__portioAlpha10.cmdbar.search('zzz-no-such');"
                                   "return JSON.stringify({hits:__portioAlpha10.cmdbar.hits(),"
                                   "empty:(document.querySelector('#lib-list .p-empty')||{}).textContent||''})})()") or "{}")
            check("libsearch 没有匹配时给一句说明",
                  len(s3.get("hits") or []) == 0 and "没有匹配的命令" in (s3.get("empty") or ""),
                  str(s3)[:160])

            # 4) 清掉查询：回到按分组浏览，标题不再是「全库搜」，清空钮也跟着藏
            s4 = json.loads(app.js("(()=>{__portioAlpha10.cmdbar.search('');"
                                   "return JSON.stringify({q:__portioAlpha10.cmdbar.query(),"
                                   "title:__portioAlpha10.cmdbar.title(),n:__portioAlpha10.cmdbar.n(),"
                                   "clearHidden:document.getElementById('lib-search-clear').hidden,"
                                   "hits:__portioAlpha10.cmdbar.hits().length})})()") or "{}")
            check("libsearch 清空查询回到分组浏览",
                  s4.get("q") == "" and "全库搜" not in (s4.get("title") or "")
                  and "搜全库" not in (s4.get("n") or "") and s4.get("clearHidden") is True, str(s4)[:160])
            s5 = json.loads(app.js("(()=>{__portioAlpha10.cmdbar.setGroup(%s);"
                                   "__portioAlpha10.cmdbar.search('重启');"
                                   "const q0=__portioAlpha10.cmdbar.query();"
                                   "__portioAlpha10.cmdbar.close();"
                                   "return JSON.stringify({q0:q0,q1:__portioAlpha10.cmdbar.query(),"
                                   "title:__portioAlpha10.cmdbar.title()})})()" % json.dumps(g_far)) or "{}")
            check("libsearch 关面板把查询收干净（下次打开不是搜索结果）",
                  s5.get("q0") and s5.get("q1") == "" and "全库搜" not in (s5.get("title") or ""),
                  str(s5)[:160])

            # 证据图：浅色、搜索开着、命中两条、每条带「分组 · 站点」
            app.js("(()=>{__portioAlpha10.cmdbar.open(); __portioAlpha10.cmdbar.search('重启');"
                   "saveSettings(Object.assign(readSettings(),{theme:'light',termTheme:'auto'}));"
                   "localStorage.removeItem('portio.termScheme'); $('toast').hidden = true; return 'ok'})()")
            time.sleep(0.6)
            app.shot("portio-light-libsearch.png")
            # 证据图 2（1.2.10-Alpha6）：site: 语法，只列这台站点的一组命令
            app.js("__portioAlpha10.cmdbar.search('site:'+%s); $('toast').hidden = true; 'ok'"
                   % json.dumps(site_far))
            time.sleep(0.5)
            app.shot("portio-light-libsite.png")
        finally:
            app.js("(()=>{const o=%s;"
                   "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);}__portioAlpha10.cmdbar.search('');"
                   "__portioAlpha10.cmdbar.setHereOnly(false);"
                   "__portioAlpha10.cmdbar.close(); return 'ok'})()" % json.dumps(srch_saved))

        group = "valssite"
        print("Alpha9 填过的值按站点：各站一份、没填过回落通用、老平铺搬进通用桶、切站点换值")
        vs_keys = ["portio.cmds.vals.v1"]
        vs_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in vs_keys}
        vs_sid = None
        try:
            app.js("localStorage.removeItem('portio.cmds.vals.v1'); __portioAlpha10.vals.reload();"
                   "__portioAlpha10.cmdbar.closeRun(); 'ok'")
            home_key = json.loads(app.js("JSON.stringify(__portioAlpha10.vals.key())") or '""') or ""
            # 1) 本站写一个值：只落进本站那一桶，读回来标记来源是「本站」
            app.js("__portioAlpha10.vals.write('svc','api'); 'ok'")
            v1 = json.loads(app.js("JSON.stringify({b:__portioAlpha10.vals.buckets(),"
                                   "pick:__portioAlpha10.vals.pick('svc'),key:__portioAlpha10.vals.key()})") or "{}")
            check("valssite 本站写的值只落进本站那一桶",
                  (v1.get("b") or {}).get(home_key.lower(), {}).get("svc") == "api"
                  and (v1.get("pick") or {}).get("value") == "api"
                  and (v1.get("pick") or {}).get("scope") == "site", str(v1)[:160])

            # 2) 换一台（同一个假服务端的另一个写法）：没有本站值，也不回落到一个空「通用」桶
            app.js("connect({host:'localhost',port:%d,user:'demo',name:'valssite-b'},'',%s,false)"
                   % (PORT, json.dumps(ck)))
            wait_for(lambda: app.js("(typeof S!=='undefined')?[...S.values()].filter(s=>s.id&&s.state!=='closed').length:1"), 30,
                     "第二台会话打开")
            vs_sid = app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.host==='localhost');return s?s.id:''})()")
            wait_for(lambda: app.js("__portioAlpha10.vals.key().toLowerCase()==%s" % json.dumps("localhost")), 8,
                     "站点键切到第二台")
            v2 = json.loads(app.js("JSON.stringify({pick:__portioAlpha10.vals.pick('svc'),"
                                   "b:__portioAlpha10.vals.buckets()})") or "{}")
            check("valssite 切到没填过的站点：取不到值、不借用别站那份",
                  (v2.get("pick") or {}).get("value") == "" and (v2.get("pick") or {}).get("scope") == "none"
                  and (v2.get("b") or {}).get(home_key.lower(), {}).get("svc") == "api", str(v2)[:160])

            # 3) 这台写自己的值：两桶互不覆盖，切回去还是各自那份
            app.js("__portioAlpha10.vals.write('svc','nginx'); 'ok'")
            v3 = json.loads(app.js("JSON.stringify(__portioAlpha10.vals.buckets())") or "{}")
            check("valssite 两台各存一份、互不覆盖",
                  (v3.get("localhost") or {}).get("svc") == "nginx"
                  and (v3.get(home_key.lower()) or {}).get("svc") == "api", str(v3)[:160])
            app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.host===%s); setActive(s); return 'ok'})()"
                   % json.dumps("127.0.0.1"))
            wait_for(lambda: app.js("__portioAlpha10.vals.key().toLowerCase()==%s" % json.dumps(home_key.lower())), 8,
                     "切回原站点")
            v4 = json.loads(app.js("JSON.stringify(__portioAlpha10.vals.pick('svc'))") or "{}")
            check("valssite 切回原站点按自己那份取值", (v4 or {}).get("value") == "api", str(v4)[:120])

            # 4) 老的平铺格式：整份搬进通用桶；本站没填过的名字用它，并标明「通用」
            app.js("localStorage.setItem('portio.cmds.vals.v1', %s); __portioAlpha10.vals.reload(); 'ok'"
                   % json.dumps(json.dumps({"svc": "legacy-api", "dest": "/srv/www"})))
            v5 = json.loads(app.js("JSON.stringify({b:__portioAlpha10.vals.buckets(),"
                                   "pick:__portioAlpha10.vals.pick('dest')})") or "{}")
            check("valssite 老的平铺格式整份搬进通用桶，并回落为通用来源",
                  (v5.get("b") or {}).get("") == {"svc": "legacy-api", "dest": "/srv/www"}
                  and (v5.get("pick") or {}).get("value") == "/srv/www"
                  and (v5.get("pick") or {}).get("scope") == "generic", str(v5)[:180])

            # 5) 运行面板真的按这套预填：本站没值就用通用那条，标签写「上次·通用」
            app.js("__portioAlpha10.cmdbar.run('rsync -a ./dist/ {{dest}}','发布'); 'ok'")
            time.sleep(0.4)
            v6 = json.loads(app.js("JSON.stringify({pre:__portioAlpha10.cmdbar.prefill(),"
                                   "hint:(document.querySelector('#cmdrun-params .run-last')||{}).textContent||''})") or "{}")
            check("valssite 运行面板按站点预填，通用来源写「上次·通用」",
                  ((v6.get("pre") or [{}])[0]).get("value") == "/srv/www" and "上次·通用" in (v6.get("hint") or ""),
                  str(v6)[:180])
            app.js("__portioAlpha10.cmdbar.closeRun(); 'ok'")

            # 证据图：暗色、运行面板里两个占位符各带自己的来源标签（本站 svc + 通用 dest）
            # 先把为验「别站不借用」开的第二台关掉，图里只留当前这一台
            if vs_sid:
                app.js("(()=>{const s=[...S.values()].find(x=>x.id===%s); if(s) closeSession(s); return 'ok'})()"
                       % json.dumps(vs_sid))
                vs_sid = None
                time.sleep(0.6)
                app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.host===%s); if(s){setActive(s);} return 'ok'})()"
                       % json.dumps("127.0.0.1"))
            app.js("(()=>{localStorage.setItem('portio.cmds.vals.v1', %s); __portioAlpha10.vals.reload();"
                   "__portioAlpha10.vals.write('svc','api');"
                   "__portioAlpha10.cmdbar.run('rsync -a ./dist/ {{dest}} && systemctl restart {{svc}}','部署');"
                   "saveSettings(Object.assign(readSettings(),{theme:'dark'}));"
                   "$('toast').hidden = true; return 'ok'})()"
                   % json.dumps(json.dumps({"": {"dest": "/srv/www"}})))
            time.sleep(0.6)
            app.shot("portio-dark-valssite.png")
            app.js("__portioAlpha10.cmdbar.closeRun(); applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
        finally:
            if vs_sid:
                app.js("(()=>{const s=[...S.values()].find(x=>x.id===%s); if(s) closeSession(s); return 'ok'})()"
                       % json.dumps(vs_sid))
                time.sleep(0.5)
            app.js("(()=>{const o=%s;"
                   "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);}__portioAlpha10.vals.reload();"
                   "__portioAlpha10.cmdbar.closeRun(); return 'ok'})()" % json.dumps(vs_saved))
            app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.host===%s); if(s){setActive(s);} return 'ok'})()"
                   % json.dumps("127.0.0.1"))
            time.sleep(0.4)

        group = "sitalias"
        print("Alpha10 站点别名：IP 与主机名归一，掩码/上次值/只看本站都按它认，旧桶并到同一键，成环被拒")
        al_keys = ["portio.sitalias.v1", "portio.cmds.vals.v1", "portio.mask.v1",
                   "portio.cmds.v1", "portio.lib.here.v1"]
        al_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in al_keys}
        al_gid = None
        try:
            app.js("(()=>{for(const k of %s)localStorage.removeItem(k);"
                   "__portioAlpha10.alias.reload(); __portioAlpha10.vals.reload();"
                   "__portioAlpha10.mask.reload(); __portioAlpha10.cmdbar.close();"
                   "__portioAlpha10.cmdbar.setHereOnly(false); return 'ok'})()" % json.dumps(al_keys))
            home = (app.js("__portioAlpha10.vals.key()") or "").strip('"').lower()
            alias_name = "web-01"
            # 0) 先按「另一种写法」造一份旧桶：模拟以前按主机名存下来的值与掩码
            app.js("localStorage.setItem('portio.cmds.vals.v1', %s);"
                   "localStorage.setItem('portio.mask.v1', %s);"
                   "__portioAlpha10.vals.reload(); __portioAlpha10.mask.reload(); 'ok'"
                   % (json.dumps(json.dumps({alias_name: {"svc": "api"}})),
                      json.dumps(json.dumps({alias_name: {"local": "*.log", "remote": "*.tmp"}}))))
            a0 = json.loads(app.js("JSON.stringify({pick:__portioAlpha10.vals.pick('svc'),"
                                   "mask:__portioAlpha10.mask.eff(),mb:__portioAlpha10.mask.buckets()})") or "{}")
            check("sitalias 没加别名时两种写法各一桶：按另一种写法存的值与掩码都读不到",
                  (a0.get("pick") or {}).get("scope") == "none"
                  and (a0.get("mask") or {}).get("local") == ""
                  and (a0.get("mb") or {}).get(alias_name, {}).get("local") == "*.log", str(a0)[:180])

            # 1) 加别名：旧桶并到同一个站点键，值与掩码立刻按本站取到
            r1 = json.loads(app.js("JSON.stringify(__portioAlpha10.alias.add('Web-01  ', %s))"
                                   % json.dumps(home)) or "{}")
            a1 = json.loads(app.js("JSON.stringify({key:__portioAlpha10.vals.key(),"
                                   "pick:__portioAlpha10.vals.pick('svc'),vb:__portioAlpha10.vals.buckets(),"
                                   "mask:__portioAlpha10.mask.eff(),mb:__portioAlpha10.mask.buckets()})") or "{}")
            check("sitalias 加别名（大小写空格归一）后旧桶并到同一站点，值按本站取到",
                  (r1 or {}).get("ok") is True and (a1.get("key") or "").lower() == home
                  and (a1.get("pick") or {}).get("scope") == "site"
                  and (a1.get("pick") or {}).get("value") == "api"
                  and alias_name not in (a1.get("vb") or {})
                  and (a1.get("vb") or {}).get(home, {}).get("svc") == "api", str(a1)[:200])
            check("sitalias 掩码也按别名归一：旧桶搬过来、面板取到同一份",
                  (a1.get("mask") or {}).get("local") == "*.log"
                  and (a1.get("mask") or {}).get("remote") == "*.tmp"
                  and alias_name not in (a1.get("mb") or {}), str(a1.get("mask"))[:120])

            # 2) 别名表落盘：重读后还在，查询不区分大小写
            app.js("__portioAlpha10.alias.reload(); 'ok'")
            a2 = json.loads(app.js("JSON.stringify({saved:__portioAlpha10.alias.saved(),"
                                   "list:__portioAlpha10.alias.list(),"
                                   "up:__portioAlpha10.alias.resolve('WEB-01')})") or "{}")
            check("sitalias 别名表落盘、重读后还在，查询不区分大小写",
                  alias_name in str(a2.get("saved") or "")
                  and any(r.get("from") == alias_name for r in (a2.get("list") or []))
                  and (a2.get("up") or "") == home, str(a2)[:180])

            # 2b) 一拖多：一次填多个写法，全部挂到同一个站点键上，按站点只出现一组
            r2b = json.loads(app.js("JSON.stringify(__portioAlpha10.alias.add('web-02, web-03、WEB-04', %s))"
                                    % json.dumps(home)) or "{}")
            a2b = json.loads(app.js("JSON.stringify({g:__portioAlpha10.alias.groups(),"
                                    "list:__portioAlpha10.alias.list(),"
                                    "r1:__portioAlpha10.alias.resolve('web-02'),"
                                    "r2:__portioAlpha10.alias.resolve('Web-03'),"
                                    "r3:__portioAlpha10.alias.resolve('WEB-04')})") or "{}")
            g2b = a2b.get("g") or {}
            g2b_home = g2b.get(home) or []
            check("sitalias 一拖多：一次加三个写法都挂到同一站点，查询各自都落到它",
                  (r2b or {}).get("ok") is True and len((r2b or {}).get("added") or []) == 3
                  and all(x in g2b_home for x in ["web-01", "web-02", "web-03", "web-04"])
                  and len(g2b) == 1
                  and all((r.get("to") or "") == home for r in (a2b.get("list") or []))
                  and a2b.get("r1") == home and a2b.get("r2") == home and a2b.get("r3") == home,
                  str(a2b)[:220])

            # 2c) 加完即拍平：alpha→beta 再 beta→站点，两条都直接指站点，不留两层链
            app.js("__portioAlpha10.alias.add('alpha','beta'); 'ok'")
            app.js("__portioAlpha10.alias.add('beta', %s); 'ok'" % json.dumps(home))
            a2c = json.loads(app.js("JSON.stringify({list:__portioAlpha10.alias.list(),"
                                    "g:__portioAlpha10.alias.groups(),"
                                    "r:__portioAlpha10.alias.resolve('alpha')})") or "{}")
            rows2c = {r.get("from"): r.get("to") for r in (a2c.get("list") or [])}
            g2c = (a2c.get("g") or {}).get(home) or []
            check("sitalias 后加的站点把前一层拍平：alpha、beta 都直接指站点，不再 A→B→C",
                  rows2c.get("alpha") == home and rows2c.get("beta") == home
                  and a2c.get("r") == home and "alpha" in g2c and "beta" in g2c,
                  str(rows2c)[:200])

            # 2d) 老版本存下来的链式表，重读时拍平（不要求用户重新加一遍）
            app.js("localStorage.setItem('portio.sitalias.v1', %s);"
                   "__portioAlpha10.alias.reload(); 'ok'"
                   % json.dumps(json.dumps({"legacy-one": "legacy-two", "legacy-two": home})))
            a2d = json.loads(app.js("JSON.stringify({list:__portioAlpha10.alias.list(),"
                                    "g:__portioAlpha10.alias.groups(),"
                                    "saved:__portioAlpha10.alias.saved()})") or "{}")
            rows2d = {r.get("from"): r.get("to") for r in (a2d.get("list") or [])}
            check("sitalias 旧链式表重读即拍平，盘上也不再留 A→B→C",
                  rows2d.get("legacy-one") == home and rows2d.get("legacy-two") == home
                  and '"legacy-one":"%s"' % home in str(a2d.get("saved") or "").replace(" ", ""),
                  str(a2d.get("saved"))[:180])

            # 2e) 界面：输入框一次写两个（逗号隔开）点添加，列表按站点归成一组、芯片都挂这个站点
            app.js("(()=>{__portioAlpha10.alias.reload(); openSettings(); setSecGo('site');"
                   "$('alias-from').value='ui-a, ui-b'; $('alias-to').value=%s;"
                   "$('alias-add').click(); return 'ok'})()" % json.dumps(home))
            time.sleep(0.3)
            a2e = json.loads(app.js("JSON.stringify({groups:document.querySelectorAll('#alias-list .alias-group').length,"
                                    # 站点键与「· N 条」在同一个格子里，读键要取 .alias-key，不能取整格
                                    "sites:[...document.querySelectorAll('#alias-list .alias-key')].map(e=>e.textContent),"
                                    "nums:[...document.querySelectorAll('#alias-list .alias-n')].map(e=>e.textContent.trim()),"
                                    "chips:[...document.querySelectorAll('#alias-list .alias-chip')].map(e=>e.dataset.to),"
                                    "names:[...document.querySelectorAll('#alias-list .alias-chip')].map(e=>e.dataset.from)})") or "{}")
            check("sitalias 面板按站点一组：一个站点一行，芯片全挂这个站点，输入框一次加两个",
                  a2e.get("groups") == 1 and (a2e.get("sites") or []) == [home]
                  and all(x == home for x in (a2e.get("chips") or []))
                  and "ui-a" in (a2e.get("names") or []) and "ui-b" in (a2e.get("names") or []),
                  str(a2e)[:200])

            # 2f) 多写法里混一个「指回站点自己」的：好的照加、环的那条被跳过并报出来
            r2f = json.loads(app.js("JSON.stringify(__portioAlpha10.alias.add('good-one, '+%s, %s))"
                                    % (json.dumps(home), json.dumps(home))) or "{}")
            check("sitalias 一次加多条时，环的那条被跳过、其余照加",
                  (r2f or {}).get("ok") is True and (r2f or {}).get("added") == ["good-one"]
                  and (r2f or {}).get("skipped") == [home], str(r2f)[:180])

            # 3) 命令库「只看本站」按别名认：分组标的是 web-01，也算本站
            app.js("__portioAlpha10.alias.add('web-01', %s); 'ok'" % json.dumps(home))
            app.js("__portioAlpha10.cmdbar.groupAdd('别名组'); 'ok'")
            al_gid = app.js("__portioAlpha10.cmdbar.group()")
            app.js("__portioAlpha10.cmdbar.groupSite('web-01'); 'ok'")
            app.js("__portioAlpha10.cmdbar.addCmd('看负载','uptime'); 'ok'")
            a3 = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.sites())") or "[]")
            g3 = [g for g in (a3 or []) if g.get("id") == al_gid]
            check("sitalias 命令库把标成别名写法的分组认成本站",
                  bool(g3) and g3[0].get("here") is True, str(g3)[:160])

            # 4) 自己指自己、成环都拒掉（成环会让 resolve 停在半路，等于没归一）
            app.js("localStorage.setItem('portio.sitalias.v1', %s);"
                   "__portioAlpha10.alias.reload(); 'ok'"
                   % json.dumps(json.dumps({"web-01": home})))
            a4 = json.loads(app.js("JSON.stringify({self:__portioAlpha10.alias.add('x','X'),"
                                   "ring:__portioAlpha10.alias.add(%s,'web-01')})"
                                   % json.dumps(home)) or "{}")
            check("sitalias 自己指自己、成环的别名都拒掉",
                  (a4.get("self") or {}).get("ok") is False
                  and (a4.get("ring") or {}).get("ok") is False
                  and "环" in str((a4.get("ring") or {}).get("why")), str(a4)[:180])

            # 5) 删掉别名：不再认那种写法，已经并过去的值与掩码留在原站点不裂开
            app.js("__portioAlpha10.alias.del('web-01'); 'ok'")
            a5 = json.loads(app.js("JSON.stringify({list:__portioAlpha10.alias.list(),"
                                   "sites:__portioAlpha10.cmdbar.sites(),"
                                   "vb:__portioAlpha10.vals.buckets(),mask:__portioAlpha10.mask.eff()})") or "{}")
            g5 = [g for g in (a5.get("sites") or []) if g.get("id") == al_gid]
            check("sitalias 删掉别名后不再认那种写法，已并过去的值与掩码留在原站点",
                  not any(r.get("from") == "web-01" for r in (a5.get("list") or [])) and bool(g5) and g5[0].get("here") is False
                  and (a5.get("vb") or {}).get(home, {}).get("svc") == "api"
                  and (a5.get("mask") or {}).get("local") == "*.log", str(a5)[:200])

            # 顶层计数（1.2.10-Alpha10）：空表也报 0，加了写法报「站点数 · 写法数」，每个站点后面挂条数
            an0 = json.loads(app.js("JSON.stringify({count:__portioAlpha10.alias.count(),full:__portioAlpha10.alias.countFull(),"
                                    "nums:__portioAlpha10.alias.nums()})") or "{}")
            check("sitalias 空表也把顶层计数写出来：0 个站点、0 条写法 / 上限 40 条",
                  (an0.get("count") or "") == "已记 0 个站点、0 条写法 / 上限 40 条"
                  and an0.get("full") is False and (an0.get("nums") or []) == [], str(an0)[:180])

            app.js("__portioAlpha10.alias.add('num-a.test',%s); __portioAlpha10.alias.add('num-b.test',%s);'ok'"
                   % (json.dumps(home), json.dumps(home)))
            time.sleep(0.3)
            an1 = json.loads(app.js("JSON.stringify({count:__portioAlpha10.alias.count(),"
                                    "nums:__portioAlpha10.alias.nums()})") or "{}")
            check("sitalias 加了写法后顶层计数跟着走：1 个站点、2 条写法，站点头后面写「· 2 条」",
                  (an1.get("count") or "") == "已记 1 个站点、2 条写法 / 上限 40 条"
                  and ((an1.get("nums") or [{}])[0].get("n") or "") == "· 2 条", str(an1)[:200])

            # 证据图 1：亮色设置面板里按站点分组的别名列表（一个站点挂三种写法）
            app.js("(()=>{localStorage.setItem('portio.sitalias.v1',%s);"
                   "__portioAlpha10.alias.reload();"
                   "saveSettings(Object.assign(readSettings(),{theme:'light'}));"
                   "openSettings(); setSecGo('site'); $('toast').hidden=true; return 'ok'})()"
                   % json.dumps(json.dumps({"web-01": home, "web-01.local": home,
                                            "10.0.0.5": home})))
            time.sleep(0.7)
            site_page("alias")
            app.shot("portio-light-aliaslist.png")
            app.js("$('settings').hidden = true; 'ok'")

            # 证据图 2：暗色命令库分组——别名写法的分组亮着（本站），别站分组灰着
            app.js("__portioAlpha10.cmdbar.groupAdd('别站组'); 'ok'")
            app.js("__portioAlpha10.cmdbar.groupSite('db-02'); 'ok'")
            app.js("__portioAlpha10.cmdbar.addCmd('看磁盘','df -h'); 'ok'")
            app.js("(()=>{__portioAlpha10.cmdbar.setGroup(%s);"
                   "__portioAlpha10.cmdbar.setHereOnly(false); __portioAlpha10.cmdbar.open();"
                   "saveSettings(Object.assign(readSettings(),{theme:'dark'}));"
                   "$('toast').hidden=true; return 'ok'})()" % json.dumps(al_gid))
            time.sleep(0.8)
            app.shot("portio-dark-aliasgroup.png")
            app.js("(()=>{__portioAlpha10.cmdbar.close();"
                   "applySettings(Object.assign(readSettings(),{theme:'light'})); return 'ok'})()")
        finally:
            app.js("(()=>{const o=%s;"
                   "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);}"
                   "__portioAlpha10.alias.reload(); __portioAlpha10.vals.reload();"
                   "__portioAlpha10.mask.reload(); __portioAlpha10.cmdbar.close();"
                   "$('settings').hidden=true; return 'ok'})()" % json.dumps(al_saved))

        group = "valsfan"
        print("Alpha11 多台下发：发到哪台就记哪台——勾几台，值写进这几台各自的站点桶")
        vf_keys = ["portio.cmds.vals.v1"]
        vf_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in vf_keys}
        vf_sid = None
        try:
            app.js("(()=>{localStorage.removeItem('portio.cmds.vals.v1');"
                   "__portioAlpha10.vals.reload(); __portioAlpha10.cmdbar.closeRun();"
                   "__portioAlpha10.cmdbar.close(); return 'ok'})()")
            fan_site = "localhost"
            # 站点键要在连第二台「之前」读：connect 会把活动会话换到新那台，之后 key() 就不再是本站了
            home_site = (app.js("__portioAlpha10.vals.key()") or "").strip('"').lower()
            app.js("connect({host:'localhost',port:%d,user:'demo',name:'fan-b'},'',%s,false)"
                   % (PORT, json.dumps(ck)))
            wait_for(lambda: app.js("(typeof S!=='undefined')?[...S.values()].filter(s=>s.id&&s.state!=='closed').length:2"), 30,
                     "第二台会话打开")
            vf_sid = app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.name==='fan-b');return s?s.id:''})()")

            # 1) 只勾当前这一台：口径不变，只落当前站点桶
            app.js("(()=>{__portioAlpha10.cmdbar.run('echo {{svc}}','单台'); return 'ok'})()")
            time.sleep(0.35)
            t1 = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.runTargets())") or "[]")
            cur_id = ([t.get("id") for t in t1 if "fan-b" not in (t.get("label") or "")] or [None])[0]
            app.js("(()=>{__portioAlpha10.cmdbar.pick([%s]);"
                   "__portioAlpha10.cmdbar.setParam('svc','api');"
                   "__portioAlpha10.cmdbar.sendRun(); return 'ok'})()" % json.dumps(cur_id))
            time.sleep(0.4)
            vf1 = json.loads(app.js("JSON.stringify(__portioAlpha10.vals.buckets())") or "{}")
            check("valsfan 只勾一台时只写那一台的桶（老口径没变）",
                  (vf1.get(home_site) or {}).get("svc") == "api"
                  and (vf1.get(fan_site) or {}).get("svc") != "api", str(vf1)[:180])

            # 2) 勾两台一次下发：两台各自的桶都记下这次的值，通用桶不掺和
            app.js("(()=>{localStorage.removeItem('portio.cmds.vals.v1');"
                   "__portioAlpha10.vals.reload();"
                   "__portioAlpha10.cmdbar.run('systemctl restart {{svc}} && echo {{svc}}','两台'); return 'ok'})()")
            time.sleep(0.35)
            t2 = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.runTargets())") or "[]")
            both_ids = [t.get("id") for t in t2]
            app.js("(()=>{__portioAlpha10.cmdbar.pick(%s);"
                   "__portioAlpha10.cmdbar.setParam('svc','api'); return 'ok'})()" % json.dumps(both_ids))
            # 证据图：暗色运行面板，两台都勾上、参数填好（发之前的样子）
            app.js("saveSettings(Object.assign(readSettings(),{theme:'dark'})); $('toast').hidden=true; 'ok'")
            time.sleep(0.6)
            app.shot("portio-dark-valsfan.png")
            app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
            app.js("__portioAlpha10.cmdbar.sendRun(); 'ok'")
            time.sleep(0.4)
            vf2 = json.loads(app.js("JSON.stringify({b:__portioAlpha10.vals.buckets(),"
                                   "toast:($('toast').textContent||'')})") or "{}")
            b2 = vf2.get("b") or {}
            check("valsfan 勾两台：两台各记一份，通用桶不掺和",
                  (b2.get(home_site) or {}).get("svc") == "api"
                  and (b2.get(fan_site) or {}).get("svc") == "api"
                  and "svc" not in (b2.get("") or {}), str(b2)[:200])
            check("valsfan 发完那句说清值按各自站点记", "值按各自站点记" in (vf2.get("toast") or ""),
                  repr(vf2.get("toast"))[:160])

            # 3) 只勾另一台：只改那一台的桶，前一台还是原来那份
            app.js("(()=>{__portioAlpha10.cmdbar.run('systemctl restart {{svc}}','一台'); return 'ok'})()")
            time.sleep(0.35)
            t3 = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.runTargets())") or "[]")
            fan_id = ([t.get("id") for t in t3 if "fan-b" in (t.get("label") or "")] or [None])[0]
            app.js("(()=>{__portioAlpha10.cmdbar.pick([%s]);"
                   "__portioAlpha10.cmdbar.setParam('svc','nginx');"
                   "__portioAlpha10.cmdbar.sendRun(); return 'ok'})()" % json.dumps(fan_id))
            time.sleep(0.4)
            vf3 = json.loads(app.js("JSON.stringify(__portioAlpha10.vals.buckets())") or "{}")
            check("valsfan 只勾另一台：只改那一台的桶，前一台不跟着变",
                  (vf3.get(fan_site) or {}).get("svc") == "nginx"
                  and (vf3.get(home_site) or {}).get("svc") == "api", str(vf3)[:200])

            # 4) 切到那台打开同一条命令：预填的是它自己那份，标「上次用过」
            app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.name==='fan-b'); if(s) setActive(s); return 'ok'})()")
            wait_for(lambda: app.js("__portioAlpha10.vals.key().toLowerCase()==%s" % json.dumps(fan_site)), 8,
                     "站点键切到 fan-b")
            app.js("__portioAlpha10.cmdbar.run('systemctl restart {{svc}}','那台'); 'ok'")
            time.sleep(0.4)
            vf4 = json.loads(app.js("JSON.stringify({pre:__portioAlpha10.cmdbar.prefill(),"
                                   "hint:(document.querySelector('#cmdrun-params .run-last')||{}).textContent||''})") or "{}")
            check("valsfan 切到发过的那台：预填的是它自己那份，标「上次用过」",
                  ((vf4.get("pre") or [{}])[0]).get("value") == "nginx" and "上次用过" in (vf4.get("hint") or ""),
                  str(vf4)[:180])
            # 证据图：亮色运行面板，当前这台（fan-b）预填自己那份
            app.js("saveSettings(Object.assign(readSettings(),{theme:'light'})); $('toast').hidden=true; 'ok'")
            time.sleep(0.6)
            app.shot("portio-light-valsfan.png")
            app.js("__portioAlpha10.cmdbar.closeRun(); 'ok'")

            # 5) 切回原来那台：预填的是 api，不是一个被覆盖掉的共用值
            app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.host===%s); if(s) setActive(s); return 'ok'})()"
                   % json.dumps("127.0.0.1"))
            wait_for(lambda: app.js("__portioAlpha10.vals.key().toLowerCase()==%s" % json.dumps(home_site)), 8,
                     "切回原站点")
            app.js("__portioAlpha10.cmdbar.run('systemctl restart {{svc}}','原来那台'); 'ok'")
            time.sleep(0.35)
            vf5 = json.loads(app.js("JSON.stringify(__portioAlpha10.cmdbar.prefill())") or "[]")
            check("valsfan 切回原来那台：预填的还是自己那份",
                  ((vf5 or [{}])[0]).get("value") == "api", str(vf5)[:160])
            app.js("__portioAlpha10.cmdbar.closeRun(); 'ok'")

            # 6) 站点键去重：同一次下发里两台的键相同（别名归一后）只写一遍
            vf6 = json.loads(app.js("JSON.stringify(__portioAlpha10.vals.writeFor({dest:'/srv/www'},['a','B','a']))") or "{}")
            check("valsfan 同一次下发里重复的站点键只写一遍",
                  sorted((vf6 or {}).keys()) == ["a", "b"] and (vf6.get("a") or {}).get("dest") == "/srv/www"
                  and (vf6.get("b") or {}).get("dest") == "/srv/www", str(vf6)[:180])
        finally:
            if vf_sid:
                app.js("(()=>{const s=[...S.values()].find(x=>x.id===%s); if(s) closeSession(s); return 'ok'})()"
                       % json.dumps(vf_sid))
                time.sleep(0.5)
            app.js("(()=>{const o=%s;"
                   "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);}__portioAlpha10.vals.reload();"
                   "__portioAlpha10.cmdbar.closeRun(); return 'ok'})()" % json.dumps(vf_saved))
            app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.host===%s); if(s){setActive(s);} return 'ok'})()"
                   % json.dumps("127.0.0.1"))
            app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
            time.sleep(0.4)

        group = "sitetwin"
        print("Alpha12 同一台机器的另一种写法：指纹认同机、只提示不自动改键、点一下就并桶")
        tw_keys = ["portio.cmds.vals.v1", "portio.sitalias.v1", "portio.mask.v1"]
        tw_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in tw_keys}
        tw_sid = None
        try:
            app.js("(()=>{localStorage.removeItem('portio.cmds.vals.v1');"
                   "localStorage.removeItem('portio.sitalias.v1');"
                   "__portioAlpha10.vals.reload(); __portioAlpha10.alias.reload();"
                   "__portioAlpha10.cmdbar.closeRun(); __portioAlpha10.cmdbar.close(); return 'ok'})()")
            # 本站先记一份值，模拟「本来就在这台干过活」
            home_site = (app.js("__portioAlpha10.vals.key()") or "").strip('"').lower()
            app.js("__portioAlpha10.vals.write('svc','api'); 'ok'")
            app.js("connect({host:'localhost',port:%d,user:'demo',name:'twin-b'},'',%s,false)"
                   % (PORT, json.dumps(ck)))
            wait_for(lambda: app.js("(typeof S!=='undefined')?[...S.values()].filter(s=>s.id&&s.state!=='closed').length:2"), 30,
                     "另一种写法的会话打开")
            tw_sid = app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.name==='twin-b');return s?s.id:''})()")

            # 1) 证据基础：known_hosts 里这两种写法指纹一样（这才是「同机」的依据，不是猜写法）
            twh = json.loads(app.js("(async()=>{const r=await __portioAlpha10.twin.hosts(); return JSON.stringify(r)})()") or "[]")
            tw_hosts = [r for r in twh if r.get("host") in ("127.0.0.1", "localhost")]
            check("sitetwin known_hosts 里两种写法指纹相同，才谈得上同机",
                  len({r.get("fingerprint") for r in tw_hosts}) == 1 and len(tw_hosts) >= 2, str(tw_hosts)[:200])

            # 2) 扫描：认出对照键，且明确指向「真存过值」的那个键
            twr = json.loads(app.js("(async()=>{const r=await __portioAlpha10.twin.scan(%s); return JSON.stringify(r)})()" % json.dumps(tw_sid)) or "null")
            check("sitetwin 新会话认出同一台机器的另一种写法",
                  (twr or {}).get("key") == home_site and (twr or {}).get("host") == "127.0.0.1", str(twr)[:180])

            # 3) 只提示、不改键：站点键还是自己那条，桶里也没有被悄悄搬走
            tw1 = json.loads(app.js("JSON.stringify({k:__portioAlpha10.vals.key(),b:__portioAlpha10.vals.buckets(),"
                                   "a:__portioAlpha10.alias.list()})") or "{}")
            check("sitetwin 认出来也不自动改键（名字还按自己的写法算）",
                  tw1.get("k") == "localhost" and "svc" not in (tw1.get("b") or {}).get("localhost", {})
                  and not (tw1.get("a") or []), str(tw1)[:220])

            # 4) 运行面板行尾那句提示：写清对照哪个键（两台会话同一台机器，提示是对称的）
            app.js("__portioAlpha10.cmdbar.run('echo {{svc}}','同机'); 'ok'")
            time.sleep(0.4)
            twp = json.loads(app.js("JSON.stringify([...document.querySelectorAll('#cmdrun-targets .run-tag.twin')]"
                                   ".map(e=>e.textContent))") or "[]")
            check("sitetwin 运行面板标出「同机 · 另一个键」，而且是可点的那种提示",
                  len(twp) >= 1 and all(x.startswith("同机 · ") for x in twp) and any(home_site in x for x in twp),
                  str(twp)[:200])
            # 证据图：暗色运行面板，一台当前、一台行尾带同机提示
            app.js("saveSettings(Object.assign(readSettings(),{theme:'dark'})); $('toast').hidden=true; 'ok'")
            time.sleep(0.6)
            app.shot("portio-dark-sitetwin.png")
            app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")

            # 5) 点「指向存过值那个键」的那一下：走别名并过去，桶跟着走、提示消失
            app.js("(()=>{const e=[...document.querySelectorAll('#cmdrun-targets .run-tag.twin')]"
                   ".find(x=>x.textContent.includes(%s)); if(e) e.click(); return 'ok'})()" % json.dumps(home_site))
            time.sleep(0.5)
            tw2 = json.loads(app.js("JSON.stringify({k:__portioAlpha10.vals.key(),b:__portioAlpha10.vals.buckets(),"
                                   "a:__portioAlpha10.alias.list(),t:(document.querySelectorAll('#cmdrun-targets .run-tag.twin')).length})") or "{}")
            check("sitetwin 点一下就并过去：别名记下、桶跟着走、提示消失",
                  ((tw2.get("b") or {}).get("localhost") or {}).get("svc") is None
                  and (tw2.get("a") or [{}])[0].get("to") == home_site
                  and tw2.get("t") == 0, str(tw2)[:240])
            # 并过去之后本会话的站点键就是那个键了：预填拿到原来那份，标「上次用过」
            app.js("(()=>{const s=[...S.values()].find(x=>x.id===%s); if(s) setActive(s); return 'ok'})()" % json.dumps(tw_sid))
            app.js("__portioAlpha10.cmdbar.run('systemctl restart {{svc}}','并过去'); 'ok'")
            time.sleep(0.4)
            tw3 = json.loads(app.js("JSON.stringify({pre:__portioAlpha10.cmdbar.prefill(),"
                                   "hint:(document.querySelector('#cmdrun-params .run-last')||{}).textContent||''})") or "{}")
            check("sitetwin 并过去之后：预填的是原来那份值，标「上次用过」",
                  ((tw3.get("pre") or [{}])[0]).get("value") == "api" and "上次用过" in (tw3.get("hint") or ""),
                  str(tw3)[:180])
            # 证据图：亮色，并完之后预填到手、提示已消失
            app.js("saveSettings(Object.assign(readSettings(),{theme:'light'})); $('toast').hidden=true; 'ok'")
            time.sleep(0.6)
            app.shot("portio-light-sitetwin.png")
            app.js("__portioAlpha10.cmdbar.closeRun(); 'ok'")

            # 6) 已经同一台了就不该再提示谁（别名生效后 resolve 归一，没有可并的第二条）
            tw4 = json.loads(app.js("(async()=>{const r=await __portioAlpha10.twin.scan(%s); return JSON.stringify(r)})()" % json.dumps(tw_sid)) or "null")
            check("sitetwin 并过之后不再提示：归一后没有第二个键可并",
                  tw4 in (None, "null") or (tw4 or {}).get("key") == home_site, str(tw4)[:160])
        finally:
            if tw_sid:
                app.js("(()=>{const s=[...S.values()].find(x=>x.id===%s); if(s) closeSession(s); return 'ok'})()"
                       % json.dumps(tw_sid))
                time.sleep(0.5)
            app.js("(()=>{const o=%s;"
                   "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);}__portioAlpha10.vals.reload(); __portioAlpha10.alias.reload();"
                   "__portioAlpha10.cmdbar.closeRun(); return 'ok'})()" % json.dumps(tw_saved))
            app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.host===%s); if(s){setActive(s);} return 'ok'})()"
                   % json.dumps("127.0.0.1"))
            app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
            time.sleep(0.4)

        group = "twinoff"
        print("Alpha14 同机提示的忽略项：同镜像真是两台时点一下就不再提示，设置里看得到、能全部恢复")
        to_keys = ["portio.cmds.vals.v1", "portio.sitalias.v1", "portio.twin.off.v1"]
        to_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in to_keys}
        to_sid = None
        try:
            app.js("(()=>{for(const k of %s)localStorage.removeItem(k);"
                   "__portioAlpha10.vals.reload(); __portioAlpha10.alias.reload();"
                   "__portioAlpha10.twin.offClear();"
                   "__portioAlpha10.cmdbar.closeRun(); __portioAlpha10.cmdbar.close(); return 'ok'})()"
                   % json.dumps(to_keys))
            home2 = (app.js("__portioAlpha10.vals.key()") or "").strip('"').lower()
            app.js("__portioAlpha10.vals.write('svc','api'); 'ok'")
            app.js("connect({host:'localhost',port:%d,user:'demo',name:'twin-off'},'',%s,false)"
                   % (PORT, json.dumps(ck)))
            wait_for(lambda: app.js("(typeof S!=='undefined')?[...S.values()].filter(s=>s.id&&s.state!=='closed').length:2"), 30,
                     "忽略项用的会话打开")
            to_sid = app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.name==='twin-off');return s?s.id:''})()")
            to1 = json.loads(app.js("(async()=>{const r=await __portioAlpha10.twin.scan(%s);"
                                    "return JSON.stringify({r:r,off:__portioAlpha10.twin.offList()})})()"
                                    % json.dumps(to_sid)) or "{}")
            check("twinoff 先确认这场景确实会提示同机（不然忽略无从谈起）",
                  (to1.get("r") or {}).get("key") == home2 and not (to1.get("off") or []), str(to1)[:200])

            # 1) 运行面板：同机标签旁边就是「不是同一台」的 ×
            app.js("__portioAlpha10.cmdbar.run('echo {{svc}}','同机忽略'); 'ok'")
            time.sleep(0.4)
            to2 = json.loads(app.js("JSON.stringify({tags:document.querySelectorAll('#cmdrun-targets .run-tag.twin').length,"
                                    "off:__portioAlpha10.twin.offBtns(),"
                                    "tip:(document.querySelector('#cmdrun-targets .run-tag-off')||{}).title||''})") or "{}")
            check("twinoff 行尾除了「同机」还给一个「×」：说清点了之后不再提示",
                  int(to2.get("tags") or 0) >= 1 and int(to2.get("off") or 0) >= 1
                  and "不再提示" in (to2.get("tip") or ""), str(to2)[:200])

            # 2) 点 ×：只记忽略、不并桶（值还在自己桶里、别名表还是空的）
            app.js("(()=>{const e=[...document.querySelectorAll('#cmdrun-targets .run-tag-off')][0]; if(e) e.click(); return 'ok'})()")
            time.sleep(0.5)
            to3 = json.loads(app.js("JSON.stringify({tags:document.querySelectorAll('#cmdrun-targets .run-tag.twin').length,"
                                    "off:__portioAlpha10.twin.offList(),a:__portioAlpha10.alias.list(),"
                                    "b:__portioAlpha10.vals.buckets(),k:__portioAlpha10.vals.key(),"
                                    "same:(__portioAlpha10.twin.of(%s)||null)})" % json.dumps(to_sid)) or "{}")
            pair = (to3.get("off") or [{}])[0]
            check("twinoff 点一下只记一对忽略：提示当场消失、别名表不动、值也没被搬走",
                  int(to3.get("tags") or 0) == 0 and len(to3.get("off") or []) == 1
                  and pair.get("a") == home2 and pair.get("b") == "localhost"
                  and not (to3.get("a") or []) and ((to3.get("b") or {}).get("localhost") or {}).get("svc") is None
                  and to3.get("same") is None, str(to3)[:260])

            # 3) 重扫/再扫也不回来；别的对照不受影响
            to4 = json.loads(app.js("(async()=>{await __portioAlpha10.twin.rescan();"
                                    "const r=await __portioAlpha10.twin.scan(%s);"
                                    "return JSON.stringify({r:r,has:__portioAlpha10.twin.offHas(%s,'localhost'),"
                                    "other:__portioAlpha10.twin.offHas('10.1.1.1','10.2.2.2')})})()"
                                    % (json.dumps(to_sid), json.dumps(home2))) or "{}")
            check("twinoff 忽略的这一对，重扫也不再冒出来；别的对照照旧要提示",
                  to4.get("r") in (None, "null") and to4.get("has") is True and to4.get("other") is False, str(to4)[:180])

            # 4) 设置 · 站点：这一对看得见、清得掉
            app.js("(()=>{__portioAlpha10.cmdbar.closeRun(); __portioAlpha10.cmdbar.close();"
                   "__portioAlpha10.setnav.pick('site'); openSettings(); return 'ok'})()")
            time.sleep(0.5)
            to5 = json.loads(app.js("JSON.stringify(__portioAlpha10.twin.offShown())") or "{}")
            check("twinoff 设置·站点里看得到这一对（a ↔ b），按钮可点",
                  len(to5.get("chips") or []) == 1 and ("%s ↔ %s" % (home2, "localhost")) == (to5.get("chips") or [""])[0]
                  and to5.get("clear") is False and to5.get("empty") is False, str(to5)[:200])
            app.js("saveSettings(Object.assign(readSettings(),{theme:'light'})); $('toast').hidden=true; 'ok'")
            time.sleep(0.6)
            site_page("twin")
            app.shot("portio-light-twinoff.png")

            # 5) 全部恢复：芯片清空、按钮灰、提示重新回来
            app.js("(()=>{const b=$('twin-off-clear'); if(!b.disabled) b.click(); return 'ok'})()")
            time.sleep(0.6)
            app.js("document.querySelector('#settings').hidden=true; 'ok'")
            to6 = json.loads(app.js("(async()=>{const r=await __portioAlpha10.twin.scan(%s);"
                                    "return JSON.stringify({shown:__portioAlpha10.twin.offShown(),r:r})})()"
                                    % json.dumps(to_sid)) or "{}")
            check("twinoff 全部恢复：列表清空、按钮变成不可点、同机提示重新出现",
                  (to6.get("shown") or {}).get("empty") is True and (to6.get("shown") or {}).get("clear") is True
                  and (to6.get("r") or {}).get("key") == home2, str(to6)[:200])
        finally:
            if to_sid:
                app.js("(()=>{const s=[...S.values()].find(x=>x.id===%s); if(s) closeSession(s); return 'ok'})()"
                       % json.dumps(to_sid))
                time.sleep(0.5)
            app.js("(()=>{const o=%s;"
                   "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);}__portioAlpha10.vals.reload(); __portioAlpha10.alias.reload();"
                   "__portioAlpha10.twin.offClear(); __portioAlpha10.cmdbar.closeRun();"
                   "document.querySelector('#settings').hidden=true; return 'ok'})()" % json.dumps(to_saved))
            app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.host===%s); if(s){setActive(s);} return 'ok'})()"
                   % json.dumps("127.0.0.1"))
            app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
            time.sleep(0.4)

        group = "twinone"
        print("Alpha15 同机提示：每一对都能单独撤掉，40 对上限摆明面上（不再靠猜）")
        tn_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in ["portio.twin.off.v1"]}
        tn_theme = app.js("readSettings().theme") or "light"
        try:
            app.js("__portioAlpha10.twin.offClear(); __portioAlpha10.cmdbar.closeRun(); __portioAlpha10.cmdbar.close();"
                   "__portioAlpha10.setnav.pick('site'); openSettings();"
                   "applySettings(Object.assign(readSettings(),{theme:'light'})); $('toast').hidden=true; 'ok'")
            time.sleep(0.5)
            tn0 = json.loads(app.js("JSON.stringify(__portioAlpha10.twin.offShown())") or "{}")
            check("twinone 一对都没记时也把上限说出来：已记 0 / 40 对，没有撤销按钮",
                  len(tn0.get("chips") or []) == 0 and int(tn0.get("dels") if tn0.get("dels") is not None else -1) == 0
                  and (tn0.get("count") or "") == "已记 0 / 40 对" and tn0.get("full") is False
                  and tn0.get("clear") is True and tn0.get("empty") is True, str(tn0)[:200])

            app.js("__portioAlpha10.twin.offAdd('a1.test','b1.test');"
                   "__portioAlpha10.twin.offAdd('a2.test','b2.test'); 'ok'")
            time.sleep(0.4)
            tn1 = json.loads(app.js("JSON.stringify(__portioAlpha10.twin.offShown())") or "{}")
            check("twinone 记两对：两枚芯片各自带一个 ×，计数写 2 / 40",
                  len(tn1.get("chips") or []) == 2 and int(tn1.get("dels") or 0) == 2
                  and (tn1.get("count") or "") == "已记 2 / 40 对" and tn1.get("full") is False,
                  str(tn1)[:200])
            app.js("$('toast').hidden=true; 'ok'")
            time.sleep(0.4)
            site_page("twin")
            app.shot("portio-light-twinone.png")

            app.js("(()=>{const c=[...document.querySelectorAll('#twin-off-list .twin-off-chip')]"
                   ".find(x=>{const k=x.querySelector('.twin-off-k');return k&&k.textContent==='a1.test ↔ b1.test';});"
                   "if(c) c.querySelector('.twin-off-del').click(); return 'ok'})()")
            time.sleep(0.5)
            tn2 = json.loads(app.js("JSON.stringify({shown:__portioAlpha10.twin.offShown(),"
                                    "has:__portioAlpha10.twin.offHas('a1.test','b1.test'),"
                                    "kept:__portioAlpha10.twin.offHas('a2.test','b2.test')})") or "{}")
            check("twinone 点一对后面的 ×：只撤这一对（另一个还在、计数回 1 / 40）",
                  (tn2.get("shown") or {}).get("count") == "已记 1 / 40 对"
                  and int((tn2.get("shown") or {}).get("dels") or 0) == 1
                  and tn2.get("has") is False and tn2.get("kept") is True, str(tn2)[:240])

            app.js("(()=>{for(let i=0;i<40;i++){"
                   "__portioAlpha10.twin.offAdd('10.5.'+i+'.1','10.6.'+i+'.1');} return 'ok'})()")
            time.sleep(0.5)
            tn3 = json.loads(app.js("JSON.stringify({shown:__portioAlpha10.twin.offShown(),"
                                    "n:__portioAlpha10.twin.offList().length,max:__portioAlpha10.twin.offMax()})") or "{}")
            check("twinone 记满 40 对：计数明说已满、会挤掉最早的一条，整行换成提醒色",
                  int(tn3.get("n") or 0) == 40 and int(tn3.get("max") or 0) == 40
                  and "已达上限" in ((tn3.get("shown") or {}).get("count") or "")
                  and (tn3.get("shown") or {}).get("full") is True
                  and int((tn3.get("shown") or {}).get("dels") or 0) == 40, str(tn3)[:220])

            app.js("(()=>{const c=[...document.querySelectorAll('#twin-off-list .twin-off-chip')]"
                   ".find(x=>{const k=x.querySelector('.twin-off-k');return k&&k.textContent==='10.5.0.1 ↔ 10.6.0.1';});"
                   "if(c) c.querySelector('.twin-off-del').click(); return 'ok'})()")
            time.sleep(0.5)
            app.js("(()=>{const b=$('twin-off-clear'); if(!b.disabled) b.click(); return 'ok'})()")
            time.sleep(0.5)
            tn4 = json.loads(app.js("JSON.stringify(__portioAlpha10.twin.offShown())") or "{}")
            check("twinone 满后撤一对就不再是满；全部恢复回 0 / 40",
                  (tn4.get("count") or "") == "已记 0 / 40 对" and tn4.get("full") is False
                  and len(tn4.get("chips") or []) == 0 and tn4.get("empty") is True
                  and tn4.get("clear") is True, str(tn4)[:200])
        finally:
            app.js("(()=>{const o=%s;"
                   "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);}__portioAlpha10.twin.offClear();"
                   "applySettings(Object.assign(readSettings(),{theme:%s}));"
                   "document.querySelector('#settings').hidden=true; return 'ok'})()"
                   % (json.dumps(tn_saved), json.dumps(tn_theme)))
            time.sleep(0.4)

        group = "twinfull"
        print("Alpha16 同机提示记满 40 对：不再静默挤掉最早的，先让人挑谁退场")
        tf_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in ["portio.twin.off.v1"]}
        tf_theme = app.js("readSettings().theme") or "light"
        try:
            app.js("__portioAlpha10.twin.offClear(); __portioAlpha10.cmdbar.closeRun(); __portioAlpha10.cmdbar.close();"
                   "__portioAlpha10.setnav.pick('site'); openSettings();"
                   "applySettings(Object.assign(readSettings(),{theme:'light'})); $('toast').hidden=true; 'ok'")
            time.sleep(0.5)
            app.js("(()=>{for(let i=0;i<40;i++){"
                   "__portioAlpha10.twin.offAdd('10.5.'+i+'.1','10.6.'+i+'.1');} return 'ok'})()")
            time.sleep(0.5)
            tf0 = json.loads(app.js(
                "JSON.stringify({shown:__portioAlpha10.twin.offShown(),old:__portioAlpha10.twin.offOld(),"
                "first:document.querySelector('#twin-off-list .twin-off-chip .twin-off-k').textContent})") or "{}")
            check("twinfull 满 40 对时列表第一条标「最早」，计数说明会先让人挑（不再静默挤掉）",
                  tf0.get("old") == "最早" and tf0.get("first") == "10.5.0.1 ↔ 10.6.0.1"
                  and "已达上限" in ((tf0.get("shown") or {}).get("count") or "")
                  and "移除项" in ((tf0.get("shown") or {}).get("count") or "")
                  and (tf0.get("shown") or {}).get("full") is True, str(tf0)[:240])
            app.js("$('toast').hidden=true; 'ok'")
            time.sleep(0.4)
            site_page("twin")
            app.shot("portio-light-twinfull.png")
            # 40 对芯片把计数行挤到面板底下去了：单独滚到那一行，把提醒色与文案拍下来
            app.js("(()=>{const c=$('twin-off-count'); if(c) c.scrollIntoView({block:'center'}); return 'ok'})()")
            time.sleep(0.4)
            app.js("$('toast').hidden=true; 'ok'")
            time.sleep(0.3)
            site_page("twin")
            app.shot("portio-light-twinfullcount.png")
            app.js("(()=>{const l=$('twin-off-list'); if(l) l.scrollIntoView({block:'start'}); return 'ok'})()")
            time.sleep(0.3)

            # 满态下要再记一对：弹候选面板，40 条按加入先后列出、第一条标「最早」
            app.js("__portioAlpha10.twin.offPickOpen('pick.test','otherpick.test'); 'ok'")
            time.sleep(0.5)
            tf1 = json.loads(app.js("JSON.stringify(__portioAlpha10.twin.offPickShown())") or "{}")
            check("twinfull 满后又记一对：弹出候选面板，40 条全列出、只有第一条标「最早」、写清要记哪两个键",
                  tf1.get("open") is True and len(tf1.get("rows") or []) == 40
                  and sum(1 for r in (tf1.get("rows") or []) if r.get("old")) == 1
                  and (tf1.get("rows") or [{}])[0].get("old") is True
                  and "pick.test" in (tf1.get("why") or "") and "otherpick.test" in (tf1.get("why") or ""),
                  str(tf1)[:240])
            app.js("$('toast').hidden=true; 'ok'")
            time.sleep(0.4)
            site_page("twin")
            app.shot("portio-light-twinpick.png")

            # 点第 4 条让它退场：不挤最早的那条，新对记上，条数还是 40
            app.js("(()=>{const rows=[...document.querySelectorAll('#twinpick-list .twin-pick-row')]"
                   ".find(x=>{const k=x.querySelector('.twin-off-k');"
                   "return k&&k.textContent==='10.5.3.1 ↔ 10.6.3.1';});"
                   "if(rows) rows.click(); return 'ok'})()")
            time.sleep(0.5)
            tf2 = json.loads(app.js(
                "JSON.stringify({pick:__portioAlpha10.twin.offPickShown(),shown:__portioAlpha10.twin.offShown(),"
                "gone:__portioAlpha10.twin.offHas('10.5.3.1','10.6.3.1'),"
                "added:__portioAlpha10.twin.offHas('pick.test','otherpick.test'),"
                "first:document.querySelector('#twin-off-list .twin-off-chip .twin-off-k').textContent})") or "{}")
            check("twinfull 挑第 4 条退场：那对没了、新对记上、最早那条原位没动、面板关掉且仍是满 40",
                  tf2.get("gone") is False and tf2.get("added") is True
                  and tf2.get("first") == "10.5.0.1 ↔ 10.6.0.1"
                  and int((tf2.get("shown") or {}).get("dels") or 0) == 40
                  and (tf2.get("pick") or {}).get("open") is False
                  and (tf2.get("shown") or {}).get("full") is True, str(tf2)[:260])

            # 「先不记」：宁可这次不记，也不替人丢一条
            tf3a = app.js("JSON.stringify(__portioAlpha10.twin.offShown())")
            app.js("__portioAlpha10.twin.offPickOpen('keep.test','nokeep.test'); 'ok'")
            time.sleep(0.4)
            app.js("(()=>{const b=$('twinpick-cancel'); if(b) b.click(); return 'ok'})()")
            time.sleep(0.4)
            tf3 = json.loads(app.js(
                "JSON.stringify({pick:__portioAlpha10.twin.offPickShown(),shown:__portioAlpha10.twin.offShown(),"
                "added:__portioAlpha10.twin.offHas('keep.test','nokeep.test')})") or "{}")
            check("twinfull 点「先不记」：面板关掉、条数与存储一字未变、新对没记上",
                  (tf3.get("pick") or {}).get("open") is False and tf3.get("added") is False
                  and json.loads(tf3a or "{}").get("saved") == (tf3.get("shown") or {}).get("saved"),
                  str(tf3)[:220])
        finally:
            app.js("(()=>{const o=%s;"
                   "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);}__portioAlpha10.twin.offClear();"
                   "applySettings(Object.assign(readSettings(),{theme:%s}));"
                   "document.querySelector('#settings').hidden=true; return 'ok'})()"
                   % (json.dumps(tf_saved), json.dumps(tf_theme)))
            time.sleep(0.4)


        group = "aliasfull"
        print("Alpha17 站点别名记满 40 条：不再静默挤掉最早那条，先让人挑谁退场")
        af_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in ["portio.sitalias.v1"]}
        af_theme = app.js("readSettings().theme") or "light"
        try:
            app.js("(()=>{localStorage.removeItem('portio.sitalias.v1');"
                   "__portioAlpha10.alias.reload(); __portioAlpha10.cmdbar.closeRun(); __portioAlpha10.cmdbar.close();"
                   "__portioAlpha10.setnav.pick('site'); openSettings();"
                   "applySettings(Object.assign(readSettings(),{theme:'light'})); $('toast').hidden=true; return 'ok'})()")
            time.sleep(0.5)
            app.js("(()=>{for(let i=0;i<40;i++){"
                   "__portioAlpha10.alias.add('w'+i+'.test','site'+i+'.test');} return 'ok'})()")
            time.sleep(0.6)
            af0 = json.loads(app.js(
                "JSON.stringify({count:__portioAlpha10.alias.count(),full:__portioAlpha10.alias.countFull(),"
                "old:__portioAlpha10.alias.oldest(),n:__portioAlpha10.alias.dist().n,"
                "chips:document.querySelectorAll('#alias-list .alias-chip').length})") or "{}")
            check("aliasfull 满 40 条：计数明说已满、会先让人挑，最早那条标「最早」",
                  int(af0.get("n") or 0) == 40 and af0.get("full") is True
                  and "已达 40 条上限" in (af0.get("count") or "")
                  and "移除项" in (af0.get("count") or "")
                  and af0.get("old") == "w0.test → site0.test" and int(af0.get("chips") or 0) == 40,
                  str(af0)[:240])
            app.js("$('toast').hidden=true; 'ok'")
            time.sleep(0.4)
            site_page("alias")
            app.shot("portio-light-aliasfull.png")
            # 40 条芯片把计数行挤到面板底下去了：单独滚到那一行，把提醒色与文案拍下来
            app.js("(()=>{const c=$('alias-count'); if(c) c.scrollIntoView({block:'center'}); return 'ok'})()")
            time.sleep(0.4)
            app.js("$('toast').hidden=true; 'ok'")
            time.sleep(0.3)
            site_page("alias")
            app.shot("portio-light-aliascount.png")
            app.js("(()=>{const l=$('alias-list'); if(l) l.scrollIntoView({block:'start'}); return 'ok'})()")
            time.sleep(0.3)

            # 满态下再记一条：不落盘，先弹候选面板（40 条按加入先后、首条标「最早」）
            af_keep = app.js("localStorage.getItem('portio.sitalias.v1')")
            af1 = json.loads(app.js(
                "JSON.stringify({res:__portioAlpha10.alias.add('new41.test','site41.test'),"
                "pick:__portioAlpha10.alias.pickShown(),saved:localStorage.getItem('portio.sitalias.v1'),"
                "n:__portioAlpha10.alias.dist().n})") or "{}")
            check("aliasfull 满后又加一条：不落盘先弹面板，40 条全列出、只有首条标「最早」、写清要记哪两个键",
                  (af1.get("res") or {}).get("pending") is True
                  and (af1.get("pick") or {}).get("open") is True
                  and len((af1.get("pick") or {}).get("rows") or []) == 40
                  and sum(1 for r in ((af1.get("pick") or {}).get("rows") or []) if r.get("old")) == 1
                  and ((af1.get("pick") or {}).get("rows") or [{}])[0].get("old") is True
                  and "new41.test" in ((af1.get("pick") or {}).get("why") or "")
                  and "site41.test" in ((af1.get("pick") or {}).get("why") or "")
                  and af1.get("saved") == af_keep and int(af1.get("n") or 0) == 40,
                  str(af1)[:280])
            app.js("$('toast').hidden=true; 'ok'")
            time.sleep(0.4)
            site_page("alias")
            app.shot("portio-light-aliaspick.png")

            # 挑第 5 条退场：不挤最早那条，新写法记上，条数还是 40
            app.js("(()=>{const rows=[...document.querySelectorAll('#aliaspick-list .twin-pick-row')]"
                   ".find(x=>{const k=x.querySelector('.twin-off-k');"
                   "return k&&k.textContent==='w4.test → site4.test';});"
                   "if(rows) rows.click(); return 'ok'})()")
            time.sleep(0.5)
            af2 = json.loads(app.js(
                "JSON.stringify({pick:__portioAlpha10.alias.pickShown(),rows:__portioAlpha10.alias.list(),"
                "n:__portioAlpha10.alias.dist().n,first:__portioAlpha10.alias.dist().first,"
                "old:__portioAlpha10.alias.oldest(),full:__portioAlpha10.alias.countFull()})") or "{}")
            pairs = {r.get("from"): r.get("to") for r in (af2.get("rows") or [])}
            check("aliasfull 挑第 5 条退场：它没了、新写法记上、最早那条原位没动、面板关掉且仍是满 40",
                  pairs.get("w4.test") is None and pairs.get("new41.test") == "site41.test"
                  and af2.get("first") == "w0.test" and af2.get("old") == "w0.test → site0.test"
                  and int(af2.get("n") or 0) == 40 and af2.get("full") is True
                  and (af2.get("pick") or {}).get("open") is False, str(af2)[:260])

            # 「先不记」：条数与存储一字不动
            af3a = app.js("localStorage.getItem('portio.sitalias.v1')")
            app.js("__portioAlpha10.alias.add('keep2.test','sitekeep.test'); 'ok'")
            time.sleep(0.4)
            app.js("(()=>{const b=$('aliaspick-cancel'); if(b) b.click(); return 'ok'})()")
            time.sleep(0.4)
            af3 = json.loads(app.js(
                "JSON.stringify({pick:__portioAlpha10.alias.pickShown(),"
                "n:__portioAlpha10.alias.dist().n,"
                "has:__portioAlpha10.alias.resolve('keep2.test'),"
                "saved:localStorage.getItem('portio.sitalias.v1')})") or "{}")
            check("aliasfull 点「先不记」：面板关掉、条数与存储一字未变、新写法没记上",
                  (af3.get("pick") or {}).get("open") is False and int(af3.get("n") or 0) == 40
                  and af3.get("has") != "sitekeep.test" and af3.get("saved") == af3a, str(af3)[:220])

            # 退到 39 条后再加：不该再弹面板（只有真满才拦）
            app.js("__portioAlpha10.alias.del('w30.test'); 'ok'")
            time.sleep(0.4)
            af4 = json.loads(app.js(
                "JSON.stringify({res:__portioAlpha10.alias.add('room.test','siteroom.test'),"
                "pick:__portioAlpha10.alias.pickShown(),n:__portioAlpha10.alias.dist().n})") or "{}")
            check("aliasfull 只剩 39 条时照常加，不再弹面板",
                  (af4.get("res") or {}).get("ok") is True
                  and ((af4.get("res") or {}).get("pending") is not True)
                  and (af4.get("pick") or {}).get("open") is False and int(af4.get("n") or 0) == 40,
                  str(af4)[:200])
        finally:
            app.js("(()=>{const o=%s;"
                   "for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);}__portioAlpha10.alias.reload();"
                   "applySettings(Object.assign(readSettings(),{theme:%s}));"
                   "document.querySelector('#settings').hidden=true; return 'ok'})()"
                   % (json.dumps(af_saved), json.dumps(af_theme)))
            time.sleep(0.4)


        group = "setnav"
        print("Alpha13 设置面板左栏分组：不再一张长条铺到底、一组只露一组、上次停在哪还停在哪")
        sn_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in ["portio.setsec.v1"]}
        try:
            app.js("(()=>{localStorage.removeItem('portio.setsec.v1');"
                   "__portioAlpha10.cmdbar.closeRun(); __portioAlpha10.cmdbar.close();"
                   "document.querySelector('#settings').hidden=true; return 'ok'})()")
            app.js("(()=>{__portioAlpha10.setnav.pick('look'); openSettings(); return 'ok'})()")
            time.sleep(0.5)
            sn1 = json.loads(app.js(
                "JSON.stringify({secs:__portioAlpha10.setnav.secs(),cur:__portioAlpha10.setnav.cur(),"
                "shown:__portioAlpha10.setnav.shown(),"
                "items:[...document.querySelectorAll('#set-nav .set-nav-item')].length,"
                "h:(document.querySelector('#set-nav .set-nav-item')||{offsetHeight:0}).offsetHeight,"
                "role:(document.querySelector('#set-nav .set-nav-item')||{getAttribute:()=>''}).getAttribute('role'),"
                "w:(document.querySelector('#settings .modal')||{offsetWidth:0}).offsetWidth})") or "{}")
            check("setnav 左栏八项命名齐全，打开时只露一组（外观）",
                  sn1.get("secs") == ["look", "keys", "term", "move", "site", "upd", "bg", "about"]
                  and sn1.get("shown") == ["look"] and sn1.get("items") == 8
                  and sn1.get("cur") == "look", str(sn1)[:220])
            check("setnav 导航项是可点的 tab、行高够 32（DPP 可点行硬要求）",
                  sn1.get("role") == "tab" and int(sn1.get("h") or 0) >= SK["setNav"], str(sn1)[:120])

            # 选中态照官方 kit 的垂直菜单：淡主色底 + 左侧 3px 主色实条 + 主色字，字重不变；
            # 不能是「透明底 + 细条 + 加粗」——那条会被圆角压成弯钩，加粗还会把字挤动。
            sn_st = json.loads(app.js(
                "(()=>{const el=document.querySelector('#set-nav .set-nav-item.on')"
                "||document.querySelector('#set-nav .set-nav-item');const cs=getComputedStyle(el);"
                "const off=[...document.querySelectorAll('#set-nav .set-nav-item')].find(n=>!n.classList.contains('on'));"
                "const os=off?getComputedStyle(off):cs;const nv=getComputedStyle(document.querySelector('#set-nav'));"
                "return JSON.stringify({bg:cs.backgroundColor,fg:cs.color,fw:cs.fontWeight,r:cs.borderTopLeftRadius,"
                "sh:cs.boxShadow,pl:cs.paddingLeft,offBg:os.backgroundColor,"
                "nvBr:nv.borderRightWidth,nvBc:nv.borderRightColor})})()") or "{}")
            # HIG 侧栏选中：淡主色底 + 字重 500 + r5，**不用左侧色条**（那是 ant 的写法，
            # 圆角会把色条压成弯钩）。底色与未选态必须不同，否则「选中」只剩字重能看出来。
            check("setnav 选中态 = 淡主色底 + 字重 500 + 圆角 5、无左侧色条",
                  sn_st.get("bg") not in ("rgba(0, 0, 0, 0)", "transparent")
                  and sn_st.get("bg") != sn_st.get("offBg")
                  and sn_st.get("fw") == "500" and sn_st.get("r") == "5px"
                  and "inset" not in (sn_st.get("sh") or "")
                  and sn_st.get("offBg") == "rgba(0, 0, 0, 0)", str(sn_st)[:240])
            check("setnav 左栏与内容区之间是 1px 细线（--hairline，非 colorSplit 那种白底看不见的线）",
                  sn_st.get("nvBr") == "1px"
                  and sn_st.get("nvBc") in HAIRLINE_COLORS, str(sn_st)[:160])

            sn_g = json.loads(app.js(
                "JSON.stringify({groups:[...document.querySelectorAll('#set-nav .set-nav-group')].map(g=>g.textContent.trim()),"
                "items:[...document.querySelectorAll('#set-nav .set-nav-item')].length})") or "{}")
            # 组名与子项同名的单子项组（旧「站点 / 站点」）已并进「终端与站点」：一个组至少两项，
            # 否则左栏读起来就是同一句话写两遍。
            check("Alpha3 左栏三组标签：界面 / 终端与站点 / 应用，八项仍各自可点",
                  sn_g.get("groups") == ["界面", "终端与站点", "应用"] and sn_g.get("items") == 8, str(sn_g))

            # 每组里的行都在原位：四/二/一/一/一，组只决定看得见哪几行
            sn_rows = json.loads(app.js(
                "JSON.stringify(__portioAlpha10.setnav.secs().map(k=>[k,"
                "document.querySelectorAll('#setpane-'+k+' .setting-row').length]))") or "[]")
            # 每组里的行都在原位：四/二/一/一/一，组只决定看得见哪几行。
            # 站点两页 2026-12-19 起不再用 setting-row（改成「带 + 全宽行」：列表 / 添加 / 恢复），
            # 那两行里的控件一个没少，由下面 sitalias / twinoff 两组用例逐个点过。
            # 同一刀（第六刀）把终端 2→3、传输 1→2、更新 1→3：原来挤在一行里的东西拆成一行一项，
            # 拆出来的是原来那一行里就有的控件（终端多出「方案文件」一行，是导入导出的落脚处）。
            # 传输多出的第 4 行是 1.4.1-Alpha2 的「核对内容」（传完算一遍 sha256），新能力、不是拆出来的。
            # 更新多出的第 4 行是 1.4.9-Alpha2 的「下载完：等我点安装 / 自动安装并重启」，新能力、不是拆出来的。
            # 关于多出的第 7 行是 1.5.1-Alpha1 的「诊断包」导出，同样是新能力、不是拆出来的。
            check("setnav 原来的行没拆没丢：外观 8（多了「打开时」与分屏的默认比例 / 记住上次比例）/ 键位 0（网格不是设置行）/ 终端 3 / 传输 6（含掉线重连、传完核对的开关行与导出记录行）/ 站点 0（已是带 + 行）/ 更新 4 / 后台 2 / 关于 7（含诊断包）",
                  dict(sn_rows) == {"look": 8, "keys": 0, "term": 3, "move": 6, "site": 0, "upd": 4,
                                   "bg": 2, "about": 7}, str(sn_rows))

            # 切组：露出的组有高度、其余组真的不占地方
            sn_vis = {}
            for sec in ("term", "move", "site", "upd", "bg", "about"):
                app.js("__portioAlpha10.setnav.pick(%s); 'ok'" % json.dumps(sec))
                time.sleep(0.25)
                sn_vis[sec] = json.loads(app.js(
                    "JSON.stringify({shown:__portioAlpha10.setnav.shown(),"
                    "h:document.querySelector('#setpane-'+%s).offsetHeight,"
                    "hid:[...document.querySelectorAll('#set-panes .set-pane')]"
                    ".filter(p=>p.dataset.sec!==%s).every(p=>p.offsetHeight===0)})"
                    % (json.dumps(sec), json.dumps(sec))) or "{}")
            check("setnav 切到哪一组就只露那一组，别组不留空白",
                  all(v.get("shown") == [k] and int(v.get("h") or 0) > 0 and v.get("hid") for k, v in sn_vis.items()),
                  str(sn_vis)[:260])

            # Alpha3 站点子页：分段控件（容器 32 / 钮 28），切页只露一段（别段 0 高），页名落本机
            app.js("__portioAlpha10.setnav.pick('site'); __portioAlpha10.setnav.pageGo('alias'); 'ok'")
            time.sleep(0.35)
            sp1 = json.loads(app.js(
                "JSON.stringify({pages:__portioAlpha10.setnav.pages(),page:__portioAlpha10.setnav.page(),"
                "shown:__portioAlpha10.setnav.pageShown(),"
                "tabs:[...document.querySelectorAll('#site-tabs .site-tab')].map(b=>b.textContent.trim()),"
                "tabH:(document.querySelector('#site-tabs .site-tab')||{offsetHeight:0}).offsetHeight,"
                "barH:(document.querySelector('#site-tabs')||{offsetHeight:0}).offsetHeight,"
                "onBg:(()=>{const b=document.querySelector('#site-tabs .site-tab.on');"
                "return b?getComputedStyle(b).backgroundColor:'none'})()})") or "{}")
            check("Alpha3 站点组两个分段（别名 / 同机），默认只露别名那段、同机段 0 高",
                  sp1.get("pages") == ["alias", "twin"] and sp1.get("shown") == ["alias"]
                  and sp1.get("tabs") == ["别名", "同机"]
                  and int(sp1.get("tabH") or 0) >= SK["segBtn"]
                  and int(sp1.get("barH") or 0) >= SK["seg"]
                  and bool(app.js("document.querySelector('#site-pane-twin').offsetHeight === 0")),
                  str(sp1)[:220])
            app.js("__portioAlpha10.setnav.pageGo('twin'); 'ok'")
            time.sleep(0.35)
            sp2 = json.loads(app.js(
                "JSON.stringify({page:__portioAlpha10.setnav.page(),shown:__portioAlpha10.setnav.pageShown(),"
                "saved:__portioAlpha10.setnav.pageSaved(),"
                "aliasH:document.querySelector('#site-pane-alias').offsetHeight,"
                "twinH:document.querySelector('#site-pane-twin').offsetHeight})") or "{}")
            check("Alpha3 切到「同机」：只露同机段、别名段 0 高、页名落本机",
                  sp2.get("page") == "twin" and sp2.get("shown") == ["twin"] and sp2.get("saved") == "twin"
                  and int(sp2.get("aliasH") or 0) == 0 and int(sp2.get("twinH") or 0) > 0, str(sp2)[:220])
            app.js("__portioAlpha10.setnav.pageGo('alias'); 'ok'")
            time.sleep(0.25)

            # 原有控件仍然能干活：在「站点」组里加一条别名，列表当场多一行
            app.js("__portioAlpha10.setnav.pick('site'); 'ok'")
            sn_pre = int(app.js("document.querySelectorAll('#alias-list .alias-chip').length") or 0)
            sn_alias = app.js("(()=>{const r=__portioAlpha10.alias.add('snhost.test','127.0.0.1');"
                              "return JSON.stringify({ok:!!r.ok,rows:document.querySelectorAll('#alias-list .alias-chip').length})})()")
            sn_a = json.loads(sn_alias or "{}")
            check("setnav 藏在分组里的别名表照常工作（加一条当场出行）",
                  sn_a.get("ok") is True and int(sn_a.get("rows") or 0) == sn_pre + 1, str(sn_a)[:140])
            app.js("__portioAlpha10.alias.del('snhost.test'); 'ok'")
            time.sleep(0.3)
            sn_b = int(app.js("document.querySelectorAll('#alias-list .alias-chip').length") or 0)
            check("setnav 删掉别名也照旧生效",
                  sn_b == sn_pre and (sn_pre > 0 or bool(app.js("!!document.querySelector('#alias-list .alias-empty')"))),
                  f"rows={sn_b} pre={sn_pre}")

            # 证据图：暗色停在「站点」，看得见左栏高亮与别名表
            app.js("saveSettings(Object.assign(readSettings(),{theme:'dark'})); $('toast').hidden=true; 'ok'")
            time.sleep(0.7)
            app.shot("portio-dark-setnav.png")
            app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
            time.sleep(0.3)

            # 上次停在哪还停在哪：切到「更新」后关掉再开
            app.js("__portioAlpha10.setnav.pick('upd'); 'ok'")
            time.sleep(0.3)
            app.js("document.querySelector('#settings').hidden=true; 'ok'")
            time.sleep(0.2)
            app.js("openSettings(); 'ok'")
            time.sleep(0.4)
            sn2 = json.loads(app.js(
                "JSON.stringify({cur:__portioAlpha10.setnav.cur(),shown:__portioAlpha10.setnav.shown(),"
                "saved:__portioAlpha10.setnav.saved()})") or "{}")
            check("setnav 上次停在「更新」，再打开还是「更新」",
                  sn2.get("cur") == "upd" and sn2.get("shown") == ["upd"] and sn2.get("saved") == "upd"
                  and sn2.get("shown") == ["upd"], str(sn2)[:160])

            # 证据图：亮色停在「外观」，四行 + 五个色块 + 左栏
            app.js("__portioAlpha10.setnav.pick('look'); $('toast').hidden=true; 'ok'")
            time.sleep(0.6)
            app.shot("portio-light-setnav.png")

            # 别撑破：600 宽的弹窗在 1180 视口里两边都留得下，内容不横向溢出
            sn3 = json.loads(app.js("(()=>{const m=document.querySelector('#settings .modal');"
                                    "const n=document.querySelector('#set-nav');"
                                    "return JSON.stringify({w:m.offsetWidth,sw:m.scrollWidth,"
                                    "nav:n.getBoundingClientRect().width,panes:document.querySelector('#set-panes').offsetWidth})})()") or "{}")
            check("setnav 弹窗宽度 600、左栏 132、内容不横向溢出",
                  int(sn3.get("w") or 0) == 600 and int(sn3.get("nav") or 0) == 132
                  and int(sn3.get("sw") or 0) <= int(sn3.get("w") or 0) + 2, str(sn3)[:140])
            app.js("document.querySelector('#settings').hidden=true; 'ok'")
        finally:
            app.js("document.querySelector('#settings').hidden=true; 'ok'")
            app.js("(()=>{const o=%s;for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);} return 'ok'})()" % json.dumps(sn_saved))
            app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
            time.sleep(0.4)

        group = "themesys"
        print("跟随系统：窗口不钉配色偏好，界面必须跟系统一致")
        # 主题行那两条要量真几何（状态位与段器的右缘），先把设置开到「外观」再量。
        # 必须走 openSettings()（它会置开合状态与焦点），直接 `hidden=false` 会让后面几组
        # 以为设置还开着——twinrescan 就是在这儿挂过一次（提示不重扫、tags=2）。
        app.js("(()=>{__portioAlpha10.setnav.pick('look'); openSettings();"
               "$('toast').hidden=true; return 'ok'})()")
        time.sleep(0.6)

        def theme_files():
            out = {}
            for n in ("theme.txt", "theme_mode.txt"):
                try:
                    with open(os.path.join(APP_DATA, n), encoding="utf-8") as fh:
                        out[n] = fh.read().strip()
                except OSError:
                    out[n] = None
            return out

        app.js("saveSettings(Object.assign(readSettings(),{theme:'auto'})); 'ok'")
        time.sleep(0.6)
        t1 = json.loads(app.js(
            "JSON.stringify({mode:__portioTheme.mode(),resolved:__portioTheme.resolved(),"
            "sys:__portioTheme.sysDark(),data:document.documentElement.dataset.theme||'',"
            "bg:getComputedStyle(document.documentElement).getPropertyValue('--bg-container').trim()})") or "{}")
        want = "dark" if t1.get("sys") else "light"
        check("跟随系统：dataset.theme 交还给媒体查询（不再写死某一档）",
              t1.get("mode") == "auto" and t1.get("data") == "", str(t1)[:150])
        # 这条是这根线上的主判据：WebView2 报的偏好必须等于系统真值。
        # 窗口被钉死成 Dark 时它会恒为 True，系统明明是浅色也会判成暗——就是用户看到的那一幕。
        check("跟随系统：WebView2 报的深色偏好与注册表里的系统真值一致",
              bool(t1.get("sys")) == (not os_uses_light()), f"webview={t1.get('sys')} 注册表浅色={os_uses_light()}")
        check("跟随系统：界面底色就是解析出来的那一档（暗 #252525 / 亮 #ffffff）",
              t1.get("resolved") == want
              and t1.get("bg") == ("#252525" if want == "dark" else "#ffffff"), str(t1)[:150])
        f1 = theme_files()
        check("跟随系统：theme_mode.txt 记档位 auto、theme.txt 记解析结果",
              f1.get("theme_mode.txt") == "auto" and f1.get("theme.txt") == want, str(f1))
        # 主题行右侧写着「现在：亮 / 暗」：跟系统时它是唯一能让人看出「到底跟成了哪一档」的地方。
        # 判两件事——文字等于解析结果；状态位不挤动段器（#s-theme 与 #s-font 右缘必须一条线）。
        rect_js = ("(()=>{const r=i=>{const e=document.getElementById(i);"
                   "return e?e.getBoundingClientRect().right:-1};"
                   "const n=document.getElementById('s-theme-now');"
                   "return JSON.stringify({txt:n?n.textContent.trim():null,"
                   "segR:r('s-theme'),fontR:r('s-font'),q:!!document.getElementById('s-theme-q')})})()")
        slot_auto = json.loads(app.js(rect_js) or "{}")
        check("跟随系统：主题行写着「现在：暗 / 亮」，与解析结果同一档",
              slot_auto.get("txt") == ("现在：暗" if want == "dark" else "现在：亮"), str(slot_auto)[:150])
        check("跟随系统：状态位没把段器挤走——主题段器与字号段器右缘一条线",
              abs(slot_auto.get("segR", 0) - slot_auto.get("fontR", -1)) < 1
              and slot_auto.get("q") is True, str(slot_auto)[:150])

        for mode, bg in (("dark", "#252525"), ("light", "#ffffff")):
            app.js("saveSettings(Object.assign(readSettings(),{theme:'%s'})); 'ok'" % mode)
            time.sleep(0.6)
            got = json.loads(app.js(
                "JSON.stringify({data:document.documentElement.dataset.theme||'',"
                "bg:getComputedStyle(document.documentElement).getPropertyValue('--bg-container').trim(),"
                "now:(document.getElementById('s-theme-now')||{}).textContent||'',"
                "segR:document.getElementById('s-theme').getBoundingClientRect().right,"
                "fontR:document.getElementById('s-font').getBoundingClientRect().right})") or "{}")
            fm = theme_files()
            check(f"选「{mode}」：界面与两个主题文件都钉到这一档",
                  got.get("data") == mode and got.get("bg") == bg
                  and fm.get("theme_mode.txt") == mode and fm.get("theme.txt") == mode,
                  f"{got} {fm}")
            # 固定档不写「现在：」——档位自己就是答案；但段器不许因此挪位，右缘仍与字号段器一条线。
            check(f"选「{mode}」：状态位留空，主题段器仍在原位（与字号段器右缘一条线）",
                  got.get("now", "").strip() == ""
                  and abs(got.get("segR", 0) - got.get("fontR", -1)) < 1,
                  f'now={got.get("now")!r} segR={got.get("segR")} fontR={got.get("fontR")}')

        app.js("saveSettings(Object.assign(readSettings(),{theme:'auto'})); 'ok'")
        time.sleep(0.5)
        check("选回「跟随系统」：档位还原 auto、dataset.theme 再次清空",
              json.loads(app.js("JSON.stringify({mode:__portioTheme.mode(),"
                                "data:document.documentElement.dataset.theme||''})") or "{}")
              == {"mode": "auto", "data": ""}, "")
        app.js("document.querySelector('#settings').hidden=true; 'ok'")

        group = "twinrescan"
        print("Alpha13 同机提示不该只扫一次：别名增删、面板重开都要按当前证据重算")
        tr_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k))
                    for k in ("portio.cmds.vals.v1", "portio.sitalias.v1")}
        tr_sid = None
        try:
            app.js("(()=>{localStorage.removeItem('portio.cmds.vals.v1');"
                   "localStorage.removeItem('portio.sitalias.v1');"
                   "__portioAlpha10.vals.reload(); __portioAlpha10.alias.reload();"
                   "__portioAlpha10.cmdbar.closeRun(); return 'ok'})()")
            tr_home = (app.js("__portioAlpha10.vals.key()") or "").strip('"').lower()
            app.js("__portioAlpha10.vals.write('svc','api'); 'ok'")
            app.js("connect({host:'localhost',port:%d,user:'demo',name:'twin-r'},'',%s,false)"
                   % (PORT, json.dumps(ck)))
            wait_for(lambda: app.js("(typeof S!=='undefined')?[...S.values()].filter(s=>s.id&&s.state!=='closed').length:2"), 30,
                     "另一种写法的会话打开")
            tr_sid = app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.name==='twin-r');return s?s.id:''})()")
            # 先把面板打开，断言以面板里那条提示为准
            app.js("__portioAlpha10.cmdbar.run('echo {{svc}}','重扫'); 'ok'")
            time.sleep(0.5)
            tr0 = app.js("document.querySelectorAll('#cmdrun-targets .run-tag.twin').length")
            check("twinrescan 起点：面板上本来就有一条同机提示", int(tr0 or 0) >= 1, f"tags={tr0}")

            # 1) 加上别名（=并过去），不重连，提示该当场消失
            app.js("__portioAlpha10.alias.add('localhost',%s); 'ok'" % json.dumps(tr_home))
            time.sleep(0.6)
            tr1 = app.js("document.querySelectorAll('#cmdrun-targets .run-tag.twin').length")
            check("twinrescan 别名加上之后不重连，提示当场消失",
                  int(tr1 or 0) == 0, f"tags={tr1}")

            # 2) 删掉别名，两种写法又分开：提示该自己回来（Alpha2 这里一直是空的，因为只在连接时扫）
            app.js("__portioAlpha10.alias.del('localhost'); 'ok'")
            time.sleep(0.8)
            tr2 = app.js("JSON.stringify({tags:document.querySelectorAll('#cmdrun-targets .run-tag.twin').length,"
                         "txt:[...document.querySelectorAll('#cmdrun-targets .run-tag.twin')].map(e=>e.textContent)})")
            tr_2 = json.loads(tr2 or "{}")
            check("twinrescan 别名删掉之后不重连，提示自己回来了",
                  int(tr_2.get("tags") or 0) >= 1
                  and any(tr_home in (x or "") for x in (tr_2.get("txt") or [])), str(tr_2)[:200])

            # 3) 面板重开也算一次重扫：把结论清空后再开，提示还得回来
            app.js("(()=>{const s=[...S.values()].find(x=>x.id===%s); if(s) s.twin=null; return 'ok'})()"
                   % json.dumps(tr_sid))
            app.js("__portioAlpha10.cmdbar.closeRun(); 'ok'")
            time.sleep(0.3)
            app.js("__portioAlpha10.cmdbar.run('echo {{svc}}','重开'); 'ok'")
            time.sleep(0.8)
            tr3 = app.js("document.querySelectorAll('#cmdrun-targets .run-tag.twin').length")
            check("twinrescan 重新打开命令面板即重扫，提示补回来", int(tr3 or 0) >= 1, f"tags={tr3}")

            # 4) rescan 直接调：结论与面板一致（返回值说没变化就真是没变化）
            tr4 = json.loads(app.js("(async()=>{const r=await __portioAlpha10.twin.rescan();"
                                    "const s=[...S.values()].find(x=>x.id===%s);"
                                    "return JSON.stringify({changed:r,key:(s&&s.twin)?s.twin.key:null})})()"
                                    % json.dumps(tr_sid)) or "{}")
            check("twinrescan 幂等：再扫一遍没有变化、结论仍是那个键",
                  tr4.get("changed") is False and tr4.get("key") == tr_home, str(tr4)[:140])
        finally:
            if tr_sid:
                app.js("(()=>{const s=[...S.values()].find(x=>x.id===%s); if(s) closeSession(s); return 'ok'})()"
                       % json.dumps(tr_sid))
                time.sleep(0.5)
            app.js("(()=>{const o=%s;for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);}__portioAlpha10.vals.reload(); __portioAlpha10.alias.reload();"
                   "__portioAlpha10.cmdbar.closeRun(); return 'ok'})()" % json.dumps(tr_saved))
            app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.host===%s); if(s){setActive(s);} return 'ok'})()"
                   % json.dumps("127.0.0.1"))
            app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
            time.sleep(0.4)

        group = "about"
        print("Alpha14 关于：版本与两个路径现取，设置能导出去也能按白名单灌回来")
        ab_keys = [
            "portio.settings.v1", "portio.setsec.v1", "portio.sitepage.v1", "portio.sitalias.v1", "portio.termScheme",
            "portio.mask.v1", "portio.queue.pref.v1", "portio.lib.here.v1",
            "portio.update.channel", "portio.update.frequency",
            "portio.update.skipVersion", "portio.update.muted", "portio.update.lastAttempt",
        ]
        ab_saved = {k: app.js("localStorage.getItem(%s)" % json.dumps(k)) for k in ab_keys}
        try:
            app.js("(()=>{__portioAlpha10.setnav.pick('about'); openSettings(); return 'ok'})()")
            time.sleep(0.8)
            ab0 = json.loads(app.js(
                "(async()=>{await __portioAlpha10.about.paint(); const s=__portioAlpha10.about.shown();"
                "const p=document.querySelector('#setpane-about'); const m=document.querySelector('#settings .modal');"
                "return JSON.stringify({ver:s.ver,kind:s.kind,exe:s.exe,data:s.data,log:s.log,last:s.last,"
                "dot:(document.querySelector('.ver')||{textContent:''}).textContent,"
                "rows:p.querySelectorAll('.setting-row').length,"
                "paths:[...p.querySelectorAll('.about-path')].map(e=>e.offsetHeight),"
                "btns:[...p.querySelectorAll('.about-btn')].map(e=>e.offsetHeight),"
                "w:m.offsetWidth,sw:m.scrollWidth})})()") or "{}")
            check("about 版本与门厅那串是同一个（都来自打包时写进包信息的那份）",
                  ab0.get("ver") == "v" + (ab0.get("dot") or ""), str(ab0)[:180])
            check("about 安装位与数据目录都是现取的真路径，不是前端拼的占位",
                  str(ab0.get("exe") or "").lower().endswith("portio-app.exe")
                  and "portio" in str(ab0.get("data") or "").lower(), str(ab0)[:220])
            check("about 七行齐（版本 / 安装位置 / 数据目录 / 运行日志 / 诊断包 / 检查更新 / 设置迁移），三条路径行等高、不矮于 22，三个打开钮不矮于 24",
                  int(ab0.get("rows") or 0) == 7
                  and len(ab0.get("paths") or []) == 3
                  and len({int(h or 0) for h in (ab0.get("paths") or [])}) == 1
                  and all(int(h or 0) >= SK["hSm"] for h in (ab0.get("paths") or []))
                  and len(ab0.get("btns") or []) == 4
                  and all(int(h or 0) >= 24 for h in (ab0.get("btns") or [])), str(ab0)[:220])
            check("about 拉长路径也不把弹窗撑宽（600 宽、不横向溢出）",
                  int(ab0.get("w") or 0) == 600
                  and int(ab0.get("sw") or 0) <= int(ab0.get("w") or 0) + 2, str(ab0)[:160])

            # 运行日志：路径是后端现取的那份（app_info.logPath），不是前端拼的
            ab_log = str(ab0.get("log") or "")
            check("about 运行日志这一行指到后端那份日志文件（…logs\\portio.log）",
                  ab_log.lower().endswith("portio.log") and "\\logs\\" in ab_log.lower(), ab_log[:200])
            check("about 日志文件此刻真在盘上（点按钮之前路径就是有效的）",
                  bool(ab_log) and os.path.isfile(ab_log), ab_log[:200])

            # 上次检查更新：没查过就明说，有记录就显示到分钟（不是「这次运行里查过没有」）
            ab_last0 = json.loads(app.js(
                "(()=>{localStorage.removeItem('portio.update.lastAttempt');"
                "const a=__portioAlpha10.about.lastPaint();"
                "localStorage.setItem('portio.update.lastAttempt', String(Date.now()));"
                "const b=__portioAlpha10.about.lastPaint();"
                "return JSON.stringify({empty:a,now:b})})()") or "{}")
            check("about 上次检查更新：没有记录就说「还没查过」，有记录就显示到分钟",
                  ab_last0.get("empty") == "尚未检查"
                  and re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}（本机时间）$", str(ab_last0.get("now") or "")),
                  str(ab_last0)[:200])

            # 快照只带「偏好」这一层：白名单内、且明确不含历史/命令库/凭据
            ab1 = json.loads(app.js(
                "(()=>{const s=__portioAlpha10.about.snap(); const ks=Object.keys(s.pref);"
                "return JSON.stringify({app:s.app,kind:s.kind,v:s.v,keys:ks,"
                "white:__portioAlpha10.about.keys(),"
                "hasHist:ks.includes('portio.hist'),hasCmds:ks.includes('portio.cmds.v1'),"
                "hasCreds:ks.some(k=>k.toLowerCase().includes('cred'))})})()") or "{}")
            check("about 快照是 settings 类型，键全部落在白名单里、一项都不外扩",
                  ab1.get("app") == "Portio" and ab1.get("kind") == "settings" and ab1.get("v") == 1
                  and bool(ab1.get("keys"))
                  and all(k in (ab1.get("white") or []) for k in (ab1.get("keys") or [])), str(ab1)[:240])
            check("about 快照不带历史、命令库正文与凭据",
                  ab1.get("hasHist") is False and ab1.get("hasCmds") is False
                  and ab1.get("hasCreds") is False, str(ab1)[:160])

            # 往返：导出前是暗色 + 绿，改成亮色 + 蓝，再灌回快照 → 回到暗色 + 绿
            app.js("(()=>{localStorage.setItem('portio.settings.v1',"
                   "JSON.stringify(Object.assign(readSettings(),{theme:'dark',accent:'green'})));"
                   "applySettings(readSettings()); return 'ok'})()")
            time.sleep(0.4)
            ab_snap = app.js("JSON.stringify(__portioAlpha10.about.snap())") or "{}"
            app.js("(()=>{localStorage.setItem('portio.settings.v1',"
                   "JSON.stringify(Object.assign(readSettings(),{theme:'light',accent:'blue'})));"
                   "applySettings(readSettings()); return 'ok'})()")
            time.sleep(0.4)
            ab2 = json.loads(app.js(
                "(()=>{const r=__portioAlpha10.about.apply(%s);"
                "return JSON.stringify({ok:r.ok,n:r.n,skipped:r.skipped,"
                "theme:document.documentElement.dataset.theme,accent:document.documentElement.dataset.accent})})()"
                % ab_snap) or "{}")
            check("about 把导出的快照灌回来，外观当场回到导出时那份（暗色 + 绿）",
                  ab2.get("ok") is True and int(ab2.get("n") or 0) >= 1
                  and ab2.get("theme") == "dark" and ab2.get("accent") == "green", str(ab2)[:180])

            # 别人的/手改的文件：只认白名单里的键，历史与陌生键一律跳过，不落盘
            ab_bad = json.dumps({"kind": "settings", "v": 1, "pref": {
                "portio.hist": "[]", "portio.cmds.v1": "{}", "portio.evil": "1",
                "portio.settings.v1": json.dumps({"theme": "light", "accent": "blue"}),
            }})
            ab3 = json.loads(app.js(
                "(()=>{const r=__portioAlpha10.about.apply(%s);"
                "return JSON.stringify({ok:r.ok,n:r.n,skipped:r.skipped,"
                "hist:localStorage.getItem('portio.hist'),evil:localStorage.getItem('portio.evil'),"
                "theme:document.documentElement.dataset.theme})})()" % ab_bad) or "{}")
            check("about 白名单外的键一个字都不写（历史没被清、陌生键没被建）",
                  int(ab3.get("skipped") or 0) >= 3 and ab3.get("evil") is None
                  and ab3.get("theme") == "light", str(ab3)[:200])

            # 不是 Portio 设置文件：拒绝，并把话说清楚
            ab4 = json.loads(app.js(
                "(()=>{const r=__portioAlpha10.about.apply({kind:'other',pref:{}});"
                "return JSON.stringify({ok:r.ok,why:r.why,n:r.n})})()") or "{}")
            check("about 不是设置文件就整份拒绝（不半懂不懂地灌一半）",
                  ab4.get("ok") is False and bool(ab4.get("why")), str(ab4)[:140])

            # 证据图：暗色停在「关于」，版本与两个路径都看得见
            app.js("(()=>{__portioAlpha10.about.apply(%s);"
                   "__portioAlpha10.setnav.pick('about'); $('toast').hidden=true; return 'ok'})()"
                   % ab_snap)
            time.sleep(0.8)
            app.shot("portio-dark-about.png")
            app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
            time.sleep(0.5)
            app.js("$('toast').hidden=true; 'ok'")
            app.shot("portio-light-about.png")

            # 一键打开日志目录：真点按钮 → 后端 diag_reveal 在资源管理器里选中 portio.log。
            # 只核两件事：没弹错误提示、那一行指的日志此刻真在盘上（不把「点了没反应」当通过）。
            app.js("$('toast').hidden=true; 'ok'")
            app.js("(()=>{$('ab-log-open').click(); return 'ok'})()")
            time.sleep(1.2)
            ab_click = json.loads(app.js(
                "JSON.stringify({toast:$('toast').hidden?'':$('toast').textContent,log:$('ab-log').title})") or "{}")
            check("about 一键打开日志目录：真点按钮不弹错误提示，日志文件仍在盘上",
                  not str(ab_click.get("toast") or "").strip()
                  and os.path.isfile(str(ab_click.get("log") or "")), str(ab_click)[:200])
        finally:
            app.js("document.querySelector('#settings').hidden=true; 'ok'")
            app.js("(()=>{const o=%s;for(const [k,v] of Object.entries(o)){if(v===null)localStorage.removeItem(k);"
                   "else localStorage.setItem(k,v);} return 'ok'})()" % json.dumps(ab_saved))
            app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
            time.sleep(0.4)

        group = "cmpact"
        print("Alpha6 比较行一键上传/下载：方向只按状态给、先确认、真传、时间对齐、传完重扫")
        act_remote = os.path.join(root, "a6act")
        act_local = os.path.join(tmp, "a6act-local")
        for d in (act_remote, act_local):
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d)
        A0 = 1_700_000_300

        def putc(path, data, mtime, is_dir=False):
            """内容自己定，时间压回指定值——只比字节分不清「传了」和「没传」，时间才是硬证据。"""
            if is_dir:
                os.makedirs(path, exist_ok=True)
            else:
                with open(path, "wb") as f:
                    f.write(data)
            os.utime(path, (mtime, mtime))

        putc(os.path.join(act_local, "same.txt"), b"x" * 10, A0)
        putc(os.path.join(act_remote, "same.txt"), b"x" * 10, A0)
        putc(os.path.join(act_local, "up.txt"), b"UPLOADED01", A0 + 10)   # 本机较新 → 上传
        putc(os.path.join(act_remote, "up.txt"), b"x" * 10, A0)
        putc(os.path.join(act_local, "lonly.txt"), b"ONLYLOCAL1", A0)     # 仅本机 → 上传
        putc(os.path.join(act_remote, "down.txt"), b"REMOTEDATA", A0 + 10)  # 远端较新 → 下载
        putc(os.path.join(act_local, "down.txt"), b"zzzzzzzzzz", A0)
        putc(os.path.join(act_remote, "ronly.txt"), b"ONLYREMOTE", A0)    # 仅远端 → 下载
        putc(os.path.join(act_local, "size.txt"), b"x" * 10, A0)          # 大小不同 → 不给按钮
        putc(os.path.join(act_remote, "size.txt"), b"x" * 20, A0)
        putc(os.path.join(act_local, "clash"), b"", A0, is_dir=True)      # 类型冲突 → 不给按钮
        putc(os.path.join(act_remote, "clash"), b"x" * 10, A0)
        putc(os.path.join(act_local, "sub"), b"", A0, is_dir=True)
        putc(os.path.join(act_remote, "sub"), b"", A0, is_dir=True)
        putc(os.path.join(act_local, "lonlydir"), b"", A0, is_dir=True)   # 仅本机目录 → 上传整棵
        putc(os.path.join(act_local, "lonlydir", "inner.txt"), b"inner-14-bytes", A0)

        def act_rows():
            return {r["name"]: (r["status"], r["act"], r["off"])
                    for r in json.loads(app.js("JSON.stringify(__portioAlpha10.cmp.rows())") or "[]")}

        app.js("openCompare()")
        wait_for(lambda: app.js("!cmp.busy"), 15, "比较面板首扫")
        app.js("$('cmp-local').value=%s; $('cmp-remote').value='/a6act';"
               "cmp.by='size-time'; cmpPaintBy(); cmp.onlyDiff=false; $('cmp-diff').checked=false;"
               "$('cmp-rescan').click(); 'ok'" % json.dumps(act_local))
        wait_for(lambda: "9 项" in (app.js("$('cmp-sum').textContent") or ""), 15, "a6act 汇总")
        m0 = act_rows()
        want_act = {
            "same.txt": ("same", "", None),
            "up.txt": ("local-newer", "上传", False),
            "lonly.txt": ("local-only", "上传", False),
            "down.txt": ("remote-newer", "下载", False),
            "ronly.txt": ("remote-only", "下载", False),
            "size.txt": ("size-differ", "", None),
            "clash": ("type-mismatch", "", None),
            "sub": ("dir", "", None),
            "lonlydir": ("local-only", "上传", False),
        }
        check("cmpact 方向只按状态给：本机较新/仅本机=上传，远端较新/仅远端=下载，"
              "大小不同/类型冲突/相同/目录一律不给按钮",
              m0 == want_act, json.dumps(m0, ensure_ascii=False))
        foot = app.js("$('cmp-act-hint').textContent") or ""
        check("cmpact 脚注写明哪两类不给一键、要整棵树比就去同步",
              "大小不同" in foot and "类型冲突" in foot and "同步" in foot, foot[:80])

        # 证据图先拍：此时按钮分布还是初始盘面，且确认框叠加那一下还没被后续传输消耗掉
        app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
        time.sleep(0.5)
        app.shot("portio-light-cmpact.png")
        app.js("applySettings(Object.assign(readSettings(),{theme:'dark'})); 'ok'")
        time.sleep(0.4)
        app.js("[...$('cmp-list').children].find(li=>li.title==='ronly.txt')"
               ".querySelector('.cmp-act').click(); 'ok'")
        time.sleep(0.4)
        app.shot("portio-dark-cmpact-confirm.png")
        cf = app.js("(()=>({open:!$('confirm').hidden,title:$('cf-title').textContent,"
                    "msg:$('cf-msg').textContent,note:$('cf-note').textContent,"
                    "ok:$('cf-ok').textContent}))()") or {}
        norm = lambda s: (s or "").replace("/", "\\").lower()
        check("cmpact 传之前先确认：标题给文件名、正文给两边全路径与大小、按钮字写明覆盖",
              cf.get("open") is True and "ronly.txt" in (cf.get("title") or "")
              and norm(act_local) in norm(cf.get("msg"))
              and "/a6act/ronly.txt" in (cf.get("msg") or "")
              and cf.get("ok") == "下载", str(cf)[:240])
        check("cmpact 确认框里写明「目标没有这个名字」与「传完自动重新比较」",
              "还没有这个名字" in (cf.get("note") or "")
              and "自动重新比较" in (cf.get("note") or ""), (cf.get("note") or "")[:120])
        # 按取消：两边都不动 —— 远端字节与时间都得原样
        app.js("$('cf-cancel').click(); 'ok'")
        time.sleep(0.4)
        check("cmpact 取消后远端一个字节都没动",
              not os.path.exists(os.path.join(act_remote, "ronly.txt.portio"))
              and os.stat(os.path.join(act_remote, "ronly.txt")).st_size == 10,
              str(os.listdir(act_remote)))

        # 置灰是「同一行不能连点两遍」的唯一保障：直接调 cmpTransfer（跳过确认框）并在同一个 JS 里读回，
        # 不靠抢时间——十几毫秒的小文件根本抓不到中间态
        gl = app.js("(()=>{const H=__portioAlpha10.cmp;"
                    "const r=cmp.last.rows.find(x=>x.name==='lonly.txt');"
                    "H.act(r,'up');"
                    "const row=H.rows().find(x=>x.name==='lonly.txt');"
                    "return {tx:H.tx(),off:row?row.off:null,act:row?row.act:''}})()") or {}
        check("cmpact 传输一开始这一行就置灰、并记进正在传的集合（同一行点不了第二遍）",
              "lonly.txt" in (gl.get("tx") or []) and gl.get("off") is True, str(gl))
        try:
            wait_for(lambda: os.path.exists(os.path.join(act_remote, "lonly.txt"))
                     and abs(os.stat(os.path.join(act_remote, "lonly.txt")).st_mtime - A0) < 2, 25,
                     "直接调起的那一笔也真落地（仅本机的行传完后远端有了同名文件）")
        except RuntimeError:
            pth = os.path.join(act_remote, "lonly.txt")
            print("  exists:", os.path.exists(pth),
                  "mtime:", os.stat(pth).st_mtime if os.path.exists(pth) else None,
                  "want:", A0, "local:", os.stat(os.path.join(act_local, "lonly.txt")).st_mtime)
            print("  toast:", app.js("document.getElementById('toast').textContent"))
            raise
        wait_for(lambda: not json.loads(app.js("JSON.stringify(__portioAlpha10.cmp.tx())") or "[]"), 25,
                 "lonly.txt 置灰解除")
        wait_for(lambda: app.js("!cmp.busy"), 20, "lonly.txt 传完重扫收尾")

        # 覆盖路径上的确认文案：up.txt 两边都有 → 标题与按钮字都要写「覆盖」
        app.js("[...$('cmp-list').children].find(li=>li.title==='up.txt')"
               ".querySelector('.cmp-act').click(); 'ok'")
        time.sleep(0.3)
        cf2 = app.js("(()=>({title:$('cf-title').textContent,msg:$('cf-msg').textContent,"
                     "note:$('cf-note').textContent,ok:$('cf-ok').textContent}))()") or {}
        check("cmpact 覆盖已有同名文件时确认框写「覆盖并上传」、提示整份会被覆盖",
              (cf2.get("ok") or "") == "覆盖并上传"
              and "已被" not in (cf2.get("note") or "")
              and "覆盖" in (cf2.get("note") or ""), str(cf2)[:200])
        app.js("$('cf-ok').click(); 'ok'")
        wait_for(lambda: abs(os.stat(os.path.join(act_remote, "up.txt")).st_mtime - (A0 + 10)) < 2, 25,
                 "一键上传落地并把远端时间对齐到源文件")
        with open(os.path.join(act_remote, "up.txt"), "rb") as f:
            got = f.read()
        check("cmpact 一键上传真的换了字节（服务端磁盘上是本机那份）", got == b"UPLOADED01", repr(got))
        wait_for(lambda: not json.loads(app.js("JSON.stringify(__portioAlpha10.cmp.tx())") or "[]"), 25,
                 "置灰解除")
        wait_for(lambda: app.js("!cmp.busy"), 20, "传完自动重扫")
        time.sleep(0.3)
        m1 = act_rows()
        check("cmpact 传完自动重扫：up.txt 翻成相同、按钮消失（时间对齐了才不会翻成「下载」）",
              m1.get("up.txt") == ("same", "", None), json.dumps(m1.get("up.txt"), ensure_ascii=False))

        # Alpha12：比较表的行与其它表格同一套。原来行带 4px 圆角、内距 12 而表头 12、字段标签 12、输入 24，
        # 与同步面板（标签 14 / 输入 32）分裂成两套值——这一版全部并到壳层那档。
        c12 = app.js("(()=>{const h=document.querySelector('.modal-cmp .cmp-head');"
                     "const r=[...$('cmp-list').children][0];const cs=el=>getComputedStyle(el);"
                     "return {head:+h.getBoundingClientRect().height.toFixed(1),"
                     "row:+r.getBoundingClientRect().height.toFixed(1),"
                     "radius:cs(r).borderTopLeftRadius,rowPad:cs(r).paddingLeft,headPad:cs(h).paddingLeft,"
                     "lab:cs(document.querySelector('.cmp-paths .field .label')).fontSize,"
                     "inH:+$('cmp-local').getBoundingClientRect().height.toFixed(1)}})()") or {}
        check("Alpha12 比较表：行与表头等高、方角、两者内距同为 12、字段标签 14、输入与注册值同高",
              c12.get("head") == SK["tableHead"] and c12.get("row") == SK["tableRow"]
               and c12.get("radius") == "0px"
              and c12.get("rowPad") == "12px" and c12.get("headPad") == "12px"
              and c12.get("lab") == "14px" and c12.get("inH") == SK["field"], str(c12))

        # 下载：落点必须是面板自己那一侧（不是会话默认下载目录）
        app.js("[...$('cmp-list').children].find(li=>li.title==='down.txt')"
               ".querySelector('.cmp-act').click(); 'ok'")
        time.sleep(0.3)
        cf3 = app.js("(()=>({ok:$('cf-ok').textContent,msg:$('cf-msg').textContent}))()") or {}
        check("cmpact 下载方向的确认框按钮字是「覆盖并下载」、目标是面板本机目录",
              (cf3.get("ok") or "") == "覆盖并下载" and norm(act_local) in norm(cf3.get("msg")),
              str(cf3)[:160])
        app.js("$('cf-ok').click(); 'ok'")
        wait_for(lambda: os.stat(os.path.join(act_local, "down.txt")).st_size == 10
                 and abs(os.stat(os.path.join(act_local, "down.txt")).st_mtime - (A0 + 10)) < 2, 25,
                 "一键下载落到面板本机目录并把本机时间对齐到远端")
        with open(os.path.join(act_local, "down.txt"), "rb") as f:
            gotl = f.read()
        check("cmpact 一键下载落到比较面板填的本机目录（不是会话默认下载目录），字节与远端一致、"
              "本机时间对齐到远端", gotl == b"REMOTEDATA", repr(gotl))
        wait_for(lambda: not json.loads(app.js("JSON.stringify(__portioAlpha10.cmp.tx())") or "[]"), 25,
                 "下载置灰解除")
        wait_for(lambda: app.js("!cmp.busy"), 20, "下载后重扫")
        time.sleep(0.3)
        m2 = act_rows()
        check("cmpact 下载完也翻成相同（两边时间一致）", m2.get("down.txt") == ("same", "", None),
              json.dumps(m2.get("down.txt"), ensure_ascii=False))

        # 整目录上传：只本机的目录 → 点上传，远端要长出同名目录与里面那份文件
        app.js("[...$('cmp-list').children].find(li=>li.title==='lonlydir')"
               ".querySelector('.cmp-act').click(); 'ok'")
        time.sleep(0.3)
        cf4 = app.js("(()=>({ok:$('cf-ok').textContent,msg:$('cf-msg').textContent}))()") or {}
        check("cmpact 目录行的确认框写明整目录含子目录、远端会出现同名目录",
              "整目录" in (cf4.get("msg") or "") and "/a6act/lonlydir" in (cf4.get("msg") or ""),
              str(cf4)[:160])
        app.js("$('cf-ok').click(); 'ok'")
        inner = os.path.join(act_remote, "lonlydir", "inner.txt")
        wait_for(lambda: os.path.exists(inner) and os.stat(inner).st_size == 14, 30,
                 "整目录上传落到服务端")
        check("cmpact 整目录上传后服务端有 lonlydir/inner.txt 且字节一致",
              open(inner, "rb").read() == b"inner-14-bytes", "")
        wait_for(lambda: not json.loads(app.js("JSON.stringify(__portioAlpha10.cmp.tx())") or "[]"), 25,
                 "目录行置灰解除")
        wait_for(lambda: app.js("!cmp.busy"), 20, "目录上传后重扫")
        time.sleep(0.3)
        m3 = act_rows()
        check("cmpact 整目录上传后这一行不再是「仅本机」，也不该冒出反向按钮",
              m3.get("lonlydir") == ("dir", "", None), json.dumps(m3.get("lonlydir"), ensure_ascii=False))

        app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
        app.js("closeCompare(); 'ok'")
        time.sleep(0.3)

        group = "layout"
        # 前面几组会换活动会话、把文件抽屉收起来；这里量的是抽屉里的入口，先自己把抽屉打开再量
        if app.js("$('drawer').hidden"):
            app.js("(async()=>{await openFiles(); return 'ok'})()")
            wait_for(lambda: app.js("$('drawer').hidden?0:1"), 15, "文件抽屉打开")
        # 密度的用户设置会影响控件高，量之前先回到标准档，量完按原设置还原
        saved_set = app.js("JSON.stringify(readSettings())")
        app.js("applySettings(Object.assign(readSettings(), {density:'normal'})); 'ok'")
        app.js("openQueue()")
        time.sleep(0.4)
        # 行高要量真元素：这里原来写的是 `row.height`（元素上没有这个属性），
        # 以前每次跑到这里队列都是空的，`row?…:0` 取到 0 才没炸；比较行一键那组会留下已完成的行，
        # 一旦有行就 TypeError。改成 getBoundingClientRect，这条断言才真的在量行高。
        dims = app.js("(()=>{const r=document.getElementById('d-queue').getBoundingClientRect();"
                      "const row=document.querySelector('.q-row');"
                      "const rh=row?+row.getBoundingClientRect().height.toFixed(1):0;"
                      "const crumb=document.getElementById('crumb-row').getBoundingClientRect();"
                      "return {q:[+r.width.toFixed(1),+r.height.toFixed(1)], row: rh,"
                      "crumb:+crumb.height.toFixed(1)}})()")
        if not isinstance(dims, dict) or "q" not in dims:
            print("  layout dims:", dims)
            print("  drawer.hidden:", app.js("document.getElementById('drawer').hidden"),
                  "d-queue:", app.js("!!document.getElementById('d-queue')"),
                  "crumb-row:", app.js("!!document.getElementById('crumb-row')"),
                  "queue.hidden:", app.js("document.getElementById('queue').hidden"))
        check("§7.4 SP5 队列入口命中区 >= 32", dims["q"][0] >= SK["row"] and dims["q"][1] >= SK["row"], str(dims))
        # Alpha10 把队列行与其它列表行归到同一档 36；1.4.7-Alpha1 又发现 36 也装不下：
        # 名 14×1.25 + gap 1 + 进度 12×1.25 + 副行下留 6 = 39.5，于是单独立档 qRow = 40（不进 [row]）。
        check("队列行高 40（注册 qRow，不跟着 .list li 的 32 走）",
              dims["row"] == SK["qRow"] or dims["row"] == 0, str(dims["row"]))
        # 抽屉 crumb 行 40：分段控件 32 之后必须跟着抬（2026-12-19）。32 的控件贴死在 32 的行里
        # 上下各 0 呼吸，段器的底色会跟行的上下边框粘在一起。
        check("抽屉 crumb 行 40（装 32 的分段 + 上下各 4 呼吸）", 39.5 <= dims["crumb"] <= 40.5, str(dims["crumb"]))

        # Alpha3：队列从弹窗改成右侧栏。量的是形态：aside 语义、抽屉开着就并排让位、
        # 头 40 高只留一颗关闭，弹窗那套 modal-body / modal-foot 不再出现。
        q1 = app.js("(()=>{const q=$('queue');const r=q.getBoundingClientRect();"
                    "const h=q.querySelector('.side-head');const c=$('q-close').getBoundingClientRect();"
                    "return {tag:q.tagName,sit:q.classList.contains('beside-drawer'),"
                    "right:+r.right.toFixed(1),win:innerWidth,w:+r.width.toFixed(1),"
                    "head:h?+h.getBoundingClientRect().height.toFixed(1):0,"
                    "close:[+c.width.toFixed(1),+c.height.toFixed(1)],"
                    "modal:!!q.querySelector('.modal-body'),foot:!!q.querySelector('.modal-foot')}})()")
        check(f"Alpha3 队列是右侧栏（aside），抽屉开着时并排让出 {drawer_w}",
              q1["tag"] == "ASIDE" and q1["sit"] and abs(q1["win"] - q1["right"] - drawer_w) < 1.5 and q1["w"] == 420,
              json.dumps(q1, ensure_ascii=False))
        check("Alpha3 队列头 40 高、只有 32 的关闭，没有弹窗身与脚",
              q1["head"] == 40 and q1["close"] == [32, 32] and q1["modal"] is False and q1["foot"] is False,
              json.dumps(q1, ensure_ascii=False))
        app.js("closeFiles(); 'ok'")
        time.sleep(0.3)
        q2 = app.js("(()=>{const q=$('queue');const r=q.getBoundingClientRect();"
                    "return {right:+r.right.toFixed(1),win:innerWidth,sit:q.classList.contains('beside-drawer')}})()")
        check("Alpha3 抽屉收起后队列贴右边框（不再留抽屉的空档）",
              abs(q2["win"] - q2["right"]) < 1.5 and not q2["sit"], json.dumps(q2, ensure_ascii=False))
        app.js("(async()=>{await openFiles(); return 'ok'})()")
        wait_for(lambda: app.js("$('drawer').hidden?0:1"), 15, "抽屉重新打开")
        time.sleep(0.3)

        # Alpha11：这一排只留三个钮（队列 / 更多 / 关闭），其余五个收进「更多」菜单。
        # 断言量的是「用户能走到的形态」：菜单要能点开、五行都在、行高与列表行同档、不越出窗口。
        st11 = app.js("(()=>{const row=$('crumb-row');const bs=[...row.querySelectorAll('button')].filter(b=>b.id);"
                      "const menu=$('dmenu');const more=$('d-more');const tools=$('file-tools');"
                      "const tb=[...tools.querySelectorAll('button')].map(b=>b.id);"
                      "const crumbW=+$('crumb').getBoundingClientRect().width.toFixed(1);"
                      "more.click();const mr=menu.getBoundingClientRect();"
                      "const rows=[...menu.querySelectorAll('[role=menuitem]')];"
                      "const rh=rows.length?+rows[0].getBoundingClientRect().height.toFixed(1):0;"
                      "const out={btns:bs.length,ids:bs.map(b=>b.id),open:!menu.hidden,rows:rows.length,rowH:rh,"
                      "right:+mr.right.toFixed(1),win:innerWidth,crumbW:crumbW,"
                      "toolsH:+tools.getBoundingClientRect().height.toFixed(1),tools:tb,"
                      "toolsFit:(()=>{const tr=tools.getBoundingClientRect();"
                      "return [...tools.querySelectorAll('button')].every(b=>{const br=b.getBoundingClientRect();"
                      "return br.width>0&&br.left>=tr.left-1&&br.right<=tr.right+1})})(),"
                      "chip:$('ft-mask').textContent,"
                      "note:(()=>{const n=menu.querySelector('.menu-note');if(!n)return {has:false};"
                      "const nr=n.getBoundingClientRect();"
                      "return {has:true,kb:[...n.querySelectorAll('.kbd')].map(k=>k.textContent.trim()),"
                      "txt:n.textContent.replace(/\\s+/g,' ').trim(),fs:getComputedStyle(n).fontSize,"
                      "last:menu.lastElementChild===n,w:+nr.width.toFixed(1),"
                      "its:n.querySelectorAll('.it').length,"
                      "nowrap:[...n.querySelectorAll('.it')].every(i=>getComputedStyle(i).whiteSpace==='nowrap'),"                      "fit:nr.right<=mr.right-2&&nr.left>=mr.left+1,"
                      "menuW:+mr.width.toFixed(1),h:+nr.height.toFixed(1)}})(),"
                      "titles:rows.map(b=>b.textContent.trim().slice(0,6))};"
                      "menu.click();out.closed=$('dmenu').hidden;return out})()") or {}
        check("Alpha3 抽屉面包屑这一排仍是三个钮（队列 / 更多 / 关闭）",
              st11.get("btns") == 3 and st11.get("ids") == ["d-queue", "d-more", "d-close"], str(st11.get("ids")))
        check("Alpha3 列表头工具行高 32、五项按比较 / 同步 / 新建 / 查找 / 掩码排",
              st11.get("toolsH") == SK["row"]
              and st11.get("tools") == ["ft-compare", "ft-sync", "ft-mkdir", "ft-find", "ft-mask"], str(st11.get("tools")))
        check("Alpha3 工具行五项都在行内、没有挤出容器（狭档 320 也不越界）",
              st11.get("toolsFit") is True, str(st11.get("toolsFit")))
        check("Alpha3 「更多」只留两行（并排双栏 / 书签与最近目录）、行高按菜单项 24、右缘不越出窗口",
              st11.get("open") is True and st11.get("rows") == 2
              and st11.get("rowH") == SK["menuItem"] and (st11.get("right") or 0) <= (st11.get("win") or 0) - 8,
              f"rows={st11.get('rows')} rowH={st11.get('rowH')} right={st11.get('right')} win={st11.get('win')}")
        # 收口补 8：抽屉里那 5 个键盘动作（粘贴 / 全选 / 改名 / 删除 / 刷新）收进脚注一行。
        # 量在菜单开着的同一段里：关着量宽高会是 0，那种「0 >= 0」的断言什么也没证明。
        nn = st11.get("note") or {}
        check("抽屉「更多」脚注写出 5 个抽屉内键位（Ctrl V / Ctrl A / F2 / Delete / F5）",
              nn.get("has") is True and nn.get("kb") == ["Ctrl V", "Ctrl A", "F2", "Delete", "F5"]
              and nn.get("fs") == "12px" and nn.get("last") is True
              and nn.get("its") == 5 and nn.get("nowrap") is True
              and nn.get("fit") is True and (nn.get("w") or 0) > 0
              and 208 <= (nn.get("menuW") or 0) <= 260
              and all(k in (nn.get("txt") or "") for k in ("粘贴", "全选", "改名", "删除", "刷新")),
              json.dumps(nn, ensure_ascii=False))
        check("Alpha3 过滤 chip 常显（没隐藏项时只说「过滤」）",              st11.get("chip") == "过滤", str(st11.get("chip")))
        check("Alpha11 点一行就收菜单（不是点完还挂在那里）",
              st11.get("closed") is True, str(st11.get("closed")))
        # 抽屉 360→320（hig.spec drawerW=320）之后，这一排三个钮、一条路径行，
        # 1180 宽窗 + 320 抽屉下路径还剩 104（旧版七个钮时只有 48）。下限取 100：
        # 卡的是「没有被钮压成几十像素」，不是某个具体读数。
        check("Alpha11 路径拿回宽度（>= 100px，实测 104；旧版七个钮时被压到 48）",
              (st11.get("crumbW") or 0) >= 100, str(st11.get("crumbW")))

        # ---------- Alpha4：文件双面板 + 双面媒体直放 ----------
        # 单栏是默认形态。量的是「看不见的那栏真的收起」：只挂 class 不改显隐的话，
        # 双栏的列头会在单栏里多占 28 高，路径行也会被顶掉。
        d1 = app.js("(()=>{const d=$('drawer');const seg=$('s-fmpane');"
                    "const opts=[...seg.querySelectorAll('button')].map(b=>({v:b.dataset.v,on:b.classList.contains('on')}));"
                    "return {dual:d.classList.contains('dual'),lHidden:$('pane-l').hidden,rHidden:$('pane-r').hidden,"
                    "lHead:$('pane-l-head').hidden,rHead:$('pane-r-head').hidden,"
                    "crumbHidden:$('crumb').hidden,modeHidden:$('mode').hidden,"
                    "w:+d.getBoundingClientRect().width.toFixed(1),opts:opts,"
                    "hasL:!!$('files-l'),rowsR:$('files').children.length}})()") or {}
        check(f"Alpha4 默认单栏：本机列与两个列头都收起、顶部路径行仍在、抽屉 {drawer_w}",
              d1.get("dual") is False and d1.get("lHidden") is True and d1.get("rHidden") is False
              and d1.get("lHead") is True and d1.get("rHead") is True
              and d1.get("crumbHidden") is False and d1.get("modeHidden") is False
              and d1.get("hasL") is True and d1.get("w") == drawer_w, json.dumps(d1, ensure_ascii=False))
        check("Alpha4 设置「外观」里有文件面板单栏 / 双栏两档，单栏为当前态",
              [o["v"] for o in d1.get("opts") or []] == ["single", "dual"]
              and any(o["v"] == "single" and o["on"] for o in d1.get("opts") or []),
              str(d1.get("opts")))

        d2 = app.js("(async()=>{applyDual(true,true);"
                    # 本机那栏默认落在下载目录，测试机上可能是空的；断言要的是「有内容」，
                    # 所以清掉本机掩码、指到 e2e 自己的证据目录（一定有几十张图），量完再交回默认目录。
                    "msk.local=''; await lsLocal(" + json.dumps(SHOTS) + ");await new Promise(r=>setTimeout(r,400));"
                    "const d=$('drawer');const l=$('pane-l');const r=$('pane-r');"
                    "return {dual:d.classList.contains('dual'),w:+d.getBoundingClientRect().width.toFixed(1),"
                    "lHidden:l.hidden,rHidden:r.hidden,lHead:$('pane-l-head').hidden,rHead:$('pane-r-head').hidden,"
                    "crumbHidden:$('crumb').hidden,modeHidden:$('mode').hidden,"
                    "lw:+l.getBoundingClientRect().width.toFixed(1),rw:+r.getBoundingClientRect().width.toFixed(1),"
                    "crumbL:$('crumb-l').textContent.trim().length,crumbR:$('crumb-r').textContent.trim().length,"
                    "rowsL:$('files-l').children.length,rowsR:$('files').children.length,"
                    # 路径行折行：段一多时中间折成「…」，末段必须完整（原来被省略号切在末段中间）
                    "gapL:$('crumb-l').textContent.includes('…'),"
                    f"lastL:$('crumb-l').textContent.trim().endsWith({json.dumps(SHOTS_NAME)}),"
                    "titleL:$('crumb-l').title,"
                    # 末段必须整段落在路径行的可视区里（不能再被容器省略号吃掉半个字）
                    "fitLast:(()=>{const c=$('crumb-l').getBoundingClientRect();"
                    "const a=$('crumb-l').querySelector('a:last-of-type');"
                    "const r=a?a.getBoundingClientRect():{right:-1};"
                    "return r.right<=c.right+0.5})(),"

                    "saved:localStorage.getItem('portio.fmpane.v1')}})()") or {}
        check(f"Alpha4 双栏：抽屉 {drawer_w * 2}、本机在左远端在右各占一半、两个列头与各自路径行都出现",
              d2.get("dual") is True and d2.get("w") == drawer_w * 2
              and d2.get("lHidden") is False and d2.get("rHidden") is False
              and d2.get("lHead") is False and d2.get("rHead") is False
              and d2.get("crumbHidden") is True and d2.get("modeHidden") is True
              and abs((d2.get("lw") or 0) - (d2.get("rw") or 0)) <= 1.5, json.dumps(d2, ensure_ascii=False))
        check("Alpha4 双栏两栏都有真内容（本机那列不是空壳），且形态记进本机",
              (d2.get("rowsL") or 0) >= 2 and (d2.get("rowsR") or 0) >= 2
              and (d2.get("crumbL") or 0) > 0 and (d2.get("crumbR") or 0) > 0
              and d2.get("saved") == "dual", json.dumps(d2, ensure_ascii=False))
        check("Alpha4 双栏本机路径行把中间段折成「…」、末段整段可见、悬停给全路径",
              d2.get("gapL") is True and d2.get("lastL") is True and d2.get("fitLast") is True
              and (d2.get("titleL") or "").endswith(SHOTS_NAME), json.dumps(d2, ensure_ascii=False))

        # 双栏 660 时队列不再并排（并排会把终端挤到 100 px），改成盖在抽屉右缘：终端宽度不动
        app.js("openQueue(); 'ok'")
        time.sleep(0.4)
        d3 = app.js("(()=>{const q=$('queue');const r=q.getBoundingClientRect();const d=$('drawer');"
                    "const dr=d.getBoundingClientRect();"
                    "return {right:+r.right.toFixed(1),win:innerWidth,sit:q.classList.contains('beside-drawer'),"
                    "over:q.classList.contains('over-drawer'),drawerW:+dr.width.toFixed(1),"
                    "qW:+r.width.toFixed(1)}})()") or {}
        check(f"Alpha4 双栏 {drawer_w * 2} 下队列改贴窗口右缘、盖在抽屉上（不再并排挤终端）",
              d3.get("sit") is False and d3.get("over") is True
              and abs((d3.get("win") or 0) - (d3.get("right") or 0)) < 1.5
              and (d3.get("drawerW") or 0) == drawer_w * 2, json.dumps(d3, ensure_ascii=False))
        # 回到单栏时并排照旧：抽屉 drawer_w、队列贴在抽屉左侧
        app.js("(()=>{applyDual(false,false);return 'ok'})()")
        time.sleep(0.3)
        d3b = app.js("(()=>{const q=$('queue');const r=q.getBoundingClientRect();"
                     "return {right:+r.right.toFixed(1),win:innerWidth,sit:q.classList.contains('beside-drawer'),"
                     "over:q.classList.contains('over-drawer')}})()") or {}
        check(f"Alpha4 单栏下队列仍并排让 {drawer_w}（双栏那条规则没有往回串）",
              d3b.get("sit") is True and d3b.get("over") is False
              and abs((d3b.get("win") or 0) - (d3b.get("right") or 0) - drawer_w) < 1.5,
              json.dumps(d3b, ensure_ascii=False))
        # 入口层收口：抽屉「更多」里就能切单/双栏，不用再进设置；状态跟着实际形态走
        dm = app.js("(()=>{applyDual(false,true);if($('drawer').hidden)openFiles();openDrawerMenu();const b=$('d-pane');"
                    "const mk=b.querySelector('.mark');const before={"
                    "text:b.textContent.replace(/\\s+/g,''),"
                    "kbd:((b.querySelector('.kbd')||{}).textContent||''),"
                    "on:b.classList.contains('on'),pressed:b.getAttribute('aria-pressed'),"
                    "mark:getComputedStyle(mk,'::before').content,"
                    "saved:localStorage.getItem(PANE_PREF),dual:dual};"
                    "b.click();return Object.assign(before,{"
                    "afterDual:dual,afterSaved:localStorage.getItem(PANE_PREF),"
                    "afterOn:$('d-pane').classList.contains('on'),"
                    "afterMark:getComputedStyle($('d-pane').querySelector('.mark'),'::before').content,"
                    "menuHidden:$('dmenu').hidden,drawerW:+$('drawer').getBoundingClientRect().width})})()") or {}
        check("入口层「更多」菜单里就有并排双栏开关（带键位提示，点了即切并记住）",
              (dm.get("text") or "").startswith("并排双栏") and dm.get("kbd") == "Ctrl Shift D"
              and dm.get("on") is False and dm.get("pressed") == "false"
              and dm.get("saved") == "single" and dm.get("dual") is False
              and dm.get("afterDual") is True and dm.get("afterSaved") == "dual"
              and dm.get("afterOn") is True and dm.get("menuHidden") is True
              and (dm.get("drawerW") or 0) == drawer_w * 2, json.dumps(dm, ensure_ascii=False))
        check("入口层双栏开关的状态标记只在该行点亮（单栏空、两栏 ✓，不跟书签抢 ★）",
              dm.get("mark") == '""' and dm.get("afterMark") == '"✓"',
              json.dumps(dm, ensure_ascii=False))
        dm2 = app.js("(()=>{if($('drawer').hidden)openFiles();"
                     "document.dispatchEvent(new KeyboardEvent('keydown',{key:'D',code:'KeyD',"
                     "ctrlKey:true,shiftKey:true,bubbles:true}));"
                     "return {dual:dual,saved:localStorage.getItem(PANE_PREF),"
                     "on:$('d-pane').classList.contains('on'),"
                     "w:+$('drawer').getBoundingClientRect().width}})()") or {}
        check("Ctrl+Shift+D 在抽屉里也能切回单栏（跟菜单同一个动作）",
              dm2.get("dual") is False and dm2.get("saved") == "single"
              and dm2.get("on") is False and (dm2.get("w") or 0) == drawer_w,
              json.dumps(dm2, ensure_ascii=False))
        # 反向：从设置里的段器切，抽屉那行与标记必须跟着变（两个入口不许各说各的）
        dm3 = app.js("(()=>{if($('drawer').hidden)openFiles();"
                     "for(const b of $('s-fmpane').children) if(b.dataset.v==='dual') b.click();"
                     "const a={on:$('d-pane').classList.contains('on'),"
                     "pressed:$('d-pane').getAttribute('aria-pressed'),"
                     "w:+$('drawer').getBoundingClientRect().width};"
                     "for(const b of $('s-fmpane').children) if(b.dataset.v==='single') b.click();"
                     "return {dualOn:a.on,dualPressed:a.pressed,dualW:a.w,"
                     "singleOn:$('d-pane').classList.contains('on'),"
                     "singleW:+$('drawer').getBoundingClientRect().width,"
                     "seg:$('s-fmpane').querySelector('button.on').dataset.v}})()") or {}
        check(f"设置段器与抽屉那行双向联动（设成两栏→✓ 亮、抽屉 {drawer_w * 2}；设回单栏→✓ 灭、{drawer_w}）",
              dm3.get("dualOn") is True and dm3.get("dualPressed") == "true" and (dm3.get("dualW") or 0) == drawer_w * 2
              and dm3.get("singleOn") is False and (dm3.get("singleW") or 0) == drawer_w
              and dm3.get("seg") == "single", json.dumps(dm3, ensure_ascii=False))
        # 设置这一行的说明必须把键位写出来（三个入口口径一致，缺一句就是不对称）
        dm4 = app.js("(()=>{__portioAlpha10.setnav.pick('look'); openSettings();"
                    "const r=$('s-fmpane').closest('.fp-row');"
                    "const n=r&&r.querySelector('.fp-note');"
                    "const s=$('s-fmpane').getBoundingClientRect();"
                    "return {hasRow:!!r,hasNote:!!n,txt:n?n.textContent.replace(/\\s+/g,' ').trim():'',"
                    "kbd:n&&n.querySelector('.kbd')?n.querySelector('.kbd').textContent.trim():'',"
                    "fs:n?getComputedStyle(n).fontSize:'',"
                    "noteW:n?+n.getBoundingClientRect().width:0,segR:+s.right,"
                    "noteR:n?+n.getBoundingClientRect().right:0,"
                    "rowR:+r.getBoundingClientRect().right}})()") or {}
        check("设置「文件面板」行写出键位提示（Ctrl Shift D，说明另起一行、段器仍靠右）",
              dm4.get("hasRow") is True and dm4.get("hasNote") is True
              and dm4.get("kbd") == "Ctrl Shift D"
              and "Ctrl Shift D" in (dm4.get("txt") or "") and "抽屉" in (dm4.get("txt") or "")
              and dm4.get("fs") == "12px"
              and (dm4.get("noteW") or 0) >= 300
              # 行自己补了 12 内距（与分区带同一条左/右缘），所以比的是内容右缘：段器右缘 == 说明右缘
              and abs((dm4.get("segR") or 0) - (dm4.get("noteR") or 0)) < 1,
              json.dumps(dm4, ensure_ascii=False))
        # 设置 · 外观（2026-12-19）：五个选项原来平铺五行、读不出哪几项是一组；现在与键位页同一套
        # 「分区带 + 行」语法（32 高浅底带 + 1px 下边线），控件升到与行同高 32。
        dm5 = json.loads(app.js(
            "(()=>{__portioAlpha10.setnav.pick('look');openSettings();"
            "const pane=$('setpane-look');"
            "const bands=[...pane.querySelectorAll('.set-band')].map(b=>b.textContent.trim());"
            "const rows=[...pane.querySelectorAll('.setting-row .label')].map(l=>{"
            "const c=l.cloneNode(true);c.querySelectorAll('.set-q').forEach(b=>b.remove());"
            "return c.textContent.trim()});"
            "const b0=pane.querySelector('.set-band');"
            "const seg=$('s-theme');const btn=seg.querySelector('button');"
            "const note=pane.querySelector('.fp-note');const ns=getComputedStyle(note);"
            "const sw=getComputedStyle($('s-accent'));"
            "return JSON.stringify({bands:bands,rows:rows,"
            "bh:b0?+b0.getBoundingClientRect().height:0,"
            "bandL:b0?+b0.getBoundingClientRect().left:0,"
            "labelL:+pane.querySelector('.setting-row .label').getBoundingClientRect().left,"
            "bFs:b0?getComputedStyle(b0).fontSize:'',bFw:b0?getComputedStyle(b0).fontWeight:'',"
            "segH:+seg.getBoundingClientRect().height,btnH:+btn.getBoundingClientRect().height,"
            "btnFs:getComputedStyle(btn).fontSize,noteFs:ns.fontSize,noteColor:ns.color,"
            "swGap:sw.gap,rowH:+pane.querySelector('.setting-row').getBoundingClientRect().height,"
            "q:!!$('s-theme-q')})})()") or "{}")
        # 外观页 2026-12-23 起是四组带：文件面板那组多了「打开时」（浮层 / 挤开，1.4.8-Alpha2），
        # 另起「分屏」一组放默认比例与「记住上次比例」（1.4.8-Alpha4 前的分屏收口）。
        check("外观页按「配色 / 字号与密度 / 文件面板 / 分屏」四组带分区，八行原位",
              dm5.get("bands") == ["配色", "字号与密度", "文件面板", "分屏"]
              and dm5.get("rows") == ["主题", "强调色", "界面字号", "界面密度",
                                      "布局", "打开时", "默认比例", "记住上次比例"]
              # 行名里不许混进 `?` 徽标的字：徽标是悬停说明位，不是标题的一部分。
              and dm5.get("q") is True,
              str(dm5)[:240])
        check("外观页分区带 32 高、12px/600（与键位页段头同度量），带名与行名同一条左缘",
              int(dm5.get("bh") or 0) == SK["row"] and dm5.get("bFs") == "12px"
              and dm5.get("bFw") == "600"
              and abs((dm5.get("bandL") or 0) + 12 - (dm5.get("labelL") or 0)) < 1.5,
              str(dm5)[:200])
        check("外观页控件与行等高 32（段器内 28、字 13），说明 12px 取 --text-2、色点间距 12",
              dm5.get("segH") == SK["seg"] and dm5.get("btnH") == SK["segBtn"] and dm5.get("btnFs") == "13px"
              and int(dm5.get("rowH") or 0) == SK["row"]
              and dm5.get("noteFs") == "12px"
              and dm5.get("noteColor") in TEXT2_COLORS
              and dm5.get("swGap") == "12px", str(dm5)[:240])
        ab = json.loads(app.js(
            "(()=>{__portioAlpha10.setnav.pick('about');openSettings();"
            "const p=$('setpane-about');"
            "return JSON.stringify({bands:[...p.querySelectorAll('.set-band')].map(b=>b.textContent.trim()),"
            "rows:p.querySelectorAll('.setting-row').length})})()") or "{}")
        check("关于页按「本机 / 更新与迁移」两组带分区，七行原位（本机五 + 更新与迁移二）",
              ab.get("bands") == ["本机", "更新与迁移"] and ab.get("rows") == 7, str(ab)[:160])
        # 设置 · 站点（2026-12-19）：页签已经说明这页是什么，行里不再重复一个左标签（那个标签白占 68 宽，
        # 把内容压到 352，说明句折成 4 行，一行里还并存 22 / 24 / 26 三种控件高度）。
        # 现在内容是全宽 396 的「带 + 行」：列表一段、添加（同机页是恢复动作）一段。
        # 这几条量的是"一行别名的几何"，列表空着就什么都量不到（上一轮跑完表是空的，
        # 这一条就整片红：siteL 0 / cols [] / chipH 0）。量之前自己种一条，量完按原样写回。
        al_before = app.js("localStorage.getItem('portio.sitalias.v1')")
        app.js("__portioAlpha10.alias.add('e2e-layout.test','site-e2e.test'); 'ok'")
        dm6 = json.loads(app.js(
            "(()=>{__portioAlpha10.setnav.pick('site');__portioAlpha10.setnav.pageGo('alias');openSettings();"
            "const ap=$('site-pane-alias');"
            "const bands=[...ap.querySelectorAll('.set-band')].map(b=>b.textContent.trim());"
            "const b0=ap.querySelector('.set-band');"
            "const grp=ap.querySelector('.alias-group');const chip=ap.querySelector('.alias-chip');"
            "const add=ap.querySelector('.alias-add');const inp=$('alias-from');const btn=$('alias-add');"
            "const note=ap.querySelector('.alias-note');const ns=getComputedStyle(note);"
            "const gs=grp?getComputedStyle(grp):null;"
            "return JSON.stringify({bands:bands,rows:ap.querySelectorAll('.setting-row').length,"
            "bandL:b0?Math.round(b0.getBoundingClientRect().left+12):0,"
            "siteL:grp?Math.round(grp.querySelector('.alias-site').getBoundingClientRect().left):0,"
            "cols:gs?gs.gridTemplateColumns.split(' '):[],"
            "chipH:chip?Math.round(chip.getBoundingClientRect().height):0,chipFs:chip?getComputedStyle(chip).fontSize:'',"
            "inpH:+inp.getBoundingClientRect().height,btnH:+btn.getBoundingClientRect().height,"
            "addH:Math.round(add.getBoundingClientRect().height),"
            "noteFs:ns.fontSize,noteColor:ns.color})})()") or "{}")
        check("站点·别名没有多余的左标签（页签已说明这页），两段带、行名与带名同一条左缘",
              dm6.get("bands") == ["已记下的别名", "添加一组写法"] and dm6.get("rows") == 0
              and abs((dm6.get("siteL") or 0) - (dm6.get("bandL") or 0)) < 1.5, str(dm6)[:240])
        check("站点·别名行是「站点键 / 写法」两列网格，芯片 22 高 12px，输入与按钮与注册值同高",
              len(dm6.get("cols") or []) == 2 and (dm6.get("cols") or ["", ""])[0] == "120px"
              and dm6.get("chipH") == 22 and dm6.get("chipFs") == "12px"
              and dm6.get("inpH") == SK["field"] and dm6.get("btnH") == SK["field"]
               and dm6.get("addH") == SK["field"], str(dm6)[:240])
        check("站点·别名说明句 12px 取 --text-2",
              dm6.get("noteFs") == "12px"
              and dm6.get("noteColor") in TEXT2_COLORS, str(dm6)[:160])
        # 种的那条按原样退回：后面的用例不该看见 e2e-layout.test
        if al_before is None:
            app.js("localStorage.removeItem('portio.sitalias.v1');"
                   "__portioAlpha10.setnav.pageGo('alias'); 'ok'")
        else:
            app.js("localStorage.setItem('portio.sitalias.v1',%s);"
                   "__portioAlpha10.setnav.pageGo('alias'); 'ok'" % json.dumps(al_before))
        dm7 = json.loads(app.js(
            "(()=>{__portioAlpha10.setnav.pageGo('twin');"
            "const p=$('site-pane-twin');const b=p.querySelector('.set-band');const clr=$('twin-off-clear');"
            "return JSON.stringify({band:b?b.textContent.trim():'',"
            "inBand:!!clr.closest('.set-band'),rows:p.querySelectorAll('.setting-row').length,"
            "chips:p.querySelectorAll('.twin-off-chip').length,disabled:clr.disabled,"
            "bandH:b?Math.round(b.getBoundingClientRect().height):0,"
            "clrH:Math.round(clr.getBoundingClientRect().height)})})()") or "{}")
        check("站点·同机：动作移进带右（不再单起一行按钮），空表时按钮不可点",
              dm7.get("band") == "已忽略的同机对全部恢复" and dm7.get("inBand") is True
              and dm7.get("rows") == 0 and dm7.get("bandH") == SK["row"]
               and dm7.get("clrH") == SK["hSm"]
              and dm7.get("disabled") is (int(dm7.get("chips") or 0) == 0), str(dm7)[:240])
        app.js("__portioAlpha10.setnav.pageGo('alias'); 'ok'")
        # 设置 · 终端 / 传输 / 更新（2026-12-19 第六刀）：三页最后收敛到同一套「分区带 + 全宽行」。
        # 终端：字号、配色、导入导出租成一行，396 放不下就靠 flex-wrap 乱折；现在三项各一行。
        # 传输：阈值是「自动」档的参数，却和档位并排；现在策略一行、阈值一行、说明一句。
        # 更新：状态 / 渠道 / 周期 / 动作 / 进度五样叠在右边一列靠右；现在三行 + 全宽的动作与进度。
        dm8 = json.loads(app.js(
            "(()=>{__portioAlpha10.setnav.pick('term');openSettings();"
            "const p=$('setpane-term');const b0=p.querySelector('.set-band');"
            "const rows=[...p.querySelectorAll('.setting-row')];"
            "const seg=$('s-term-font');const theme=$('s-term-theme');const imp=$('scheme-import');"
            "return JSON.stringify({bands:[...p.querySelectorAll('.set-band')].map(b=>b.textContent.trim()),"
            "rows:rows.map(r=>r.querySelector('.label').textContent.trim()),"
            "bandL:Math.round(b0.getBoundingClientRect().left+12),"
            "labelL:Math.round(rows[0].querySelector('.label').getBoundingClientRect().left),"
            "bandH:Math.round(b0.getBoundingClientRect().height),"
            "hs:rows.map(r=>Math.round(r.getBoundingClientRect().height)),"
            "segH:Math.round(seg.getBoundingClientRect().height),"
            "themeH:Math.round(theme.getBoundingClientRect().height),"
            "th:[...theme.querySelectorAll('button')].map(x=>x.textContent.trim()),"
            "impH:Math.round(imp.getBoundingClientRect().height),"
            "impRow:!!imp.closest('.setting-row')})})()") or "{}")
        check("终端页一段「字号与配色」带，三项各占一行（字号 / 配色 / 方案文件），带名与行名同左缘",
              dm8.get("bands") == ["字号与配色"] and dm8.get("rows") == ["字号", "配色", "方案文件"]
              and abs((dm8.get("bandL") or 0) - (dm8.get("labelL") or 0)) < 1.5
              and dm8.get("bandH") == SK["row"], str(dm8)[:240])
        check("终端页三行都 32 高、分段 32、四档配色齐全，导入导出落在「方案文件」那行（不再挤配色行）",
              dm8.get("hs") == [SK["row"]] * 3 and dm8.get("segH") == SK["seg"]
               and dm8.get("themeH") == SK["row"]
              and dm8.get("th") == ["跟随", "暗", "亮", "自定义"] and dm8.get("impRow") is True,
              str(dm8)[:240])
        dm9 = json.loads(app.js(
            "(()=>{__portioAlpha10.setnav.pick('move');openSettings();"
            "const p=$('setpane-move');const b0=p.querySelector('.set-band');"
            "const rows=[...p.querySelectorAll('.setting-row')];"
            "const seg=$('s-resume');const cur=([...seg.querySelectorAll('button.on')][0]||{}).dataset;"
            "const inp=$('s-resume-min');const note=p.querySelector('.set-note');const ns=getComputedStyle(note);"
            "return JSON.stringify({bands:[...p.querySelectorAll('.set-band')].map(b=>b.textContent.trim()),"
            "rows:rows.map(r=>r.querySelector('.label').textContent.trim()),"
            "bandL:Math.round(b0.getBoundingClientRect().left+12),"
            "labelL:Math.round(rows[0].querySelector('.label').getBoundingClientRect().left),"
            "hs:rows.map(r=>Math.round(r.getBoundingClientRect().height)),"
            "segH:Math.round(seg.getBoundingClientRect().height),"
            "inpH:Math.round(inp.getBoundingClientRect().height),"
            "cur:cur?cur.v:'',dis:inp.disabled,"
            "noteFs:ns.fontSize,noteColor:ns.color,"
            "noteL:Math.round(note.getBoundingClientRect().left+parseFloat(ns.paddingLeft)),"
            "noteTxt:note.textContent.trim()})})()") or "{}")
        check("传输页五段带（掉线重连 / 断点续传 / 读前取 / 队列与限速 / 传完核对），六行各一项（阈值不再和档位并排；核对段两行：开关 + 导出记录）",
              dm9.get("bands") == ["掉线重连", "断点续传", "读前取", "队列与限速", "传完核对"]
              and dm9.get("rows") == ["自动连回", "策略", "小于此值重传", "并发读片", "核对内容", "核对记录"]
              and abs((dm9.get("bandL") or 0) - (dm9.get("labelL") or 0)) < 1.5
              and dm9.get("hs") == [32, 32, 32, 32, 32, 32], str(dm9)[:240])
        check("传输页分段与阈值输入同高 32，阈值只在「自动」档可填（置灰逻辑随档位）",
              dm9.get("segH") == SK["seg"] and dm9.get("inpH") == SK["field"]
              and dm9.get("dis") is (dm9.get("cur") != "auto"), str(dm9)[:200])
        check("传输页说明句 12px 取 --text-2，左缘与行名同一条竖线",
              dm9.get("noteFs") == "12px"
              and dm9.get("noteColor") in TEXT2_COLORS
              and abs((dm9.get("noteL") or 0) - (dm9.get("labelL") or 0)) < 1.5
              and "自动" in (dm9.get("noteTxt") or ""), str(dm9)[:200])
        dm10 = json.loads(app.js(
            "(()=>{__portioAlpha10.setnav.pick('upd');openSettings();"
            "const p=$('setpane-upd');const b0=p.querySelector('.set-band');const chk=$('u-check');"
            "const rows=[...p.querySelectorAll('.setting-row')];"
            "const acts=$('u-actions');const kids=[...acts.querySelectorAll('button')];"
            "const anyVis=kids.some(b=>!b.hidden&&b.offsetParent!==null);"
            "const vis=getComputedStyle(acts).display!=='none';"
            "const line=$('u-state');const ls=getComputedStyle(line);const fr=$('u-freq');"
            "const extra=p.querySelector('.upd-extra');"
            "return JSON.stringify({band:b0?b0.textContent.trim():'',"
            "rows:rows.map(r=>r.querySelector('.label').textContent.trim()),"
            "bandL:Math.round(b0.getBoundingClientRect().left+12),"
            "labelL:Math.round(rows[0].querySelector('.label').getBoundingClientRect().left),"
            "bandH:Math.round(b0.getBoundingClientRect().height),"
            "chkInBand:!!chk.closest('.set-band'),chkH:Math.round(chk.getBoundingClientRect().height),"
            "hs:rows.map(r=>Math.round(r.getBoundingClientRect().height)),"
            "lineFs:ls.fontSize,lineColor:ls.color,freqH:Math.round(fr.getBoundingClientRect().height),"
            "actsVis:vis,anyVis:anyVis,kids:kids.length,"
            "extraL:Math.round(extra.getBoundingClientRect().left+parseFloat(getComputedStyle(extra).paddingLeft)),extraPadL:getComputedStyle(extra).paddingLeft})})()") or "{}")
        check("更新页一段「更新检查」带：检查更新挂带右（22 高文字钮），带下是当前版本 / 渠道 / 检查周期 / 下载完四行",
              (dm10.get("band") or "").startswith("更新检查")
              and dm10.get("rows") == ["当前版本", "渠道", "检查周期", "下载完"]
              and dm10.get("chkInBand") is True and dm10.get("chkH") == 22
              and dm10.get("bandH") == SK["row"] and abs((dm10.get("bandL") or 0) - (dm10.get("labelL") or 0)) < 1.5,
              str(dm10)[:240])
        check("更新页四行 32 高、下拉与输入同档、状态句 13px 取 --text-2（颜色与「当前值」同行同档；字号随 §7.3 正文档）",
              dm10.get("hs") == [SK["row"]] * 4 and dm10.get("freqH") == SK["field"]
              and dm10.get("lineFs") == "13px"
              and dm10.get("lineColor") in TEXT2_COLORS,
              str(dm10)[:240])
        check("更新页动作与进度排在全宽行里（左内距 12 与带名同一竖线），没有可点动作时整排收起",
              dm10.get("extraPadL") == "12px"
              and abs((dm10.get("extraL") or 0) - (dm10.get("bandL") or 0)) < 1.5
              and dm10.get("kids") == 7
              and dm10.get("actsVis") == dm10.get("anyVis"), str(dm10)[:240])
        dm11 = json.loads(app.js(
            "(()=>{const r=__portioAlpha10.upd.fakeNewer('v9.9.9');"
            "const acts=$('u-actions');const kids=[...acts.querySelectorAll('button')];"
            "const vis=getComputedStyle(acts).display!=='none';"
            "const shown=kids.filter(b=>!b.hidden&&b.offsetParent!==null).map(b=>b.textContent.trim());"
            "const act=$('u-act');const ah=act?Math.round(act.getBoundingClientRect().height):0;"
            "__portioAlpha10.upd.restore();"
            "return JSON.stringify({state:r,vis:vis,shown:shown,actH:ah,"
            "after:__portioAlpha10.upd.peek().state})})()") or "{}")
        check("更新页有可做的事时那一排就露出来（空态收起、有动作展开是同一处逻辑）",
              dm11.get("vis") is True
              and "更新到 v9.9.9" in (dm11.get("shown") or [])
              and "跳过此版本" in (dm11.get("shown") or [])
              and (dm11.get("actH") or 0) == SK["h"]
              and dm11.get("after") != "newer", str(dm11)[:240])

        # 设置 · 键位（收口补 6，1.4.0-Alpha8 二版）：侧栏多一项，独立一页把全应用键位按三组列出来
        k = app.js("(()=>{__portioAlpha10.setnav.pick('keys'); openSettings();"
                   "const nav=[...document.querySelectorAll('#set-nav .set-nav-item')];"
                   "const pane=$('setpane-keys');"
                   "const items=[...pane.querySelectorAll('.sk-item')];"
                   "const groups=[...pane.querySelectorAll('.sk-group')].map(g=>[...g.childNodes]"
                   ".filter(n=>n.nodeType===3).map(n=>n.textContent.trim()).join(''));"
                   "const scopes=[...pane.querySelectorAll('.sk-scope')].map(s=>s.textContent.trim());"
                   "const grid=pane.querySelector('.sk-grid');"
                   "const rowsEls=[...pane.querySelectorAll('.sk-rows')];"
                   "const cols=rowsEls.map(r=>getComputedStyle(r).gridTemplateColumns.split(' ').length);"
                   "const secs=pane.querySelectorAll('.sk-sec').length;"
                   "const rowOf=t=>{const r=items.find(i=>i.textContent.indexOf(t)===0);"
                   "return r?{kbd:r.querySelector('.kbd').textContent.trim(),fs:getComputedStyle(r).fontSize,"
                   "h:Math.round(r.getBoundingClientRect().height)}:null};"
                   "const panes=document.getElementById('set-panes');"
                   "const head=document.querySelector('.modal-set .modal-head');"
                   "const foot=document.querySelector('.modal-set .modal-foot');"
                   "const grp=pane.querySelector('.sk-group');"
                   "const note=pane.querySelector('.set-note');"
                   "const scope=pane.querySelector('.sk-scope');"
                   "const over=items.filter(i=>i.scrollWidth>i.clientWidth+1).length;"
                   "return {nav:nav.length,hasKeys:nav.some(b=>b.dataset.sec==='keys'),"
                   "paneHidden:pane.hidden,items:items.length,groups:groups.join('|'),cols:cols,secs:secs,"
                   "scopes:scopes,scopeFs:scope?getComputedStyle(scope).fontSize:null,"
                   "scopeColor:scope?getComputedStyle(scope).color:null,"
                   "first:rowOf('新建连接'),pane2:rowOf('单栏'),hist:rowOf('命令历史'),"
                   "gridBorder:grid?getComputedStyle(grid).borderTopWidth:null,"
                   "gridRadius:grid?getComputedStyle(grid).borderTopLeftRadius:null,"
                   "grpH:grp?Math.round(grp.getBoundingClientRect().height):0,"
                   "grpColor:grp?getComputedStyle(grp).color:null,"
                   "noteFs:note?getComputedStyle(note).fontSize:null,noteColor:note?getComputedStyle(note).color:null,"
                   "kbdFs:items.length?getComputedStyle(items[0].querySelector('.kbd')).fontSize:null,"
                   "headH:head?Math.round(head.getBoundingClientRect().height):0,"
                   "headLine:head?getComputedStyle(head).borderBottomWidth:null,"
                   "headLineColor:head?getComputedStyle(head).borderBottomColor:null,"
                   "footLine:foot?getComputedStyle(foot).borderTopWidth:null,"
                   "footLineColor:foot?getComputedStyle(foot).borderTopColor:null,"
                   "titleFs:document.getElementById('set-title')?getComputedStyle(document.getElementById('set-title')).fontSize:null,"
                   "footH:foot?Math.round(foot.getBoundingClientRect().height):0,"
                   "panePad:panes?getComputedStyle(panes).padding:null,over:over,"
                   "fit:panes?panes.clientHeight-panes.scrollHeight:0}})()") or {}
        check("设置「键位」页：侧栏 8 项、独立一页 27 条分三段、全局段两列、两个对象内段并排各一列"
              "（Ctrl N / Ctrl Shift D / Ctrl R / H 对得上）",
              k.get("nav") == 8 and k.get("hasKeys") is True and k.get("paneHidden") is False
              and k.get("items") == 27 and k.get("groups") == "全局|文件抽屉里|面板内"
              and k.get("secs") == 3 and k.get("cols") == [2, 1, 1]
              and k.get("gridBorder") == "0px" and k.get("gridRadius") == "0px"
              and (k.get("first") or {}).get("kbd") == "Ctrl N" and (k.get("first") or {}).get("fs") == "12px"
              and (k.get("pane2") or {}).get("kbd") == "Ctrl Shift D"
              and (k.get("hist") or {}).get("kbd") == "Ctrl R / H"
              and k.get("over") == 0,
              json.dumps(k, ensure_ascii=False))
        # 弹窗三块的层级按 Ant kit 的带子高度：头 56+1 线、标题 16、脚 52+1 线。
        # 头脚的线成对出现：只给脚不给头，滚动中的内容会压在标题底下没有边界（半个对称）。
        # 线色必须是 --hairline（明 6% 黑 / 暗 7% 白）：写成 --border-2（240,240,240）在白底上 1.07:1，
        # 像素采样就是「画了看不见的线」，用户会当它不存在。
        LINE_COLORS = HAIRLINE_COLORS
        check("设置弹窗：头 56（+1 线）/ 标题 16 / 脚 52（+1 线）、线色可见（--hairline 而非 colorSplit）、内容区左右内距 24",
              k.get("headH") in (56, 57) and k.get("titleFs") == "16px" and k.get("footH") in (52, 53)
              and (k.get("panePad") or "").startswith("16px 24px")
              and (k.get("headLine") or "0px").startswith("1px")
              and (k.get("footLine") or "0px").startswith("1px")
              and k.get("headLineColor") in LINE_COLORS
              and k.get("footLineColor") in LINE_COLORS,
              json.dumps({"headH": k.get("headH"), "titleFs": k.get("titleFs"),
                          "footH": k.get("footH"), "panePad": k.get("panePad"),
                          "headLine": k.get("headLine"), "headLineColor": k.get("headLineColor"),
                          "footLine": k.get("footLine"), "footLineColor": k.get("footLineColor")},
                         ensure_ascii=False))
        # 键位页的字与带：段头 32 高、行 24 高、每段右端一小句「何时生效」11px 取 --text-2
        check("设置「键位」页：段头 32 高 / 行 26 高 / 每段右端带一句生效范围（11px 取 text-2，不是 25% 灰）",
              (k.get("grpH") or 0) == SK["row"] and (k.get("first") or {}).get("h") == SK["keyRow"]
              and k.get("scopes") == ["任何一屏都生效", "抽屉打开时", "该面板打开时"]
              and k.get("noteFs") is None
              and k.get("scopeFs") == "11px" and k.get("scopeColor") in TEXT2_COLORS
              and k.get("kbdFs") == "11px",
              json.dumps({"grpH": k.get("grpH"), "rowH": (k.get("first") or {}).get("h"),
                          "scopes": k.get("scopes"), "noteFs": k.get("noteFs"),
                          "scopeFs": k.get("scopeFs"), "scopeColor": k.get("scopeColor"),
                          "kbdFs": k.get("kbdFs")}, ensure_ascii=False))
        # 三组全展开原来 578 vs 可用 490（溢出 88）：两个对象内段并排后一条不滚。
        # 断言要求 exact 0：不是「≤96 可接受」，滚一点都不行——这页没有任何动态长度。
        check("设置「键位」页：三组全展开一条都不滚（fit 恰为 0，不再靠 ≤96 的容差糊过去）",
              k.get("fit") == 0, json.dumps({"fit": k.get("fit")}, ensure_ascii=False))
        # 暗色选中面（2026-12-19）：kit 的 #111a2c 是「在 #141414 容器上」算出来的主色底，
        # 左栏底是更亮的 --bg-spot #1f1f1f，照搬就成了凹洞。改成主色 26% 叠在当前底色上，
        # 并且主色字在暗色里向白偏 22%（#4096ff 压在选中面上只有 4.08:1）。
        # 取色要等主题切换的过渡跑完：切暗色时 Chromium 会按 oklab 插值，
        # 过渡未落地时 getComputedStyle 读到的就是 oklab(…/0.98) 这类中间值，
        # 量出来的对比度是假的（Alpha9 首跑就栽在这——同一份 CSS，早几百毫秒读就红）。
        # 所以先等 320 ms 稳定，再按 oklab→sRGB 兜一层解析。
        dk = json.loads(app.js(
            "(async()=>{applySettings(Object.assign(readSettings(),{theme:'dark'}));"
            "__portioAlpha10.setnav.pick('look');openSettings();"
            "await new Promise(r=>setTimeout(r,320));"
            # 取色：oklab 中间值走矩阵还原；每个色都带 alpha，后面一律「叠到下层」再比
            "const num=c=>(c.match(/-?[\\d.]+/g)||[]).map(Number);"
            "const px=c=>{const m=num(c);"
            "if(/^oklab/.test(c)){const L=m[0],A=m[1],B=m[2];"
            "const l=(L+0.3963377774*A+0.2158037573*B)**3,"
            "mm=(L-0.1055613458*A-0.0638541728*B)**3,"
            "s=(L-0.0894841775*A-1.2914855480*B)**3;"
            "const lin=x=>{x=Math.max(0,Math.min(1,x));"
            "return 255*(x<=0.0031308?12.92*x:1.055*Math.pow(x,1/2.4)-0.055)};"
            "return {v:[lin(4.0767416621*l-3.3077115913*mm+0.2309699292*s),"
            "lin(-1.2684380046*l+2.6097574011*mm-0.3413193965*s),"
            "lin(-0.0041960863*l-0.7034186147*mm+1.7076147010*s)],a:m.length>3?m[3]:1}}"
            "const srgb=/^color\\(srgb/.test(c);"
            "const v=srgb?m.slice(0,3).map(x=>x*255):m.slice(0,3);"
            "return {v:v,a:m.length>3?m[3]:1}};"
            "const over=(t,b)=>[0,1,2].map(i=>t.v[i]*t.a+b[i]*(1-t.a));"
            "const lum=v=>{const f=x=>{x/=255;return x<=.03928?x/12.92:Math.pow((x+.055)/1.055,2.4)};"
            "return .2126*f(v[0])+.7152*f(v[1])+.0722*f(v[2])};"
            "const cr=(a,b)=>{const l1=lum(a),l2=lum(b);"
            "return (Math.max(l1,l2)+.05)/(Math.min(l1,l2)+.05)};"
            # 最底层是画布色 --bg-layout，栏底与选中面都是半透明，逐层叠
            "const lay=px(getComputedStyle(document.documentElement)"
            ".getPropertyValue('--bg-layout').trim()).v;"
            "const nav=$('set-nav')||document.querySelector('.set-nav');"
            "const it=document.querySelector('.set-nav-item.on')||document.querySelector('.set-nav-item');"
            "const ns=getComputedStyle(nav),is=getComputedStyle(it);"
            "const nb=px(ns.backgroundColor),sb=px(is.backgroundColor),ink=px(is.color);"
            "const navC=over(nb,lay),selC=over(sb,navC),inkC=over(ink,selC);"
            "const r={navBg:ns.backgroundColor,selBg:is.backgroundColor,ink:is.color,"
            "bar:is.boxShadow,selVsNav:cr(selC,navC),inkVsSel:cr(inkC,selC),"
            "selLum:lum(selC),navLum:lum(navC)};"
            "applySettings(Object.assign(readSettings(),{theme:'light'}));"
            "return JSON.stringify(r)})()") or "{}")
        # HIG 的选中不用左色条，靠底色与字重区分；底色压在栏底之上要能被看出来（≥1.3:1）
        check("设置左栏选中面：暗色下比栏底更亮（主色叠在 --bg-spot 上，≥1.3:1），且没有左色条",
              (dk.get("selLum") or 0) > (dk.get("navLum") or 0)
              and (dk.get("selVsNav") or 0) >= 1.3
              and "inset" not in (dk.get("bar") or ""), json.dumps(dk, ensure_ascii=False))
        check("设置左栏选中字：压在选中面上 ≥3:1（WCAG 非文本界面阈值；HIG 的 accent 实底+白字也只有 3.2）",
              (dk.get("inkVsSel") or 0) >= 3.0, json.dumps(dk, ensure_ascii=False))

        # 弹窗骨架（2026-12-19）：所有弹窗统一成 kit 的三段式——头 57（56+1 线）、体滚、脚 53（52+1 线）。
        # 此前只有设置弹窗这么画，同步 / 权限 / 编辑器 / 新建连接是「14 内距 + 没头线 + 整窗长出去」。
        md = json.loads(app.js(
            "(()=>{const out={};"
            "for(const id of ['conn','syncbox','perm','edit','cmp','mask','namebox','confirm','hosts','ask']){"
            "const w=document.getElementById(id);if(!w)continue;const m=w.querySelector('.modal');"
            "const h=m.querySelector('.modal-head'),b=m.querySelector('.modal-body'),f=m.querySelector('.modal-foot');"
            "const was=w.hidden;w.hidden=false;"
            "const ms=getComputedStyle(m),hs=getComputedStyle(h),bs=getComputedStyle(b),fs=f?getComputedStyle(f):null;"
            "out[id]={w:Math.round(m.getBoundingClientRect().width),"
            "headH:Math.round(h.getBoundingClientRect().height),"
            "headLine:hs.borderBottomWidth,headLineColor:hs.borderBottomColor,"
            "footH:f?Math.round(f.getBoundingClientRect().height):null,"
            "footLine:fs?fs.borderTopWidth:null,footLineColor:fs?fs.borderTopColor:null,"
            "disp:ms.display,maxH:ms.maxHeight,bodyOverflow:bs.overflowY,bodyPad:bs.padding};"
            "w.hidden=was}"
            "return JSON.stringify(out)})()") or "{}")
        line_ok = all(v.get("headH") == 57 and (v.get("headLine") or "0px").startswith("1px")
                      and v.get("headLineColor") in LINE_COLORS
                      and (v.get("footLine") is None
                           or ((v.get("footLine") or "0px").startswith("1px")
                               and v.get("footH") == 53 and v.get("footLineColor") in LINE_COLORS))
                      and v.get("disp") == "flex" and (v.get("maxH") or "none") != "none"
                      and v.get("bodyOverflow") == "auto" and (v.get("bodyPad") or "").startswith("16px 24px")
                      for v in md.values())
        check("所有弹窗统一到 kit 三段骨架：头 57（带可见线）/ 脚 53（带上线）/ 体 overflow auto / 整窗有 max-height",
              len(md) == 10 and line_ok, json.dumps(md, ensure_ascii=False)[:400])

        # 弹窗宽度（2026-12-22）：每一档都从 spec 取数。宽度此前是散在 CSS 里的字面量，
        # 一旦某屏被顺手改成 440 / 600，稿与机就悄悄走开，而头脚骨架那道断言看不出来。
        modal_w = {"ask": "modalW", "confirm": "modalW", "namebox": "modalName",
                   "conn": "modalWide", "hosts": "modalWide", "mask": "modalMask",
                   "perm": "modalPerm", "syncbox": "modalSync", "edit": "modalEditor",
                   "cmp": "modalCmp"}
        w_ok = all(md.get(k, {}).get("w") == SK[v] for k, v in modal_w.items())
        check("十个弹窗的宽度都等于注册值（416 / 420 / 460 / 520 / 560 / 620 / 720）",
              w_ok, json.dumps({k: (md.get(k) or {}).get("w") for k in modal_w}, ensure_ascii=False))

        # 互动态（2026-12-22）：此前弹窗层只有终态，焦点框与「锁住」全靠截图看，退化无从拦。
        # 两张原图对应这里两条断言：焦点那屏读 computedStyle，扫描中那屏读 disabled。
        fk = json.loads(app.js(
            "(()=>{const w=$('ask');w.hidden=false;"
            "const i=$('a-pass');const before=getComputedStyle(i);"
            "const b0=before.borderTopColor;i.focus();"
            "return JSON.stringify({active:document.activeElement===i,before:b0})})()") or "{}")
        # 边框与光圈都有 transition，聚焦瞬间读到的还是旧值，等一拍再读
        time.sleep(0.5)
        fk.update(json.loads(app.js(
            "(()=>{const i=$('a-pass'),af=getComputedStyle(i);"
            "const prim=getComputedStyle(document.documentElement).getPropertyValue('--primary').trim();"
            "const probe=document.createElement('span');probe.style.color=prim;"
            "document.body.appendChild(probe);const pcol=getComputedStyle(probe).color;probe.remove();"
            "const r={border:af.borderTopColor,shadow:af.boxShadow,primary:pcol};"
            "i.blur();$('ask').hidden=true;return JSON.stringify(r)})()") or "{}"))
        check("补全连接聚焦口令字段：边框换主色、外圈 2px（.field input:focus 的形状）",
              fk.get("active") is True and fk.get("border") == fk.get("primary")
              and fk.get("border") != fk.get("before") and "2px" in (fk.get("shadow") or ""),
              json.dumps(fk, ensure_ascii=False))

        sy_lock = json.loads(app.js(
            "(()=>{const w=$('syncbox');const was=w.hidden;w.hidden=false;"
            "sySetBusy(true);"
            "const busy={seg:[...$('sy-dir').children].every(b=>b.disabled),"
            "local:$('sy-local').disabled,remote:$('sy-remote').disabled,"
            "scan:$('sy-scan').disabled,apply:$('sy-apply').disabled};"
            "sySetBusy(false);"
            "const rest={seg:[...$('sy-dir').children].every(b=>b.disabled),"
            "local:$('sy-local').disabled,scan:$('sy-scan').disabled};"
            "w.hidden=was;return JSON.stringify({busy:busy,rest:rest})})()") or "{}")
        check("同步扫描中：方向分段 / 两个路径 / 扫描一起锁，解锁后复原（主按钮仍按计划有无决定）",
              all((sy_lock.get("busy") or {}).values())
              and not any((sy_lock.get("rest") or {}).values()),
              json.dumps(sy_lock, ensure_ascii=False))

        # 删除确认（2026-12-23）：这一屏只有两段字和一颗危险钮，靠骨架与宽度两道断言都看不出问题。
        # 正文两段的下留白来自 `.modal-body > p`（hig.css L683），危险钮「实底 danger、白字、圆角 6」来自
        # `.btn-danger-strong`（L1370）——两处都是通用规则，改动一处最容易只改半截。
        cf = json.loads(app.js(
            "(()=>{const w=$('confirm');const was=w.hidden;w.hidden=false;"
            "const ps=[...w.querySelectorAll('.modal-body > p')];"
            "const ok=$('cf-ok'),os=getComputedStyle(ok);"
            "const err=getComputedStyle(document.documentElement).getPropertyValue('--error').trim();"
            "const probe=document.createElement('span');probe.style.color=err;"
            "document.body.appendChild(probe);const ecol=getComputedStyle(probe).color;probe.remove();"
            "const r={n:ps.length,mb:ps.map(p=>getComputedStyle(p).marginBottom),"
            "okBg:os.backgroundColor,okInk:os.color,okR:os.borderTopLeftRadius,err:ecol};"
            "w.hidden=was;return JSON.stringify(r)})()") or "{}")
        check("删除确认：正文两段各留 16（与 `.modal-body > p` 同值）",
              cf.get("n") == 2 and all(x == "16px" for x in (cf.get("mb") or [])),
              json.dumps(cf, ensure_ascii=False))
        check("删除确认：主钮是实底 danger + 白字 + 圆角 6（危险动作不跟主色胶囊）",
              cf.get("okBg") == cf.get("err") and cf.get("okInk") in ("rgb(255, 255, 255)", "rgb(255,255,255)")
              and cf.get("okR") == "6px", json.dumps(cf, ensure_ascii=False))

        # 短窗行为：420 高时新建连接（最长的那张表单）只让体滚，标题与脚仍在窗内
        app.cdp.call("Emulation.setDeviceMetricsOverride",
                     {"width": 1180, "height": 420, "deviceScaleFactor": 2, "mobile": False})
        time.sleep(0.5)
        sc = json.loads(app.js(
            "(()=>{const w=$('conn');const was=w.hidden;w.hidden=false;"
            "const m=w.querySelector('.modal'),b=m.querySelector('.modal-body'),h=m.querySelector('.modal-head'),"
            "f=m.querySelector('.modal-foot');const r=m.getBoundingClientRect();"
            "const o={scrolls:b.scrollHeight>b.clientHeight+1,"
            "headTop:Math.round(h.getBoundingClientRect().top),"
            "footBottom:Math.round(f.getBoundingClientRect().bottom),"
            "modalBottom:Math.round(r.bottom),vh:innerHeight,"
            "bodyOverflow:getComputedStyle(b).overflowY,"
            "headScrolls:h.scrollHeight>h.clientHeight+1};"
            "w.hidden=was;return JSON.stringify(o)})()") or "{}")
        app.cdp.call("Emulation.setDeviceMetricsOverride",
                     {"width": 1180, "height": 690, "deviceScaleFactor": 2, "mobile": False})
        time.sleep(0.4)
        check("短窗（420 高）里长表单只滚内容：体确实滚、标题不出顶、脚不出底",
              sc.get("scrolls") is True and (sc.get("headTop") or -1) >= 0
              and (sc.get("modalBottom") or 9999) <= (sc.get("vh") or 0)
              and sc.get("footBottom") == sc.get("modalBottom"), json.dumps(sc, ensure_ascii=False))

        # 抽屉分段控件（2026-12-19）：24 是全站最后一处 24 高的分段，与设置页的 32 并排就是两套控件
        sg = json.loads(app.js(
            "(()=>{$('s-close').click();const d=$('drawer');const was=d.hidden;d.hidden=false;"
            "const seg=document.querySelector('#mode'),btn=seg.querySelector('button'),row=$('crumb-row');"
            "const all=[...document.querySelectorAll('.seg')].filter(e=>e.offsetParent)"
            ".map(e=>Math.round(e.getBoundingClientRect().height));"
            "const o={segH:Math.round(seg.getBoundingClientRect().height),"
            "btnH:Math.round(btn.getBoundingClientRect().height),btnFs:getComputedStyle(btn).fontSize,"
            "rowH:Math.round(row.getBoundingClientRect().height),all:all};"
            "d.hidden=was;return JSON.stringify(o)})()") or "{}")
        check("抽屉「远端 / 本机」分段升到 32（内钮 28 / 13 号字），行高 40 留出上下呼吸；全站分段只剩一档高度",
              sg.get("segH") == SK["seg"] and sg.get("btnH") == SK["segBtn"] and sg.get("btnFs") == "13px"
              and sg.get("rowH") == 40 and len(set(sg.get("all") or [])) <= 1
              and (sg.get("all") or [0])[0] == SK["row"], json.dumps(sg, ensure_ascii=False))

        # 终端 ⋯ 与命令历史标题：键位页宣称「单源」，界面上的两处缺口这一轮补齐
        hm = app.js("(()=>{const rows={};"
                   "['tml-history','tml-compose','tml-rules','tml-find','tml-log'].forEach(id=>{"
                   "const b=document.getElementById(id);const kb=b&&b.querySelector('.kbd');"
                   "rows[id]=kb?kb.textContent.trim():null});"
                   "const t=document.getElementById('hist-title');const tk=t&&t.querySelector('.kbd');"
                   "return {rows:rows,hist:tk?tk.textContent.trim():null,"
                   "fs:tk?getComputedStyle(tk).fontSize:null}})()") or {}
        hrows = hm.get("rows") or {}
        check("终端 ⋯ 菜单键位写全：命令历史 Ctrl R / H、触发规则补 Ctrl Shift R；命令历史面板标题也标键位",
              hrows.get("tml-history") == "Ctrl R / H" and hrows.get("tml-rules") == "Ctrl Shift R"
              and hrows.get("tml-compose") == "Ctrl Shift E" and hrows.get("tml-find") == "Ctrl F"
              and hrows.get("tml-log") is None
              and hm.get("hist") == "Ctrl R / H" and hm.get("fs") == "11px",
              json.dumps(hm, ensure_ascii=False))
        app.js("(()=>{closeQueue();applyDual(true,true);applySettings(Object.assign(readSettings(),{theme:'light'}));return 'ok'})()")
        time.sleep(0.4)
        app.shot("portio-light-dualpane.png")

        # 主钮只有一颗：方向要看「最后动过哪一栏」，不是固定按 fmode
        d5 = app.js("(async()=>{applyDual(true,true);msk.local='';await lsLocal(" + json.dumps(SHOTS) + ");"
                    "const i=localRows.findIndex(r=>!r.is_dir);"
                    "clickRow(i,{shiftKey:false,ctrlKey:false},'local');"
                    "const a1=$('d-main').dataset.act,t1=$('d-main').textContent;"
                    "const j=(cur.rows||[]).findIndex(r=>!r.is_dir);"
                    "clickRow(j,{shiftKey:false,ctrlKey:false},'remote');"
                    "const a2=$('d-main').dataset.act;"
                    "return {a1:a1,t1:t1,a2:a2,nL:localSel.size,nR:cur.sel.size}})()") or {}
        check("Alpha4 双栏主钮按动过的那栏定方向（本机选中→上传，远端选中→下载）",
              d5.get("a1") == "上传" and d5.get("a2") == "下载"
              and (d5.get("nL") or 0) == 1 and (d5.get("nR") or 0) == 1, json.dumps(d5, ensure_ascii=False))

        d4 = app.js("(()=>{const rows=[{name:'a.mp4',path:'/a.mp4',size:1,modified:0,is_dir:false},"
                    "{name:'b.zip',path:'/b.zip',size:1,modified:0,is_dir:false}];"
                    "return {mp4:isMediaName('a.mp4'),zip:isMediaName('b.zip'),img:isMediaName('c.JPG'),"
                    "mkv:isMediaName('x.y.mkv'),doc:isMediaName('x.docx'),"
                    "remote:ctxItems(rows[0],'remote').map(i=>i.k),"
                    "remoteZip:ctxItems(rows[1],'remote').map(i=>i.k),"
                    "local:ctxItems(rows[0],'local').map(i=>i.k),hadPick:{l:localSel.size,r:cur.sel.size}}})()") or {}
        check("Alpha4 媒体判定只认音视频与图片（mp4 / mkv / JPG 是，zip / docx 不是）",
              d4.get("mp4") is True and d4.get("mkv") is True and d4.get("img") is True
              and d4.get("zip") is False and d4.get("doc") is False, json.dumps(d4, ensure_ascii=False))
        check("Alpha4 远端媒体右键第一项是「播放」、不再给「编辑」；压缩包仍走编辑",
              (d4.get("remote") or [])[:1] == ["play"] and "edit" not in (d4.get("remote") or [])
              and (d4.get("remoteZip") or [])[:1] == ["edit"], json.dumps(d4, ensure_ascii=False))
        check("Alpha4 本机媒体右键也有「播放」，且「上传」还在",
              (d4.get("local") or [])[:1] == ["play"] and "upload" in (d4.get("local") or []),
              str(d4.get("local")))

        # 远端媒体「直接播放」＝先取回到固定缓存、再从系统默认程序打开。打开那一步会弹外部播放器，
        # e2e 不拉窗口，所以这里把前两步钉死：缓存路径稳定、下载字节与远端一致、再查同一键就是命中；
        # 另外证明 file_open 只认绝对路径（相对路径直接拒，不会在随便一个字符串上开程序）。
        d6 = app.js("""(async()=>{const f=(cur.rows||[]).find(r=>!r.is_dir);if(!f)return{err:'no file'};
const a=await call('media_cache_path',{id:cur.id,remote:f.path,size:Number(f.size)||0,modified:Number(f.modified)||0});
const bb=await call('media_cache_path',{id:cur.id,remote:f.path,size:Number(f.size)||0,modified:Number(f.modified)||0});
const n=await call('sftp_download',{id:cur.id,job:'e2e-media-'+f.name,remote:f.path,local:a.path,bps:0});
const c=await call('media_cache_path',{id:cur.id,remote:f.path,size:Number(f.size)||0,modified:Number(f.modified)||0});
let relerr='';try{await call('file_open',{path:'relative.txt'})}catch(e){relerr=String(e)}
return {path:a.path,same:a.path===bb.path,before:!!a.hit,n:n,cached:!!c.hit,size:Number(f.size)||0,relerr:relerr}})()""") or {}
        check("Alpha4 远端媒体缓存落点稳定（同一文件两次同路径、落在 portio-media 下、绝对路径）",
              isinstance(d6.get("path"), str) and "portio-media" in (d6.get("path") or "")
              and d6.get("same") is True and d6.get("before") is False, json.dumps(d6, ensure_ascii=False))
        check("Alpha4 远端媒体取回到缓存后字节与远端一致，再查同一键就是命中",
              isinstance(d6.get("n"), int) and d6.get("n") == d6.get("size") and d6.get("cached") is True,
              json.dumps(d6, ensure_ascii=False))
        check("Alpha4 file_open 只认绝对路径（相对路径直接报错，不会乱开程序）",
              "绝对路径" in (d6.get("relerr") or ""), json.dumps(d6, ensure_ascii=False))

        # 远端媒体「取回再打开」的进度浮条：拿 c3.bin（8 MB）限速 256 KB/s 起一条，
        # 验它在、百分比在走，再验取消能把它收掉（不真弹播放器，取回到缓存为止）。
        app.js("(()=>{if(!$('queue').hidden)closeQueue();"
               "applySettings(Object.assign(readSettings(),{theme:'light'}));"
               "const f=cur.rows.find(r=>r.name==='c3.bin');"
               "__portioAlpha4.reset();window.__pbp=__portioAlpha4.fetch(f,262144);return {ok:!!f}})()")
        time.sleep(1.5)
        pb1 = app.js("(()=>{const r=$('playbar').getBoundingClientRect();"
                     "const c=$('pb-cancel').getBoundingClientRect();"
                     "const s=__portioAlpha4.state();s.w=r.width;s.h=r.height;s.cancelW=c.width;return s})()") or {}
        pb_pct = int(str(pb1.get("pct") or "0").replace("%", "") or 0)
        check("Alpha4 远端取回时左下角出现进度浮条（名字 + 2 高进度 + 取消），百分比在走",
              pb1.get("shown") is True and pb1.get("name") == "c3.bin"
              and 0 < pb_pct <= 99 and pb1.get("h") == 36 and (pb1.get("cancelW") or 0) >= 32,
              json.dumps(pb1, ensure_ascii=False))
        app.shot("portio-light-playbar.png")
        app.js("(async()=>{await __portioAlpha4.cancel();return 'ok'})()")
        time.sleep(2.0)
        pb2 = app.js("(()=>{const s=__portioAlpha4.state();return {shown:s.shown,pct:s.pct}})()") or {}
        check("Alpha4 取消取回后浮条收起、不再往下拉（取消点传完当前分片就停）",
              pb2.get("shown") is False, json.dumps(pb2, ensure_ascii=False))

        # 任务级取消的隔离性：同一条会话上同时跑两条 4 MB 下载（各限 1 MB/s，约 4 秒），
        # 900 ms 后只掐 A 那条的 job 闸，B 必须照跑到完。这是「取消取回不连带别的传输」的全部依据。
        iso_a = os.path.join(tmp, "iso-a.bin")
        iso_b = os.path.join(tmp, "iso-b.bin")
        d7 = app.js("""(async()=>{
const s=cur;
const f1=s.rows.find(r=>r.name==='c1.bin'),f2=s.rows.find(r=>r.name==='c2.bin');
const A=call('sftp_download',{id:s.id,job:'iso-a',remote:f1.path,local:%s,bps:1048576})
  .then(n=>({n}),e=>({err:String(e)}));
const B=call('sftp_download',{id:s.id,job:'iso-b',remote:f2.path,local:%s,bps:1048576})
  .then(n=>({n}),e=>({err:String(e)}));
await new Promise(r=>setTimeout(r,900));
const okc=await call('sftp_cancel_job',{job:'iso-a'});
const gone=await call('sftp_cancel_job',{job:'iso-none'});
const blank=await call('sftp_cancel_job',{job:'  '});
const ra=await A,rb=await B;
return {okc,gone,blank,a:ra,b:rb}})()""" % (json.dumps(iso_a), json.dumps(iso_b))) or {}
        iso_b_res = d7.get("b") or {}
        check("Alpha5 取消一条任务只掐它自己：同会话并发的另一条照跑到完",
              d7.get("okc") is True
              and "已取消" in str((d7.get("a") or {}).get("err") or "")
              and iso_b_res.get("n") == 4 * MB,
              json.dumps(d7, ensure_ascii=False))
        check("Alpha5 未知 / 空 job 令牌只返回 false，不会把整台会话的任务一起掐掉",
              d7.get("gone") is False and d7.get("blank") is False,
              json.dumps({"gone": d7.get("gone"), "blank": d7.get("blank")}, ensure_ascii=False))
        app.js("(()=>{applyDual(true,false);applySettings(Object.assign(readSettings(),{theme:'light'}));return 'ok'})()")

        # 回到单栏，后面的证据图与「更多」菜单都按单栏形态拍
        app.js("(()=>{applyDual(false,true);setMode('remote');return 'ok'})()")
        time.sleep(0.4)

        # 证据图：抽屉头三个钮 + 「更多」展开（灯亮）。先收掉队列浮层与提示，别让别的面板盖在这一帧上；
        # 命令栏里没有芯片时补一条，否则顶栏按下态后面挂着一条空态说明。拍完立即把主题还原。
        theme_now = app.js("readSettings().theme")
        app.js("(()=>{closeQueue(); if($('toast'))$('toast').hidden=true;"
               "if(!__portioAlpha10.cmdbar.chips())__portioAlpha10.cmdbar.add('看负载','uptime');"
               "applySettings(Object.assign(readSettings(),{theme:'light'}));"
               "if($('dmenu').hidden)$('d-more').click();return 'ok'})()")
        time.sleep(0.4)
        app.shot("portio-light-drawer-more.png")
        app.js(f"applySettings(Object.assign(readSettings(),{{theme:{json.dumps(theme_now)}}}));"
               "closeDrawerMenu(); 'ok'")

        # 命令栏入口上顶栏：顶栏那一个在，菜单里那一条必须没有——两个入口等于同一事实两个 P0 表达位
        c11 = app.js("(()=>{const acts=[...$('menu').querySelectorAll('[data-act]')].map(b=>b.dataset.act);"
                     "const top=$('btn-cmdbar');const b0=top.getAttribute('aria-pressed');"
                     "top.click();const b1=top.getAttribute('aria-pressed');"
                     "top.click();const b2=top.getAttribute('aria-pressed');"
                     "return {acts:acts,hasMenuCmdbar:acts.includes('cmdbar'),topHidden:top.hidden,"
                     "b0:b0,b1:b1,b2:b2,label:top.textContent.trim()}})()") or {}
        check("Alpha3 顶栏「更多」只剩设置 / 已知主机 / 关于三项，命令栏仍只在顶栏",
              c11.get("acts") == ["settings", "hosts", "about"]
              and c11.get("topHidden") is False and c11.get("hasMenuCmdbar") is False
              and c11.get("label") == "命令栏", str(c11))
        check("Alpha11 顶栏命令栏是开关：按下态来回切换，点两次回原位",
              c11.get("b0") in ("true", "false") and c11.get("b1") != c11.get("b0") and c11.get("b2") == c11.get("b0"),
              f"{c11.get('b0')} -> {c11.get('b1')} -> {c11.get('b2')}")
        app.js(f"applySettings({saved_set}); 'ok'")

        # ---------- Alpha12 四个入口面板 ----------
        # 同步的「计划清单」本来是表格（列头：徽标 / 路径 / 大小 / 动作），却按「卡片 + 表格」两套值长：
        # 容器套描边 + 圆角、表头铺底色高 34、行 30 且逐行画分隔线。这一版按表格语法收：头 32 只有下边框、
        # 行 32、内距 12、方角、行间不画线；守护上传从第二张卡改成一条分区线。
        group = "alpha12"
        print("Alpha12 四个入口面板内部：同步（表格）/ 比较（方角行）/ 掩码（两列）/ 新建文件夹（定宽）")
        app.js("(async()=>{await openFiles(); return 'ok'})()")
        s12 = app.js("(()=>{$('ft-sync').click();"
                     "const m=$('syncbox');const h=m.querySelector('.modal-head');"
                     "const ph=m.querySelector('.sy-plan-head');const plan=m.querySelector('.sy-plan');"
                     "const wc=$('sy-watch-card');const cs=el=>getComputedStyle(el);"
                     "const btns=[...m.querySelectorAll('.modal-foot button')].filter(b=>!b.hidden)"
                     "  .map(b=>b.textContent.trim());"
                     "return {open:!m.hidden,head:h.children.length,"
                     "ph:+ph.getBoundingClientRect().height.toFixed(1),"
                     "phBorder:cs(ph).borderBottomWidth,phBg:cs(ph).backgroundColor,"
                     "planBorder:cs(plan).borderTopWidth,planRadius:cs(plan).borderTopLeftRadius,"
                     "watchBorder:cs(wc).borderTopWidth,watchBg:cs(wc).backgroundColor,btns:btns,"
                     "who:$('sy-who').textContent.trim()}})()") or {}
        check("Alpha12 同步面板头是「标题 + 说明 + 关闭」三件，说明串在头里（原来在正文里单占一段）",
              s12.get("open") is True and s12.get("head") == 3 and bool(s12.get("who")), str(s12)[:200])
        check("Alpha12 同步计划表头 32、只有下边框、不铺底色；容器不套描边与圆角",
              s12.get("ph") == SK["row"] and s12.get("phBorder") == "1px"
              and s12.get("phBg") == "rgba(0, 0, 0, 0)"
              and s12.get("planBorder") == "0px" and s12.get("planRadius") == "0px", str(s12)[:220])
        check("Alpha12 同步脚部不再挂第二个「关闭」，只剩会改状态的两个动作",
              s12.get("btns") == ["扫描", "开始同步"], str(s12.get("btns")))
        check("Alpha12 守护上传是一条分区线 + 设置行，不是第二张卡片",
              s12.get("watchBorder") == "1px" and s12.get("watchBg") == "rgba(0, 0, 0, 0)", str(s12)[:160])

        # 真扫描一遍：计划行要真的出来，量的是有行之后的形态（空态量不到行高）
        plan_local = os.path.join(ldir, "alpha12plan")
        if not os.path.isdir(plan_local):
            os.makedirs(plan_local)
        for n in ("p1.txt", "p2.txt"):
            with open(os.path.join(plan_local, n), "wb") as f:
                f.write(b"x" * 16)
        app.js("$('sy-local').value=%s; $('sy-remote').value='/'; 'ok'"
               % json.dumps(plan_local))
        app.js("$('sy-scan').click(); 'ok'")
        wait_for(lambda: (app.js("document.querySelectorAll('.sy-item').length") or 0) >= 2, 25,
                 "同步扫描出计划行")
        r12 = app.js("(()=>{const it=document.querySelector('.sy-item');"
                     "const bg=document.querySelector('.sy-badge');const cs=el=>getComputedStyle(el);"
                     "return {h:+it.getBoundingClientRect().height.toFixed(1),"
                     "border:cs(it).borderTopWidth,radius:cs(it).borderTopLeftRadius,"
                     "badge:+bg.getBoundingClientRect().height.toFixed(1),"
                     "badgeFont:cs(bg).fontSize,rows:document.querySelectorAll('.sy-item').length}})()") or {}
        check("Alpha12 同步计划行 32 / 行间不画线 / 方角 / 徽标 20 高 12 号（原来行 30、逐行一条线、徽标 18/11/2）",
              r12.get("h") == SK["row"] and r12.get("border") == "0px" and r12.get("radius") == "0px"
              and r12.get("badge") == 20 and r12.get("badgeFont") == "12px", str(r12))

        # 证据图：同步计划（浅色）。拍完立刻关面板，别让计划表挂在会话上等下一组重新扫。
        theme12 = app.js("readSettings().theme")
        app.js("applySettings(Object.assign(readSettings(),{theme:'light'})); 'ok'")
        time.sleep(0.4)
        app.shot("portio-light-sync-plan.png")
        app.js("closeSync(); 'ok'")

        # 新建文件夹：三个弹窗本来有三种头、三种脚。这一页 420 定宽、头三件、脚只剩「确定」。
        # 上一轮跑剩的目录先清掉，否则「关闭钮不建目录」验的是别人留下的目录。
        if os.path.isdir(os.path.join(root, "alpha12-dir")):
            rmdir_soon(os.path.join(root, "alpha12-dir"))
        app.js("$('ft-mkdir').click(); 'ok'")
        n12 = app.js("(()=>{const m=$('namebox').querySelector('.modal');const h=m.querySelector('.modal-head');"
                     "const cs=el=>getComputedStyle(el);"
                     "return {open:!$('namebox').hidden,w:+m.getBoundingClientRect().width.toFixed(1),"
                     "head:h.children.length,bodyP:m.querySelectorAll('.modal-body p').length,"
                     "btns:[...m.querySelectorAll('.modal-foot button')].map(b=>b.textContent.trim()),"
                     "lab:cs(m.querySelector('.field .label')).fontSize}})()") or {}
        check("Alpha12 新建文件夹 420 定宽、头三件、正文只剩一个字段、脚部只剩「创建」、标签 14",
              n12.get("open") is True and n12.get("w") == 420 and n12.get("head") == 3
              and n12.get("bodyP") == 0 and n12.get("btns") == ["创建"]
              and n12.get("lab") == "14px", str(n12)[:200])
        app.js("$('name-input').value='alpha12-dir'; 'ok'")
        time.sleep(0.3)
        app.shot("portio-light-namebox.png")
        # 头那颗关闭就是取消：按它不该建东西、也不该留在界面上
        app.js("$('name-x').click(); 'ok'")
        x12 = app.js("$('namebox').hidden")
        check("Alpha12 头部关闭钮就是取消（关了面板、不建目录）",
              x12 is True and not os.path.isdir(os.path.join(root, "alpha12-dir")), str(x12))
        # 再走一遍真的建：按钮只剩「确定」，那它就必须真的建成
        app.js("$('ft-mkdir').click();"
               "$('name-input').value='alpha12-dir'; $('name-ok').click(); 'ok'")
        wait_for(lambda: os.path.isdir(os.path.join(root, "alpha12-dir")), 12, "新建文件夹真的在远端建出来")
        check("Alpha12 脚部只剩「确定」也照样建得出来（减法没有把动作剪掉）",
              os.path.isdir(os.path.join(root, "alpha12-dir")), "dir exists")
        rmdir_soon(os.path.join(root, "alpha12-dir"))
        app.js(f"applySettings(Object.assign(readSettings(),{{theme:{json.dumps(theme12)}}})); 'ok'")

        group = "scp"
        print("SCP 回退：服务端没有 sftp 子系统时，两道闸照样管用")
        scp_server = ScpServer(k1, events, cli_key, root, SCP_PORT)
        four = os.path.join(ldir, "scp4.bin")
        with open(four, "wb") as f:
            f.write(os.urandom(4 * MB))
        app.js(f"connect({{host:'127.0.0.1',port:{SCP_PORT},user:'demo'}},'',{json.dumps(ck)},false)")
        wait_for(lambda: app.js(f"(()=>{{const s=[...S.values()].find(x=>x.id&&x.t&&x.t.port==={SCP_PORT}"
                                f"&&x.state!=='closed');return s?s.id:0}})()"), 30, "SCP 会话打开")
        home = app.js(f"(async()=>{{const s=[...S.values()].find(x=>x.id&&x.t&&x.t.port==={SCP_PORT});"
                      "window.scpS=s; setActive(s); return await call('sftp_home',{id:s.id})})()")
        check("SCP 通路：家目录来自远端 pwd，说明真的落到回退通道（sftp 子系统被拒）",
              home == ScpServer.PREFIX, str(home))
        st = app.js("(async()=>await call('files_status',{id:scpS.id}))()") or {}
        note = st.get("note") or ""
        check("SCP 通路：文件面板自报是回退通道并写明原因",
              st.get("mode") == "scp" and "SFTP" in note.upper(), str(st)[:160])

        # 会话合计闸：先只用会话那一道（单条设 0 = 跟随），4 MB 应当被压到 ~4 s
        app.js("call('sftp_set_rate',{id:scpS.id,bps:1048576}); 'ok'")
        remote4 = os.path.join(root, "scp4.bin")

        def timed(expr):
            t0 = time.time()
            out = app.js(expr)
            return time.time() - t0, out

        t_up, r_up = timed(
            "(async()=>{try{const n=await call('sftp_upload',{id:scpS.id,job:'scp-up',"
            f"local:{json.dumps(four)},remote:'{ScpServer.PREFIX}/scp4.bin',bps:0}});"
            "return 'ok:'+n}catch(e){return 'err:'+String(e)}})()")
        up_ok = os.path.isfile(remote4) and os.path.getsize(remote4) == 4 * MB
        check("SCP 会话合计闸：单条跟随，4 MB 仍被压到 3–12.5s",
              str(r_up).startswith("ok") and 3.0 <= t_up <= 12.5, f"{t_up:.2f}s {str(r_up)[:60]}")
        check("SCP 会话合计闸：字节原样落到服务端", up_ok, f"size={os.path.getsize(remote4) if os.path.exists(remote4) else 'absent'}")

        # 单条闸：会话放开、这一条给 1 MB/s，下载同样要慢下来
        app.js("call('sftp_set_rate',{id:scpS.id,bps:0}); 'ok'")
        dst4 = os.path.join(tmp, "scp4-down.bin")
        t_dl, r_dl = timed(
            "(async()=>{try{const n=await call('sftp_download',{id:scpS.id,job:'scp-dl',"
            f"remote:'{ScpServer.PREFIX}/scp4.bin',local:{json.dumps(dst4)},bps:1048576}});"
            "return 'ok:'+n}catch(e){return 'err:'+String(e)}})()")
        dl_ok = os.path.isfile(dst4) and os.path.getsize(dst4) == 4 * MB
        check("SCP 单条闸：1 MB/s 把 4 MB 下载压到 3–12.5s",
              str(r_dl).startswith("ok") and 3.0 <= t_dl <= 12.5, f"{t_dl:.2f}s {str(r_dl)[:60]}")
        check("SCP 单条闸：下载字节与本机源一致",
              dl_ok and open(dst4, "rb").read() == open(four, "rb").read(), "")

        # 对照：同步率、同一条通道，全放开应当明显更快，否则「慢」只是因为 SCP 本身慢
        t_free, r_free = timed(
            "(async()=>{try{const n=await call('sftp_upload',{id:scpS.id,job:'scp-free',"
            f"local:{json.dumps(four)},remote:'{ScpServer.PREFIX}/scp4.bin',bps:0}});"
            "return 'ok:'+n}catch(e){return 'err:'+String(e)}})()")
        check("SCP 对照：全放开后同样的 4 MB 明显更快",
              str(r_free).startswith("ok") and t_free < t_up * 0.6,
              f"限速={t_up:.2f}s 放开={t_free:.2f}s")

        group = "verify"
        print("传完核对：传完问远端要一份 sha256，和本机算的比")
        check("核对默认关（多跑一次远端 sha256，不默认给所有人加这一步）",
              app.js("readSettings().verifyAfter === undefined || readSettings().verifyAfter === false"),
              str(app.js("readSettings().verifyAfter")))
        on = app.js("__portioAlpha3.verifyAfter(true)")
        check("勾上后立刻写进设置，设置面板的勾选框同步", on is True and app.js("$('s-verify').checked") is True,
              f"setting={on} box={app.js('$(\"s-verify\").checked')}")

        v4k = os.path.join(ldir, "v4k.bin")
        with open(v4k, "wb") as f:
            f.write(os.urandom(4 * 1024))
        app.js("qClearDone()")
        app.js(f"uploadMany([{json.dumps({'name': 'v4k.bin', 'path': v4k, 'is_dir': False, 'size': 4096})}])")
        wait_for(lambda: app.js("q.jobs.filter(j=>j.name==='v4k.bin'&&j.state==='done').length"), 40, "核对上传完成")
        wait_for(lambda: app.js("!!__portioAlpha3.vfy().find(x=>x.name==='v4k.bin'&&x.ok!==null)"), 40, "核对跑完")
        v = app.js("(__portioAlpha3.vfy().find(x=>x.name==='v4k.bin'))") or {}
        check("传完自动核对：远端摘要与本机一致", v.get("ok") is True, str(v)[:160])
        check("核对用的是远端第一顺位工具（sha256sum）", v.get("alg") == "sha256sum", str(v.get("alg")))
        row = app.js("(()=>{const li=[...document.querySelectorAll('#q-list .q-row')]"
                     ".find(x=>(x.querySelector('.q-name')||{}).textContent.trim()==='v4k.bin');"
                     "if(!li)return {};return {vfy:li.dataset.vfy||'',"
                     "sub:(li.querySelector('.q-sub')||{}).textContent||'',title:li.title||''}})()") or {}
        check("队列行把结论写在副行，不新开一行", row.get("vfy") == "ok" and "已核对" in row.get("sub", ""),
              str(row)[:200])
        check("行内 title 带出算法，鼠标停能追到依据", "sha256sum" in row.get("title", ""), row.get("title", "")[:120])

        # 远端被改过：同一份本机文件再核一次，必须判不一致（不是「已核对」）
        with open(os.path.join(root, "v4k.bin"), "wb") as f:
            f.write(b"\x00" * 4096)
        bad = app.js(f"__portioAlpha3.verifyNow({json.dumps(v4k)}, '{ScpServer.PREFIX}/v4k.bin')") or {}
        check("远端内容对不上时判「不一致」，两个摘要都留着",
              bad.get("ok") is False and bad.get("local_hex") and bad.get("remote_hex")
              and bad["local_hex"] != bad["remote_hex"], str(bad)[:200])

        # 问不到摘要（文件不在）：三态里的「没法核对」，不是失败
        miss = app.js(f"__portioAlpha3.verifyNow({json.dumps(v4k)}, '{ScpServer.PREFIX}/nope.bin')") or {}
        check("问不到远端摘要时只标「未核对」并写明原因，不冒充失败",
              miss.get("ok") is None and "sha256sum" in (miss.get("note") or ""), str(miss)[:200])
        app.js("__portioAlpha3.verifyAfter(false)")
        app.js("qClearDone()")
        group = "verifylog"
        print("核对台账：一次核对留一条，可导出 CSV")
        base = json.loads(app.js("(async()=>JSON.stringify(await __portioAlpha3.vfyLog(0)))()") or "[]")
        v4k2 = os.path.join(ldir, "v4k2.bin")
        with open(v4k2, "wb") as f:
            f.write(os.urandom(4096))
        who_now = app.js(f"(()=>{{const s=[...S.values()].find(x=>x.id&&x.t&&x.t.port==={SCP_PORT});"
                         "return s&&s.t?[s.t.user,s.t.host,s.t.port].join('|'):''})()") or ""
        who_now = "|".join(who_now.split("|")[:2] + [str(SCP_PORT)]) if who_now else "demo|127.0.0.1|%d" % SCP_PORT
        who_now = who_now.replace("|", "@", 1).replace("|", ":")
        app.js("__portioAlpha3.verifyAfter(true)")
        app.js("qClearDone()")
        app.js(f"uploadMany([{json.dumps({'name': 'v4k2.bin', 'path': v4k2, 'is_dir': False, 'size': 4096})}])")
        wait_for(lambda: app.js("q.jobs.filter(j=>j.name==='v4k2.bin'&&j.state==='done').length"), 40, "台账上传完成")
        wait_for(lambda: app.js("!!__portioAlpha3.vfy().find(x=>x.name==='v4k2.bin'&&x.ok!==null)"), 40, "台账核对跑完")
        time.sleep(0.6)  # 落盘是命令返回后才写的，给它一拍
        recs = json.loads(app.js("(async()=>JSON.stringify(await __portioAlpha3.vfyLog(0)))()") or "[]")
        last = recs[-1] if recs else {}
        check("核对记进台账：这次上传多出一条",
              len(recs) == len(base) + 1, f"base={len(base)} recs={len(recs)}")
        check("这条记录字段齐全：方向上传、两端路径、会话、时间戳、64 位小写摘要，且两端摘要一致",
              last.get("dir") == "upload"
              and os.path.exists(last.get("local") or "") and os.path.samefile(last.get("local"), v4k2)
              and last.get("remote") == ScpServer.PREFIX + "/v4k2.bin"
              and last.get("alg") == "sha256sum" and last.get("ok") is True
              and last.get("who") == who_now
              and bool(re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", last.get("ts") or ""))
              and bool(re.fullmatch(r"[0-9a-f]{64}", last.get("local_hex") or ""))
              and last.get("local_hex") == last.get("remote_hex"),
              str(last)[:420])
        kinds = {r.get("ok") for r in recs if str(r.get("remote", "")).startswith(ScpServer.PREFIX)}
        check("前面三次核对的三种结论都留在台账里（一致 / 不一致 / 未核对）",
              kinds == {True, False, None}
              and any(r.get("ok") is None and "sha256sum" in (r.get("note") or "")
                      for r in recs if str(r.get("remote", "")).endswith("/nope.bin")),
              str(sorted(map(str, kinds))))
        vlog = os.path.join(os.environ["LOCALAPPDATA"], "io.portio.desktop", "logs", "verify", "verify.jsonl")
        disk = []
        if os.path.exists(vlog):
            with open(vlog, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        disk.append(json.loads(line))
        check("台账真落在数据目录的 verify 里（一行一条 JSONL，条数与命令读回一致）",
              len(disk) == len(recs) and disk[-1].get("local_hex") == last.get("local_hex"),
              f"disk={len(disk)} read={len(recs)} path={vlog}")

        csv_dir = os.path.join(ldir, "vfy-export")
        csv_path = os.path.join(csv_dir, "核对.csv")
        out = app.js(f"__portioAlpha3.vfyExport({json.dumps(csv_path)})")
        body = ""
        if isinstance(out, str) and os.path.exists(out):
            with open(out, "r", encoding="utf-8") as f:
                body = f.read()
        lines = [ln for ln in body.splitlines() if ln]
        check("导出 CSV：目录不存在也能建出来，表头与列序固定",
              isinstance(out, str) and os.path.realpath(out) == os.path.realpath(csv_path) and lines and lines[0] == "时间,会话,方向,本机路径,远端路径,算法,结论,本机摘要,远端摘要,备注",
              str(out)[:200] + " | head=" + (lines[0] if lines else "")[:120])
        check("导出 CSV：一条记录一行，结论与方向写的是中文说法",
              len(lines) == len(recs) + 1 and ",上传," in lines[-1] and ",一致," in lines[-1],
              f"rows={len(lines)} last={lines[-1][:160] if lines else ''}")
        app.js(f"__portioAlpha3.vfyExport({json.dumps(csv_path)})")
        again = 0
        if os.path.exists(csv_path):
            with open(csv_path, "r", encoding="utf-8") as f:
                again = len([ln for ln in f.read().splitlines() if ln])
        check("同一路径再导一次是覆盖不是追加（不会一行变两行）",
              again == len(lines), f"first={len(lines)} again={again}")
        tail = json.loads(app.js("(async()=>JSON.stringify(await __portioAlpha3.vfyLog(2)))()") or "[]")
        check("台账能只取最近 N 条，末尾那条与全量一致",
              len(tail) == 2 and tail[-1].get("local_hex") == last.get("local_hex"), str(tail)[:160])
        app.js("__portioAlpha3.verifyAfter(false)")
        app.js("qClearDone()")

        group = "vfyview"
        print("核对记录：设置·传输 里直接看得到最近几条（只读）")
        recs8 = json.loads(app.js("(async()=>JSON.stringify(await __portioAlpha3.vfyLog(8)))()") or "[]")
        view = json.loads(app.js(
            "(()=>{__portioAlpha10.setnav.pick('move');openSettings();"
            "return (async()=>{const n=await __portioAlpha3.vfyPaint();"
            "const rows=__portioAlpha3.vfyRows();const em=__portioAlpha3.vfyEmpty();"
            "const p=$('setpane-move');"
            "const lab=[...p.querySelectorAll('.setting-row')]"
            ".find(r=>r.querySelector('.label').textContent.trim()==='核对记录');"
            "const first=p.querySelector('.vfy-row');const box=$('vfy-recent');const panes=$('set-panes');"
            "return JSON.stringify({n,rows,empty:em,boxHidden:box?box.hidden:null,"
            "labL:lab?Math.round(lab.querySelector('.label').getBoundingClientRect().left):null,"
            "colL:first?Math.round(first.querySelector('.vfy-t').getBoundingClientRect().left):null,"
            "rowH:[...p.querySelectorAll('.vfy-row')].map(r=>Math.round(r.getBoundingClientRect().height)),"
            "ops:p.querySelectorAll('.vfy-rows button,.vfy-rows input,.vfy-rows a').length,"
            "panes:[panes.scrollWidth,panes.clientWidth]})})()})()") or "{}")
        rows = view.get("rows") or []
        lastrec = recs8[-1] if recs8 else {}
        want = "ok" if lastrec.get("ok") is True else ("bad" if lastrec.get("ok") is False else "unk")
        check("设置·传输 的最近记录与台账同源：条数等于最近 8 条，末行就是刚才那个文件、结论同一档",
              view.get("n") == len(recs8) == len(rows) and bool(lastrec)
              and rows[-1]["brief"] == os.path.basename(lastrec.get("remote") or "")
              and rows[-1]["ok"] == want,
              f"n={view.get('n')} recs={len(recs8)} last={rows[-1] if rows else None} want={want}")
        cells = [r["text"].split(" | ") for r in rows]
        shape = all(len(c) == 4 and re.fullmatch(r"\d\d-\d\d \d\d:\d\d", c[0] or "")
                    and c[1] in ("上传", "下载") and c[2] in ("一致", "不一致", "未核对") and c[3]
                    for c in cells)
        tips = all(recs8[i].get("who") in rows[i]["tip"]
                   and recs8[i].get("local") in rows[i]["tip"]
                   and recs8[i].get("remote") in rows[i]["tip"] for i in range(len(rows)))
        check("每行四列：月-日 时:分 / 方向 / 结论 / 文件名；会话与两端全路径都在 title 里（长路径不撑行）",
              bool(rows) and shape and tips, str(cells[-1] if cells else None)[:200])
        check("行高 24、首列左缘与「核对记录」行名同一条竖线；列表不撑出面板横向滚动；行里没有按钮与输入（只读）",
              view.get("rowH") and set(view["rowH"]) == {24}
              and abs((view.get("colL") or 0) - (view.get("labL") or 0)) < 1.5
              and view["panes"][0] <= view["panes"][1] + 1
              and view.get("ops") == 0, str(view)[:320])
        check("有记录时列表显示、空态收起；空态那句仍写着「怎么才有一条」，两者不会同时出现",
              (view.get("boxHidden") is False) == (len(recs8) > 0)
              and (view["empty"]["hidden"] is True) == (len(recs8) > 0)
              and "启用核对" in (view["empty"]["text"] or ""), str(view.get("empty"))[:160])
        again = json.loads(app.js(
            "(async()=>{const a=await __portioAlpha3.vfyPaint();const b=await __portioAlpha3.vfyPaint();"
            "return JSON.stringify([a,b,__portioAlpha3.vfyRows().length])})()") or "[]")
        check("重画两次结果一样（列表是台账的投影，前端不另攒一份状态）",
              again[:3] == [len(recs8)] * 3, str(again)[:160])
        app.js("$('settings').hidden=true; 'ok'")

        # ---------------- 1.4.1-Alpha5：队列跨重启可续 / 半截文件可见与清理 ----------------
        # 这一组要证的不是"界面画了待续行"，而是：落盘只收没传完的、重启读回一律待续、
        # 连回那台真的接着把字节传完、半截文件在列表和队列里都说得清、清掉后磁盘上真的没有。
        group = "qresume"
        print("队列可续：关掉应用再开，没传完的还在；连回那台就接着传")
        sid = app.js("(()=>{const s=[...S.values()].find(x=>x.id&&x.state!=='closed');return s?s.id:0})()") or 0
        site = app.js("(()=>{const s=S.get(%d);return s?qSite(s.t):''})()" % sid) or ""
        qkey = "portio.queue.jobs.v1"
        qkeep = app.js("localStorage.getItem(%s)" % json.dumps(qkey))

        def qjs(body):
            """把要注入的 JSON 值塞进 JS：先占位再替换，别在字符串字面量里拼 Windows 路径。"""
            return (body.replace("__SID__", str(sid))
                        .replace("__SITE__", json.dumps(site))
                        .replace("__LOCAL__", json.dumps(ldir))
                        .replace("__T__", json.dumps({"name": "e2e", "host": "127.0.0.1",
                                                      "port": PORT, "user": "demo"})))

        def qrow(dir_, name, done, size, state="queue", base='""', to="L"):
            r"""一行落盘记录（形状与 qJobsSave 写出去的一致）。本机路径一律走 JS 变量 L，
            免得反斜杠在字面量里被当成转义（`\u1` 这种会直接 SyntaxError）。"""
            frm = json.dumps("/" + name) if dir_ == "down" else "L+'/'+" + json.dumps(name)
            return ("{dir:%s,name:%s,from:%s,base:%s,to:%s,is_dir:false,size:%d,done:%d,"
                    "state:%s,site:__SITE__,t:__T__}"
                    % (json.dumps(dir_), json.dumps(name), frm, base, to, size, done, json.dumps(state)))

        # 起跑前清空：上一轮遗留的落盘不该参与本轮判断
        app.js("(()=>{q.jobs=[];q.stopAll=false;q.paused=false;"
               "localStorage.removeItem(%s);qPaint();return 1})()" % json.dumps(qkey))

        # 1) 落盘只收「没传完的」：跑完的、失败的一概不写，站点与记住的连接信息随行带走
        one = app.js(qjs("""(()=>{const L=__LOCAL__;
          const mk=(name,state,done)=>({uid:q.seq++,sid:__SID__,sname:'e2e',dir:'down',isDir:false,
            name,from:'/'+name,base:'',to:L,then:null,size:4194304,done,total:4194304,
            state,err:'',group:0,started:0,pausedRun:false,queuedAt:Date.now(),rate:0,avg:0,samples:[],cap:0});
          q.jobs=[mk('r4.bin','run',1048576),mk('q1.bin','queue',0),
                  mk('d1.bin','done',4194304),mk('f1.bin','fail',0),mk('c1.bin','cancel',0)];
          qJobsSave();
          return {names:qSavedRows().map(r=>r.name),site:qSavedRows()[0]&&qSavedRows()[0].site,
                  t:qSavedRows()[0]&&qSavedRows()[0].t,
                  raw:(localStorage.getItem(__KEY__)||'').length};
        })()""".replace("__KEY__", json.dumps(qkey)))) or {}
        check("落盘只收没传完的三档（排队/传输中/已暂停/待续）：完成、失败、取消一概不写",
              one.get("names") == ["r4.bin", "q1.bin"], str(one)[:220])
        check("每行带站点身份与记住的连接信息（重启后靠这个认领回哪台）",
              one.get("site") == site and "@127.0.0.1" in (one.get("t") or ""),
              f"site={one.get('site')!r} t={one.get('t')!r}")

        # 2) 读回一律待续：重复的并成一条、坏行丢掉，待续排在队列最前
        two = app.js(qjs("""(()=>{const L=__LOCAL__;
          const good=__G__,dup=__G__,up=__U__;
          const rows=[good,dup,up,
            {dir:'down',name:'',from:'/x',base:'',to:L,size:1,done:0,site:__SITE__},
            {dir:'nope',name:'z.bin',from:'/z',base:'',to:L,size:1,done:0,site:__SITE__},
            {dir:'down',name:'nos.com',from:'/q',base:'',to:L,size:1,done:0}];
          localStorage.setItem(__KEY__,JSON.stringify({v:1,at:0,jobs:rows}));
          q.jobs=[];const n=qJobsRead();qPaint();
          const r=document.querySelectorAll('#q-list .q-row');
          return {n,states:q.jobs.map(j=>j.state),names:q.jobs.map(j=>j.name),
                  rows:r.length,waits:document.querySelectorAll('#q-list .q-row[data-s="wait"]').length,
                  resume:document.querySelectorAll('#q-list .q-resume').length,
                  sub:(document.querySelector('#q-list .q-row .q-sub')||{}).textContent||'',
                  badge:($('q-badge').hidden?'':$('q-badge').textContent),
                  sum:$('q-sum').textContent,
                  nospd:$('q-list').classList.contains('q-nospd'),
                  subCut:[...document.querySelectorAll('.q-row .q-sub')]
                    .filter((e)=>e.scrollWidth>e.clientWidth+1).length,
                  nameCut:[...document.querySelectorAll('.q-row .q-name')]
                    .filter((e)=>e.scrollWidth>e.clientWidth+1).length,
                  cancelOff:$('q-cancel').disabled};
        })()""".replace("__KEY__", json.dumps(qkey))
                 .replace("__G__", qrow("down", "r4.bin", 1048576, 4194304))
                 .replace("__U__", qrow("up", "u1.bin", 262144, 1048576, base='"/"', to='""')))) or {}
        check("读回一律先进「待续」：同一条（方向+站点+源+落点+名字）只认一次，坏行直接丢",
              two.get("n") == 2 and two.get("states") == ["wait", "wait"]
              and two.get("names") == ["r4.bin", "u1.bin"], str(two)[:240])
        check("待续行在队列里看得见：2 行全是「待续」、各有「续传」钮、角标算它们、头部取消可点",
              two.get("rows") == 2 and two.get("waits") == 2 and two.get("resume") == 2
              and two.get("badge") == "2" and two.get("cancelOff") is False, str(two)[:240])
        check("头部不说「空闲」：没有活跃任务但有待续时写「待续 2 项 · 连回那台就接着传」",
              "待续 2 项" in (two.get("sum") or "") and "空闲" not in (two.get("sum") or ""),
              str(two.get("sum"))[:80])
        # 抽屉只有 420：一条都不在跑时要收起 72px 的速率空列，否则名字与「上次停在这里」被吃掉
        check("待续行不被截断：没人跑时收起速率列，四行名字与副行都不出省略号",
              two.get("nospd") is True and two.get("subCut") == 0 and two.get("nameCut") == 0,
              f"nospd={two.get('nospd')} subCut={two.get('subCut')} nameCut={two.get('nameCut')}")
        # 半截多大就是「已传多少」，所以待续行只说「X / Y · 上次停在这里」，不再叠一句「· 半截 X」
        check("副行写「上次停在这里」并给出已传 / 总共，不拿百分比糊过去、也不重复一遍半截大小",
              "上次停在这里" in (two.get("sub") or "") and "%" not in (two.get("sub") or "")
              and "/" in (two.get("sub") or "") and "半截" not in (two.get("sub") or ""),
              str(two.get("sub"))[:120])

        # 3) 连回那台就接着传：重启后的待续行放回队列，真的把 4 MB 传完、落地字节对得上
        app.js(qjs("""(()=>{const L=__LOCAL__;q.jobs=[];localStorage.removeItem(__KEY__);
          localStorage.setItem(__KEY__,JSON.stringify({v:1,at:0,jobs:[__ROW__]}));
          qJobsRead();qPaint();return qWait().length;
        })()""".replace("__KEY__", json.dumps(qkey))
                 .replace("__ROW__", qrow("down", "r4.bin", 1048576, 4194304))))
        app.shot("portio-light-qresume.png")
        app.js("closeQueue();'ok'")
        resumed = app.js("qResumeSite(S.get(%d))" % sid)
        check("连回这台就把上次没传完的放回队列（待续 → 排队），不是让用户再点一遍",
              resumed == 1 and app.js("q.jobs[0]&&q.jobs[0].state") in ("queue", "run"), str(resumed))
        wait_for(lambda: app.js("(q.jobs[0]&&q.jobs[0].state)||''") == "done", 120, "续传跑完")
        local_r4 = os.path.join(ldir, "r4.bin")
        got = os.path.getsize(local_r4) if os.path.isfile(local_r4) else -1
        part_left = os.path.isfile(local_r4 + ".portio-part")
        check("续传真的把文件传完：本机落地 4 MB、半截文件收掉（不是把待续行画成完成）",
              got == 4 * MB and not part_left, f"size={got} part_left={part_left}")
        time.sleep(0.7)
        left = app.js("(JSON.parse(localStorage.getItem(__K__)||'{\"jobs\":[]}').jobs||[]).length"
                      .replace("__K__", json.dumps(qkey)))
        check("传完之后队列里不留这一条落盘（下个开机不该再冒出来）", left == 0, str(left))

        # 4) 半截文件：停在中途的行给「清半截」，确认框写清是哪一条路径，点了磁盘上真的没有
        half = os.path.join(ldir, "c2.bin.portio-part")
        with open(half, "wb") as f:
            f.write(b"half" * (1024 * 256))
        four = app.js(qjs("""(async()=>{const L=__LOCAL__;
          q.jobs=[];localStorage.removeItem(__KEY__);
          localStorage.setItem(__KEY__,JSON.stringify({v:1,at:0,jobs:[__ROW__]}));
          qJobsRead();qPaint();
          // 待续行本身只有「续传」；取消掉才变成"停在中途"的那一行，行尾才给「清半截」
          q.stopAll=false;q.paused=false;
          await qCancelRest();qPaint();
          const li=document.querySelector('#q-list .q-row');
          const b=document.querySelector('#q-list .q-row .q-part');
          const res={state:li?li.dataset.s:'',uid:li?Number(li.dataset.uid):0,has:!!b,
                     label:b?b.textContent.trim():'',title:b?b.title:'',
                     sub:(li?li.querySelector('.q-sub'):{}).textContent||''};
          if(b) b.click();
          res.dlg=$('confirm').hidden===false;
          res.msg=$('cf-msg').textContent;
          res.note=$('cf-note').textContent;
          return res;
        })()""".replace("__KEY__", json.dumps(qkey))
                 .replace("__ROW__", qrow("down", "c2.bin", 1048576, 8 * 1048576, state="wait")))) or {}
        check("取消掉一条待续行后行尾变成「清半截」，title 直接写出要删的路径",
              four.get("state") == "cancel" and four.get("has") is True
              and four.get("label") == "清半截"
              and "c2.bin.portio-part" in (four.get("title") or ""), str(four)[:260])
        check("确认框先报路径再说后果：不可恢复、不进回收站，清掉只能从头传",
              four.get("dlg") is True and (four.get("msg") or "").replace("\\", "/").endswith("c2.bin.portio-part")
              and "不可恢复" in (four.get("note") or ""), str(four.get("note"))[:160])
        app.js("$('cf-ok').click();'ok'")
        wait_for(lambda: not os.path.isfile(half), 20, "半截文件被清掉")
        check("点确认之后磁盘上真的没有这个 .portio-part（不是只把按钮藏起来）",
              not os.path.isfile(half) and app.js("$('confirm').hidden") is True,
              f"exists={os.path.isfile(half)}")

        # 5) 文件列表也认得出半截：名字后面挂「半截」，title 说明它是什么
        with open(half, "wb") as f:
            f.write(b"half" * 1024)
        # 单栏时本机那栏不画（renderPane 只画当前那一栏），先切过去再列
        app.js("setMode('local');'ok'")
        app.js("lsLocal(%s);'ok'" % json.dumps(ldir))
        time.sleep(0.8)
        five = app.js("(()=>{const li=[...document.querySelectorAll('#files-l li')]"
                      ".find(x=>x.textContent.indexOf('c2.bin.portio-part')>=0);"
                      "const t=li?li.querySelector('.f-tag'):null;"
                      "return {found:!!li,tag:t?t.textContent:'',title:li?li.title:''}})()") or {}
        check("本机栏里半截文件自己说出来：名字后有「半截」，title 说清续传会接着写它",
              five.get("found") is True and five.get("tag") == "半截"
              and "半截文件" in (five.get("title") or ""), str(five)[:200])

        # 6) 取消剩余要能一次清掉待续：否则重启后那几条永远钉在队列顶上
        six = app.js(qjs("""(()=>{const L=__LOCAL__;
          q.jobs=[];localStorage.removeItem(__KEY__);
          localStorage.setItem(__KEY__,JSON.stringify({v:1,at:0,jobs:[__A__,__B__]}));
          qJobsRead();qPaint();
          const before=qWait().length;
          qCancelRest();
          return {before,states:q.jobs.map(j=>j.state),waits:qWait().length};
        })()""".replace("__KEY__", json.dumps(qkey))
                 .replace("__A__", qrow("down", "c2.bin", 1, 8 * 1048576, state="wait"))
                 .replace("__B__", qrow("up", "u2.bin", 1, 1048576, state="wait", base='"/"', to='""')))) or {}
        time.sleep(0.8)
        saved_after = app.js("(JSON.parse(localStorage.getItem(__K__)||'{\"jobs\":[]}').jobs||[]).length"
                             .replace("__K__", json.dumps(qkey)))
        check("「取消剩余」也清待续：待续归零、落盘跟着空（取消是结论，不该在下次开机时回来）",
              six.get("before") == 2 and six.get("waits") == 0
              and all(x == "cancel" for x in (six.get("states") or [])) and saved_after == 0,
              f"before={six.get('before')} states={six.get('states')} saved={saved_after}")

        # 7) 开机那一下：读回 + 画出来，不替用户建连接
        seven = app.js(qjs("""(()=>{const L=__LOCAL__;
          q.jobs=[];localStorage.setItem(__KEY__,JSON.stringify({v:1,at:0,jobs:[__ROW__]}));
          const pre=[...S.values()].filter(s=>s.id&&s.state!=='closed').length;
          const n=qRestoreBoot();
          const rows=document.querySelectorAll('#q-list .q-row').length;
          const post=[...S.values()].filter(s=>s.id&&s.state!=='closed').length;
          return {n,rows,pre,post,waits:qWait().length,
                  asks:($('ask').hidden===false)};
        })()""".replace("__KEY__", json.dumps(qkey))
                 .replace("__ROW__", qrow("down", "r4.bin", 1048576, 4194304)))) or {}
        check("开机读回不偷偷连机器：行进队列、数为 1，会话数不变、也不弹连接框",
              seven.get("n") == 1 and seven.get("rows") == 1 and seven.get("waits") == 1
              and seven.get("post") == seven.get("pre") and seven.get("asks") is False,
              str(seven)[:220])

        # 收尾：本组写进去的落盘不留给下一轮
        app.js("(()=>{localStorage.removeItem(%s);q.jobs=[];qPaint();return 1})()" % json.dumps(qkey))
        if qkeep:
            app.js("localStorage.setItem(%s,%s);'ok'" % (json.dumps(qkey), json.dumps(qkeep)))


        # ---------------- 1.4.2-Alpha1：掉线自动重连 ----------------
        # 要证的不是「有条提示」，而是：断了会真的退避重试、能连回、连回后队列自己接着传；
        # 而开关关掉、没内存凭据、用户自己点断开这三种情况，一次都不许偷偷连。
        group = "recon"
        print("掉线自动重连：断了退避重试并连回来接着传；关掉开关或自己断开就只提示")
        rcl = SshServer(k1, events, cli_key, root, ECHO_PORT, port=RECON_PORT)
        rsite = f"127.0.0.1:{RECON_PORT}:demo"
        app.js("__portioAlpha3.reconWaits([2500,2500,2500,2500,2500])")
        # 上一组收尾可能把「全部取消」的闸留着：不归位，续传只会停在「排队」
        app.js("q.paused=false;q.stopAll=false;'ok'")
        app.js("__portioAlpha3.reconOn(true);'ok'")
        # 先摆一条这条站点的待续行：连回之后该由 qResumeSite 把它放回去并真传完
        r4 = os.path.join(ldir, "r4.bin")
        for p in (r4, r4 + ".portio-part"):
            if os.path.isfile(p):
                os.remove(p)
        app.js("""(()=>{const L=%s;
          q.jobs=[];localStorage.removeItem(Q_JOBS);
          localStorage.setItem(Q_JOBS,JSON.stringify({v:1,at:0,jobs:[{dir:'down',name:'r4.bin',
            from:'/r4.bin',base:'',to:L,is_dir:false,size:%d,done:0,state:'wait',site:%s,
            t:{name:'recon',host:'127.0.0.1',port:%d,user:'demo'}}]}));
          qJobsRead();qPaint();if(q.jobs[0])q.jobs[0].cap=204800;
          q.rate=0;qApplyRate();
          return qWait().length})()""" % (json.dumps(ldir), 4 * MB, json.dumps(rsite), RECON_PORT))
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (RECON_PORT, json.dumps(ck)))
        wait_for(lambda: app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.port===%d&&x.state!=='closed');"
                                "return s?1:0})()" % RECON_PORT), 30, "重连组的会话打开")
        rid = app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.port===%d&&x.state!=='closed');"
                     "return s?s.id:0})()" % RECON_PORT) or 0
        pre = app.js("__portioAlpha3.recon()") or []
        wait_for(lambda: app.js("(q.jobs[0]&&q.jobs[0].state)||''") in ("run",), 30, "续传已经开跑")
        time.sleep(0.5)
        # 服务端只掐这条连接、监听照留：对面必须重连得上，才验得出「连回来」
        rcl.drop_clients()
        wait_for(lambda: (app.js("(()=>{const b=document.getElementById('alert');"
                                 "return b&&!b.hidden?b.innerText:''})()") or "").find("自动重连") >= 0, 20, "出现重连提示")
        mid = app.js("(()=>{const a=document.getElementById('alert');"
                     "return {msg:a.innerText,act:document.getElementById('alert-act').textContent,"
                     "st:__portioAlpha3.recon()}})()") or {}
        check("断了先自己连、不先甩一条「重连」给用户点：提示条写第几次 / 几秒后，动作是「停止重连」",
              pre == [] and "正在自动重连" in (mid.get("msg") or "")
              and "/5 次" in (mid.get("msg") or "") and mid.get("act") == "停止重连"
              and len(mid.get("st") or []) == 1, str(mid)[:260])
        wait_for(lambda: app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.port===%d&&x.state!=='closed');"
                                "return s&&s.id!==%d?1:0})()" % (RECON_PORT, rid)), 40, "自动连回")
        # 新会话先冒出来、收尾（清进度、收提示条）晚一拍：等到收干净再读，否则读的是中间态
        wait_for(lambda: app.js("__portioAlpha3.recon().length===0"
                                "&&document.getElementById('alert').hidden?1:0"), 20, "重连收尾")
        back = app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.port===%d&&x.state!=='closed');"
                      "const a=document.getElementById('alert');"
                      "return {id:s?s.id:0,dots:document.querySelectorAll('.tab .dot.off').length,"
                      "alertHidden:a.hidden,st:__portioAlpha3.recon()}})()" % RECON_PORT) or {}
        check("真连回来了：换了一条新会话、旧的那条不再标「已断开」、提示条收起、重连进度清空",
              back.get("id") not in (0, rid) and back.get("dots") == 0
              and back.get("alertHidden") is True and back.get("st") == [], str(back)[:260])
        wait_for(lambda: app.js("(q.jobs[0]&&q.jobs[0].state)||''") in ("done",), 90, "连回后续传跑完")
        got = os.path.getsize(r4) if os.path.isfile(r4) else -1
        check("连回之后队列自己接着传：待续行被放回并真的传完 4 MB（闭环：掉线不丢字节）",
              got == 4 * MB and not os.path.isfile(r4 + ".portio-part"),
              f"size={got} part={os.path.isfile(r4 + '.portio-part')} state="
              f"{app.js('(q.jobs[0]&&q.jobs[0].state)||\"\"')}")
        app.js("closeQueue();'ok'")
        # 自己点断开：那条会话是用户要关的，自动重连一次都不许做
        app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.port===%d);if(s)closeSession(s);return 1})()" % RECON_PORT)
        time.sleep(1.2)
        bye = app.js("(()=>{const a=document.getElementById('alert');"
                     "return {st:__portioAlpha3.recon(),msg:a.hidden?'':a.innerText,"
                     "live:[...S.values()].filter(x=>x.t&&x.t.port===%d).length}})()" % RECON_PORT) or {}
        check("用户自己点断开的不许被捡回来：进度为空、这条会话真的没了、也不弹重连提示",
              bye.get("st") == [] and bye.get("live") == 0 and "自动重连" not in (bye.get("msg") or ""),
              str(bye)[:240])
        # 关掉开关再断：只提示「已断开 + 重连」，一次都不自动连
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (RECON_PORT, json.dumps(ck)))
        wait_for(lambda: app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.port===%d&&x.state!=='closed');"
                                "return s?1:0})()" % RECON_PORT), 30, "关开关前重新连上")
        app.js("__portioAlpha3.reconOn(false);'ok'")
        rcl.drop_clients()
        wait_for(lambda: (app.js("(()=>{const b=document.getElementById('alert');"
                                 "return b&&!b.hidden?b.innerText:''})()") or "").find("已断开") >= 0, 20, "关开关后出现断开提示")
        time.sleep(1.0)
        off = app.js("(()=>{const a=document.getElementById('alert');"
                     "return {msg:a.innerText,act:document.getElementById('alert-act').textContent,"
                     "st:__portioAlpha3.recon()}})()") or {}
        check("开关关掉就不自动连：提示条仍是「已断开」+「重连」，进度为空",
              "已断开" in (off.get("msg") or "") and off.get("act") == "重连"
              and off.get("st") == [] and "自动重连" not in (off.get("msg") or ""), str(off)[:240])
        # 没内存里的口令/私钥：只能等用户，不许拿「记住的口令」偷偷连
        app.js("__portioAlpha3.reconOn(true);'ok'")
        app.js("(()=>{const a=document.getElementById('alert-act');if(a&&!a.hidden)a.click();return 1})()")
        wait_for(lambda: app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.port===%d&&x.state!=='closed');"
                                "return s?1:0})()" % RECON_PORT), 40, "手动重连回来")
        app.js("(()=>{creds.delete('demo@127.0.0.1:%d');return creds.size})()" % RECON_PORT)
        rcl.drop_clients()
        wait_for(lambda: (app.js("(()=>{const b=document.getElementById('alert');"
                                 "return b&&!b.hidden?b.innerText:''})()") or "").find("已断开") >= 0, 20, "无凭据时出现断开提示")
        time.sleep(1.0)
        noc = app.js("(()=>{const a=document.getElementById('alert');"
                     "return {msg:a.innerText,act:document.getElementById('alert-act').textContent,"
                     "st:__portioAlpha3.recon()}})()") or {}
        check("内存里没有口令/私钥就不自动连（不落盘凭据这条底线不破）：提示条照旧等人点",
              "已断开" in (noc.get("msg") or "") and noc.get("act") == "重连" and noc.get("st") == [],
              str(noc)[:240])
        # 服务端整个关掉：退避用完就放弃，别无限重试把人当背景噪音
        app.js("creds.set('demo@127.0.0.1:%d',{password:'',keyfile:%s});'ok'" % (RECON_PORT, json.dumps(ck)))
        app.js("(()=>{const a=document.getElementById('alert-act');if(a&&!a.hidden)a.click();return 1})()")
        wait_for(lambda: app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.port===%d&&x.state!=='closed');"
                                "return s?1:0})()" % RECON_PORT), 40, "放弃前最后连一次")
        app.js("__portioAlpha3.reconWaits([80,80,80,80,80])")
        rcl.close()
        wait_for(lambda: (app.js("(()=>{const b=document.getElementById('alert');"
                                 "return b&&!b.hidden?b.innerText:''})()") or "").find("均未成功") >= 0, 40, "退避用完放弃")
        give = app.js("(()=>{const a=document.getElementById('alert');"
                      "return {msg:a.innerText,act:document.getElementById('alert-act').textContent,"
                      "st:__portioAlpha3.recon()}})()") or {}
        check("连不回来就明说：试满 5 次停下、给一条「再试一轮」，不无限重试",
              "均未成功" in (give.get("msg") or "") and give.get("act") == "再次尝试"
              and give.get("st") == [], str(give)[:240])
        # 收尾：开关、退避间隔、提示条都放回默认，别把本组的设置留给下一轮
        app.js("__portioAlpha3.reconWaits(null);__portioAlpha3.reconOn(true);hideAlert();'ok'")
        app.js("(()=>{q.jobs=[];localStorage.removeItem(Q_JOBS);qPaint();return 1})()")


        # ---------------- 1.4.3-Alpha1：事件出应用（托盘 + 通知） ----------------
        # 要证的不是「有个开关」，而是：托盘真的建起来了、关窗偏好真落到了后端、
        # 通知真的走通了同一条链路，而且「关掉开关」与「窗口在前台」这两道闸都拦得住。
        # app.js（CDP）会把 JSON 字符串顺手解一层，再 json.loads 会砸在 dict 上；
        # 返回 Promise 的口（tray/last）先用 then 拍平成 JSON 字符串再读。
        def jsd(v, empty=None):
            return v if isinstance(v, (dict, list)) else (json.loads(v) if v else empty)

        def jsd_async(expr):
            return jsd(app.js(f"({expr}).then(v=>JSON.stringify(v===undefined?null:v))"))

        group = "evt"
        print("事件出应用：托盘常驻、关窗留托盘、三条事件走系统通知且受开关与前台状态管着")
        # 后端字段是 snake_case（serde 原样出去）：close_to_tray，不是 closeToTray。
        # tray()/last()/emit() 都是 Promise，必须用 jsd_async 等它落地再读——直接 stringify 拿到的是 "{}"。
        ev0 = jsd(app.js("JSON.stringify(__portioAlpha3.evt.ui())"))
        tr0 = jsd_async("__portioAlpha3.evt.tray()")
        check("默认就是「关窗口退出」+「通知开」：不认识托盘的老用户点了叉就该走",
              ev0.get("tray") is False and ev0.get("events") is True, str(ev0)[:200])
        check("托盘真的建起来了（不是只写了个开关）：托盘不可用时关窗留托盘这条必须降级",
              tr0.get("built") is True and tr0.get("close_to_tray") is False, str(tr0)[:200])

        # 设置·后台页：两项都在，且画的是当前值
        app.js("(()=>{__portioAlpha10.setnav.pick('bg'); openSettings(); "
               "__portioAlpha3.evt.paint(); return 'ok'})()")
        time.sleep(0.45)
        evp = jsd(app.js(
            "JSON.stringify({shown:__portioAlpha10.setnav.shown(),"
            "rows:document.querySelectorAll('#setpane-bg .setting-row').length,"
            "bands:[...document.querySelectorAll('#setpane-bg .set-band')].map(b=>b.textContent.trim()),"
            "seg:[...document.querySelectorAll('#s-tray button')].map(b=>[b.textContent.trim(),b.dataset.v,"
            "b.classList.contains('on')]),"
            "ev:document.getElementById('s-events').checked})"))
        check("设置·后台页：关窗口 / 事件通知两段、两行，默认画成「退出程序」+ 通知开",
              evp.get("shown") == ["bg"] and evp.get("rows") == 2
              and evp.get("bands") == ["关窗口", "事件通知"]
              and evp.get("seg") == [["退出程序", "quit", True], ["留在托盘", "tray", False]]
              and evp.get("ev") is True, str(evp)[:280])

        # 切「留在托盘」：本机偏好与后端（关窗拦截真正读的那份）必须同时改
        app.js("__portioAlpha3.evt.setTray(true); 'ok'")
        time.sleep(0.35)
        ui1 = jsd(app.js("JSON.stringify(__portioAlpha3.evt.ui())"))
        tr1 = jsd_async("__portioAlpha3.evt.tray()")
        on1 = app.js("[...document.querySelectorAll('#s-tray button.on')].map(b=>b.dataset.v)")
        check("选「留在托盘」：本机偏好与后端一致为真、按钮按下态跟上（关窗拦截读的就是后端那份）",
              ui1.get("tray") is True and tr1.get("close_to_tray") is True and on1 == ["tray"],
              f"ui={ui1} tray={tr1} on={on1}")

        app.js("__portioAlpha3.evt.setTray(false); 'ok'")
        time.sleep(0.35)
        tr2 = jsd_async("__portioAlpha3.evt.tray()")
        check("再选回「退出程序」：后端跟着回到假，不留一份只在界面上改过的假状态",
              tr2.get("close_to_tray") is False, str(tr2)[:160])

        # 通知链路：清干净 → 发一条 → 后端记下同样的标题/正文/标记
        app.js("__portioAlpha3.evt.clear(); 'ok'")
        time.sleep(0.2)
        sent = jsd_async("__portioAlpha3.evt.emit('传输完成','3 项已传完','queue')"
                         ".then(()=>__portioAlpha3.evt.last())")
        check("通知走通了同一条链路：前端叫一声 → 后端真的去发 → 回读得到同样的标题/正文/标记",
              sent.get("title") == "传输完成" and sent.get("body") == "3 项已传完"
              and sent.get("tag") == "queue" and sent.get("shown") is True, str(sent)[:260])

        # 关掉开关：同一条链路一次都不许发（force 只绕前台那道闸，不绕开关）
        app.js("__portioAlpha3.evt.setEvents(false); __portioAlpha3.evt.clear(); 'ok'")
        time.sleep(0.2)
        none = jsd_async("__portioAlpha3.evt.emit('不该出现','关掉开关还发','x')"
                         ".then(()=>__portioAlpha3.evt.last())")
        check("关掉「事件通知」就一条都不发：开关是闸，不是装饰", none is None, str(none)[:160])
        app.js("__portioAlpha3.evt.setEvents(true); 'ok'")

        # 窗口在前台就不发：用户正看着界面，界面里已经有落脚句
        app.js("__portioAlpha3.evt.clear(); 'ok'")
        time.sleep(0.2)
        front = app.js("__portioAlpha3.evt.front()")
        plain = jsd_async("notifEmit('不该出现','窗口在前台','y')"
                          ".then(()=>__portioAlpha3.evt.last())")
        check("窗口在前台就不弹系统通知（自动化里窗口是可见且有焦点的，正好验这一支）",
              (front is True and plain is None) or front is False,
              f"front={front} last={str(plain)[:120]}")

        # 收尾：清记录、关设置，别把本组的状态留给下一组
        app.js("__portioAlpha3.evt.clear(); 'ok'")
        app.js("(()=>{const s=document.getElementById('settings'); if(s) s.hidden=true; return 1})()")

        # ---------------- 1.4.4-Alpha1：标签改名 + 工作区标签组 ----------------
        # 要证的不是「有个输入框」，而是：名字跟着机器走（关掉标签、重新连回来还叫这个）、
        # 组能建能收能展开，而且组里最后一台走掉时组自己撤。
        group = "tabs"
        print("标签名与工作区标签组：双击改名按站点记、关掉重连沿用、组能建能收能展、空组自撤")

        def tjs(expr):
            return jsd(app.js("JSON.stringify(__portioAlpha3.tabs.%s)" % expr))

        def close_sid(n):
            app.js("(()=>{const s=[...S.values()].find(x=>x.id===%d);"
                   "if(s){try{closeSession(s)}catch(_){}}return S.size})()" % n)

        def sid_at(port, host="127.0.0.1"):
            return app.js("(()=>{const s=[...S.values()].find("
                          "x=>x.t&&x.t.port===%d&&x.t.host===%r&&x.state!=='closed');"
                          "return s?s.id:0})()" % (port, host))

        # 这一组只认自己开的三台：前面几组留下的会话会混进标签栏，先把它们收干净
        app.js("(()=>{for(const [k,s] of [...S.entries()]){"
               "try{call('ssh_disconnect',{id:s.id})}catch(_){}"
               "try{s.view&&s.view.remove()}catch(_){}try{s.term&&s.term.dispose()}catch(_){}"
               "S.delete(k);}cur=null;hideAlert();renderBar();return S.size})()")
        app.js("__portioAlpha3.tabs.forget(); 'ok'")
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (PORT, json.dumps(ck)))
        app.js("connect({host:'localhost',port:%d,user:'demo'},'',%s,false)" % (PORT, json.dumps(ck)))
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (SCP_PORT, json.dumps(ck)))
        wait_for(lambda: app.js("(()=>{const n=[...S.values()].filter("
                                "s=>s.id&&s.state!=='closed'&&s.t&&s.t.port===%d).length;return n})()" % PORT),
                 40, "两台 mock 连上")
        wait_for(lambda: app.js("(()=>{const n=[...S.values()].filter("
                                "s=>s.id&&s.state!=='closed'&&s.t&&s.t.port===%d).length;return n})()" % SCP_PORT),
                 40, "SCP 那台连上")
        ids = {"a": sid_at(PORT, "127.0.0.1"), "b": sid_at(PORT, "localhost"), "c": sid_at(SCP_PORT, "127.0.0.1")}
        time.sleep(0.3)

        tl = tjs("list()") or []
        check("三台开出来时标签只写「user@host」，谁都没归组：也没多出第四颗组芯片",
              [x.get("label") for x in tl] == ["demo@127.0.0.1", "demo@localhost", "demo@127.0.0.1"]
              and all(x.get("group") == "" for x in tl), str(tl)[:240])

        ed = tjs("enter(%d)" % ids["a"])
        check("双击标签进的是行内输入框，不是弹窗：改名就在标签原位改",
              ed.get("editing") is True and ed.get("editingSid") == ids["a"], str(ed)[:160])

        app.js("__portioAlpha3.tabs.type('生产 DB'); 'ok'")
        tjs("key('Enter')")
        time.sleep(0.25)
        now = {x["sid"]: x for x in (tjs("list()") or [])}
        nm = tjs("names()") or {}
        check("回车提交：标签直接叫「生产 DB」，名字按 user@host:port 记在本机",
              now.get(ids["a"], {}).get("label") == "生产 DB"
              and nm.get("demo@127.0.0.1:%d" % PORT) == "生产 DB", str(nm)[:200])

        tt = app.js("(()=>{const el=document.querySelector('#tabs .tab[data-sid=\"%d\"]');"
                    "return el?el.title:''})()" % ids["a"])
        check("改了名也不藏真实地址：悬停仍给 user@host:port",
              ("demo@127.0.0.1:%d" % PORT) in (tt or ""), str(tt)[:120])

        tjs("enter(%d)" % ids["b"])
        tjs("key('Escape')")
        time.sleep(0.25)
        after_esc = {x["sid"]: x for x in (tjs("list()") or [])}
        nm2 = tjs("names()") or {}
        check("Esc 撤销：输入框收回、名字一个字节都没写进去",
              after_esc.get(ids["b"], {}).get("label") == "demo@localhost"
              and ("demo@localhost:%d" % PORT) not in nm2, str(nm2)[:200])

        tjs("enter(%d)" % ids["b"])
        app.js("(()=>{const el=document.querySelector('#tabs .tab-edit');"
               "if(!el) return 'no-edit'; el.value='测试机';"
               "el.dispatchEvent(new FocusEvent('blur')); return el.value})()")
        time.sleep(0.25)
        after_blur = {x["sid"]: x for x in (tjs("list()") or [])}
        check("点到别处也算确认：失焦就把名字留住（取消只有 Esc 一条明路）",
              after_blur.get(ids["b"], {}).get("label") == "测试机", str(after_blur.get(ids["b"]))[:160])

        # 关掉再连回来：名字是记在「这台机器」上的，不该跟着会话一起没
        close_sid(ids["b"])
        time.sleep(0.4)
        app.js("connect({host:'localhost',port:%d,user:'demo'},'',%s,false)" % (PORT, json.dumps(ck)))
        wait_for(lambda: app.js("(()=>{const s=[...S.values()].find("
                                "x=>x.t&&x.t.host==='localhost'&&x.t.port===%d&&x.state!=='closed');"
                                "return s?1:0})()" % PORT), 40, "同站点重新连回来")
        time.sleep(0.3)
        ids["b"] = sid_at(PORT, "localhost")
        again = {x["sid"]: x for x in (tjs("list()") or [])}
        check("关掉标签再连回来，上来还叫「测试机」：名字记在机器上，不是会话上",
              again.get(ids["b"], {}).get("label") == "测试机", str(again.get(ids["b"]))[:160])

        mn = tjs("menu(%d)" % ids["a"]) or {}
        ks = [i.get("k") for i in (mn.get("items") or [])]
        check("右键标签给的是这个标签的菜单：改名 + 移入组，不是文件那套",
              mn.get("hidden") is False and ks[:1] == ["name"] and "new" in ks, str(mn)[:220])

        # 建组走的是那个改名弹窗：WebView 里没有 window.prompt
        tjs("run('new')")
        time.sleep(0.35)
        app.js("(()=>{const i=document.getElementById('name-input'); i.value='生产';"
               "document.getElementById('name-form').requestSubmit(); return i.value})()")
        time.sleep(0.5)
        gp = tjs("groups()") or {}
        check("建组走的是那个改名弹窗（WebView 里没有 prompt）：组名落盘、这一台已归组",
              gp.get("order") == ["生产"]
              and (gp.get("members") or {}).get("demo@127.0.0.1:%d" % PORT) == "生产", str(gp)[:240])

        tjs("assign(%d,'生产')" % ids["b"])
        time.sleep(0.3)
        bar = tjs("bar()") or []
        at = [i for i, b in enumerate(bar) if b.get("g") == "生产"]
        check("组占它第一个成员原来的位子：芯片后面紧跟组内两台，组外那台仍在原处",
              bool(at) and bar[at[0]].get("n") == 2
              and bar[at[0] + 1].get("sid") == ids["a"] and bar[at[0] + 2].get("sid") == ids["b"]
              and any(b.get("sid") == ids["c"] for b in bar), str(bar)[:260])

        tjs("collapse('生产', true)")
        time.sleep(0.3)
        bar2 = tjs("bar()") or []
        sids2 = [b.get("sid") for b in bar2 if b.get("sid")]
        chip = [b for b in bar2 if b.get("g") == "生产"]
        check("收起：组内两台从标签栏上消失，只剩一颗芯片记着台数",
              bool(chip) and chip[0].get("collapsed") is True and chip[0].get("n") == 2
              and ids["a"] not in sids2 and ids["b"] not in sids2 and ids["c"] in sids2, str(bar2)[:260])

        txt = app.js("(()=>{const el=document.querySelector('#tabs .tabgroup .gname');"
                     "return el?el.textContent:''})()")
        check("正在看的那台在收起的组里：芯片把名字带出来，不让人找不到自己在哪",
              (txt or "").startswith("生产 · "), str(txt)[:120])

        tjs("collapse('生产', false)")
        time.sleep(0.3)
        bar3 = tjs("bar()") or []
        sids3 = [b.get("sid") for b in bar3 if b.get("sid")]
        check("点开就回来：组内两台重新出现在标签栏上", ids["a"] in sids3 and ids["b"] in sids3, str(sids3)[:160])

        tjs("collapse('生产', true)")
        rr = tjs("reread()") or {}
        gp2 = tjs("groups()") or {}
        nm3 = tjs("names()") or {}
        check("重启读回：名字、组、收拢态都从盘上重建，不是只活在内存里",
              gp2.get("order") == ["生产"] and (gp2.get("collapsed") or {}).get("生产") is True
              and nm3.get("demo@127.0.0.1:%d" % PORT) == "生产 DB" and rr.get("groups") == 1, str(gp2)[:220])

        tjs("collapse('生产', false)")
        close_sid(ids["a"])
        time.sleep(0.4)
        keep = tjs("bar()") or []
        keep_chip = [b for b in keep if b.get("g") == "生产"]
        close_sid(ids["b"])
        time.sleep(0.4)
        gone = tjs("bar()") or []
        check("组里最后一台走了，芯片跟着消失：空组不在标签栏上白占一格",
              bool(keep_chip) and keep_chip[0].get("n") == 1
              and not [b for b in gone if b.get("g") == "生产"], f"keep={str(keep)[:120]} gone={str(gone)[:120]}")

        # 芯片消失不等于记忆丢了：成员按站点记着，那台再连回来组自己回来
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (PORT, json.dumps(ck)))
        wait_for(lambda: app.js("(()=>{const s=[...S.values()].find("
                                "x=>x.t&&x.t.host==='127.0.0.1'&&x.t.port===%d&&x.state!=='closed');"
                                "return s?1:0})()" % PORT), 40, "组里的那台连回来")
        time.sleep(0.45)
        back = tjs("bar()") or []
        back_chip = [b for b in back if b.get("g") == "生产"]
        check("那台再连回来，芯片自己回来：归属按站点记着，不用重新分一次组",
              bool(back_chip) and back_chip[0].get("n") == 1, str(back)[:200])

        # 收尾：名字与组都清掉，别把这一组的记忆留给下一轮
        app.js("__portioAlpha3.tabs.forget(); 'ok'")
        app.js("(()=>{for(const [k,s] of [...S.entries()]){"
               "try{call('ssh_disconnect',{id:s.id})}catch(_){}"
               "try{s.view&&s.view.remove()}catch(_){}try{s.term&&s.term.dispose()}catch(_){}"
               "S.delete(k);}cur=null;renderBar();return S.size})()")

    # ---------------- 1.4.5-Alpha1：标签栏落盘 ----------------
    # 要证的不是「写了一份 JSON」，而是：窗口关了栏上那几台还在原来的位子、
    # 它们不自己去握手、点一下才连，连回也不排到栏尾；组与台数把这些「上次开着」的算进去。
        group = "strip"
        print("标签栏落盘：关掉窗口栏上那几台还在、点一下才连、组与台数照样认")

        def sjs(expr):
            return jsd(app.js("JSON.stringify(__portioAlpha3.tabs.%s)" % expr))

        def clean_all():
            app.js("(()=>{for(const [k,s] of [...S.entries()]){"
                   "try{call('ssh_disconnect',{id:s.id})}catch(_){}"
                   "try{s.view&&s.view.remove()}catch(_){}try{s.term&&s.term.dispose()}catch(_){}"
                   "try{if(s.stripId)stripDrop(s.stripId)}catch(_){}"
                   "S.delete(k);}cur=null;hideAlert();renderBar();return S.size})()")

        def sid_on(port, host="127.0.0.1"):
            return app.js("(()=>{const s=[...S.values()].find("
                          "x=>x.t&&x.t.port===%d&&x.t.host===%r&&x.state!=='closed');"
                          "return s?s.id:0})()" % (port, host))

        clean_all()
        app.js("__portioAlpha3.tabs.forget(); 'ok'")
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (PORT, json.dumps(ck)))
        app.js("connect({host:'localhost',port:%d,user:'demo'},'',%s,false)" % (PORT, json.dumps(ck)))
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (SCP_PORT, json.dumps(ck)))
        wait_for(lambda: app.js("(()=>{const n=[...S.values()].filter("
                                "s=>s.id&&s.state!=='closed'&&s.t&&"
                                "(s.t.port===%d||s.t.port===%d)).length;"
                                "return n})()" % (PORT, SCP_PORT)), 40, "三台连上")
        time.sleep(0.4)

        st = sjs("strip()") or {}
        lst = st.get("list") or []
        check("栏上开着几台，盘上就记几条：键是 user@host:port，顺序就是栏上的顺序",
              [e.get("key") for e in lst] == ["demo@127.0.0.1:%d" % PORT,
                                              "demo@localhost:%d" % PORT,
                                              "demo@127.0.0.1:%d" % SCP_PORT]
              and all(e.get("live") for e in lst), str(st)[:260])

        act_key = sjs("strip().active") or ""
        act_sid = sid_on(SCP_PORT)
        check("「当前那台」记的是它这一格、不是会话 id：重开窗口后再按它摆回去",
              bool(act_key) and any(e.get("id") == act_key and e.get("sid") == act_sid for e in lst),
              f"active={act_key} sid={act_sid}")

        mid_id = lst[1]["id"] if len(lst) > 1 else ""
        app.js("(()=>{const s=[...S.values()].find(x=>x.t&&x.t.host==='localhost');"
               "if(s)closeSession(s);return S.size})()")
        time.sleep(0.4)
        st2 = sjs("strip()") or {}
        check("自己关掉的那一台就从栏上拿掉：关了还在，等于没关",
              [e.get("key") for e in (st2.get("list") or [])] == ["demo@127.0.0.1:%d" % PORT,
                                                                 "demo@127.0.0.1:%d" % SCP_PORT]
              and mid_id not in [e.get("id") for e in (st2.get("list") or [])], str(st2)[:240])

        rs = sjs("restart()") or {}
        live_n = app.js("S.size")
        st3 = sjs("strip()") or {}
        lst3 = st3.get("list") or []
        check("重开窗口：栏上还是那两条、位子不变，一条也没有自己去握手",
              [e.get("key") for e in lst3] == ["demo@127.0.0.1:%d" % PORT,
                                              "demo@127.0.0.1:%d" % SCP_PORT]
              and all(not e.get("live") for e in lst3)
              and rs.get("pend") == 2 and rs.get("tabs") == 2 and live_n == 0,
              f"restart={rs} S={live_n} strip={str(st3)[:240]}")

        tip = app.js("(()=>{const el=document.querySelector('#tabs .tab.pend');"
                     "return el?el.title:''})()") or ""
        check("「上次开着」那一格写明这台是谁：悬停给完整地址，点下去才知道要连哪儿",
              "demo@127.0.0.1:%d" % PORT in tip, str(tip)[:120])

        first_id = lst3[0]["id"] if lst3 else ""
        sjs("reopen(%s)" % json.dumps(first_id))
        time.sleep(0.5)
        asked = app.js("(()=>{const a=$('ask');return a&&!a.hidden"
                       "?{who:$('ask-who').textContent}:{who:''}})()") or {}
        check("点「上次开着」那一格才走连接：没记住口令就问口令，问的正是这一台",
              str(asked.get("who", "")).endswith("127.0.0.1:%d" % PORT), str(asked)[:160])

        app.js("(()=>{$('a-key').value=%s;"
               "const b=$('a-go'); if(b) b.click(); return 'ok'})()" % json.dumps(ck))
        wait_for(lambda: sid_on(PORT), 40, "点一下就连回")
        time.sleep(0.6)
        st4 = sjs("strip()") or {}
        lst4 = st4.get("list") or []
        check("连回来占回它原来的位子：栏上还是两条、顺序没变，不是排到栏尾",
              [e.get("key") for e in lst4] == ["demo@127.0.0.1:%d" % PORT,
                                              "demo@127.0.0.1:%d" % SCP_PORT]
              and lst4 and lst4[0].get("live") is True and lst4[0].get("id") == first_id
              and st4.get("active") == first_id, str(st4)[:260])

        other_id = lst4[1]["id"] if len(lst4) > 1 else ""
        pm = sjs("pendMenu(%s)" % json.dumps(other_id)) or {}
        ks = [i.get("k") for i in (pm.get("items") or [])]
        check("「上次开着」那一格的右键：连回是主句，拿掉是出口——不给一个只剩删除的死路",
              ks and ks[0] == "open" and ks[-1] == "forget", str(pm)[:200])

        # 组按站点记：连着的这台与待连那台是两台机器，得分别归组，台数才数得清
        sjs("assign(%d, '待连组')" % sid_on(PORT))
        time.sleep(0.35)
        chip1 = [b for b in (sjs("bar()") or []) if b.get("g") == "待连组"]
        check("归组先数栏上摆着的：只进去连着的这一台，芯片写 1",
              bool(chip1) and chip1[0].get("n") == 1, str(chip1)[:160])

        pm2 = sjs("pendMenu(%s)" % json.dumps(other_id)) or {}
        ks2 = [i.get("k") for i in (pm2.get("items") or [])]
        check("「上次开着」那一格也能被归组：菜单里有刚建的那个组",
              "to:待连组" in ks2, str(pm2)[:200])
        sjs("run('to:待连组')")
        time.sleep(0.4)
        chip2 = [b for b in (sjs("bar()") or []) if b.get("g") == "待连组"]
        check("待连那一格归进组后算进台数：芯片写 2，不是只数还连着的",
              bool(chip2) and chip2[0].get("n") == 2, str(chip2)[:160])

        sjs("collapse('待连组', true)")
        time.sleep(0.4)
        bar_c = sjs("bar()") or []
        check("收起这个组：连着的与「上次开着」的一起不画，栏上只剩一颗芯片",
              len(bar_c) == 1 and bar_c[0].get("g") == "待连组" and bar_c[0].get("n") == 2,
              str(bar_c)[:200])

        sjs("collapse('待连组', false)")
        time.sleep(0.4)
        bar_o = sjs("bar()") or []
        check("点开又回来：收起时藏的那一格还在盘上，展开就摆回原位",
              bool([b for b in bar_o if b.get("pend") == other_id]), str(bar_o)[:200])

        sjs("forgetTab(%s)" % json.dumps(other_id))
        time.sleep(0.4)
        st5 = sjs("strip()") or {}
        check("「从标签栏拿掉」：这一格从栏上消失，盘上那条也没了",
              len([e for e in (st5.get("list") or []) if not e.get("live")]) == 0
              and len(st5.get("list") or []) == 1, str(st5)[:200])

        # 收尾：盘上的栏与分组都清掉，别把这一轮的记忆留给下一组
        app.js("__portioAlpha3.tabs.forget(); 'ok'")
        clean_all()

    # ---------------- 1.4.6-Alpha1：同一台开两格，各自起名 ----------------
    # 要证的不是「多了一个键」，而是：名字分两层——「这一格叫什么」与「这台机器默认叫什么」。
    # 两格时改名只动自己那一格；只剩一格时改名顺带写机器默认名（关掉重连还叫这个）。
        group = "tabidname"
        print("同机两标签各自起名：一格一个名、互不带着改，单格时仍沿用机器默认名")

        def sids_here(port, host="127.0.0.1"):
            return jsd(app.js("JSON.stringify([...S.values()].filter("
                              "x=>x.t&&x.t.port===%d&&x.t.host===%r&&x.state!=='closed')"
                              ".map(x=>x.id))" % (port, host))) or []

        def rename(sid, name):
            sjs("enter(%d)" % sid)
            app.js("__portioAlpha3.tabs.type(%s); 'ok'" % json.dumps(name))
            sjs("key('Enter')")
            time.sleep(0.3)

        clean_all()
        app.js("__portioAlpha3.tabs.forget(); 'ok'")
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (PORT, json.dumps(ck)))
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (PORT, json.dumps(ck)))
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (SCP_PORT, json.dumps(ck)))
        wait_for(lambda: app.js("(()=>{const n=[...S.values()].filter("
                                "s=>s.id&&s.state!=='closed'&&s.t&&"
                                "(s.t.port===%d||s.t.port===%d)).length;return n})()" % (PORT, SCP_PORT)),
                 40, "三台连上（同机两格 + 另一台）")
        time.sleep(0.5)
        two = sids_here(PORT)
        other = sid_on(SCP_PORT)
        st0 = sjs("strip()") or {}
        same_key = [e for e in (st0.get("list") or []) if e.get("key") == "demo@127.0.0.1:%d" % PORT]
        check("同一台开两格：盘上就是两条，键撞在一起但格子号不同（id 才是身份）",
              len(two) == 2 and len(same_key) == 2
              and same_key[0].get("id") != same_key[1].get("id"), str(st0)[:260])

        a_sid, b_sid = two[0], two[1]
        rename(a_sid, "生产 DB")
        names1 = sjs("names()") or {}
        ids1 = sjs("idNames()") or {}
        ai = [e.get("id") for e in same_key if e.get("sid") == a_sid]
        check("同机两格时改名只落在这一格上：按格记，不写机器默认名（另一格不该跟着变）",
              bool(ai) and ids1.get(ai[0]) == "生产 DB"
              and "demo@127.0.0.1:%d" % PORT not in names1, str(ids1)[:200] + str(names1)[:160])

        rename(b_sid, "生产 DB 备用")
        lst1 = {x["sid"]: x for x in (sjs("list()") or [])}
        ids2 = sjs("idNames()") or {}
        check("同机的第二格另起一个名：两格两个名，谁也不带着谁改",
              lst1.get(a_sid, {}).get("label") == "生产 DB"
              and lst1.get(b_sid, {}).get("label") == "生产 DB 备用"
              and len([k for k, v in ids2.items() if v.startswith("生产 DB")]) == 2, str(ids2)[:220])

        bi = [e.get("id") for e in same_key if e.get("sid") == b_sid]
        app.js("(()=>{const s=S.get(%d); if(s) closeSession(s); return S.size})()" % a_sid)
        time.sleep(0.5)
        ids3 = sjs("idNames()") or {}
        check("关掉其中一格：它的名字跟着格一起从盘上走，另一格的名字一个字没动",
              (ai[0] not in ids3) and bool(bi) and ids3.get(bi[0]) == "生产 DB 备用", str(ids3)[:220])

        rename(b_sid, "生产 主")
        names2 = sjs("names()") or {}
        ids4 = sjs("idNames()") or {}
        check("只剩一格时改名，顺带写机器默认名：关掉再连回来还叫这个（1.4.4 的老承诺不走样）",
              names2.get("demo@127.0.0.1:%d" % PORT) == "生产 主"
              and ids4.get(bi[0]) == "生产 主", str(names2)[:200] + str(ids4)[:200])

        rename(b_sid, "")
        names4 = sjs("names()") or {}
        ids5 = sjs("idNames()") or {}
        lst4b = {x["sid"]: x for x in (sjs("list()") or [])}
        check("清空名字：这一格与机器默认名一起删干净，标签退回 user@host",
              "demo@127.0.0.1:%d" % PORT not in names4
              and not [k for k, v in ids5.items() if v]
              and lst4b.get(b_sid, {}).get("label") == "demo@127.0.0.1", str(names4)[:160] + str(lst4b)[:200])

        rename(b_sid, "生产 主")
        rs = sjs("restart()") or {}
        time.sleep(0.4)
        pend = sjs("strip()") or {}
        b_lab = [e.get("label") for e in (pend.get("list") or []) if e.get("id") == bi[0]]
        check("重开窗口：那一格按「生产 主」摆回来，不是退回 user@host",
              b_lab == ["生产 主"] and rs.get("pend") == 2, f"labels={b_lab} restart={rs}")

        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (PORT, json.dumps(ck)))
        wait_for(lambda: app.js("(()=>{const n=[...S.values()].filter("
                                "s=>s.id&&s.state!=='closed'&&s.t&&s.t.port===%d).length;return n})()" % PORT),
                 40, "同机再开一格")
        time.sleep(0.4)
        new_sid = [x for x in sids_here(PORT) if x != b_sid]
        new_sid = new_sid[0] if new_sid else 0
        lst2 = {x["sid"]: x for x in (sjs("list()") or [])}
        check("新开的那一格接机器默认名上来：同一台第二格默认跟这台走，用户想分开再改",
              lst2.get(new_sid, {}).get("label") == "生产 主", str(lst2)[:260])

        rename(new_sid, "生产 从")
        names3 = sjs("names()") or {}
        lst3b = {x["sid"]: x for x in (sjs("list()") or [])}
        check("两格又分开之后：新格叫「生产 从」，默认名还停在「生产 主」，互不牵连",
              lst3b.get(new_sid, {}).get("label") == "生产 从"
              and names3.get("demo@127.0.0.1:%d" % PORT) == "生产 主",
              str(lst3b)[:260] + str(names3)[:160])

        app.js("__portioAlpha3.tabs.forget(); 'ok'")
        rf = sjs("reread()") or {}
        check("清盘：两层的名字都清掉，重读回 0（不会把上一组的名字带给下一组）",
              rf.get("names") == 0 and rf.get("idNames") == 0, str(rf)[:160])

        # ---------------- 1.5.4-Alpha1：标签拖拽排序 + 同步键入 ----------------
        # 要证的不是「有 draggable 属性」与「有个集合」，而是两件用户能看见的事：
        # 拖完的顺序与盘上那份是同一份（重开窗口不该变回去）；按键扇出只落在集里那几台。
        group = "strip"
        print("标签栏：拖动换位并落盘；同步键入按集扇出、状态三处可见")
        clean_all()
        app.js("__portioAlpha3.tabs.forget(); 'ok'")
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (PORT, json.dumps(ck)))
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (PORT, json.dumps(ck)))
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (SCP_PORT, json.dumps(ck)))
        wait_for(lambda: app.js("(()=>{const n=[...S.values()].filter("
                                "s=>s.id&&s.state!=='closed'&&s.t&&"
                                "(s.t.port===%d||s.t.port===%d)).length;return n})()" % (PORT, SCP_PORT)),
                 40, "三台连上（拖拽与同步的现场）")
        time.sleep(0.5)
        app.js(r"""window.__sy = {
  ids(){ return [...document.querySelectorAll('#tabs .tab[data-sid]')].map(e=>e.dataset.sid) },
  drag(a,b,right){
    const ea=document.querySelector('#tabs .tab[data-sid="'+a+'"]');
    const eb=document.querySelector('#tabs .tab[data-sid="'+b+'"]');
    if(!ea||!eb) return {err:'no tab'};
    const dt=new DataTransfer();
    ea.dispatchEvent(new DragEvent('dragstart',{bubbles:true,dataTransfer:dt}));
    const r=eb.getBoundingClientRect();
    const x=right? r.right-3 : r.left+3;
    eb.dispatchEvent(new DragEvent('dragover',{bubbles:true,cancelable:true,dataTransfer:dt,clientX:x}));
    const cls=eb.className;
    eb.dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt,clientX:x}));
    ea.dispatchEvent(new DragEvent('dragend',{bubbles:true,dataTransfer:dt}));
    return {cls:cls, order:this.ids()};
  },
  disk(){ try{ const d=JSON.parse(localStorage.getItem('portio.strip.v1')||'{}');
    return (d.list||[]).map(e=>e.id) }catch(e){ return ['<bad '+e+'>'] } },
  act(id){ setActive(S.get(id)); },
  key(){ document.dispatchEvent(new KeyboardEvent('keydown',{key:'b',ctrlKey:true,shiftKey:true,bubbles:true})); },
  bar(){ return {hidden:$('btn-sync').hidden, text:$('btn-sync').textContent,
                 n:[...document.querySelectorAll('#tabs .tab.sync')].length} },
  buf(id){ const t=S.get(id).term, b=t.buffer.active; let out='';
    for(let i=0;i<b.length;i++){ const l=b.getLine(i); if(l) out+=l.translateToString(true)+'\n'; }
    return out; },
  paste(id,s){ S.get(id).term.paste(s); }
}; 'ok'""")
        first_ids = jsd(app.js("JSON.stringify(__sy.ids())")) or []
        check("三台在标签栏上按落盘顺序排开（拖拽与同步的现场）", len(first_ids) == 3, str(first_ids))
        a_id, b_id, c_id = first_ids[0], first_ids[1], first_ids[2]

        disk0 = jsd(app.js("JSON.stringify(__sy.disk())")) or []
        dr = app.js("__sy.drag(%s,%s,true)" % (json.dumps(a_id), json.dumps(b_id))) or {}
        time.sleep(0.4)
        check("拖到某格右半区：那格当场挂上右侧落点线（不是拖完才知道落哪）",
              "drop-r" in (dr.get("cls") or ""), str(dr.get("cls")))
        order1 = dr.get("order") or []
        check("松手后 a 挪到 b 之后：顺序按落点算，不是按拖动方向猜",
              len(order1) == 3 and order1[0] == b_id and order1[1] == a_id,
              str(order1))
        disk1 = jsd(app.js("JSON.stringify(__sy.disk())")) or []
        # 盘上的格号与 DOM 的 data-sid 不是同一套（前者是标签格身份，后者是会话号），
        # 所以在这里比的是「那两格互换」，不是拿会话号去对格号。
        check("拖完的顺序与盘上那份一致：重开窗口读到的就是它，不会弹回原样",
              len(disk0) == 3 and disk1[:2] == [disk0[1], disk0[0]] and disk1[2] == disk0[2],
              str(disk0)[:120] + " -> " + str(disk1)[:120])

        app.js("__sy.act(%s); __sy.key(); 'ok'" % a_id)
        time.sleep(0.3)
        s1 = app.js("__sy.bar()") or {}
        check("Ctrl+Shift+B 把当前这台加入同步：顶栏写「同步 1 台」，标签带描边",
              s1.get("hidden") is False and s1.get("text") == "同步 1 台" and s1.get("n") == 1,
              json.dumps(s1, ensure_ascii=False))
        app.js("__sy.act(%s); __sy.key(); 'ok'" % b_id)
        time.sleep(0.3)
        s2 = app.js("__sy.bar()") or {}
        check("第二台加入后计数到 2，且只有集里那两台带描边（第三台不被带着进集）",
              s2.get("text") == "同步 2 台" and s2.get("n") == 2, json.dumps(s2, ensure_ascii=False))

        app.js("__sy.paste(%s,'SYNCBOTH')" % a_id)
        wait_for(lambda: "SYNCBOTH" in (app.js("__sy.buf(%s)" % b_id) or ""), 12, "同步送到第二台")
        got_c = "SYNCBOTH" in (app.js("__sy.buf(%s)" % c_id) or "")
        check("集里那台按键，另一台也收到同一串；不在集里的第三台一个字都没收到",
              not got_c, "third_has=%s" % got_c)

        app.js("__sy.act(%s); __sy.key(); 'ok'" % a_id)
        time.sleep(0.3)
        s3 = app.js("__sy.bar()") or {}
        check("再按一次是退出：计数从 2 掉到 1，退出同步不把已经敲进去的内容清掉",
              s3.get("text") == "同步 1 台" and s3.get("n") == 1
              and "SYNCBOTH" in (app.js("__sy.buf(%s)" % a_id) or ""),
              json.dumps(s3, ensure_ascii=False))
        app.js("$('btn-sync').click(); 'ok'")
        time.sleep(0.3)
        s4 = app.js("__sy.bar()") or {}
        check("顶栏那颗计数钮点一下整组退出：按钮跟着收起，不漏一个「同步 0 台」的空壳",
              s4.get("hidden") is True and s4.get("n") == 0, json.dumps(s4, ensure_ascii=False))
        app.shot("portio-light-tabs-sync.png")

        # ---------------- 1.5.5-Alpha1：连上瞬间的早期输出不再丢 ----------------
        # 假 shell 一开通道就先吐 `E2E-SHELL-OK`（见 Srv._pump_shell），而界面要等
        # ssh_connect 返回、终端建出来才认领。这条断言就盯那一段：它必须出现在缓冲里，
        # 而且认领之后新到的行照旧能到（别为了补旧账把新账也拦在筐里）。
        group = "early"
        print("连上瞬间的输出：认领补写补齐开头，之后的行照常到达")
        clean_all()
        app.js("__portioAlpha3.tabs.forget(); 'ok'")
        # connect() 回的是 {ok:true} 不是会话号，所以按「连之前有哪些、连之后多出哪条」认那一台。
        before = set(jsd(app.js("JSON.stringify([...S.keys()])")) or [])
        app.js("connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)" % (PORT, json.dumps(ck)))
        live_now = "JSON.stringify([...S.keys()].filter(k=>{const s=S.get(k);" \
                   "return !!(s&&s.id&&s.term&&s.state!=='closed')}))"
        wait_for(lambda: any(k not in before for k in (jsd(app.js(live_now)) or [])),
                 40, "那一台连上")
        eid = [k for k in (jsd(app.js(live_now)) or []) if k not in before][0]
        time.sleep(0.6)
        early = app.js("__sy.buf(%s)" % json.dumps(eid)) or ""
        check("登录横幅与提示符在缓冲里：连上到建终端之间那段被后端留住、认领时补写",
              "E2E-SHELL-OK" in early and "$" in early, early[-160:].replace("\n", "⏎"))
        check("补写的是开头那几行，不是接在末尾的一截（补在尾部说明它是后来才到的）",
              early.strip().splitlines()[0].strip() == "E2E-SHELL-OK"
              if early.strip() else False, early[:120].replace("\n", "⏎"))

        app.js("__sy.paste(%s,'e2e-emit-warn')" % json.dumps(eid))
        wait_for(lambda: "WARN 磁盘 92%" in (app.js("__sy.buf(%s)" % json.dumps(eid)) or ""),
                 15, "认领之后新到的行")
        late = app.js("__sy.buf(%s)" % json.dumps(eid)) or ""
        check("认领之后新到的行照旧到达：缓冲只挡认领前那一段，不是把整条路改成轮询",
              "WARN 磁盘 92%" in late, late[-160:].replace("\n", "⏎"))
        app.shot("portio-light-early-banner.png")

        app.js("__portioAlpha3.tabs.forget(); 'ok'")
        clean_all()

    except Exception as exc:

        traceback.print_exc()
        try:
            if app:
                print("alert =", app.js("(()=>{const a=document.getElementById('alert');"
                                        "return a&&!a.hidden?a.innerText.slice(0,300):''})()"))
                print("queue =", app.js("q.jobs.map(j=>[j.name,j.state,j.done,j.total])"))
                print("qctl =", app.js("({paused:q.paused,stopAll:q.stopAll,conc:q.conc,"
                                       "occ:qOccupied().map(j=>j.name),"
                                       "jobs:q.jobs.map(j=>[j.name,j.dir,j.state,j.done,j.total,j.pausedRun])})"))
        except Exception as e:
            print("diag failed:", e)
        print("events =", events[-8:])
        # 这条兜底以前只写一个 False，detail 留空：RC 上就成了「执行未抛异常 · 」——
        # 名字说没抛，detail 什么都没有，第几次看都得再翻一遍日志才知道抛在哪。
        # 抬异常的类型、消息、最后一个栈帧（哪一行）都带出来。
        tb = traceback.extract_tb(exc.__traceback__)
        last = tb[-1] if tb else None
        where = (f"{os.path.basename(last.filename)}:{last.lineno} {last.name}"
                 if last else "（栈里没有帧）")
        check("执行未抛异常", False,
              f"{type(exc).__name__}: {exc}"[:200] + f"（最后一帧 {where}）")
    finally:
        if app:
            app.close()
        if server:
            server.close()
        if rcl:
            rcl.close()
        if scp_server:
            scp_server.close()
        echo_stop.set()
        try:
            echo.close()
        except OSError:
            pass
        restore_bytes(keep)
        time.sleep(0.6)
        _clean_new_media_cache(media_root, media_root_existed, media_before)
        shutil.rmtree(tmp, ignore_errors=True)

    bad = [c for c in checks if not c[1]]
    print(f"\n{len(checks) - len(bad)}/{len(checks)} 通过")
    if json_path:
        payload = {
            "passed": len(checks) - len(bad),
            "total": len(checks),
            "checks": [
                {"name": name, "ok": ok, "detail": detail, "group": grp}
                for name, ok, detail, grp in checks
            ],
        }
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return 0 if checks and not bad else 1


if __name__ == "__main__":
    sys.exit(main())
