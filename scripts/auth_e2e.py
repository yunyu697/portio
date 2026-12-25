"""1.4.11-Alpha1 真链路端到端：keyboard-interactive 认证 + 密钥生成 + 部署公钥。

判据都落在服务器侧事件与磁盘字节上，不看界面自己说成功：
  - 交互认证：只挂 keyboard-interactive 的机器（RHEL 系、堡垒机的常态）能登进去；
    第一问是不回显的口令，手头有密码就自动答、只答一次；第二问是动态码，必须问人；
    弹窗里的输入行数与 echo 跟服务器问的一一对应；服务器侧确实收到两轮回答；
  - 取消：弹窗点「取消」＝这次连接作废，会话数不增，服务器侧那一轮拿不到答案；
  - 生成密钥：走界面按钮生成，文件真写盘、私钥能被产品自己读回、同名再生成顺延不覆盖；
  - 部署公钥：走已连接会话把公钥追加到远端 authorized_keys，原有内容一行不少，
    再部署一次不重复追加。

起两台假服务器：一台只认 keyboard-interactive（KbiServer），一台复用 alpha3 的
SshServer 但把 exec 交给本机 Git Bash 真跑（DeployServer）——`grep / printf / umask`
那串远端脚本不能靠假 shell 糊过去，否则「写进去了」只是测试自己说写进去了。
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import alpha3_e2e as a3  # noqa: E402
import paramiko  # noqa: E402
from ssh_e2e import free_port, register_test_ports, wait_for  # noqa: E402

# 端口与 alpha3（2225–2231）/ alpha4（2235–2236）都错开
PORT = 2240
DEPLOY_PORT = 2241
CDP_PORT = 9418
ECHO_PORT = 2242
a3.PORT = PORT
a3.CDP_PORT = CDP_PORT
a3.ECHO_PORT = ECHO_PORT
register_test_ports(PORT, DEPLOY_PORT, ECHO_PORT)

PASS_WORD = "kbi-pass"
OTP = "654321"


def find_bash():
    """远端脚本要真执行：本机 Git Bash 优先，其它平台退回 PATH 里的 bash/sh。"""
    for cand in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\bash.exe"):
        if os.path.isfile(cand):
            return cand
    for name in ("bash", "sh"):
        found = shutil.which(name)
        if found:
            return found
    return None


BASH = find_bash()


def posix(path):
    """把 Windows 路径翻成 Git Bash 认得的样子（C:\\a\\b -> /c/a/b）。"""
    p = os.path.abspath(path).replace("\\", "/")
    if len(p) > 1 and p[1] == ":":
        p = "/" + p[0].lower() + p[2:]
    return p


# ---------- 只认 keyboard-interactive 的服务器 ----------


class KbiSrv(paramiko.ServerInterface):
    """只挂 keyboard-interactive，两轮：口令（不回显）→ 动态码（回显）。"""

    def __init__(self, events, password, code):
        self.events = events
        self.password = password
        self.code = code
        self.stage = 0
        self.chan_ready = threading.Event()

    def _log(self, *row):
        self.events.append(row)

    def check_channel_request(self, kind, chanid):
        return (paramiko.OPEN_SUCCEEDED if kind == "session"
                else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED)

    def get_allowed_auths(self, username):
        # 一台只会交互认证的机器：口令与公钥都不在允许表里
        return "keyboard-interactive"

    def check_auth_none(self, username):
        return paramiko.AUTH_FAILED

    def check_auth_password(self, username, password):
        self._log("auth_password", username, False)
        return paramiko.AUTH_FAILED

    def check_auth_publickey(self, username, key):
        self._log("auth_publickey", username, False)
        return paramiko.AUTH_FAILED

    def _ask(self, instructions, prompts):
        # 记下「服务器问了什么」：下一轮收到应答时与答案配成一对，判据靠这份原始记录
        self._asked = tuple(prompts)
        return paramiko.InteractiveQuery("Portio 认证", instructions, *prompts)

    def check_auth_interactive(self, username, submethods):
        self._log("kbi-start", username)
        return self._ask("先输口令，再输动态码", (("Password: ", False),))

    def check_auth_interactive_response(self, responses):
        answers = tuple(responses)
        self.events.append(("kbi-round", tuple(getattr(self, "_asked", ())), answers))
        if self.stage == 0:
            if answers and answers[0] == self.password:
                self.stage = 1
                return self._ask("再输动态码", (("Verification code: ", True),))
            return paramiko.AUTH_FAILED
        if answers and answers[0] == self.code:
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def check_channel_pty_request(self, *a, **k):
        return True

    def check_channel_shell_request(self, channel):
        self._log("shell")
        # 服务端 accept 把这个通道交回来之前不能开口：抢在回调里 sendall 会撞 "Socket is closed"
        threading.Thread(target=self._pump_shell, args=(channel,), daemon=True).start()
        return True

    def _pump_shell(self, channel):
        try:
            if not self.chan_ready.wait(5.0):
                self._log("shell-no-accept")
                return
            # 与 alpha3 同一条时序：得让客户端把 ssh_connect 走完、xterm 建起来，
            # 抢在前面发的字节会落在「会话还没登记」的窗口里被丢掉
            time.sleep(1.2)
            self._log("shell-ready")
            while not channel.closed:
                data = channel.recv(1024)
                if not data:
                    break
                self._log("input", data)
                # 认一次按键就回一行：判据验的是「按键能走通、回显能落进终端」，不赌欢迎行的时序
                channel.sendall(b"\r\nE2E-KBI-OK\r\n$ ")
        except Exception as e:  # noqa: BLE001
            self._log("shell-fail", repr(e))


class KbiServer:
    def __init__(self, key_path, events, password, code, port):
        self.key = paramiko.RSAKey(filename=key_path)
        self.events = events
        self.password = password
        self.code = code
        self.transports = []
        self.stop = False
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", port))
        self.sock.listen(8)
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        self.sock.settimeout(0.5)
        while not self.stop:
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
            srv = KbiSrv(self.events, self.password, self.code)
            t.start_server(server=srv)
            # 通道要在这里 accept 才算 active；shell 那侧靠这个事件等我们交回通道
            while t.is_active() and not self.stop:
                try:
                    chan = t.accept(0.2)
                except Exception:
                    break
                if chan is not None:
                    srv.chan_ready.set()
        except Exception:
            pass
        finally:
            if t is not None:
                try:
                    t.close()
                except Exception:
                    pass

    def close(self):
        self.stop = True
        try:
            self.sock.close()
        except OSError:
            pass
        for t in list(self.transports):
            try:
                t.close()
            except Exception:
                pass


# ---------- 复用 alpha3 的测试台，但把 exec 交给真 Bash ----------


class DeployServer(a3.SshServer):
    """只接会话通道的测试台：accept 回来的通道登记进 accepted，DeploySrv 的 `_wait_then` 就是等这张表。

    alpha3 主台的 `_handle` 只收 direct-tcpip（会话通道交给 paramiko 的 subsystem），
    拿它跑 exec 会一直等不到 accepted，客户端只能看到「远端命令超时」。
    """

    def __init__(self, key_path, events, allowed_key, home, echo_port, port):
        super().__init__(key_path, events, allowed_key, home, echo_port, port)
        self.home = home

    def _handle(self, client):
        t = None
        try:
            t = paramiko.Transport(client)
            self.transports.append(t)
            t.add_server_key(self.key)
            srv = DeploySrv(self.events, self.allowed_key, self.echo_port, self.home)
            self._srv = srv
            t.start_server(server=srv)
            while t.is_active() and not self.stop_flag:
                try:
                    ch = t.accept(0.2)
                except Exception:
                    break
                if ch is None:
                    continue
                srv.accepted[id(ch)] = ch
        except Exception:
            pass
        finally:
            if t is not None:
                try:
                    t.close()
                except Exception:
                    pass


class DeploySrv(a3.Srv):
    """exec 不再模拟 SCP，而是真跑命令：HOME 指到临时 root，`~/.ssh` 就在里面。"""

    def __init__(self, events, allowed_key, echo_port, home):
        super().__init__(events, allowed_key, echo_port)
        self.home = home

    def check_channel_exec_request(self, channel, command):
        self._log("exec", command)
        # 与 alpha3 同一条时序约束：要等 accept 把通道交回来再开口
        threading.Thread(target=self._wait_then, args=(self._exec_bash, channel, command),
                         daemon=True).start()
        return True

    def _exec_bash(self, channel, command):
        # paramiko 递进来的命令行是 bytes；直接 % 格式化会带上 b'' 前缀，bash 把整串当命令名
        if isinstance(command, bytes):
            command = command.decode("utf-8", "replace")
        if not BASH:
            try:
                channel.sendall_stderr(b"no bash available\n")
                channel.send_exit_status(127)
                channel.close()
            except Exception:
                pass
            return
        script = 'export HOME=%s; cd "$HOME" || exit 1; %s' % (
            "'" + posix(self.home) + "'", command)
        try:
            r = subprocess.run([BASH, "-c", script], capture_output=True, timeout=30)
            self._log("exec-done", r.returncode)
            if r.stdout:
                channel.sendall(r.stdout)
            if r.stderr:
                channel.sendall_stderr(r.stderr)
            channel.send_exit_status(r.returncode)
        except Exception as e:  # noqa: BLE001
            self._log("exec-fail", str(e))
            try:
                channel.sendall_stderr(str(e).encode("utf-8"))
                channel.send_exit_status(1)
            except Exception:
                pass
        finally:
            try:
                channel.close()
            except Exception:
                pass


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    json_path = args[args.index("--json") + 1] if "--json" in args else ""
    if "--no-shots" in args:
        a3.TAKE_SHOTS = False
    if not os.path.isfile(a3.EXE):
        raise SystemExit(f"没有待测 exe：{a3.EXE}")
    for port in (PORT, DEPLOY_PORT, CDP_PORT, ECHO_PORT):
        if not free_port(port):
            raise SystemExit(f"{port} 被占用了，先放掉再跑")

    tmp = tempfile.mkdtemp(prefix="portio-auth-")
    deploy_root = os.path.join(tmp, "deploy-home")
    keydir = os.path.join(tmp, "keys")
    os.makedirs(deploy_root)
    os.makedirs(keydir)
    # 远端 authorized_keys 里先放一行注释：部署只许追加，不许重写
    os.makedirs(os.path.join(deploy_root, ".ssh"))
    keep_line = "# keep-this-line\n"
    with open(os.path.join(deploy_root, ".ssh", "authorized_keys"), "w", encoding="utf-8") as f:
        f.write(keep_line)

    k1 = os.path.join(tmp, "host1")
    k2 = os.path.join(tmp, "host2")
    ck = os.path.join(tmp, "client_ed25519")
    a3.paramiko.RSAKey.generate(2048).write_private_key_file(k1)
    a3.paramiko.RSAKey.generate(2048).write_private_key_file(k2)
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    raw = ed25519.Ed25519PrivateKey.generate()
    with open(ck, "wb") as f:
        f.write(raw.private_bytes(serialization.Encoding.PEM,
                                  serialization.PrivateFormat.OpenSSH,
                                  serialization.NoEncryption()))
    cli_key = a3.paramiko.Ed25519Key(filename=ck)

    kbi_events = []
    keep = a3.saved_bytes()
    checks = []
    kbi = None
    deploy = None
    app = None

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
        print(("PASS " if ok else "FAIL ") + name + (f" · {detail}" if detail else ""))

    def js(expr):
        return app.js(expr)

    def rounds():
        return [e for e in kbi_events if e and e[0] == "kbi-round"]

    try:
        kbi = KbiServer(k1, kbi_events, PASS_WORD, OTP, PORT)
        deploy = DeployServer(k2, [], cli_key, deploy_root, ECHO_PORT, DEPLOY_PORT)
        app = a3.App()
        js("window.__portioKeygenDir = " + json.dumps(keydir))

        # ---------- F2 交互认证：口令自动答 + 动态码问人 ----------
        print("F2 keyboard-interactive")
        url = json.dumps(ck)
        # 不返回 promise：connect 会一直等到人作答，await 它等于把自己挂死
        js(f"(() => {{ window.__kbiFirst = connect({{host:'127.0.0.1',port:{PORT},user:'demo'}},"
           f"{json.dumps(PASS_WORD)},'',false); return 1; }})()")
        try:
            wait_for(lambda: js("!document.getElementById('authp').hidden"), 25, "提问弹窗出现")
        except RuntimeError:
            # 门禁红了要能说清为什么：把服务器侧记到的轮次与界面上的提示原样带出来
            print("   诊断 · 服务器侧轮次:", rounds())
            print("   诊断 · 提示条:", js("(document.getElementById('alert-msg')||{}).textContent"))
            print("   诊断 · 弹窗 hidden:", js("document.getElementById('authp').hidden"))
            raise
        shown = js("""(() => {
          const box = document.getElementById('authp-fields');
          const ins = [...box.querySelectorAll('input')];
          return {
            note: document.getElementById('authp-note').textContent.trim(),
            n: ins.length,
            types: ins.map(i => i.type),
            labels: [...box.querySelectorAll('.label')].map(l => l.textContent.trim()),
            title: document.getElementById('authp-title').textContent.trim(),
          };
        })()""")
        print("   弹窗:", shown)
        check("口令那轮不弹窗（手头有密码就自动答）",
              len(rounds()) >= 1 and rounds()[0][2] == (PASS_WORD,),
              f"服务器收到 {[r[2] for r in rounds()]}")
        check("动态码那轮弹窗只问一项，且是回显输入",
              shown["n"] == 1 and shown["types"] == ["text"], str(shown))
        check("弹窗标题与提问用的是服务器原话",
              shown["title"] == "服务器要求应答" and "Verification code" in shown["labels"][0],
              str(shown["labels"]))
        check("弹窗带上服务器的说明文字",
              "Portio 认证" in shown["note"] or "动态码" in shown["note"], shown["note"])

        if a3.TAKE_SHOTS:
            app.shot("v150a1-authp-prompt.png")

        js(f"""(async () => {{
          const el = document.querySelector('#authp-fields input');
          el.value = {json.dumps(OTP)};
          await submitAuthPrompt();
        }})()""")
        wait_for(lambda: js("S.size >= 1"), 25, "交互认证后连上")
        check("两轮答完真的登进去了", js("S.size") == 1, f"S.size={js('S.size')}")
        check("弹窗收场后自动关闭", js("document.getElementById('authp').hidden") is True)
        check("服务器侧确实收到两轮交互回答",
              len(rounds()) == 2 and rounds()[1][1][0][1] is True,
              f"{[(r[1], r[2]) for r in rounds()]}")
        # 终端可用不该靠「欢迎行赶在前头」这种时序：让假 shell 认一次回车，看回显能不能落到终端里。
        # 这条同时验了「前端 → 后端 → 服务器」与「服务器 → 后端 → 前端」两段。
        js("(async () => { await core.invoke('ssh_input', { id: cur.id, data: '\\r' }); })()")
        sent = wait_for(lambda: any(e[0] == "input" for e in kbi_events), 10, "服务器收到按键")
        check("交互认证登进去之后，按键能送到远端", bool(sent))
        screen = wait_for(
            lambda: js("[...Array(cur.term.buffer.active.length)].map((_,i)=>"
                       "cur.term.buffer.active.getLine(i)?.translateToString(true)||'').join('|')"),
            15, "终端缓冲")
        check("终端可用（远端回显落进终端缓冲）",
              "E2E-KBI-OK" in str(screen or ""), str(screen)[:60])
        if "E2E-KBI-OK" not in str(screen or ""):
            print("   诊断 · 服务器侧事件:", [e for e in kbi_events if e[0] != "kbi-round"][-6:])

        # ---------- F2 取消即作废 ----------
        print("F2 取消")
        before = js("S.size")
        # 口令与私钥都不给：只剩键盘交互这条路，第一问（不回显的口令）必须问人
        js(f"(() => {{ window.__kbiCancel = connect({{host:'127.0.0.1',port:{PORT},user:'demo'}},'','',false); return 1; }})()")
        wait_for(lambda: js("!document.getElementById('authp').hidden"), 25, "第二次弹窗出现")
        # 这次没给口令：第一问（不回显的口令）就得问人——没有密码可自动答时不许乱猜
        cancel_shown = js("""(() => {
          const box = document.getElementById('authp-fields');
          const ins = [...box.querySelectorAll('input')];
          return { n: ins.length, types: ins.map(i => i.type) };
        })()""")
        check("没密码时口令那轮也问人（且按不回显处理）",
              cancel_shown["n"] == 1 and cancel_shown["types"] == ["password"], str(cancel_shown))
        js("(async () => { await cancelAuthPrompt(); })()")
        wait_for(lambda: js("document.getElementById('authp').hidden"), 10, "取消后弹窗关闭")
        time.sleep(1.5)
        check("取消后不新增会话", js("S.size") == before, f"S.size {before} → {js('S.size')}")
        check("取消后弹窗干净收场", js("document.getElementById('authp-fields').children.length") == 0)

        # ---------- F1 生成密钥 ----------
        print("F1 生成密钥")
        if a3.TAKE_SHOTS:
            js("openConn(null)")
            js("setConnAuth('key')")
            time.sleep(0.3)
            app.shot("v150a1-keygen-form.png")
            js("closeConn()")
        gen = js("""(async () => {
          openConn(null);
          setConnAuth('key');
          document.getElementById('c-keygen').click();
          const boxOpen = !document.getElementById('keygen').hidden;
          document.getElementById('kg-ok').click();
          return { boxOpen };
        })()""")
        wait_for(lambda: js("document.getElementById('c-key').value.length > 0"), 25, "私钥路径填回表单")
        check("「生成…」弹出类型选择", gen["boxOpen"] is True, str(gen))
        priv = js("document.getElementById('c-key').value")
        pub = priv + ".pub"
        print("   生成:", priv)
        check("私钥与公钥都真写盘", os.path.isfile(priv) and os.path.isfile(pub),
              f"{os.path.basename(priv)}")
        with open(priv, encoding="utf-8") as f:
            pem = f.read()
        with open(pub, encoding="utf-8") as f:
            pub_line = f.read().strip()
        check("私钥是 OpenSSH 格式、公钥行带 portio 注释",
              "BEGIN OPENSSH PRIVATE KEY" in pem and pub_line.startswith("ssh-ed25519 ")
              and pub_line.endswith("portio"), pub_line[:48] + "…")
        check("默认落在测试目录（正式跑才是用户 ~/.ssh）",
              os.path.dirname(priv) == keydir, os.path.dirname(priv))
        js("closeConn()")
        again = js("""(async () => {
          document.getElementById('c-keygen').click();
          document.getElementById('kg-ok').click();
          return true;
        })()""")
        wait_for(lambda: js("document.getElementById('c-key').value.endsWith('-2')"), 25, "同名顺延")
        second = js("document.getElementById('c-key').value")
        check("同名再生成顺延为 -2，不覆盖",
              second.endswith("-2") and os.path.isfile(priv) and os.path.isfile(second),
              os.path.basename(second))
        js("closeConn()")

        # ---------- F1 部署公钥 ----------
        print("F1 部署公钥")
        js(f"connect({{host:'127.0.0.1',port:{DEPLOY_PORT},user:'demo'}},'',{url},false)")
        wait_for(lambda: js(f"S.size === {before + 1}"), 30, "部署台会话")
        js("openFiles()")
        wait_for(lambda: js("cur && cur.rows && cur.rows.length >= 0"), 20, "文件面板就绪")
        target = os.path.join(deploy_root, ".ssh", "authorized_keys")
        first = js(f"""(async () => {{
          return await call('ssh_deploy_key', {{ id: cur.id, keyPath: {json.dumps(pub)} }});
        }})()""")
        time.sleep(0.3)
        with open(target, encoding="utf-8") as f:
            written = f.read()
        check("首次部署报告「已追加」", first and first.get("added") is True, str(first))
        check("公钥真的落进远端 authorized_keys", pub_line.split()[1] in written,
              written.replace("\n", " | ")[:80])
        check("原有内容一行不少（只追加、不重写）", written.startswith(keep_line), written[:24])
        second_try = js(f"""(async () => {{
          return await call('ssh_deploy_key', {{ id: cur.id, keyPath: {json.dumps(pub)} }});
        }})()""")
        with open(target, encoding="utf-8") as f:
            written2 = f.read()
        check("再部署一次不重复追加",
              second_try and second_try.get("added") is False
              and written2.count(pub_line.split()[1]) == 1, str(second_try))
        # 只给私钥、不给 .pub 也要能部署：现导公钥这条路得通
        os.remove(pub)
        third = js(f"""(async () => {{
          try {{ return await call('ssh_deploy_key', {{ id: cur.id, keyPath: {json.dumps(priv)} }}); }}
          catch (e) {{ return {{ err: String(e) }}; }}
        }})()""")
        check("只有私钥时现导公钥，认出已经部署过",
              third and third.get("added") is False, str(third))
        bad = js("""(async () => {
          try { return await call('ssh_deploy_key', { id: cur.id, keyPath: 'C:/nope/none' }); }
          catch (e) { return { err: String(e) }; }
        })()""")
        check("密钥文件不存在时明确报错", bool(bad.get("err")) and "找不到" in bad["err"], str(bad))

        # ---------- 汇总 ----------
        passed = sum(1 for _, ok, _ in checks if ok)
        print(f"\n{passed}/{len(checks)} 通过")
        for name, ok, detail in checks:
            if not ok:
                print(f"FAILED {name} · {detail}")
        if json_path:
            payload = {"passed": passed, "total": len(checks),
                       "checks": [{"name": n, "ok": bool(ok), "detail": d, "group": "auth"}
                                  for n, ok, d in checks]}
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
                f.write("\n")
        return 0 if passed == len(checks) else 1
    finally:
        if app:
            try:
                app.close()
            except Exception:
                pass
        if deploy:
            deploy.close()
        if kbi:
            kbi.close()
        a3.restore_bytes(keep)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
