"""队列速率的证据图（能力线：行内速率 / 剩余时间 / 平均 / 头部合计 / 双向同时在跑）：行内实时速率 + 剩余时间、完成后平均速率、头部合计、上传下载同时在跑。

复用 alpha3_e2e 的测试台（SshServer + App + connect），但不动 docs/shots 清单，
截图落在 C:\\ProgramData\\queue-shots\\，由交付环节自己上传回核。

用法：python scripts/queue_shots.py（先在 target/release 有产物）
"""
import os, shutil, sys, time, json, tempfile, base64

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import alpha3_e2e as E  # noqa: E402

import paramiko  # noqa: E402

OUT = r"C:\ProgramData\queue-shots"
os.makedirs(OUT, exist_ok=True)
MB = 1024 * 1024


def save(app, name, w=1180, h=690):
    app.cdp.call("Emulation.setDeviceMetricsOverride",
                 {"width": w, "height": h, "deviceScaleFactor": 2, "mobile": False})
    app.js("document.activeElement && document.activeElement.blur()")
    time.sleep(0.35)
    data = base64.b64decode(app.cdp.call("Page.captureScreenshot", {"format": "png"})["data"])
    p = os.path.join(OUT, name)
    with open(p, "wb") as f:
        f.write(data)
    print("shot", p, len(data), "B")
    return len(data)


tmp = tempfile.mkdtemp(prefix="portio-qshot-")
root = os.path.join(tmp, "remote")
ldir = os.path.join(tmp, "local")
os.makedirs(root)
os.makedirs(ldir)
with open(os.path.join(root, "r4.bin"), "wb") as f:
    f.write(os.urandom(4 * MB))
for n in ("c1.bin", "c2.bin", "c3.bin"):
    with open(os.path.join(ldir, n), "wb") as f:
        f.write(os.urandom(4 * MB))

k1 = os.path.join(tmp, "host1")
ck = os.path.join(tmp, "client_ed25519")
paramiko.RSAKey.generate(2048).write_private_key_file(k1)
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

with open(ck, "wb") as f:
    f.write(ed25519.Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
        serialization.NoEncryption()))
cli_key = paramiko.Ed25519Key(filename=ck)

# 上一轮假服务器的主机密钥每轮都是新的：留着的指纹会把连接拦在「主机密钥变了」上。
# 起跑前摘掉这一行，跑完原样写回（产品数据净变化为零）。
kh_path = os.path.join(E.APP_DATA, "known_hosts")
kh_old = None
if os.path.isfile(kh_path):
    with open(kh_path, "rb") as f:
        kh_old = f.read()
    rows = [x for x in kh_old.split(b"\n") if b"127.0.0.1:2225" not in x]
    with open(kh_path, "wb") as f:
        f.write(b"\n".join(rows))

server = None
app = None
try:
    events = []
    server = E.SshServer(k1, events, cli_key, root, E.ECHO_PORT)
    app = E.App()
    app.js("applySettings(Object.assign(readSettings(),{theme:'light'}))")
    time.sleep(0.6)
    app.js(f"connect({{host:'127.0.0.1',port:{E.PORT},user:'demo'}},'',{json.dumps(ck)},false)")
    E.wait_for(lambda: app.js("(typeof S!=='undefined')?[...S.values()].filter(s=>s.id&&s.state!=='closed').length:0"),
               30, "会话打开")
    time.sleep(1.2)

    # 会话合计 1 MB/s + 两个并发位：行内速率、剩余时间、头部合计都读得出来
    app.js("qClearDone(); q.paused=false; q.stopAll=false; q.rate=1048576; qApplyRate();"
           " qSetConc(2); openQueue(); 'ok'")
    time.sleep(0.5)

    rows = [{"name": n, "path": os.path.join(ldir, n), "is_dir": False,
             "size": os.path.getsize(os.path.join(ldir, n))}
            for n in ("c1.bin", "c2.bin", "c3.bin")]
    app.js(f"uploadMany({json.dumps(rows)})")
    time.sleep(0.4)
    # 下载落点必须自己指到干净的临时目录：默认落点是 Downloads\Portio\<主机>，
    # 上一轮留下的同名文件会让应用弹「是否覆盖」，模态框一挂，CDP 就整段超时。
    dl = os.path.join(tmp, "dl")
    os.makedirs(dl, exist_ok=True)
    app.js(f"cur.localDir = {json.dumps(dl)}; 'ok'")
    app.js(f"downloadMany([{{name:'r4.bin',path:'/r4.bin',size:{4 * MB},is_dir:false}}]); 'ok'")

    # 等「上传一条 + 下载一条」同时在跑，且速率已经估出来
    end = time.time() + 20
    pair = False
    while time.time() < end:
        d = app.js("qRunning().map(j=>j.dir).sort().join(',')") or ""
        r = app.js("qRateNow()") or 0
        if d == "down,up" and r > 0:
            pair = True
            break
        time.sleep(0.15)
    # 刚开跑那 0.8 秒里速率还没估出来（右栏是空的），等两条都估出来再拍
    for _ in range(20):
        if app.js("qRunning().length") and app.js("qRunning().every(j=>j.rate>0)"):
            break
        time.sleep(0.2)
    print("pair", pair, app.js("qRunning().map(j=>j.name+':'+j.dir).join(' ')"),
          app.js("$('q-sum').textContent"),
          app.js("qRunning().map(j=>Math.round(j.rate/1024)).join('/')"))
    save(app, "queue-bidir-light.png")

    # 跑完之后：完成行改显示平均速率
    E.wait_for(lambda: app.js("qActive().length") == 0, 60, "队列跑完")
    time.sleep(0.5)
    save(app, "queue-done-light.png")

    app.js("applySettings(Object.assign(readSettings(),{theme:'dark'}))")
    time.sleep(0.8)
    save(app, "queue-done-dark.png")
finally:
    try:
        if app is not None:
            app.close()
    except Exception:
        pass
    try:
        if server is not None:
            server.stop_flag = True
    except Exception:
        pass
    if kh_old is not None:
        with open(kh_path, "wb") as f:
            f.write(kh_old)
    shutil.rmtree(tmp, ignore_errors=True)
    print("done")
