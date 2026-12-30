"""覆盖补条真机取证（A74）：把 `ui-coverage.md` 里六处「条款不全」逐条量出来。

这六处以前的状态是 ⚠：「实现了，但没人说清它在什么状态下该什么样」。
补条款容易，难的是**证明条款说的是界面真做的事**——所以这条脚本每条都真开窗口、真读几何/文字，
不看代码注释自证。

  C1 连接提示条的折叠态：一行 → 展开后长高且按钮变「收起」→ 收起回一行
  C2 视图区只有两格：静态没有第三格的选择器；分屏比例上下夹在 25% / 75%
  C3 菜单定位只认视口：贴着右下角开、窗口矮到 760×520 也要整块可见（≥8px 边距）
  C4 播放条只报取回进度：里面没有 audio/video、唯一按钮是取消；开合跟 pbShow/pbHide 走
  C5 拖放三种态：系统拖入显示落区并写清落点、离开收起、界面内部拖拽不许触发落区
  C6 进度轨三处同高：`--track-h` = 3px，更新条 / 播放条 / 队列行一致
  C7 三档密度行高：紧凑 28 / 标准 32 / 宽松 38（真机读 .files li 的实际高度）
  C8 界面字号三档只放大文字：16 档下正文 16px 而行高仍是 32（结构高度不跟字号走）

跑前把 sessions.json / credentials.json / known_hosts 按跑前字节收回。
退出码 0 = 全过；非 0 = 哪条没过看输出。
"""

import json
import os
import shutil
import re
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import files_e2e as F  # noqa: E402
from ssh_e2e import free_port, saved_bytes, restore_bytes, wait_for  # noqa: E402

# 自己的端口：不与 files_e2e 抢（它自己也跑一遍）
F.PORT = 2234
F.CDP_PORT = 9423
TAKE_SHOTS = True


def css_value(app, sel, prop):
    return app.js(f"(()=>{{const el=document.querySelector({json.dumps(sel)});"
                  f"return el?getComputedStyle(el).getPropertyValue({json.dumps(prop)}).trim():null}})()")


