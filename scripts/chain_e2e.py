"""1.5.2-Alpha1 真链路端到端：多跳跳板（F4）+ ssh-agent 认证与转发（F3）的界面侧证据。

判据落在服务器侧事件与盘上字节，不看界面自己说成功：
  - 两跳：客户端只连第一跳，第一跳用 direct-tcpip 把字节送到目标机的 22 端口；
    目标机的 shell 真的回了标记行，说明穿过去的是真 SSH 会话，不是本地假装的；
  - 三跳：第一跳转到第二跳、第二跳再转到目标，两段转发各记一条事件；
  - 跳板口令错：报「第 1 跳」，目标机一次登录都没收到（别把错误说成目标机的问题）；
  - 第二跳主机密钥换了：报「第 2 跳」并带上新旧指纹，界面给的是「第 2 跳的主机密钥变了」；
  - 勾了 agent 转发而服务器不认：连接照样成功（服务器回失败是常态，不能当连接失败）；
  - agent 探测：后端探到「能不能用」与界面那一档是否可选必须一致；
  - 表单：最多 3 跳、第 N 跳空主机有明确文案、存盘的多跳记录里没有口令明文字段。

起三台假服务器：两台跳板（认 direct-tcpip，只放行「下一跳」端口）、一台目标机（只给 shell）。
"""

import json
import logging
import os
import socket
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

# 与 alpha3（2225–2231）/ alpha4（2235–2236）/ auth（2240–2242）全部错开
BASTION1 = 2250
BASTION2 = 2251
TARGET = 2252
CDP_PORT = 9420
a3.PORT = BASTION1
a3.CDP_PORT = CDP_PORT
a3.ECHO_PORT = TARGET
register_test_ports(BASTION1, BASTION2, TARGET)

HOP_PASS = "hop-pass"
HOP2_PASS = "hop2-pass"
TARGET_PASS = "target-pass"


class HopSrv(paramiko.ServerInterface):
    """跳板与目标机共用的一套极小服务端：认口令、给一条 shell、按需转发 direct-tcpip。"""

    def __init__(self, events, tag, password, allow_ports):
        self.events = events
        self.tag = tag
        self.password = password
        self.allow_ports = set(allow_ports)
        self.dests = {}
        self.transport = None

    def _log(self, *row):
        self.events.append((self.tag,) + row)

    def check_channel_request(self, kind, chanid):
        self._log("channel-open", kind)
        if kind == "session":
            return paramiko.OPEN_SUCCEEDED
        return paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_channel_subsystem_request(self, channel, name):
        # 这一版没有 sftp：产品会回退 SCP，正好顺带验「降级不算连接失败」
        self._log("subsystem", name, False)
        return False

    def check_channel_window_change_request(self, channel, width, height, pixwidth, pixheight):
        # 前端 xterm 建好后会发一次 resize。接受它，别让「窗口变了」把通道关掉。
        self._log("window-change", width, height)
        return True

    def get_allowed_auths(self, username):
        return "password"

    def check_auth_password(self, username, password):
        ok = password == self.password
        self._log("auth", username, ok)
        return paramiko.AUTH_SUCCESSFUL if ok else paramiko.AUTH_FAILED

    def check_channel_pty_request(self, *a, **k):
        return True

    def check_channel_shell_request(self, channel):
        self._log("shell-request")

        def hello():
            # 等客户端先敲一个字节再回话。真服务器的提示符是等通道握手完才发，
            # 这里抢在界面建好终端之前发，字节会落在「还没人订阅」的那一段里被丢掉——
            # 2026-12-26 实测过：服务端记了 shell-sent，界面终端却一直是空屏。
            deadline = time.time() + 10
            got = False
            while time.time() < deadline:
                try:
                    if channel.recv_ready():
                        channel.recv(1024)
                        got = True
                        break
                except Exception:
                    break
                time.sleep(0.05)
            try:
                channel.send(("SHELL@%s\r\n" % self.tag).encode())
                self._log("shell-sent", channel.get_id(), got)
            except Exception as exc:
                # 通道是哪一步断的：把 transport 是否还活着一起记下来，别只留 OSError
                alive = None
                try:
                    alive = bool(self.transport and self.transport.is_active())
                except Exception:
                    pass
                self._log("shell-send-failed", repr(exc), "transport-active=%s" % alive, "got=%s" % got)

        threading.Thread(target=hello, daemon=True).start()
        return True

    def check_channel_exec_request(self, channel, command):
        def out():
            time.sleep(0.12)
            try:
                channel.send(("EXEC@%s\r\n" % self.tag).encode())
                channel.send_exit_status(0)
            except Exception:
                pass
            channel.close()

        threading.Thread(target=out, daemon=True).start()
        return True

    def check_channel_direct_tcpip_request(self, chanid, origin, destination):
        host, port = destination
        allowed = port in self.allow_ports and host in ("127.0.0.1", "localhost")
        self._log("direct-tcpip", host, port, allowed)
        if not allowed:
            return paramiko.OPEN_FAILED_CONNECT_FAILED
        self.dests[chanid] = (host, port)
        return paramiko.OPEN_SUCCEEDED

    def check_port_forward_request(self, address, port):
        self._log("tcpip-forward", address, port)
        return False


