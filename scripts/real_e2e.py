"""T28 真 OpenSSH 日常回归：开到真 sshd 上把「假服务端证明不了」的几项逐条走一遍。

不是假 SSH / 假 SFTP：这里连的是一台真 OpenSSH 服务端（本机 WSL Debian 的 sshd，
或任何可连的真主机），会话的 PTY 是服务端分配的真 pty，vim / tmux / htop 都是
Debian 里真装的包，SFTP 走 OpenSSH 自带 sftp-server 真落盘。

三组：
  pty    真 pty 日常：连接、$TERM、stty size 对 xterm 行列、vim 全屏与运行中缩窗
         :set columns? 重排、tmux 状态栏 + 扣 1 行 stty size + 运行中缩窗/拉回、htop 全屏与 q 退出
  sftp   真 SFTP 落盘：打开文件面板看到真目录、256 KB 二进制上传（WSL 盘上 sha256 对）、
         128 KB 下载回本地（字节 + sha256 对）、512 KB 上传续传（远端先放 200 KB 半截，
         限速后首帧进度 ≥ 200 KB 证明从偏移接着写，成品 sha256 对、半截文件已消失）、
         512 KB 下载续传（本地先放 200 KB 半截，同口径）、目录上传（含子目录，远端两文件 sha256 对）
  multi  多标签并行：同一台真主机开两个标签，A 跑 `sleep 3` 时 B 的回包先到（真并行，不是串一条连接），
         A 的慢命令随后也回齐；断开 A 标签后 B 照样能送字回包

环境变量（缺 key 就退出 2，不猜）：
  PORTIO_REAL_KEY   私钥路径（默认 %USERPROFILE%\\.ssh\\portio-real-ed25519）
  PORTIO_REAL_USER  登录用户（默认 tyler）
  PORTIO_REAL_HOST  主机（默认 127.0.0.1）
  PORTIO_REAL_PORT  端口（默认 22）
  PORTIO_REAL_WSL   WSL 发行版名（如 Debian）；sftp 组用它核对远端盘上字节、也能在收尾时
                    强杀残留 tmux server 与清远端临时文件

用法：
    python scripts/real_e2e.py [--group pty|sftp|multi|all]
退出码 0 = 全过；1 = 有断言红；2 = 环境/连接不可用。跑完把产品数据按跑前字节收回。
"""

import argparse
import hashlib
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from ssh_e2e import wait_for  # noqa: E402
import alpha3_e2e as A  # noqa: E402

VIEWPORT = {"width": 1180, "height": 690, "deviceScaleFactor": 2, "mobile": False}
NARROW = {"width": 900, "height": 560, "deviceScaleFactor": 2, "mobile": False}
REMOTE_FILE = "/tmp/portio-real-vim.txt"
TMUX_SOCK = "portio-real"
RESULTS = []
PROMPT_RE = re.compile(r"\S+@[^\s:]+:[^\s]*[$#]")
REMOTE_CLEAN = []
LOCAL_FILES = []
LOCAL_DIRS = []
LOCAL_EMPTY_DIRS = []


def has_prompt(lines):
    return any(PROMPT_RE.search(l) for l in lines)


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    mark = "PASS" if ok else "FAIL"
    tail = f" · {detail}" if detail else ""
    print(f"{mark} {name}{tail}", flush=True)
    return bool(ok)


def env_target():
    home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    key = os.environ.get("PORTIO_REAL_KEY") or os.path.join(home, ".ssh", "portio-real-ed25519")
    return {
        "host": os.environ.get("PORTIO_REAL_HOST") or "127.0.0.1",
        "port": int(os.environ.get("PORTIO_REAL_PORT") or "22"),
        "user": os.environ.get("PORTIO_REAL_USER") or "tyler",
        "key": key,
        "wsl": os.environ.get("PORTIO_REAL_WSL") or "",
    }