def box(app, sel):
    return app.js(f"(()=>{{const el=document.querySelector({json.dumps(sel)});"
                  "if(!el)return null;const r=el.getBoundingClientRect();"
                  "return {x:r.x,y:r.y,w:r.width,h:r.height,right:r.right,bottom:r.bottom}})()")


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    json_path = ""
    global TAKE_SHOTS
    if "--json" in args:
        json_path = args[args.index("--json") + 1]
    if "--no-shots" in args:
        TAKE_SHOTS = False
        F.TAKE_SHOTS = False
    if not os.path.isfile(F.EXE):
        raise SystemExit(f"没有待测 exe：{F.EXE}")
    for port in (F.PORT, F.CDP_PORT):
        if not free_port(port):
            raise SystemExit(f"{port} 被占用了，先放掉再跑")

    tmp = tempfile.mkdtemp(prefix="portio-cov-")
    root = os.path.join(tmp, "remote")
    os.makedirs(root)
    for i in range(6):
        with open(os.path.join(root, f"c{i}.txt"), "w", encoding="utf-8") as f:
            f.write("x\n")

    # 静态判据：视图区没有第三格的选择器（"三格只在分屏代码里有分支"这句话得能被反证）
    ui_src = ""
    for name in ("index.html", "main.js", os.path.join("skins", "hig.css")):
        with open(os.path.join(ROOT, "ui", name), encoding="utf-8") as f:
            ui_src += f.read()

    k1 = os.path.join(tmp, "host1")
    import paramiko
    paramiko.RSAKey.generate(2048).write_private_key_file(k1)
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
    ck = os.path.join(tmp, "client_ed25519")
    raw = ed25519.Ed25519PrivateKey.generate()
    with open(ck, "wb") as f:
        f.write(raw.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
                                  serialization.NoEncryption()))

    keep = saved_bytes()
    checks = []
    app = None
    server = None

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
        print(("PASS " if ok else "FAIL ") + name + (f" · {detail}" if detail else ""))

    def shot_pair(stem):
        """同一状态出深浅两张：证据图按「一场景一对主题」登记，补一张缺口就补一双。"""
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
        events = []
        # allowed_key 必须是 paramiko 的 key 对象（传 None 会拒认证，会话根本起不来）
        server = F.SshServer(k1, events, paramiko.Ed25519Key(filename=ck), root)
        app = F.App()
        app.js("document.documentElement.dataset.theme='light'")
        app.js(f"connect({{host:'127.0.0.1',port:{F.PORT},user:'demo'}},'',{json.dumps(ck)},false)")
        wait_for(lambda: app.js("(typeof S!=='undefined')?[...S.values()].filter(s=>s.t.host==='127.0.0.1'&&s.id&&s.state!=='closed').length:0"), 30, "会话打开")
        app.js("(async()=>{ await openFiles(); await ls('/'); return cur.rows.length })()")
        wait_for(lambda: app.js("(cur&&cur.rows)?cur.rows.length:0"), 15, "远端列表")

        # C1 提示条折叠态
        app.js("showAlert('主机密钥变了：新旧指纹不一致', {facts:[{k:'SHA256',v:'aa:bb:cc'}],"
               "copy:{value:'aa:bb:cc',label:'复制指纹'}})")
        wait_for(lambda: app.js("document.getElementById('alert').hidden") is False, 5, "提示条出现")
        h1 = box(app, "#alert")["h"]
        btn = app.js("document.getElementById('alert-more-btn').textContent")
        check("C1 折叠态默认一行且按钮写「核对指纹」", h1 >= 30 and btn == "核对指纹", f"h={h1} btn={btn}")
        app.js("document.getElementById('alert-more-btn').click()")
        wait_for(lambda: app.js("document.getElementById('alert-more').hidden") is False, 5, "详情展开")
        h2 = box(app, "#alert")["h"]
        btn2 = app.js("document.getElementById('alert-more-btn').textContent")
        shot_pair("alert-more")
        check("C1 展开后长高且按钮变「收起」", h2 > h1 + 8 and btn2 == "收起", f"h={h2} btn={btn2}")
        app.js("document.getElementById('alert-more-btn').click()")
        wait_for(lambda: app.js("document.getElementById('alert-more').hidden") is True, 5, "详情收起")
        h3 = box(app, "#alert")["h"]
        check("C1 收起回一行", abs(h3 - h1) < 2, f"h={h3}")
        app.js("hideAlert()")

        # C2 视图区只有两格，比例夹在 25%–75%
        three_pane = bool(re.search(r"pane-c|pane-c-|\.views[^\n]*pane-3", ui_src))
        lo = app.js("(()=>{const v=splitSetRatio(0.05,false);return v})()")
        hi = app.js("(()=>{const v=splitSetRatio(0.95,false);return v})()")
        app.js("splitSetRatio(0.5,false)")
        check("C2 界面里没有第三格的选择器", not three_pane, f"found={three_pane}")
        check("C2 分屏比例夹在 25%–75%", abs(lo - 0.25) < 1e-9 and abs(hi - 0.75) < 1e-9, f"lo={lo} hi={hi}")

        # C3 菜单定位只认视口（矮窗也要整块可见）
        app.js("(()=>{const r=(cur.rows||[]).find(x=>x.name==='c0.txt');ctxOpen(window.innerWidth-4, window.innerHeight-4, r, 'remote')})()")
        wait_for(lambda: app.js("!document.getElementById('ctxmenu').hidden"), 5, "菜单打开")
        r1 = box(app, "#ctxmenu")
        vw = app.js("window.innerWidth")
        vh = app.js("window.innerHeight")
        inside = r1["x"] >= 8 and r1["y"] >= 8 and r1["right"] <= vw - 8 + 0.5 and r1["bottom"] <= vh - 8 + 0.5
        check("C3 贴右下角打开也在视口内（≥8px）", inside, f"rect={r1} vp={vw}x{vh}")
        app.js("ctxClose()")
        app.js("document.documentElement.style.setProperty('--x','0')")
        app.cdp.call("Emulation.setDeviceMetricsOverride",
                     {"width": 760, "height": 520, "deviceScaleFactor": 1, "mobile": False})
        wait_for(lambda: app.js("window.innerHeight") == 520, 5, "矮窗生效")
        app.js("(()=>{const r=(cur.rows||[]).find(x=>x.name==='c1.txt');ctxOpen(700, 480, r, 'remote')})()")
        wait_for(lambda: app.js("!document.getElementById('ctxmenu').hidden"), 5, "矮窗菜单打开")
        r2 = box(app, "#ctxmenu")
        inside2 = r2["y"] >= 8 and r2["bottom"] <= 520 - 8 + 0.5 and r2["right"] <= 760 - 8 + 0.5
        shot_pair("menu-short")
        check("C3 760×520 矮窗下菜单整块可见", inside2, f"rect={r2}")
        app.js("ctxClose()")
        app.cdp.call("Emulation.clearDeviceMetricsOverride")

        # C4 播放条只报取回进度
        inner = app.js("document.getElementById('playbar').innerHTML")
        has_media = ("<audio" in (inner or "")) or ("<video" in (inner or ""))
        btns = app.js("[...document.querySelectorAll('#playbar button')].map(b=>b.textContent.trim())")
        app.js("pbShow('big.iso')")
        shown = app.js("document.getElementById('playbar').hidden") is False
        app.js("pbSet(42)")
        pct = app.js("document.getElementById('pb-pct').textContent")
        app.js("pbHide()")
        hidden = app.js("document.getElementById('playbar').hidden") is True
        check("C4 播放条里没有播放器、只有取消", (not has_media) and btns == ["取消"], f"media={has_media} btns={btns}")
        check("C4 开合与进度都跟取回走", shown and hidden and pct == "42%", f"pct={pct}")

        # C5 拖放三种态 + 自身落点
        app.js("dropStage()")
        wait_for(lambda: app.js("document.getElementById('drop').hidden") is False, 5, "落区出现")
        to = app.js("document.getElementById('drop-to').textContent")
        what = app.js("document.getElementById('drop-what').textContent")
        shot_pair("drop")
        app.js("dropClear()")
        hidden_drop = app.js("document.getElementById('drop').hidden") is True
        # 界面内部拖拽（标签栏 DOM drag）不许把落区带出来
        app.js("(()=>{const tab=document.querySelector('#tabs .tab')||document.getElementById('tabs');"
               "if(!tab)return 'no-tab';"
               "const ev=new Event('dragover',{bubbles:true});"
               "ev.dataTransfer={types:['text/plain'],dropEffect:'none',effectAllowed:'move'};"
               "tab.dispatchEvent(ev);return document.getElementById('drop').hidden})()")
        inner_drag = app.js("document.getElementById('drop').hidden")
        check("C5 系统拖入显示落区并写清落点", "/" in (to or "") and "上传" in (what or ""), f"to={to} what={what}")
        check("C5 离开后落区收起", hidden_drop, f"hidden={hidden_drop}")
        check("C5 界面内部拖拽不触发落区", inner_drag is True, f"hidden={inner_drag}")

        # C6 进度轨三处同高
        track_h = css_value(app, ":root", "--track-h")
        up_h = css_value(app, ".updbar-track", "height")
        pb_h = css_value(app, ".pb-track", "height")
        q_h = app.js("(()=>{const s=document.createElement('span');s.className='q-bar';"
                     "s.innerHTML='<i style=\"width:10%\"></i>';document.body.append(s);"
                     "const h=getComputedStyle(s).height;s.remove();return h})()")
        check("C6 三个进度轨高度一致且等于 --track-h",
              track_h == "3px" and up_h == "3px" and pb_h == "3px" and q_h == "3px",
              f"token={track_h} upd={up_h} pb={pb_h} q={q_h}")

        # C7 三档密度行高（真机读 .files li）
        def row_h():
            return app.js("(()=>{const li=document.querySelector('.files li');"
                          "return li?Math.round(li.getBoundingClientRect().height):null})()")
        app.js("document.documentElement.dataset.density='normal'")
        h_normal = row_h()
        app.js("document.documentElement.dataset.density='compact'")
        h_compact = row_h()
        app.js("document.documentElement.dataset.density='loose'")
        h_loose = row_h()
        app.js("document.documentElement.dataset.density='normal'")
        check("C7 三档行高 28 / 32 / 38", (h_compact, h_normal, h_loose) == (28, 32, 38),
              f"compact={h_compact} normal={h_normal} loose={h_loose}")

        # C8 字号三档只放大文字，不动结构高度
        app.js("document.documentElement.dataset.uiSize='16'")
        body_fs = css_value(app, "body", "font-size")
        h16 = row_h()
        app.js("document.documentElement.dataset.uiSize='13'")
        body_fs13 = css_value(app, "body", "font-size")
        app.js("document.documentElement.dataset.uiSize='14'")
        check("C8 字号档放大正文（13 / 16 两档）", body_fs == "16px" and body_fs13 == "13px",
              f"16={body_fs} 13={body_fs13}")
        check("C8 字号档不动行高", h16 == 32, f"row={h16}")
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
