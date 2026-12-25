"""Alpha4 真链路端到端：G6 同步 / 双向合并 / 守护上传 + G7 分屏。

判据都落在服务端磁盘与真实布局上，不看界面自己说成功：
  - 分屏：两栏同时有 offsetWidth，宽度之和约等于画布，活动栏只有一栏；终端 cols 真的变小；
  - 同步：计划里的 new / update / conflict 与服务端文件时间对得上，跑完按磁盘字节核对；
    单向默认不碰较新的目标端，勾覆盖才写；双向只在一边有的各走一边，两边都改过的按较新走；
  - 取消：限速下中途点取消，服务端文件必须不足整份；
  - 守护上传：开之后新改的文件自动上传，删除不动；停掉后 running=false。

起真 SSH/SFTP 服务端（复用 alpha3_e2e 的 SshServer / DemoIface），产品连上去，
动作全走界面函数（toggleSplit / openSync / syScan / syApply / syCancelRun / syWatchToggle）。
跑完收回 sessions.json / credentials.json / known_hosts，退出码 0 = 全过。
"""

import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import alpha3_e2e as a3  # noqa: E402
from ssh_e2e import free_port, register_test_ports, wait_for  # noqa: E402

# 端口不与 alpha3 撞：两个脚本可以先后跑，不用等 TIME_WAIT
PORT = 2235
CDP_PORT = 9416
ECHO_PORT = 2236
a3.PORT = PORT
a3.CDP_PORT = CDP_PORT
a3.ECHO_PORT = ECHO_PORT
# 2235 / 2236 必须进回环测试口名单：这个脚本跑挂一次会把那一轮的密钥留在 known_hosts 里，
# 下一轮现生成的新密钥就被判「这台机器指纹变了」——2026-12-24 A67 在 RC 里红了两回，
# 直跑也红，根因就是 2235 没登记（名单里只有 alpha3 那批 2225–2231）。
register_test_ports(PORT, ECHO_PORT)

MB = 1024 * 1024