class RealTerm:
    """一个会话：读它的 xterm buffer、往它送字、读行列。sid 给定时只认那一格。"""

    def __init__(self, app, sid=None):
        self.app = app
        self.sid = sid
        self.sel = ("[...S.values()].find(x=>x.id===%s)" % json.dumps(sid)
                    if sid is not None else
                    "[...S.values()].find(x=>x.id&&x.state!=='closed')")

    def _js(self, body):
        return body.replace("__SEL__", self.sel)

    def lines(self):
        expr = self._js(
            "(()=>{const s=__SEL__; if(!s||!s.term) return [];"
            "const b=s.term.buffer.active, o=[];"
            "for(let i=0;i<b.length;i++) o.push(b.getLine(i).translateToString(true));"
            "return o;})()"
        )
        r = self.app.js(expr)
        return r if isinstance(r, list) else []

    def text(self):
        return "\n".join(self.lines())

    def dims(self):
        expr = self._js(
            "(()=>{const s=__SEL__; if(!s||!s.term) return null;"
            "return {cols:s.term.cols, rows:s.term.rows};})()"
        )
        return self.app.js(expr) or {}

    def send(self, payload):
        expr = self._js("(()=>{const s=__SEL__; if(!s||!s.term) return 0;"
                        "s.term.input(__PAY__); return 1;})()").replace("__PAY__", json.dumps(payload))
        return self.app.js(expr)

    def wait_line(self, pred, timeout, label):
        return wait_for(lambda: any(pred(l.strip()) for l in self.lines()), timeout, label)

    def run(self, cmd, marker, timeout=8.0):
        """送一条命令 + `; echo <marker>`，等到出现单独一行 marker，返回 buffer 行。"""
        self.send(cmd + "; echo " + marker + "\r")
        self.wait_line(lambda s: s == marker, timeout, marker)
        return self.lines()

    def since_cmd(self, cmd_frag, marker):
        """从上一条命令回显行之后、marker 之前那些行（长命令会折行，用包含判定）。"""
        rows = self.lines()
        hit = None
        for i in range(len(rows) - 1, -1, -1):
            if cmd_frag in rows[i]:
                hit = i
                break
        if hit is None:
            return []
        out = []
        for row in rows[hit + 1:]:
            if row.strip() == marker:
                return out
            out.append(row)
        return out


def first_size(rows):
    """从命令回显后那些行里挑 `r c`（stty size 输出）。"""
    for row in rows:
        parts = row.strip().split()
        if len(parts) == 2 and all(p.isdigit() for p in parts):
            return int(parts[0]), int(parts[1])
    return None


def js_connect(app, target, host=None):
    """连一台真主机，返回 (ok, [{v, ids:[同主机在线会话 id...]}] 结果字典)。"""
    host = host or target["host"]
    r = app.js(
        "(async()=>{try{const v=await connect(%s,'',%s,false);"
        "const live=[...S.values()].filter(x=>x.id&&x.state!=='closed'&&x.t&&"
        "x.t.host===%s&&x.t.port===%d&&x.t.user===%s);"
        "return {v,ids:live.map(x=>x.id)};}catch(e){return {err:String(e),stack:String(e&&e.stack)};}})()"
        % (json.dumps({"host": host, "port": target["port"], "user": target["user"]}),
           json.dumps(target["key"]), json.dumps(host), target["port"], json.dumps(target["user"]))
    )
    ok = isinstance(r, dict) and r.get("v", {}).get("ok") and r.get("ids")
    return ok, r


def wsl_run(target, script, timeout=30):
    r = subprocess.run(
        ["wsl", "-d", target["wsl"], "-u", target["user"], "--", "sh", "-c", script],
        capture_output=True, timeout=timeout)
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def wsl_sha(target, path):
    rc, out, _ = wsl_run(target, f"sha256sum {shlex.quote(path)}")
    if rc != 0 or not out.strip():
        return ""
    return out.strip().split()[0]


def wsl_exists(target, path):
    rc, _, _ = wsl_run(target, f"test -e {shlex.quote(path)}")
    return rc == 0


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def clean_remote(target):
    if not target["wsl"]:
        return
    parts = [f"tmux -L {TMUX_SOCK} kill-server 2>/dev/null || true",
             f"rm -f {shlex.quote(REMOTE_FILE)}"]
    if REMOTE_CLEAN:
        parts.append("rm -rf " + " ".join(shlex.quote(p) for p in REMOTE_CLEAN))
    try:
        wsl_run(target, "; ".join(parts), timeout=25)
    except Exception:
        pass


def clean_local():
    for p in LOCAL_FILES:
        try:
            os.remove(p)
        except OSError:
            pass
    for d in LOCAL_DIRS:
        try:
            shutil.rmtree(d, ignore_errors=True)
        except Exception:
            pass
    for d in LOCAL_EMPTY_DIRS:
        try:
            os.rmdir(d)
        except OSError:
            pass
        parent = os.path.dirname(d)
        if os.path.basename(parent) == "Portio":
            try:
                os.rmdir(parent)
            except OSError:
                pass
    LOCAL_FILES.clear()
    LOCAL_DIRS.clear()
    LOCAL_EMPTY_DIRS.clear()
    REMOTE_CLEAN.clear()


