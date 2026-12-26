"""更新整圈：真下载 → 真安装 → 新版本真起来（门禁 A56）。

为什么单独一条：这三步一直是分开验的——A34 只证明「包里那份 == 构建那份」，
`update_download` 的镜像/校验逻辑只有一条 `#[ignore]` 的 Rust 测试（要人手动跑），
而「静默装完由看门进程把新版本拉起来」从来没有自动跑通过。用户报过的
「点更新之后没有任何反馈，操作的时候突然自动退出」正好落在这条缝里。

做法（全部走应用自己的命令，不绕开它）：
  1. 从 `docs/artifacts.json` 取本版 Windows setup 资产的 bytes / sha256 / tag；
  2. 真发一次 `update_download`（走网络，经 `PORTIO_TEST_PROXY` 或系统代理），
     断言进度单调、终态哈希与清单一致、落盘路径在系统下载目录；
  3. 真发一次 `update_install{mode:"auto"}`：本进程退出 → NSIS 静默装 → 看门进程拉新版本；
  4. 断言新进程真的起来了、路径还是安装位置、exe 是这次装出来的（mtime / 体积）；
  5. 收干净：杀掉被拉起的空壳、删掉本次下载的包、还原本机原有的同名文件。

网络不可达时记**未验**（exit 3）并说明原因，不谎报通过——这是外部依赖，不是代码的错。
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

def wait_target(*args, **kwargs):
    """按需取 ssh_e2e.wait_target。

    ssh_e2e 一进门就 `import paramiko`；CI 的「进位规则单测」只装 Pillow（Pillow 是给
    render_design 的帧扫描用的），在模块顶层拉它会让 import 直接炸。等真要起窗口时再取。
    """
    from ssh_e2e import wait_target as _wait

    return _wait(*args, **kwargs)
def Cdp(*args, **kwargs):
    """按需取 ux_smoke.Cdp。

    `ux_smoke` 在模块顶层读 `os.environ["LOCALAPPDATA"]`（Windows-only 的路径），
    Linux 上一导入就 KeyError。这两条门禁本来只在 Windows 真机上跑，但它们的纯函数
    要能在 CI 的单测里被导入，所以真机依赖一律等到用的时候再取。
    """
    from ux_smoke import Cdp as _Cdp

    return _Cdp(*args, **kwargs)

MANIFEST = os.path.join(ROOT, "docs", "artifacts.json")
INSTALL_DIR = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Portio")
EXE = os.path.join(INSTALL_DIR, "portio-app.exe")
CDP_PORT = int(os.environ.get("PORTIO_CDP_PORT", "9417"))
PROXY = os.environ.get("PORTIO_TEST_PROXY", "http://127.0.0.1:7897")


def known_downloads():
    """系统真正的「下载」目录。

    这台机器把它重定向到了 `D:\\Data\\Downloads\\Downloads`（User Shell Folders 里就这么写的），
    按 `%USERPROFILE%\\Downloads` 猜会猜错——门禁判据得照系统说的算。
    """
    import winreg

    key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    guid = "{374DE290-123F-4565-9164-39C4925E467B}"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            raw, _ = winreg.QueryValueEx(k, guid)
        path = os.path.expandvars(raw)
        if path and os.path.isdir(path):
            return path
    except OSError:
        pass
    return os.path.join(os.environ.get("USERPROFILE", ""), "Downloads")


DOWNLOADS = known_downloads()

# 网络类的失败原因：命中就记未验，不记红
NETWORK_HINTS = ("请求失败", "下载中断", "timed out", "timeout", "连接", "HTTP 5", "HTTP 4")
# 安装类的失败原因：命中就记红（应用自己的逻辑走错了）


def latest_windows_setup():
    with open(MANIFEST, encoding="utf-8") as f:
        data = json.load(f)
    items = data if isinstance(data, list) else (data.get("items") or data.get("artifacts") or [])
    rows = [x for x in items if x.get("platform") == "windows-x64" and str(x.get("asset", "")).endswith(".exe")]
    if not rows:
        return None
    return rows[-1]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def titled_windows(pids):
    """这些进程名下**可见且有标题**的顶层窗口：(pid, 标题)。

    不信 `Get-Process` 的 `MainWindowTitle`：它取的是「第一个可见、无属主的顶层窗口」，
    而 Portio 启动时会先建一块无标题的底层窗口，猜中的就是它 —— 自动化模式下标题因此恒为空
    （2026-12-26 整份 RC 实测 `['']`，同时 Win32 侧明明有一块可见的 `Portio` 窗口）。
    这里逐窗问，标题是不是真有由窗口自己说。
    """
    import ctypes
    import ctypes.wintypes as wt

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    out = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _l):
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value.strip():
                out.append((pid.value, buf.value))
        return True

    user32.EnumWindows(cb, 0)
    return out


def process_path(name="portio-app"):
    """列出该名字的进程：(pid, 路径, 窗口标题)。没有就返回空表。"""
    ps = (
        "$ErrorActionPreference='SilentlyContinue';"
        f"Get-Process {name} | ForEach-Object {{ "
        "\"$($_.Id)|$($_.Path)|$($_.MainWindowTitle)\" }"
    )
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                             capture_output=True, text=True, timeout=30).stdout
    except Exception:  # noqa: BLE001
        return []
    rows = []
    for line in out.splitlines():
        parts = line.strip().split("|")
        if len(parts) >= 3 and parts[0].isdigit():
            rows.append((int(parts[0]), parts[1], parts[2]))
    return rows


def kill_tree(pid):
    subprocess.run(["taskkill", "/PID", str(pid), "/F", "/T"], capture_output=True)


def version_under_test():
    """仓库里这一版是多少——用来跟「清单上最新已发版」区分开。"""
    try:
        with open(os.path.join(ROOT, "package.json"), encoding="utf-8") as f:
            return json.load(f).get("version", "")
    except (OSError, ValueError):
        return ""


def snapshot_install():
    """把装着的这份整个备下来。整圈会把机器换成清单那版，跑完得能还回去。"""
    snap = tempfile.mkdtemp(prefix="uc-inst-")
    try:
        shutil.copytree(INSTALL_DIR, os.path.join(snap, "Portio"))
    except OSError as exc:
        shutil.rmtree(snap, ignore_errors=True)
        print(f"备不下装着的这份（{exc}），整圈不跑——不能让机器停在清单那版上")
        return None
    return snap


def registry_version():
    """注册表里「装的是哪一版」。A50/A51 认的就是这个，光把文件拷回去不够。"""
    ps = (
        "$ErrorActionPreference='SilentlyContinue';"
        "(Get-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*'"
        " | Where-Object { $_.DisplayName -like 'Portio*' }"
        " | Select-Object -First 1).DisplayVersion"
    )
    try:
        return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                              capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def local_setup(ver):
    """本轮构建出来的那份安装包（装回本版用；没有就退回快照拷贝）。"""
    p = os.path.join(ROOT, "target", "release", "bundle", "nsis", f"Portio_{ver}_x64-setup.exe")
    return p if os.path.isfile(p) else None


def restore_install(snap):
    """把机器装回在测那版。返回 (成了吗, 说明)。

    优先用本轮构建的安装包走一次真安装：文件与注册表一起回到本版（只拷文件的话，
    `DisplayVersion` 还停在清单那版，A50/A51 会红）。包里没有就用快照整目录换回，
    并单独把注册表值写回去。
    """
    ver = version_under_test()
    for pid, _path, _title in process_path():
        kill_tree(pid)
    time.sleep(1.5)
    setup = local_setup(ver)
    how = "快照"
    if setup:
        how = "本地包"
        try:
            subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "install_quiet.py"), setup],
                           capture_output=True, text=True, timeout=300)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(2.0)
    if read_file_version(EXE) != ver:
        # 安装包没成（或压根没有）：退回快照，并把注册表值写回去
        how = "快照"
        try:
            if os.path.isdir(INSTALL_DIR):
                shutil.rmtree(INSTALL_DIR)
            shutil.copytree(os.path.join(snap, "Portio"), INSTALL_DIR)
        except OSError as exc:
            return False, f"还回去失败：{exc}"
        ps = (
            "$ErrorActionPreference='SilentlyContinue';"
            "Get-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*'"
            f" | Where-Object {{ $_.DisplayName -like 'Portio*' }} | ForEach-Object {{ "
            f"Set-ItemProperty $_.PSPath -Name DisplayVersion -Value '{ver}' }}"
        )
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                       capture_output=True, text=True, timeout=60)
    shutil.rmtree(snap, ignore_errors=True)
    back_file, back_reg = read_file_version(EXE), registry_version()
    ok = back_file == ver and back_reg == ver
    return ok, f"走{how}装回：exe {back_file} / 注册表 {back_reg}（在测 {ver}）"


def main():
    if os.name != "nt":
        print("未验：更新整圈只在 Windows 上跑（NSIS 静默安装 + 看门重启都是 Windows 路径）")
        return 3
    asset = latest_windows_setup()
    if not asset:
        print("清单里没有 Windows setup 资产，先回填 docs/artifacts.json")
        return 1
    version = asset["version"]
    name = asset["asset"].split("/")[-1]
    size = int(asset["bytes"])
    sha = asset["sha256"]
    url = f"https://github.com/yunyu697/portio/releases/download/v{version}/{name}"

    res = []

    def check(text, ok, detail=""):
        res.append((text, bool(ok)))
        print(("PASS " if ok else "FAIL ") + text + (f" · {detail}" if detail else ""), flush=True)

    if not os.path.isfile(EXE):
        print(f"没有已安装的 exe：{EXE}（先装一次再跑这条）")
        return 1
    before = os.stat(EXE)
    before_ver = read_file_version(EXE)
    under_test = version_under_test()
    print(f"装着的版本：{before_ver}；清单要装的：{version}", flush=True)
    if under_test and under_test != version:
        # 发版前整跑就是这种局面：清单上最新的是上一版，机器上装的是这一版。
        # 这一圈跑完机器会停到清单那版上，然后由下面的还原把它换回来。
        print(f"清单最新是 v{version}（已发版），当前在测 v{under_test}；跑完会把机器装回 {under_test}", flush=True)

    snap = snapshot_install()
    if snap is None:
        return 1

    os.makedirs(DOWNLOADS, exist_ok=True)
    target = os.path.join(DOWNLOADS, name)
    backup = None
    if os.path.isfile(target):
        # 用户下载目录里可能真有一份。先挪开，跑完按原样还回去。
        backup = target + ".a56bak"
        os.replace(target, backup)

    tmp = tempfile.mkdtemp(prefix="uc-")
    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={CDP_PORT}"
    env["WEBVIEW2_USER_DATA_FOLDER"] = os.path.join(tmp, "webview")
    env["HTTPS_PROXY"] = PROXY
    env["HTTP_PROXY"] = PROXY
    proc = None
    relaunched = []
    try:
        proc = subprocess.Popen([EXE], env=env)
        cdp = Cdp(wait_target(CDP_PORT, timeout=40))
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")

        js = """
        (() => {
          window.__a56 = {events: [], done: null, err: null, peak: 0, mono: true};
          (async () => {
            const ch = new window.__TAURI__.core.Channel();
            let last = 0;
            ch.onmessage = (e = {}) => {
              window.__a56.events.push(e.kind);
              if (e.kind === 'progress') {
                if (e.received < last) window.__a56.mono = false;
                last = e.received;
                window.__a56.peak = Math.max(window.__a56.peak, e.received);
              }
            };
            try {
              window.__a56.done = await window.__TAURI__.core.invoke('update_download', {
                req: {urls: [__URL__], sha256: __SHA__, size: __SIZE__, fileName: __NAME__},
                onEvent: ch});
            } catch (e) { window.__a56.err = String(e || '未知'); }
          })();
          return 'fired';
        })()
        """
        js = (js.replace("__URL__", json.dumps(url)).replace("__SHA__", json.dumps("sha256:" + sha))
                .replace("__SIZE__", str(size)).replace("__NAME__", json.dumps(name)))
        cdp.eval(js)

        st = {}
        t0 = time.time()
        while time.time() - t0 < 240:
            time.sleep(1.0)
            st = cdp.eval("({events:window.__a56.events, done:window.__a56.done, err:window.__a56.err,"
                          " peak:window.__a56.peak, mono:window.__a56.mono})") or {}
            if st.get("done") or st.get("err"):
                break

        err = st.get("err")
        if err:
            if any(h in err for h in NETWORK_HINTS):
                print(f"未验：下载这一步网络不通（{err}）。代码逻辑没验到，不记绿。")
                return 3
            check("下载没有报错", False, str(err))
            return 1

        done = st.get("done") or {}
        check("下载走的是网络、拿到终态", bool(done), f"事件序列 {'→'.join(st.get('events') or [])}")
        check("进度单调不回退", bool(st.get("mono")) and st.get("peak") == size, f"峰值 {st.get('peak')} / {size}")
        check("应用报回来的哈希与清单一致", done.get("sha256") == sha, f"{done.get('sha256')}")
        path = done.get("path") or ""
        check("落点在系统下载目录", os.path.dirname(path) == DOWNLOADS, path)
        local_ok = os.path.isfile(path) and os.path.getsize(path) == size and sha256_file(path) == sha
        check("盘上那份字节数与哈希都对得上清单", local_ok,
              f"{os.path.getsize(path) if os.path.isfile(path) else '缺文件'} 字节")

        # ---- 真装 ----
        t_install = time.time()
        cdp.eval("window.__a56.install=(window.__a56.install||0)+1;"
                 "window.__TAURI__.core.invoke('update_install',{mode:'auto'})"
                 ".then(()=>{window.__a56.installed='ok'},e=>{window.__a56.installErr=String(e)});'fired'")
        exited = False
        try:
            proc.wait(timeout=30)
            exited = True
        except subprocess.TimeoutExpired:
            exited = False
        check("安装开始后应用自己退出（把 exe 让给安装器）", exited, f"exit={proc.returncode if exited else '仍在跑'}")

        # ---- 看门进程拉新版本 ----
        rows = []
        t1 = time.time()
        while time.time() - t1 < 180:
            rows = [r for r in process_path() if r[1] and r[1].lower().endswith(os.path.basename(EXE).lower())]
            if rows and os.stat(EXE).st_mtime >= t_install - 1:
                break
            time.sleep(2.0)
        relaunched = [r[0] for r in rows]
        check("装完自己把新版本拉起来（看门进程真的干了活）", bool(rows),
              f"进程 {[(r[0], r[2]) for r in rows]}")
        after = os.stat(EXE)
        # 「换了吗」不能只看 mtime：同一版再装一遍，盘上那份字节不变本来就是对的行为。
        # 真正要核的是「现在盘上这份，就是刚下载那个包里那份」（只放过打包器写的标记），
        # 比 A34 只多了一步：这次那份是**从网络下来再装进去**的。
        import rc as rcmod

        same, why = False, "没拆开包"
        work = Path(tempfile.mkdtemp(prefix="uc-payload-"))
        try:
            seven = rcmod.find_7z()
            if seven is None:
                why = "没装 7-Zip，拆不开包就没法核装进去的是哪份"
            else:
                got, note = rcmod.extract_payload(Path(target), seven, work)
                if got is None:
                    why = f"拆包没拿到 portio-app.exe：{note}"
                else:
                    status, detail = rcmod.payload_verdict(Path(EXE).read_bytes(), got.read_bytes())
                    same = status == "PASS"
                    why = detail
        finally:
            import shutil as _sh

            _sh.rmtree(work, ignore_errors=True)
        check("装进安装目录的那份 == 刚下载的包里那份（同一版重装字节不变是正常的）", same,
              f"{why}；mtime {time.strftime('%H:%M:%S', time.localtime(before.st_mtime))} → "
              f"{time.strftime('%H:%M:%S', time.localtime(after.st_mtime))}；{before.st_size} → {after.st_size}")
        after_ver = read_file_version(EXE)
        check("起来的是清单里那版", after_ver == version, f"exe 版本 {after_ver}（应为 {version}）")
        # 标题不能只取一个瞬时样本：看门进程刚把应用拉起来的那一瞬，进程已在表里、窗口还没挂上标题
        # （2026-12-26 整份 RC 实测拿到空串，A56 判红而应用其实起来了）。给足 60 秒逐轮看有没有标题，
        # 一轮都没有才算「起来就死」；这期间新出现的 pid 一并记下，收尾一起收掉。
        # 标题从窗口自己问（titled_windows），不用 Get-Process 猜的「主窗口」。
        titled = []
        seen_titles = []
        t2 = time.time()
        while time.time() - t2 < 60:
            live = [r for r in process_path()
                    if r[1] and r[1].lower().endswith(os.path.basename(EXE).lower())]
            for pid, _path, _title in live:
                if pid not in relaunched:
                    relaunched.append(pid)
            seen_titles = [t for _pid, t in titled_windows(set(relaunched))]
            titled = [t for t in seen_titles if "portio" in t.lower()]
            if titled:
                break
            time.sleep(1.0)
        check("拉起来的窗口能出标题（不是起来就死）", bool(titled),
              str(titled or seen_titles or [r[2] for r in rows]))
    finally:
        for pid in relaunched:
            kill_tree(pid)
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=8)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        # 下载目录还原：本次下的包删掉，原来那份（若有）挪回去
        if os.path.isfile(target):
            try:
                os.remove(target)
            except OSError:
                pass
        if backup and os.path.isfile(backup):
            os.replace(backup, target)
        time.sleep(0.5)
        shutil.rmtree(tmp, ignore_errors=True)

    # 机器得回到跑之前那版：整圈验的是「清单那版能不能装上并起来」，
    # 不是「把开发机降级成上一版」。这一步不成也算红。
    restored, why = restore_install(snap)
    check("跑完机器装回在测那版（不留降级尾巴）", restored, why)

    ok = sum(1 for _, v in res if v)
    print(f"更新整圈 {ok}/{len(res)} 条")
    return 0 if ok == len(res) and len(res) >= 8 else 1


def read_file_version(path):
    ps = f"(Get-Item -LiteralPath '{path}').VersionInfo.FileVersion"
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                             capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""
    return out


if __name__ == "__main__":
    raise SystemExit(main())