def write(path, data, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "wb" if isinstance(data, bytes) else "w"
    kw = {} if isinstance(data, bytes) else {"encoding": "utf-8", "newline": "\n"}
    with open(path, mode, **kw) as f:
        f.write(data)
    if mtime:
        os.utime(path, (mtime, mtime))


def read(path):
    with open(path, "rb") as f:
        return f.read()


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    json_path = args[args.index("--json") + 1] if "--json" in args else ""
    if "--no-shots" in args:
        a3.TAKE_SHOTS = False   # shot() 读的是 alpha3_e2e 的模块全局
    if not os.path.isfile(a3.EXE):
        raise SystemExit(f"没有待测 exe：{a3.EXE}")
    for port in (PORT, CDP_PORT, ECHO_PORT):
        if not free_port(port):
            raise SystemExit(f"{port} 被占用了，先放掉再跑")

    tmp = tempfile.mkdtemp(prefix="portio-a4-")
    root = os.path.join(tmp, "sftp-root")
    ldir = os.path.join(tmp, "local")
    lwatch = os.path.join(tmp, "watch-local")
    rdir = os.path.join(root, "sync", "remote")
    os.makedirs(ldir)
    os.makedirs(lwatch)
    os.makedirs(rdir)
    os.makedirs(os.path.join(ldir, "sub"))
    os.makedirs(os.path.join(rdir, "sub2"))

    now = time.time()
    old = now - 3600
    # 单向上传：新增 / 更新 / 冲突（远端较新）/ 子目录
    write(os.path.join(ldir, "new.txt"), "local-new\n", now)
    write(os.path.join(ldir, "upd.txt"), "local-updated-v2\n", now)
    write(os.path.join(ldir, "conflict.txt"), "local-older\n", old - 600)
    write(os.path.join(ldir, "sub", "deep.txt"), "deep-local\n", now)
    write(os.path.join(rdir, "upd.txt"), "remote-old\n", old)
    write(os.path.join(rdir, "conflict.txt"), "remote-newer\n", now)
    write(os.path.join(rdir, "remote-only.txt"), "remote-only\n", now)
    write(os.path.join(rdir, "sub2", "r.txt"), "remote-sub\n", now)

    k1 = os.path.join(tmp, "host1")
    ck = os.path.join(tmp, "client_ed25519")
    a3.paramiko.RSAKey.generate(2048).write_private_key_file(k1)
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    raw = ed25519.Ed25519PrivateKey.generate()
    with open(ck, "wb") as f:
        f.write(raw.private_bytes(serialization.Encoding.PEM,
                                  serialization.PrivateFormat.OpenSSH,
                                  serialization.NoEncryption()))
    cli_key = a3.paramiko.Ed25519Key(filename=ck)

    keep = a3.saved_bytes()
    checks = []
    server = None
    app = None

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
        print(("PASS " if ok else "FAIL ") + name + (f" · {detail}" if detail else ""))

    def js(expr):
        return app.js(expr)

    try:
        # 端口必须显式传：`a3.SshServer` 的 `port=PORT` 默认值在定义时就绑定了 alpha3 的 2225，
        # 光改模块常量（L33 `a3.PORT = PORT`）骗不到默认参数——服务端起在 2225、客户端连 2235，
        # 于是「两台会话」30s 等不到，脚本静默烂了半个多月（图片物料停在 12-07）。
        server = a3.SshServer(k1, [], cli_key, root, ECHO_PORT, PORT)
        app = a3.App()
        url = json.dumps(ck)
        for _ in range(2):
            js(f"connect({{host:'127.0.0.1',port:{PORT},user:'demo'}},'',{url},false)")
        wait_for(lambda: js("S.size"), 30, "两台会话")
        wait_for(lambda: js("cur && cur.state !== 'closed'"), 20, "会话就绪")
        js("document.documentElement.dataset.theme='light'")
        js("openFiles()")
        wait_for(lambda: js("cur.rows && cur.rows.length > 0"), 15, "远端列表")

        # ---------- G7 分屏 ----------
        print("G7 分屏")
        cols_before = js("cur.term.cols")
        layout = js("""(() => {
          toggleSplit();
          const stageEl = document.getElementById('views');
          const stage = stageEl.getBoundingClientRect();
          const panes = [...document.querySelectorAll('#views .view.pane-a, #views .view.pane-b')];
          return {
            on: splitLive(),
            n: panes.length,
            stage: Math.round(stage.width),
            gap: parseFloat(getComputedStyle(stageEl).columnGap) || 0,
            stagePad: [parseFloat(getComputedStyle(stageEl).paddingLeft) || 0,
                       parseFloat(getComputedStyle(stageEl).paddingRight) || 0],
            paneBox: panes.map(v => {
              const cs = getComputedStyle(v), r = v.getBoundingClientRect();
              return {ml: parseFloat(cs.marginLeft) || 0, mr: parseFloat(cs.marginRight) || 0,
                      bl: parseFloat(cs.borderLeftWidth) || 0, br: parseFloat(cs.borderRightWidth) || 0,
                      l: Math.round(r.left), w: Math.round(r.width)};
            }),
            widths: panes.map(v => Math.round(v.offsetWidth)),
            visible: panes.filter(v => v.offsetWidth > 0 && v.offsetHeight > 0).length,
            active: panes.filter(v => v.classList.contains('active')).length,
            cols: [...S.values()].map(s => s.term.cols),
          };
        })()""")
        check("分屏开启：两栏都可见", layout["on"] and layout["visible"] == 2,
              f"panes={layout['n']} visible={layout['visible']}")
        # 「各占一半」按舞台宽扣掉**真实栏间空隙**再对半分：两栏之间有一条缝（实测 9px），
        # 硬拿舞台宽除 2 会把那条缝判成「没占满」（586+586 vs 1180）。空隙从两栏的 left 差量，
        # 不读 columnGap——这里不是 grid/flex gap，读了是 0。
        boxes = layout["paneBox"]
        gap_px = (boxes[1]["l"] - (boxes[0]["l"] + boxes[0]["w"])) if len(boxes) == 2 else 0
        half = (layout["stage"] - gap_px) / 2
        check("两栏各占一半（等宽、扣掉栏间那条缝正好铺满）",
              abs(boxes[0]["w"] - boxes[1]["w"]) <= 2
              and abs(min(layout["widths"]) - half) <= 3
              and layout["stage"] - (boxes[1]["l"] + boxes[1]["w"]) <= 2,
              f"{layout['widths']} 缝 {gap_px} / stage {layout['stage']}（每栏应 {half:.0f}）")
        check("活动栏只有一栏", layout["active"] == 1, f"active={layout['active']}")
        check("分屏后终端列数变小", min(layout["cols"]) < cols_before,
              f"cols {cols_before} → {layout['cols']}")
        # 点另一栏：活动会话切过去，分屏不散
        switched = js("""(() => {
          const other = [...S.values()].find(s => s !== cur);
          setActive(other);
          return {
            cur: cur.id === other.id,
            on: splitLive(),
            active: [...document.querySelectorAll('#views .view.active')].length,
          };
        })()""")
        check("点另一栏切活动会话，分屏不散",
              switched["cur"] and switched["on"] and switched["active"] == 1, str(switched))
        # Ctrl+\ 退出，再开回来留截图
        toggled = js("""(() => {
          window.dispatchEvent(new KeyboardEvent('keydown', {key: '\\\\', ctrlKey: true, bubbles: true}));
          return splitLive();
        })()""")
        check("Ctrl+\\ 退出分屏", toggled is False, f"splitLive={toggled}")
        js("toggleSplit()")
        # 截图用：关掉文件抽屉，两台终端各写一段典型画面（布局证据在 checks 里，不靠这段文字）
        js("closeFiles()")
        js(r"""(() => {
          const a = S.get(split.a), b = S.get(split.b);
          if (a) a.term.write("Last login: Mon Dec  7 09:12:44 2026 from 10.0.8.1\r\nroot@prod-gz-a:~# systemctl status nginx --no-pager\r\n\r\n\u25cf nginx.service - A high performance web server\r\n     Active: active (running) since Fri 2026-12-04 21:10:02 CST; 2 days ago\r\nroot@prod-gz-a:~# ");
          if (b) b.term.write("Last login: Mon Dec  7 09:13:02 2026 from 10.0.8.1\r\ndeploy@web-01:~$ docker ps\r\nNAMES    STATUS\r\napi      Up 12 days (healthy)\r\nworker   Up 12 days\r\ndeploy@web-01:~$ ");
        })()""")
        time.sleep(0.8)
        app.shot("alpha4-split-light.png")
        js("document.documentElement.dataset.theme='dark'")
        time.sleep(0.3)
        app.shot("alpha4-split-dark.png")
        js("document.documentElement.dataset.theme='light'")

        # ---------- F7 远端移动 ----------
        print("F7 远端移动：rename / 跨盘退路 / 已存在")
        write(os.path.join(rdir, "move-src.txt"), "move-me\n", now)
        os.makedirs(os.path.join(rdir, "move-dst"), exist_ok=True)
        write(os.path.join(rdir, "movetree", "a.txt"), "a\n", now)
        write(os.path.join(rdir, "movetree", "deep", "b.txt"), "b\n", now)

        def move_call(frm, to, copy=False):
            """走界面自己的 invoke 封装，返回 {kind,reason,files} 或 {err}。"""
            return js(f"""(async () => {{
              try {{
                const r = await call('sftp_move', {{id: cur.id, from: {json.dumps(frm)},
                  to: {json.dumps(to)}, copyFallback: {'true' if copy else 'false'}}});
                return {{kind: r.kind, reason: r.reason, files: r.files}};
              }} catch (e) {{ return {{err: String(e)}}; }}
            }})()""")

        keys = js("ctxItems({name:'move-src.txt', path:'/sync/remote/move-src.txt', is_dir:false}, 'remote').map(i => i.k)")
        check("右键菜单有「移动到…」", "move" in (keys or []), str(keys))
        # 列表得先列到这一层：`cur.rows` 还停在上一轮的目录，找不到这一项就点不出弹窗
        js("(async () => { await ls('/sync/remote'); })()")
        wait_for(lambda: js("(cur.rows || []).some(r => r.name === 'move-src.txt')"), 15, "列表含移动源")
        dlg = js("""(() => {
          const f = cur.rows.find(r => r.name === 'move-src.txt');
          doMove(f);
          const out = {title: document.getElementById('name-title').textContent,
                       label: document.getElementById('name-label').textContent,
                       val: document.getElementById('name-input').value,
                       where: document.getElementById('name-where').textContent};
          closeName();
          return out;
        })()""")
        check("移动弹窗默认填当前目录、只问目标目录",
              dlg["val"] == "/sync/remote" and dlg["label"] == "目标目录"
              and "移动" in dlg["title"], str(dlg))

        m1 = move_call("/sync/remote/move-src.txt", "/sync/remote/move-dst/move-src.txt")
        check("文件移动走服务端 rename", m1.get("kind") == "moved", str(m1))
        check("移动后源消失、目标字节一致",
              not os.path.isfile(os.path.join(rdir, "move-src.txt"))
              and read(os.path.join(rdir, "move-dst", "move-src.txt")) == b"move-me\n")

        m2 = move_call("/sync/remote/movetree", "/sync/remote/move-dst/movetree")
        check("目录连子目录一起移动",
              m2.get("kind") == "moved" and not os.path.isdir(os.path.join(rdir, "movetree"))
              and read(os.path.join(rdir, "move-dst", "movetree", "deep", "b.txt")) == b"b\n",
              str(m2))

        m3 = move_call("/sync/remote/move-dst/move-src.txt", "/sync/remote/no-such/x.txt")
        check("目标目录不存在时直说、源不动",
              "不存在" in (m3.get("err") or "")
              and os.path.isfile(os.path.join(rdir, "move-dst", "move-src.txt")), str(m3))

        m4 = move_call("/sync/remote/move-dst/move-src.txt", "/sync/remote/move-dst/move-src.txt")
        check("源与目标同一路径时拒绝", "同一个路径" in (m4.get("err") or ""), str(m4))

        # 跨盘那条退路：同盘 rename 不会失败，用测试口跳过 rename 直取「复制后删」分支
        write(os.path.join(rdir, "copysrc", "one.txt"), "one\n", now)
        write(os.path.join(rdir, "copysrc", "sub", "two.txt"), "two\n", now)
        os.makedirs(os.path.join(rdir, "copydst"), exist_ok=True)
        js("call('test_move_force_copy', {on: true})")
        m5 = move_call("/sync/remote/copysrc", "/sync/remote/copydst/copysrc", copy=True)
        js("call('test_move_force_copy', {on: false})")
        check("跨盘退路：复制后删，字节一致、源已删、文件数如实",
              m5.get("kind") == "copied" and m5.get("files") == 2
              and read(os.path.join(rdir, "copydst", "copysrc", "sub", "two.txt")) == b"two\n"
              and not os.path.isdir(os.path.join(rdir, "copysrc")), str(m5))

        # 目标已存在时不合并：先报出来，源保持原样
        write(os.path.join(rdir, "clash-src.txt"), "src\n", now)
        write(os.path.join(rdir, "move-dst", "clash-src.txt"), "taken\n", now)
        js("call('test_move_force_copy', {on: true})")
        m6 = move_call("/sync/remote/clash-src.txt", "/sync/remote/move-dst/clash-src.txt", copy=True)
        js("call('test_move_force_copy', {on: false})")
        check("目标已存在时不合并、源保持原样",
              "已经存在" in (m6.get("err") or "")
              and read(os.path.join(rdir, "move-dst", "clash-src.txt")) == b"taken\n"
              and read(os.path.join(rdir, "clash-src.txt")) == b"src\n", str(m6))

        # ---------- G6 单向上传 ----------
        print("G6 单向上传：计划 / 冲突 / 覆盖")
        lq = json.dumps(ldir.replace("\\", "/"))
        rq = json.dumps("/sync/remote")
        plan = js(f"""(async () => {{
          openSync();
          document.getElementById('sy-local').value = {lq};
          document.getElementById('sy-remote').value = {rq};
          sy.dir = 'up'; paintSyDir();
          await syScan();
          return {{
            total: syPlanTotal(sy.plan),
            files: sy.plan.copy_files,
            dirs: sy.plan.mkdirs,
            conflicts: sy.plan.conflicts,
            rows: sy.plan.entries.filter(e => e.status !== 'same').map(e => [e.rel, e.status, e.action]),
          }};
        }})()""")
        rows = {r[0]: (r[1], r[2]) for r in plan["rows"]}
        check("计划认出新文件", rows.get("new.txt", ("", ""))[1] == "up", str(rows.get("new.txt")))
        check("计划认出更新", rows.get("upd.txt", ("", ""))[0] == "update", str(rows.get("upd.txt")))
        check("远端较新记为冲突且不动作",
              rows.get("conflict.txt", ("", "")) == ("conflict", ""), str(rows.get("conflict.txt")))
        check("子目录按层建", rows.get("sub", ("", ""))[0] in ("mkdir", "same"), str(rows.get("sub")))
        app.shot("alpha4-sync-plan-light.png")
        js("syApply()")
        wait_for(lambda: js("sy.busy === false"), 40, "上传同步收口")
        check("新文件落到服务端", read(os.path.join(rdir, "new.txt")) == b"local-new\n")
        check("更新文件内容已换", read(os.path.join(rdir, "upd.txt")) == b"local-updated-v2\n")
        check("默认不覆盖较新目标端",
              read(os.path.join(rdir, "conflict.txt")) == b"remote-newer\n")
        check("子目录文件也到位", read(os.path.join(rdir, "sub", "deep.txt")) == b"deep-local\n")

        js("document.getElementById('sy-over').checked = true; syScan()")
        wait_for(lambda: js("sy.busy === false && sy.plan && !sy.plan.entries.some(e => e.rel === 'conflict.txt' && e.status === 'conflict')"), 20, "覆盖计划")
        js("syApply()")
        wait_for(lambda: js("sy.busy === false"), 40, "覆盖同步收口")
        check("勾覆盖后较新目标端被替换",
              read(os.path.join(rdir, "conflict.txt")) == b"local-older\n")

        # ---------- G6 单向下载 ----------
        print("G6 单向下载")
        js("""(() => {
          document.getElementById('sy-over').checked = false;
          sy.dir = 'down'; paintSyDir();
          sy.plan = null; document.getElementById('sy-apply').disabled = true;
        })()""")
        js("syScan()")
        wait_for(lambda: js("sy.busy === false && sy.plan"), 20, "下载计划")
        down_rows = js("sy.plan.entries.filter(e => e.status !== 'same').map(e => [e.rel, e.status, e.action])")
        check("下载计划把远端独有的记为 new/down",
              ["remote-only.txt", "new", "down"] in down_rows, str(down_rows[:6]))
        js("syApply()")
        wait_for(lambda: js("sy.busy === false"), 40, "下载同步收口")
        check("远端独有文件落到本机",
              os.path.isfile(os.path.join(ldir, "remote-only.txt"))
              and read(os.path.join(ldir, "remote-only.txt")) == b"remote-only\n")

        # ---------- G6 双向合并 ----------
        print("G6 双向合并：两边都改过的按较新走")
        write(os.path.join(ldir, "both-local.txt"), "both-local\n", now)
        write(os.path.join(rdir, "both-remote.txt"), "both-remote\n", now)
        write(os.path.join(ldir, "both.txt"), "both-newer-local\n", now)
        write(os.path.join(rdir, "both.txt"), "both-older-remote\n", old)
        js("""(() => {
          sy.dir = 'both'; paintSyDir();
          sy.plan = null; document.getElementById('sy-apply').disabled = true;
        })()""")
        js("syScan()")
        wait_for(lambda: js("sy.busy === false && sy.plan"), 20, "双向计划")
        both_rows = js("sy.plan.entries.filter(e => e.status !== 'same').map(e => [e.rel, e.status, e.action])")
        check("双向计划一边一项：本机独有上行，远端独有下行",
              ["both-local.txt", "new", "up"] in both_rows and ["both-remote.txt", "new", "down"] in both_rows,
              str(both_rows[:8]))
        check("两边都有的按较新给 action",
              any(r[0] == "both.txt" and r[2] in ("up", "down") for r in both_rows),
              str([r for r in both_rows if r[0] == "both.txt"]))
        js("syApply()")
        wait_for(lambda: js("sy.busy === false"), 40, "双向同步收口")
        check("本机独有文件已上传", read(os.path.join(rdir, "both-local.txt")) == b"both-local\n")
        check("远端独有文件已下载",
              read(os.path.join(ldir, "both-remote.txt")) == b"both-remote\n")
        check("较新的一边赢", read(os.path.join(rdir, "both.txt")) == b"both-newer-local\n")

        # ---------- G6 取消 ----------
        print("G6 取消：当前文件传完就停")
        big = os.path.join(ldir, "big.bin")
        write(big, os.urandom(6 * MB), now)
        js("q.rate = 1048576; qApplyRate()")
        js("""(() => {
          sy.dir = 'up'; paintSyDir();
          document.getElementById('sy-over').checked = false;
          sy.plan = null; document.getElementById('sy-apply').disabled = true;
        })()""")
        js("syScan()")
        wait_for(lambda: js("sy.busy === false && sy.plan"), 20, "取消前计划")
        # 不能 await：awaitPromise 会一直等到整份传完，那就没得取消了
        js("syApply(); 'started'")
        wait_for(lambda: js("sy.busy === true"), 10, "同步开始跑")
        wait_for(lambda: js("(document.getElementById('sy-fill').style.width || '0%') !== '0%'"), 20, "出现进度")
        js("syCancelRun()")
        wait_for(lambda: js("sy.busy === false"), 30, "取消收口")
        cancelled = js("document.getElementById('sy-sum').textContent")
        rbig = os.path.join(rdir, "big.bin")
        size_done = os.path.getsize(rbig) if os.path.isfile(rbig) else 0
        check("取消后界面如实说已取消", "已取消" in (cancelled or ""), cancelled)
        check("取消后服务端文件不足整份", size_done < 6 * MB, f"{size_done} / {6 * MB}")
        js("q.rate = 0; qApplyRate()")

        # ---------- G6 守护上传 ----------
        print("G6 守护上传：开之后新改的才传")
        write(os.path.join(lwatch, "seed.txt"), "seed\n", now)
        rwatch = os.path.join(root, "sync", "watch")
        os.makedirs(rwatch)
        wstate = js(f"""(async () => {{
          document.getElementById('sy-local').value = {json.dumps(lwatch.replace("\\", "/"))};
          document.getElementById('sy-remote').value = {json.dumps("/sync/watch")};
          sy.dir = 'up'; paintSyDir();
          await syWatchToggle();
          return {{ running: cur.watch.running, msg: cur.watch.message }};
        }})()""")
        check("守护上传立即返回并进入运行态", wstate["running"] is True, str(wstate))
        # 基线是「开之后又变了」的对照；等两轮扫描（3s）再看老文件有没有被误传
        time.sleep(3.2)
        check("基线建立前不重复上传已有文件", not os.path.isfile(os.path.join(rwatch, "seed.txt")))
        write(os.path.join(lwatch, "fresh.txt"), "fresh-content\n", time.time())
        st = {}
        for _ in range(20):
            st = js("cur.watch") or {}
            if (st.get("uploaded") or 0) >= 1:
                break
            time.sleep(1)
        print("   watch status:", st)
        print("   remote watch dir:", os.listdir(rwatch) if os.path.isdir(rwatch) else "缺失")
        check("新改文件自动上传",
              os.path.isfile(os.path.join(rwatch, "fresh.txt"))
              and read(os.path.join(rwatch, "fresh.txt")) == b"fresh-content\n")
        js("document.documentElement.dataset.theme='dark'")
        # 截图用：把上一轮取消留下的计划清掉，让画面只讲守护上传这一件事
        js("""(() => {
          sy.plan = null;
          document.getElementById('sy-sum').textContent = '尚未扫描';
          document.getElementById('sy-count').textContent = '';
          document.getElementById('sy-list').textContent = '';
          document.getElementById('sy-bar').hidden = true;
          document.getElementById('sy-apply').disabled = true;
          document.getElementById('sy-apply').textContent = '开始同步';
        })()""")
        js("paintWatch(cur)")
        time.sleep(0.4)
        app.shot("alpha4-sync-watch-dark.png")
        js("document.documentElement.dataset.theme='light'")
        stopped = js("(async () => { await syWatchToggle(); return {running: cur.watch.running, stopping: cur.watch.stopping, msg: cur.watch.message}; })()")
        wait_for(lambda: js("cur.watch.running === false"), 20, "守护上传停止")
        check("停止后 running=false", stopped["running"] is False or js("cur.watch.running === false"),
              str(stopped))

        # ---------- 汇总 ----------
        passed = sum(1 for _, ok, _ in checks if ok)
        print(f"\n{passed}/{len(checks)} 通过")
        for name, ok, detail in checks:
            if not ok:
                print(f"FAILED {name} · {detail}")
        if json_path:
            # 与 alpha3_e2e 同一个 JSON 形状：rc.py 的 A67 直接读它。
            payload = {"passed": passed, "total": len(checks),
                       "checks": [{"name": n, "ok": bool(ok), "detail": d, "group": "a4"}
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
        if server:
            server.close()
        a3.restore_bytes(keep)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