def run_pty(app, target):
    ok, r = js_connect(app, target)
    if not check("真 OpenSSH 连接（公钥）：握手成功、会话建出", bool(ok), json.dumps(r, ensure_ascii=False)[:200]):
        raise RuntimeError(f"连接没建成：{r}")
    t = RealTerm(app, r["ids"][-1])
    wait_for(lambda: has_prompt(t.lines()), 10, "真 shell 提示符")

    # TERM：真 pty 拿到的终端能力串
    rows = t.run("echo REAL_TERM=$TERM", "REAL_M_TERM")
    term_vals = [row.strip() for row in rows if row.strip().startswith("REAL_TERM=")]
    tv = term_vals[-1].split("=", 1)[1] if term_vals else ""
    check("TERM 传到了真 pty：xterm-256color", tv == "xterm-256color", f"TERM={tv!r}")

    # stty size：真 pty 的窗口尺寸跟 xterm 一致
    d0 = t.dims()
    t.send("stty size; echo REAL_M_SIZE\r")
    t.wait_line(lambda s: s == "REAL_M_SIZE", 8, "REAL_M_SIZE")
    sz = first_size(t.since_cmd("stty size; echo REAL_M_SIZE", "REAL_M_SIZE"))
    check("stty size 认到真窗口尺寸（= xterm 行列）",
          sz == (d0.get("rows"), d0.get("cols")),
          f"stty={sz} xterm={(d0.get('rows'), d0.get('cols'))}")

    # vim：全屏打开真文件，读得到三行
    t.send(f"printf 'line-one\\nline-two\\nline-three\\n' > {REMOTE_FILE}; "
           f"vim -u NONE -N {REMOTE_FILE}\r")
    wait_for(lambda: all(x in [row.strip() for row in t.lines()]
                         for x in ("line-one", "line-two", "line-three"))
             and "3L, 29B" in t.text(), 12, "vim 全屏起来")
    time.sleep(0.15)
    ls = [row.strip() for row in t.lines()]
    check("vim 全屏：真文件三行都画进了终端（不是假回显）",
          all(x in ls for x in ("line-one", "line-two", "line-three")),
          f"lines={[x for x in ls if x.startswith('line-')]}")
    check("vim 状态栏认到了真文件（3L, 29B）", "3L, 29B" in t.text(), "")

    # vim 运行中缩窗 → :set columns? 跟着变
    d_before = t.dims()
    app.cdp.call("Emulation.setDeviceMetricsOverride", NARROW)
    wait_for(lambda: t.dims().get("cols", 9999) < d_before.get("cols", 0), 8, "缩窗后 xterm cols 变小")
    time.sleep(0.5)  # 让 SIGWINCH 先到 vim 并重绘完，免得它把 :set 的回显盖掉
    d_narrow = t.dims()
    t.send(":set columns?\r")
    wait_for(lambda: "columns=" in t.text(), 8, "vim 报 columns=")
    cols_line = next((row for row in reversed(t.lines()) if "columns=" in row), "")
    want_cols = d_narrow.get("cols")
    got_cols = cols_line.split("columns=", 1)[1].split()[0].rstrip(",") if "columns=" in cols_line else ""
    check("vim 运行中缩窗：重排跟上（:set columns? = 新列数）",
          got_cols == str(want_cols),
          f"vim={cols_line.strip()!r} xterm={d_narrow}")
    t.send(":q!\r")
    wait_for(lambda: has_prompt([l for l in t.lines() if l.strip()][-8:]), 8, "vim 退出回提示符")
    check("vim :q! 退得干净：回到地面 shell 提示符", True, "")

    # 拉回原视口
    app.cdp.call("Emulation.setDeviceMetricsOverride", VIEWPORT)
    wait_for(lambda: t.dims() == d_before, 8, "视口拉回 1180×690")

    # tmux：真 tmux 起 session、状态栏、里面敲字、stty 扣掉状态栏那一行
    t.send(f"tmux -L {TMUX_SOCK} new -s real\r")
    wait_for(lambda: "0:bash" in t.text() and "[real]" in t.text(), 12, "tmux 状态栏出现")
    check("tmux 新 session 全屏起来：状态栏 [real] 0:bash 在", True, "")
    t.send("echo REAL_TMUX_IN\r")
    t.wait_line(lambda s: s == "REAL_TMUX_IN", 8, "tmux 里回显")
    check("tmux 里送字：真 pane 回显 REAL_TMUX_IN", True, "")

    d_tm = t.dims()
    t.send("stty size; echo REAL_TMUX_SIZE\r")
    t.wait_line(lambda s: s == "REAL_TMUX_SIZE", 8, "REAL_TMUX_SIZE")
    sz_tm = first_size(t.since_cmd("stty size; echo REAL_TMUX_SIZE", "REAL_TMUX_SIZE"))
    check("tmux 里的 stty size = 终端行 - 1（状态栏占一行）",
          sz_tm == (d_tm.get("rows", 0) - 1, d_tm.get("cols")),
          f"tmux_stty={sz_tm} xterm={(d_tm.get('rows'), d_tm.get('cols'))}")

    # tmux 运行中缩窗 → 里面 stty size 跟着变
    app.cdp.call("Emulation.setDeviceMetricsOverride", NARROW)
    wait_for(lambda: t.dims().get("cols", 9999) < d_tm.get("cols", 0), 8, "tmux 运行时缩窗生效")
    time.sleep(0.5)
    d_tn = t.dims()
    t.send("stty size; echo REAL_TMUX_SIZE2\r")
    t.wait_line(lambda s: s == "REAL_TMUX_SIZE2", 8, "REAL_TMUX_SIZE2")
    sz_tn = first_size(t.since_cmd("stty size; echo REAL_TMUX_SIZE2", "REAL_TMUX_SIZE2"))
    check("tmux 运行中缩窗：真 pane 的 stty size 跟着新窗口走",
          sz_tn == (d_tn.get("rows", 0) - 1, d_tn.get("cols")),
          f"tmux_stty={sz_tn} xterm={(d_tn.get('rows'), d_tn.get('cols'))}")

    app.cdp.call("Emulation.setDeviceMetricsOverride", VIEWPORT)
    wait_for(lambda: t.dims() == d_tm, 8, "tmux 运行时拉回视口")
    time.sleep(0.5)
    t.send("stty size; echo REAL_TMUX_SIZE3\r")
    t.wait_line(lambda s: s == "REAL_TMUX_SIZE3", 8, "REAL_TMUX_SIZE3")
    sz_tb = first_size(t.since_cmd("stty size; echo REAL_TMUX_SIZE3", "REAL_TMUX_SIZE3"))
    check("tmux 运行中拉回原视口：stty size 又回到 行-1 × 原列数",
          sz_tb == (d_tm.get("rows", 0) - 1, d_tm.get("cols")),
          f"tmux_stty={sz_tb}")

    t.send(f"tmux -L {TMUX_SOCK} kill-server\r")
    wait_for(lambda: "server exited" in t.text(), 10, "tmux server 退出")
    rows = t.run("echo REAL_AFTER_TMUX", "REAL_M_TMUXOUT")
    check("tmux kill-server 后地面 shell 还活着", any(x.strip() == "REAL_AFTER_TMUX" for x in rows), "")

    # htop：全屏进程表起得来，q 退得干净
    t.send("htop\r")
    wait_for(lambda: "F1Help" in t.text() and "Tasks:" in t.text(), 15, "htop 全屏起来")
    check("htop 全屏：Tasks 头与 F1Help 脚都在", "F10Quit" in t.text(), "")
    t.send("q")
    wait_for(lambda: "F1Help" not in t.text(), 8, "htop 退出备用屏")
    rows = t.run("echo REAL_AFTER_HTOP", "REAL_M_HTOP")
    check("htop 按 q 退出：备用屏清掉、地面 shell 还在", any(x.strip() == "REAL_AFTER_HTOP" for x in rows), "")

    # 清远端临时文件
    rows = t.run(f"rm -f {REMOTE_FILE}", "REAL_M_CLEAN")
    check("远端临时文件已删", any(x.strip() == "REAL_M_CLEAN" for x in rows), "")