class HopServer:
    def __init__(self, key_path, events, tag, password, allow_ports, port):
        self.key = paramiko.RSAKey(filename=key_path)
        self.events = events
        self.tag = tag
        self.password = password
        self.allow_ports = allow_ports
        self.port = port
        self.transports = []
        self.stop_flag = False
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", port))
        self.sock.listen(8)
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
            srv = HopSrv(self.events, self.tag, self.password, self.allow_ports)
            t.start_server(server=srv)
            srv.transport = t
            while t.is_active() and not self.stop_flag:
                try:
                    chan = t.accept(0.2)
                except Exception:
                    break
                if chan is None:
                    continue
                # paramiko 的 Channel.get_name() 不是通道类型，只能靠 check_* 里记下的 chanid 认
                dest = srv.dests.pop(chan.chanid, None)
                if dest:
                    threading.Thread(target=self._bridge, args=(chan, dest), daemon=True).start()
        except Exception as exc:
            self.events.append((self.tag, "transport-exit", repr(exc)))
        finally:
            if t is not None:
                try:
                    t.close()
                except Exception:
                    pass

    def _bridge(self, chan, dest):
        self.events.append((self.tag, "bridge-start", dest))
        try:
            up = socket.create_connection(dest, timeout=5)
        except OSError as exc:
            self.events.append((self.tag, "bridge-connect-failed", repr(exc)))
            try:
                chan.close()
            except Exception:
                pass
            return
        # 连上之后必须回到阻塞：留着 5 秒超时，目标机沉默 5 秒就会被当成断线，
        # 桥一关，客户端整条链路跟着断——这条坑吃过一次了。
        up.settimeout(None)

        def down():
            why = "?"
            try:
                while True:
                    data = chan.recv(8192)
                    if not data:
                        why = "client-eof"
                        break
                    up.sendall(data)
            except Exception as exc:
                why = repr(exc)
            finally:
                # 谁先退：客户端发 EOF，还是目标机关了 socket——这条决定了排障方向
                self.events.append((self.tag, "bridge-c2s-exit", why))
                try:
                    up.shutdown(socket.SHUT_WR)
                except OSError:
                    pass

        threading.Thread(target=down, daemon=True).start()
        why2 = "?"
        try:
            while True:
                data = up.recv(8192)
                if not data:
                    why2 = "target-eof"
                    break
                chan.sendall(data)
        except Exception as exc:
            why2 = repr(exc)
        finally:
            self.events.append((self.tag, "bridge-s2c-exit", why2))
            try:
                chan.shutdown_write()
                chan.close()
            except Exception:
                pass
            try:
                up.close()
            except OSError:
                pass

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


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if "--no-shots" in args:
        a3.TAKE_SHOTS = False
    if not os.path.isfile(a3.EXE):
        raise SystemExit(f"没有待测 exe：{a3.EXE}")
    for port in (BASTION1, BASTION2, TARGET, CDP_PORT):
        if not free_port(port):
            raise SystemExit(f"{port} 被占用了，先放掉再跑")

    tmp = tempfile.mkdtemp(prefix="portio-chain-")
    # 假服务器的协议层日志：判据红要能说清「是客户端断了，还是服务端把它关了」
    if "--debug" in args:
        logging.basicConfig(filename=os.path.join(ROOT, "_chain-paramiko.log"), filemode="w",
                            level=logging.DEBUG,
                            format="%(asctime)s %(threadName)s %(message)s")
    keys = {}
    for name in ("b1", "b2", "b2new", "target"):
        p = os.path.join(tmp, name)
        paramiko.RSAKey.generate(2048).write_private_key_file(p)
        keys[name] = p

    events = []
    checks = []
    b1 = b2 = target = app = None
    keep = a3.saved_bytes()

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
        print(("PASS " if ok else "FAIL ") + name + (f" · {detail}" if detail else ""))

    def js(expr):
        return app.js(expr)

    def names(tag, kind):
        return [e for e in events if e[0] == tag and e[1] == kind]

    def targets(tag):
        return [e[3] for e in names(tag, "direct-tcpip") if e[4]]

    def live():
        return js("[...S.values()].filter(s=>s.id&&s.state!=='closed').length") or 0

    def term_text():
        """把所有会话的终端文本拼起来：三跳那一组要数「两份标记」，只看一格会漏。"""
        return js("(() => { let out='';"
                  "for (const cur of [...S.values()]) { if(!cur.term) continue;"
                  "const b=cur.term.buffer.active;"
                  "for(let i=0;i<b.length;i++){const l=b.getLine(i);"
                  "if(l) out+=l.translateToString(true)+'\\n';}"
                  "out+='\\n---\\n'; } return out; })()") or ""

    def try_connect(t, password):
        """发起一次连接，等它落地（成功或失败），返回界面上的实话。"""
        payload = json.dumps(t)
        js(f"(() => {{ window.__chainVal=null; window.__chainErr=null;"
           f"connect({payload},{json.dumps(password)},'',false,null)"
           f".then(v=>{{window.__chainVal=v}},e=>{{window.__chainErr=String(e)}}); return 1; }})()")
        deadline = time.time() + 25
        while time.time() < deadline:
            if js("window.__chainVal!==null || window.__chainErr!==null"):
                break
            time.sleep(0.2)
        return js("({val:window.__chainVal, err:window.__chainErr})") or {}

    def hops(*specs):
        out = []
        for host, port, user, password in specs:
            out.append({"host": host, "port": port, "user": user, "password": password})
        return out

    try:
        b1 = HopServer(keys["b1"], events, "bastion1", HOP_PASS, {BASTION2, TARGET}, BASTION1)
        b2 = HopServer(keys["b2"], events, "bastion2", HOP2_PASS, {TARGET}, BASTION2)
        target = HopServer(keys["target"], events, "target", TARGET_PASS, set(), TARGET)
        app = a3.App()

        # ---------- 先自检：同一条假服务器直连（不经跳板）shell 是否正常 ----------
        # 这一条是给多跳那几条兜底的：假服务器自己有毛病时，别把账算到链路实现头上。
        print("自检：直连目标机")
        got = try_connect({"host": "127.0.0.1", "port": TARGET, "user": "demo"}, TARGET_PASS)
        ok0 = bool(got.get("val", {}).get("ok"))
        if ok0:
            js("(async () => { const c=[...S.values()][0];"
               "await core.invoke('ssh_input', { id: c.id, data: '\\r' }); })()")
            try:
                wait_for(lambda: "SHELL@target" in term_text(), 12, "直连欢迎行")
            except RuntimeError:
                print("   诊断 · 事件:", events[-8:], flush=True)
                raise
        check("自检：同一条假服务器直连能拿到标记行（否则问题在假服务器，不在链路）",
              ok0 and "SHELL@target" in term_text(), f"ok={ok0}")
        # 断掉这条，后面的多跳从干净状态开始
        js("(async () => { for (const s of [...S.values()]) { try { await core.invoke('ssh_close',"
           " { id: s.id }); } catch(_) {} } })()")
        time.sleep(1.0)

        # ---------- 两跳 ----------
        print("两跳：经第一跳进目标机")
        t2 = {"host": "127.0.0.1", "port": TARGET, "user": "demo",
              "jumps": hops(("127.0.0.1", BASTION1, "hop", HOP_PASS))}
        got = try_connect(t2, TARGET_PASS)
        ok2 = bool(got.get("val", {}).get("ok"))
        check("多跳：两跳连接真的建起来了", ok2, json.dumps(got, ensure_ascii=False)[:160])
        if ok2:
            # 敲一个回车：假服务器收到输入才回标记行（见 HopSrv.check_channel_shell_request）
            js("(async () => { const c=[...S.values()][0];"
               "await core.invoke('ssh_input', { id: c.id, data: '\\r' }); })()")
            try:
                wait_for(lambda: "SHELL@target" in term_text(), 15, "目标机欢迎行")
            except RuntimeError:
                # 红了要能说清是「没穿过去」还是「穿过去了但界面没显示」：两边的原话都摆出来
                print("   诊断 · 服务器事件:", events[-12:], flush=True)
                print("   诊断 · 终端尾部:", json.dumps(term_text()[-200:], ensure_ascii=False), flush=True)
                print("   诊断 · 会话:", js("[...S.values()].map(s=>({id:s.id,st:s.state,"
                                       "hasTerm:!!s.term}))"), flush=True)
                print("   诊断 · 首行:", json.dumps(js("(()=>{const c=[...S.values()][0];"
                                                   "const b=c.term.buffer.active;"
                                                   "return {len:b.length,curY:b.cursorY,cursorX:b.cursorX,"
                                                   "baseY:b.baseY,l0:b.getLine(0)?b.getLine(0).translateToString(true):null};})()"),
                                              ensure_ascii=False), flush=True)
                raise
        check("多跳：终端里出现目标机自己的标记（字节真穿过了跳板，不是本地假装）",
              "SHELL@target" in term_text(), term_text()[-120:].replace("\n", "⏎"))
        check("多跳：第一跳确实开了 direct-tcpip 到目标机的 22",
              TARGET in targets("bastion1"), str(targets("bastion1")))
        check("多跳：目标机收到的是我们填的目标机口令",
              [e for e in names("target", "auth") if e[3] is True], str(names("target", "auth")))

        # ---------- 三跳 ----------
        print("三跳：第一跳 → 第二跳 → 目标机")
        before_auth = len(names("target", "auth"))
        t3 = {"host": "127.0.0.1", "port": TARGET, "user": "demo",
              "jumps": hops(("127.0.0.1", BASTION1, "hop", HOP_PASS),
                            ("127.0.0.1", BASTION2, "hop2", HOP2_PASS))}
        got = try_connect(t3, TARGET_PASS)
        ok3 = bool(got.get("val", {}).get("ok"))
        check("多跳：三跳连接真的建起来了", ok3, json.dumps(got, ensure_ascii=False)[:160])
        if ok3:
            for _s in (js("[...S.values()].filter(s=>s.state!=='closed').map(s=>s.id)") or []):
                js(f"(async () => {{ await core.invoke('ssh_input', {{ id: {json.dumps(_s)}, data: '\\r' }}); }})()")
            try:
                wait_for(lambda: term_text().count("SHELL@target") >= 2, 15, "第二台终端欢迎行")
            except RuntimeError:
                print("   诊断 · 事件:", events[-14:], flush=True)
                print("   诊断 · 会话:", js("[...S.values()].map(s=>({id:s.id,st:s.state,"
                                       "hasTerm:!!s.term,host:s.t&&s.t.host,port:s.t&&s.t.port}))"), flush=True)
                print("   诊断 · 各格标记数:", js("(() => [...S.values()].map(c => {"
                                           "if(!c.term) return 0; const b=c.term.buffer.active; let n=0;"
                                           "for(let i=0;i<b.length;i++){const l=b.getLine(i);"
                                           "if(l && l.translateToString(true).includes('SHELL@target')) n++;}"
                                           "return n;}))()"), flush=True)
                raise
        check("多跳：三跳时第一跳转发到第二跳、第二跳转发到目标",
              BASTION2 in targets("bastion1") and TARGET in targets("bastion2"),
              f"b1→{targets('bastion1')} b2→{targets('bastion2')}")
        check("多跳：三跳真的落到了目标机（多一次登录记录）",
              len(names("target", "auth")) > before_auth, str(names("target", "auth")))

        # ---------- 跳板口令错 ----------
        print("跳板口令错：要说清是第几跳")
        bad = json.loads(json.dumps(t2))
        bad["jumps"][0]["password"] = "wrong-pass"
        before_sess = live()
        before_auth = len(names("target", "auth"))
        got = try_connect(bad, TARGET_PASS)
        err = got.get("err") or ""
        alert = js("(document.getElementById('alert-msg')||{}).textContent") or ""
        check("多跳：跳板口令错时报「第 1 跳」，并把跳板地址写出来",
              ("第 1 跳" in err or "第 1 跳" in alert) and "2250" in (err + alert),
              f"err={err[:90]} alert={alert[:90]}")
        check("多跳：跳板认证失败时目标机一次登录都没收到（不许错报到目标机）",
              len(names("target", "auth")) == before_auth, str(names("target", "auth")))
        check("多跳：跳板口令错时不留下半截会话", live() == before_sess, f"{before_sess} → {live()}")

        # ---------- 第二跳主机密钥变更 ----------
        print("第二跳换密钥：界面要指到第 2 跳")
        b2.close()
        events.append(("bastion2", "rotated"))
        b2 = HopServer(keys["b2new"], events, "bastion2", HOP2_PASS, {TARGET}, BASTION2)
        got = try_connect(t3, TARGET_PASS)
        err = got.get("err") or ""
        alert = js("(document.getElementById('alert-msg')||{}).textContent") or ""
        hop_facts = js("(() => { const b=document.getElementById('alert-facts');"
                       "return b?b.innerText.replace(/\\n/g,' / '):''; })()") or ""
        check("多跳：第 2 跳换了密钥时报的是第 2 跳（不是笼统「主机密钥变了」）",
              "第 2 跳" in (err + alert) and "2251" in (err + alert + hop_facts),
              f"err={err[:80]} alert={alert[:80]} facts={hop_facts[:80]}")
        check("多跳：密钥变更的提示里带得出新旧指纹",
              "SHA256" in (err + hop_facts), f"{err[:60]} facts={hop_facts[:80]}")

        # ---------- 勾了转发但服务器不认 ----------
        print("agent 转发：服务器不认也不算连接失败")
        before_sess = live()
        t_fwd = {"host": "127.0.0.1", "port": TARGET, "user": "demo",
                 "forwardAgent": True,
                 "jumps": hops(("127.0.0.1", BASTION1, "hop", HOP_PASS))}
        got = try_connect(t_fwd, TARGET_PASS)
        check("ssh-agent：勾了转发而服务器不支持时，连接照样成功（不能把回绝当失败）",
              bool(got.get("val", {}).get("ok")) and live() > before_sess,
              json.dumps(got, ensure_ascii=False)[:140])

        # ---------- agent 探测与界面档位 ----------
        print("ssh-agent 探测")
        probe = js("(async () => await core.invoke('agent_probe', { socket: null }))()") or {}
        usable = bool(probe.get("available")) and int(probe.get("keys") or 0) > 0
        note = js("(document.getElementById('c-agent-note')||{}).textContent") or ""
        js("openConn(null)")
        wait_for(lambda: not js("document.getElementById('c-agent-note').textContent.includes('正在检测')"), 15,
                 "agent 探测落地")
        note = js("document.getElementById('c-agent-note').textContent") or ""
        disabled = js("document.getElementById('c-auth-agent').disabled")
        check("ssh-agent：后端探测结果与界面那一档是否可选保持一致",
              bool(disabled) == (not usable), f"usable={usable} disabled={disabled} note={note[:60]}")
        check("ssh-agent：不可用时把原因写在那一行，而不是留空",
              usable or ("不可用" in note or "没有钥匙" in note), note[:90])
        js("closeConn()")

        # ---------- 表单：最多 3 跳 ----------
        print("表单：多跳收发表单")
        js("openConn(null)")
        js("$('c-jump-wrap').open = true")
        for _ in range(4):
            js("document.getElementById('c-jump-add').click()")
        rows = js("document.querySelectorAll('#c-jumps .jump-hop').length")
        add_disabled = js("document.getElementById('c-jump-add').disabled")
        check("表单：跳板最多 3 跳，加满后「添加一跳」置灰（不许无限加）",
              rows == 3 and add_disabled is True, f"rows={rows} disabled={add_disabled}")
        hint = js("document.getElementById('c-jump-hint').textContent") or ""
        check("表单：加满后提示行说清现在的跳数", "3" in hint, hint[:60])

        # 第 2 跳留空主机：存盘时要报出是第几跳，不许整表静默不提交
        js("$('c-host').value='127.0.0.1'; $('c-port').value='%d'; $('c-user').value='demo';" % TARGET)
        for i in range(3):
            js(f"(() => {{ const r=document.querySelectorAll('#c-jumps .jump-hop')[{i}];"
               f"const h=r.querySelector('[data-f=host]'); const u=r.querySelector('[data-f=user]');"
               f"const p=r.querySelector('[data-f=port]');"
               f"p.value='{[BASTION1, BASTION2, TARGET][i]}';"
               f"if({i}===0){{h.value='127.0.0.1'; u.value='hop';}}"
               f"else if({i}===2){{h.value='127.0.0.1'; u.value='hop2';}}"
               f"else {{h.value=''; u.value='hop2';}}}})()")
        js("(document.getElementById('alert')||{}).hidden=true")
        js("document.getElementById('conn-form').requestSubmit()")
        time.sleep(0.4)
        alert = js("(document.getElementById('alert-msg')||{}).textContent") or ""
        toast_txt = js("(document.getElementById('toast')||{}).textContent") or ""
        # 只看 toast：上一次「第 2 跳密钥变了」的旧 alert 里也有「第 2 跳」，混着看会假绿
        check("表单：第 2 跳主机为空时明确报「第 2 跳」，不静默吞掉",
              "第 2 跳" in toast_txt, f"alert={alert[:60]} toast={toast_txt[:60]}")

        # 填好三跳再存一次：记录里要有三跳，且不含口令明文字段
        js("(() => { const r=document.querySelectorAll('#c-jumps .jump-hop')[1];"
           "r.querySelector('[data-f=host]').value='127.0.0.1';})()")
        js("document.getElementById('conn-form').requestSubmit()")
        # 主口令留空 → 记录先落盘、再弹补全框（ask）。这条只核落盘内容，不等连接。
        time.sleep(2.0)
        wait_for(lambda: bool(js("(() => { for (const r of store.values()) {"
                                 "if (Array.isArray(r.jumps) && r.jumps.length === 3) return true; }"
                                 "return false; })()")), 15, "三跳记录落盘")
        rec = js("(() => { let best=null; for (const r of store.values()) {"
                 "if (Array.isArray(r.jumps) && (!best || r.jumps.length > best.jumps.length)) best=r; }"
                 "return best?JSON.parse(JSON.stringify(best)):null; })()")
        ports = [int(j.get("port")) for j in (rec or {}).get("jumps", [])] if rec else []
        check("表单：三跳记录存盘时三跳都在（顺序从第一跳到最后一跳）",
              ports == [BASTION1, BASTION2, TARGET], json.dumps(ports, ensure_ascii=False))
        js("(document.getElementById('ask')||{}).hidden=true")
        leaked = [k for j in (rec or {}).get("jumps", []) for k in j if k in ("password", "pass", "pw")]
        check("表单：落盘的多跳记录里没有任何口令字段（口令只进凭据库）", not leaked, str(leaked))

        # 收尾：把这一轮开的会话断干净，别让下一组断言撞上残留终端
        js("(async () => { for (const s of [...S.values()]) { try { await core.invoke('ssh_close',"
           " { id: s.id }); } catch(_) {} } })()")
        time.sleep(0.6)
    finally:
        for srv in (b1, b2, target):
            if srv is not None:
                try:
                    srv.close()
                except Exception:
                    pass
        if app is not None:
            app.close()
        a3.restore_bytes(keep)
        try:
            import shutil

            shutil.rmtree(tmp, ignore_errors=True)
        except Exception:
            pass

    passed = sum(1 for _, ok, _ in checks if ok)
    failed = [c for c in checks if not c[1]]
    print(f"\n多跳与 ssh-agent 真链路：{passed}/{len(checks)} 通过")
    if "--json" in args:
        path = args[args.index("--json") + 1]
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"total": len(checks), "passed": passed,
                       "checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks]},
                      f, ensure_ascii=False, indent=2)
    if failed:
        for n, _, d in failed:
            print("FAIL " + n + (f" · {d}" if d else ""))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