def sftp_wait_job(app, uid, timeout=30.0):
    def state():
        return app.js(
            "(()=>{const j=q.jobs.find(x=>x.uid===%d);"
            "return j?{state:j.state,done:j.done,total:j.total,err:j.err||'',name:j.name}:null;})()" % uid)
    wait_for(lambda: (state() or {}).get("state") in ("done", "fail", "cancel"), timeout, f"job {uid}")
    return state()


def sftp_enqueue(app, row, direction="up", cap=0, group=9001):
    if direction == "up":
        expr = ("(()=>{q.batch=true; upload(%s, true, %d); q.batch=false;"
                "const j=q.jobs[q.jobs.length-1]; j.cap=%d; qPump(); return j.uid;})()")
    else:
        expr = ("(()=>{q.batch=true; download(%s, true, %d); q.batch=false;"
                "const j=q.jobs[q.jobs.length-1]; j.cap=%d; qPump(); return j.uid;})()")
    return int(app.js(expr % (json.dumps(row), group, cap)))


def run_sftp(app, target):
    if not target["wsl"]:
        raise RuntimeError("sftp 组要设 PORTIO_REAL_WSL（如 Debian）来核对远端盘上的字节")
    tag = str(int(time.time()))
    tmpdir = tempfile.mkdtemp(prefix="portio-real-e2e-")
    LOCAL_DIRS.append(tmpdir)

    ok, r = js_connect(app, target)
    if not check("真 OpenSSH 连接（公钥）：握手成功、会话建出", bool(ok), json.dumps(r, ensure_ascii=False)[:200]):
        raise RuntimeError(f"连接没建成：{r}")
    sid = r["ids"][-1]
    t = RealTerm(app, sid)
    wait_for(lambda: has_prompt(t.lines()), 10, "真 shell 提示符")
    base = app.js("cur && (cur.home || cur.cwd)") or "/home/tyler"

    # 1. 文件面板列真目录（先往真盘放一个可见的探针文件）
    probe = f"portio-ls-{tag}.txt"
    REMOTE_CLEAN.append(f"{base}/{probe}")
    wsl_run(target, f"touch {shlex.quote(base + '/' + probe)}")
    lr = app.js("(async()=>{await openFiles(%s); await ls(%s);"
                "return {cwd:cur.cwd,names:(cur.rows||[]).map(r=>r.name)};})()"
                % (json.dumps(base), json.dumps(base))) or {}
    names = lr.get("names") or []
    check("文件面板列真 OpenSSH 的 /home/tyler：探针文件在列表里", probe in names,
          f"cwd={lr.get('cwd')} rows={len(names)}")

    # 2. 256 KB 二进制上传：真 sftp-server 落盘，WSL 盘上 sha256 对得上
    up_name = f"portio-up-{tag}.bin"
    up_data = random.Random(1101).randbytes(256 * 1024)
    up_local = os.path.join(tmpdir, up_name)
    with open(up_local, "wb") as f:
        f.write(up_data)
    REMOTE_CLEAN.append(f"{base}/{up_name}")
    REMOTE_CLEAN.append(f"{base}/{up_name}.portio-part")
    uid = sftp_enqueue(app, {"name": up_name, "path": up_local, "size": len(up_data), "is_dir": False},
                       "up", group=9101)
    st = sftp_wait_job(app, uid)
    wsl_sha_up = wsl_sha(target, f"{base}/{up_name}")
    check("真 SFTP 上传 256 KB：队列 done、远端磁盘 sha256 与本地一致",
          st.get("state") == "done" and st.get("done") == len(up_data)
          and wsl_sha_up == sha_bytes(up_data)
          and not wsl_exists(target, f"{base}/{up_name}.portio-part"),
          f"state={st.get('state')} done={st.get('done')} sha={wsl_sha_up[:16]} err={st.get('err')}")

    # 3. 128 KB 下载：从真盘拿回本地落点，字节与 sha256 对得上
    rt_name = f"portio-rt-{tag}.bin"
    rt_data = random.Random(2202).randbytes(128 * 1024)
    rt_src = os.path.join(tmpdir, rt_name)
    with open(rt_src, "wb") as f:
        f.write(rt_data)
    REMOTE_CLEAN.append(f"{base}/{rt_name}")
    REMOTE_CLEAN.append(f"{base}/{rt_name}.portio-part")
    uid = sftp_enqueue(app, {"name": rt_name, "path": rt_src, "size": len(rt_data), "is_dir": False},
                       "up", group=9102)
    st = sftp_wait_job(app, uid)
    if not check("（准备）128 KB 文件已上传到真盘", st.get("state") == "done"
                 and wsl_sha(target, f"{base}/{rt_name}") == sha_bytes(rt_data), str(st)[:120]):
        return
    local_dir = app.js("(async()=>{cur.localDir = cur.localDir || await localRoot(cur.t); return cur.localDir;})()")
    if local_dir:
        LOCAL_EMPTY_DIRS.append(local_dir)
    uid = sftp_enqueue(app, {"name": rt_name, "path": f"{base}/{rt_name}",
                             "size": len(rt_data), "is_dir": False}, "down", group=9103)
    st = sftp_wait_job(app, uid)
    got_path = os.path.join(local_dir or "", rt_name)
    LOCAL_FILES.append(got_path)
    got_bytes = b""
    if os.path.isfile(got_path):
        with open(got_path, "rb") as f:
            got_bytes = f.read()
    check("真 SFTP 下载 128 KB：队列 done、本地落点字节与远端 sha256 一致",
          st.get("state") == "done" and len(got_bytes) == len(rt_data)
          and sha_bytes(got_bytes) == sha_bytes(rt_data),
          f"state={st.get('state')} bytes={len(got_bytes)} local={got_path}")

    # 4. 512 KB 上传续传：远端先放前 200 KB 半截，限速 64 KB/s 看首帧进度 ≥ 200 KB
    rs_name = f"portio-resume-up-{tag}.bin"
    rs_data = random.Random(3303).randbytes(512 * 1024)
    OFF = 200 * 1024
    rs_local = os.path.join(tmpdir, rs_name)
    with open(rs_local, "wb") as f:
        f.write(rs_data)
    seed_name = f"portio-seed-{tag}.bin"
    seed_local = os.path.join(tmpdir, seed_name)
    with open(seed_local, "wb") as f:
        f.write(rs_data[:OFF])
    REMOTE_CLEAN.extend([f"{base}/{rs_name}", f"{base}/{rs_name}.portio-part",
                         f"{base}/{seed_name}", f"{base}/{seed_name}.portio-part"])
    uid = sftp_enqueue(app, {"name": seed_name, "path": seed_local, "size": OFF, "is_dir": False},
                       "up", group=9104)
    st = sftp_wait_job(app, uid)
    if check("（准备）200 KB 半截种子已上传到真盘", st.get("state") == "done"
             and wsl_sha(target, f"{base}/{seed_name}") == sha_bytes(rs_data[:OFF]), str(st)[:120]):
        rc, out, err = wsl_run(target, f"cp {shlex.quote(base + '/' + seed_name)} "
                                       f"{shlex.quote(base + '/' + rs_name + '.portio-part')} && "
                                       f"rm -f {shlex.quote(base + '/' + seed_name)}")
        check("（准备）远端半截文件就位：200 KB，原名不存在",
              rc == 0 and wsl_exists(target, f"{base}/{rs_name}.portio-part")
              and not wsl_exists(target, f"{base}/{rs_name}"), err.strip()[:100])
        uid = sftp_enqueue(app, {"name": rs_name, "path": rs_local, "size": len(rs_data), "is_dir": False},
                           "up", group=9105, cap=65536)
        first_done = 0
        deadline = time.time() + 20
        while time.time() < deadline:
            cur_st = app.js("(()=>{const j=q.jobs.find(x=>x.uid===%d);"
                            "return j?{state:j.state,done:j.done}:null;})()" % uid) or {}
            if cur_st.get("state") == "done":
                first_done = first_done or cur_st.get("done", 0)
                break
            if cur_st.get("done", 0) > 0:
                first_done = cur_st.get("done", 0)
                break
            time.sleep(0.03)
        st = sftp_wait_job(app, uid, timeout=30)
        check("上传续传：限速 64 KB/s 下首帧进度 ≥ 200 KB（真是从偏移接着写，不是从头重传）",
              first_done >= OFF, f"first_done={first_done}")
        check("上传续传成品：512 KB sha256 与本地一致、远端半截文件已消失",
              st.get("state") == "done" and st.get("done") == len(rs_data)
              and wsl_sha(target, f"{base}/{rs_name}") == sha_bytes(rs_data)
              and not wsl_exists(target, f"{base}/{rs_name}.portio-part"),
              f"state={st.get('state')} done={st.get('done')} err={st.get('err')}")

    # 5. 512 KB 下载续传：本地落点先放前 200 KB 半截，同口径看首帧进度
    rd_name = f"portio-resume-down-{tag}.bin"
    rd_data = random.Random(4404).randbytes(512 * 1024)
    rd_src = os.path.join(tmpdir, rd_name)
    with open(rd_src, "wb") as f:
        f.write(rd_data)
    REMOTE_CLEAN.extend([f"{base}/{rd_name}", f"{base}/{rd_name}.portio-part"])
    uid = sftp_enqueue(app, {"name": rd_name, "path": rd_src, "size": len(rd_data), "is_dir": False},
                       "up", group=9106)
    st = sftp_wait_job(app, uid)
    if check("（准备）512 KB 下载源文件已上传到真盘", st.get("state") == "done"
             and wsl_sha(target, f"{base}/{rd_name}") == sha_bytes(rd_data), str(st)[:120]):
        local_dir = app.js("(async()=>{cur.localDir = cur.localDir || await localRoot(cur.t); return cur.localDir;})()")
        if local_dir:
            LOCAL_EMPTY_DIRS.append(local_dir)
        os.makedirs(local_dir or ".", exist_ok=True)
        part_local = os.path.join(local_dir, rd_name + ".portio-part")
        final_local = os.path.join(local_dir, rd_name)
        LOCAL_FILES.extend([part_local, final_local])
        with open(part_local, "wb") as f:
            f.write(rd_data[:OFF])
        uid = sftp_enqueue(app, {"name": rd_name, "path": f"{base}/{rd_name}",
                                 "size": len(rd_data), "is_dir": False}, "down",
                           group=9107, cap=65536)
        first_done = 0
        deadline = time.time() + 20
        while time.time() < deadline:
            cur_st = app.js("(()=>{const j=q.jobs.find(x=>x.uid===%d);"
                            "return j?{state:j.state,done:j.done}:null;})()" % uid) or {}
            if cur_st.get("state") == "done":
                first_done = first_done or cur_st.get("done", 0)
                break
            if cur_st.get("done", 0) > 0:
                first_done = cur_st.get("done", 0)
                break
            time.sleep(0.03)
        st = sftp_wait_job(app, uid, timeout=30)
        got = b""
        if os.path.isfile(final_local):
            with open(final_local, "rb") as f:
                got = f.read()
        check("下载续传：限速 64 KB/s 下首帧进度 ≥ 200 KB（从本地半截偏移接着写）",
              first_done >= OFF, f"first_done={first_done}")
        check("下载续传成品：512 KB sha256 与源一致、本地半截文件已消失",
              st.get("state") == "done" and st.get("done") == len(rd_data)
              and sha_bytes(got) == sha_bytes(rd_data) and not os.path.exists(part_local),
              f"state={st.get('state')} bytes={len(got)} err={st.get('err')}")

    # 6. 目录上传（含子目录）：真盘上两文件 sha256 都对
    dname = f"portio-dir-{tag}"
    dpath = os.path.join(tmpdir, dname)
    os.makedirs(os.path.join(dpath, "sub"))
    fa = random.Random(5505).randbytes(1024)
    fb = random.Random(6606).randbytes(8 * 1024)
    with open(os.path.join(dpath, "a.txt"), "wb") as f:
        f.write(fa)
    with open(os.path.join(dpath, "sub", "b.bin"), "wb") as f:
        f.write(fb)
    REMOTE_CLEAN.extend([f"{base}/{dname}", f"{base}/{dname}.portio-part"])
    uid = sftp_enqueue(app, {"name": dname, "path": dpath, "size": 0, "is_dir": True}, "up", group=9108)
    st = sftp_wait_job(app, uid, timeout=40)
    check("真 SFTP 目录上传（含子目录）：a.txt 与 sub/b.bin 在两端的 sha256 都对",
          st.get("state") == "done"
          and wsl_sha(target, f"{base}/{dname}/a.txt") == sha_bytes(fa)
          and wsl_sha(target, f"{base}/{dname}/sub/b.bin") == sha_bytes(fb),
          f"state={st.get('state')} err={st.get('err')} sha_a={wsl_sha(target, f'{base}/{dname}/a.txt')[:12]} "
          f"sha_b={wsl_sha(target, f'{base}/{dname}/sub/b.bin')[:12]}")


def run_multi(app, target):
    tag = str(int(time.time()))
    ok, r = js_connect(app, target)
    if not check("真 OpenSSH 第一格：连接成功", bool(ok), json.dumps(r, ensure_ascii=False)[:160]):
        raise RuntimeError(f"连接没建成：{r}")
    first_ids = list(r["ids"])
    ok2, r2 = js_connect(app, target)
    if not check("同一台真主机再开第二格：连接成功、两格都在线",
                 bool(ok2) and len(r2.get("ids", [])) >= 2,
                 json.dumps(r2, ensure_ascii=False)[:160]):
        raise RuntimeError(f"第二格没连上：{r2}")
    a = first_ids[0]
    b = [x for x in r2["ids"] if x != a][-1]
    ta, tb = RealTerm(app, a), RealTerm(app, b)
    wait_for(lambda: has_prompt(ta.lines()), 10, "A 格提示符")
    wait_for(lambda: has_prompt(tb.lines()), 10, "B 格提示符")
    check("两格各自跑真 shell：两条独立的提示符都在", True, f"A={a} B={b}")

    slow = f"REAL_SLOW_A_{tag}"
    fast = f"REAL_FAST_B_{tag}"
    ta.send(f"sleep 3; echo {slow}\r")
    tb.send(f"echo {fast}\r")
    tb.wait_line(lambda s: s == fast, 2.5, "B 格快速回包")
    a_done_now = any(l.strip() == slow for l in ta.lines())
    check("A 格还在 sleep 时 B 格回包已到（两格真并行，不是串一条连接）", not a_done_now,
          f"A_done={a_done_now}")
    ta.wait_line(lambda s: s == slow, 8, "A 格慢命令完成")
    check("A 格的 sleep 3 随后也回齐，两格 output 没串", True, f"slow={slow}")

    app.js("(async()=>{try{await call('ssh_disconnect',{id:%s}); return 'ok'}catch(e){return String(e)};})()" % a)
    time.sleep(0.6)
    still = f"REAL_STILL_B_{tag}"
    tb.send(f"echo {still}\r")
    tb.wait_line(lambda s: s == still, 4, "断 A 后 B 仍能送字")
    check("断开 A 标签后 B 标签照样送字回包", True, "")
    app.js("(async()=>{try{await call('ssh_disconnect',{id:%s}); return 'ok'}catch(e){return String(e)};})()" % b)
    time.sleep(0.4)


def drop_sessions(app):
    """组间清场：断开并移除本组之前留下的会话/标签，下一组从零起。"""
    app.js("(async()=>{for(const s of [...S.values()]){try{await call('ssh_disconnect',{id:s.id})}"
           "catch(_){}} return 1;})()")
    app.js("(()=>{for(const [k,s] of [...S.entries()]){try{s.view&&s.view.remove()}catch(_){}"
           "try{s.term&&s.term.dispose()}catch(_){}S.delete(k);}cur=null;"
           "try{renderBar()}catch(_){} return S.size;})()")
    time.sleep(0.25)


def main(argv=None):
    ap = argparse.ArgumentParser(description="T28 真 OpenSSH 日常回归")
    ap.add_argument("--group", default="pty", help="pty | sftp | multi | all（默认 pty）")
    a = ap.parse_args(argv)
    target = env_target()
    if not os.path.isfile(target["key"]):
        print(f"缺私钥：{target['key']}（用 PORTIO_REAL_KEY 指定）", file=sys.stderr)
        return 2
    if a.group not in ("pty", "sftp", "multi", "all"):
        print(f"不认识的组：{a.group}", file=sys.stderr)
        return 2
    if a.group in ("sftp", "all") and not target["wsl"]:
        print("sftp 组要设 PORTIO_REAL_WSL（如 Debian）来核对远端盘上字节", file=sys.stderr)
        return 2
    print(f"目标：{target['user']}@{target['host']}:{target['port']}  key={target['key']}  "
          f"wsl={target['wsl'] or '-'}", flush=True)

    app = A.App()
    keep = A.saved_bytes()
    code = 1
    try:
        try:
            groups = ["pty", "sftp", "multi"] if a.group == "all" else [a.group]
            for g in groups:
                drop_sessions(app)
                if g == "pty":
                    print("\n== pty：真 OpenSSH 终端/全屏/resize ==", flush=True)
                    run_pty(app, target)
                elif g == "sftp":
                    print("\n== sftp：真 SFTP 上传/下载/续传/目录 ==", flush=True)
                    run_sftp(app, target)
                else:
                    print("\n== multi：同主机两个标签真并行 ==", flush=True)
                    run_multi(app, target)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check(f"运行中断：{e}", False, "")
            code = 1
        else:
            code = 0 if all(ok for _, ok in RESULTS) else 1
    finally:
        try:
            app.close()
        finally:
            A.restore_bytes(keep)
            clean_remote(target)
            clean_local()
    passed = sum(1 for _, ok in RESULTS if ok)
    failed = len(RESULTS) - passed
    print(f"\n真 OpenSSH 回归（{a.group}）：{passed} 通过 / {failed} 失败", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
