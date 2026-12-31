"""把被测应用放进一个私有桌面：测试照跑，你的前台不被打扰。

为什么不是「虚拟桌面」：Windows 的虚拟桌面（Win+Ctrl+D 那套）没有公开 API，
脚本切过去还会把你自己的窗口一起带走。这里用的是 Win32 的桌面对象
（`CreateDesktopW`）——一个不带输入、不显示的独立桌面，进程在里面照常建窗口、
WebView2 照常渲染、CDP 照常连，但屏幕上看不到，也不会抢焦点。

为什么必须走 `CreateProcessW`：`subprocess.Popen(startupinfo=...)` 在我们的
环境里 lpDesktop 会被丢掉（2026-12-09 实测：用 Popen 拉 Portio，EnumWindows
在默认桌面上照样数得到 'Portio' 窗口）；直接调 `CreateProcessW` 就干净了
（同一份 exe：默认桌面 0 个该进程窗口、CDP 命中、截图 102 KB 真图）。

用法：`popen([EXE], env=env, stdout=out, stderr=out)` 代替 `subprocess.Popen`；
不想用时设 `PORTIO_E2E_DESKTOP=0`，行为退回老的 Popen。
拉起时顺手把 WebView2 的 profile 换成一次性目录（见 `isolate_webview_profile`）。
"""

from __future__ import annotations

import atexit
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time

_WIN = sys.platform == "win32"

# Linux / macOS 上 `ctypes.wintypes` 与 `msvcrt` 是导不进来的（`_type_ 'v' not supported` /
# `No module named msvcrt`）——CI 会在 ubuntu 上无脑 `unittest discover` 一遍 scripts，
# 那时 `import rc` 会连带 import 到这里，模块级硬 import 会让整条 CI 红（2026-12-09 实测）。
# 所以 Windows 专属的东西全放进这一个分支里，非 Windows 拿到的是 None，谁调谁自己先看 enabled()。
if _WIN:
    import ctypes.wintypes as wt
    import msvcrt
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _SI(ctypes.Structure):
        _fields_ = [
            ("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR), ("lpTitle", wt.LPWSTR),
            ("dwX", wt.DWORD), ("dwY", wt.DWORD), ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
            ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD),
            ("dwFlags", wt.DWORD), ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD),
            ("lpReserved2", ctypes.c_void_p), ("hStdInput", wt.HANDLE),
            ("hStdOutput", wt.HANDLE), ("hStdError", wt.HANDLE),
        ]

    class _PI(ctypes.Structure):
        _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE),
                    ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD)]
else:  # pragma: no cover - 这条分支只在 CI 的 mac/linux 上走
    wt = None
    msvcrt = None
    _user32 = None
    _k32 = None
    _SI = None
    _PI = None


DESKTOP_NAME = "portio-e2e"
_MAXIMUM_ALLOWED = 0x02000000
_OFF_ENV = "PORTIO_E2E_DESKTOP"
_STARTF_USESTDHANDLES = 0x00000100
_HANDLE_FLAG_INHERIT = 0x00000001
_CREATE_UNICODE_ENVIRONMENT = 0x00000400


def enabled() -> bool:
    return _WIN and os.environ.get(_OFF_ENV, "1") != "0"


class Desktop:
    """一个私有桌面；handle 关掉后，桌面随里面最后一个窗口一起消失。"""

    def __init__(self, name: str = DESKTOP_NAME):
        self.name = name
        self.handle = None
        if not enabled():
            return
        _user32.CreateDesktopW.restype = wt.HANDLE
        _user32.CreateDesktopW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, ctypes.c_void_p,
                                           wt.DWORD, wt.DWORD, ctypes.c_void_p]
        handle = _user32.CreateDesktopW(name, None, None, 0, _MAXIMUM_ALLOWED, None)
        if not handle:
            raise OSError(ctypes.get_last_error(), f"CreateDesktopW({name}) 失败")
        self.handle = handle

    def close(self) -> None:
        if self.handle:
            _user32.CloseDesktop(self.handle)
            self.handle = None

    def __enter__(self) -> "Desktop":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class Proc:
    """够用的 Popen 替身：pid / terminate / kill / wait / poll / returncode。"""

    def __init__(self, handle, pid, desktop, opened_fds):
        self._handle = handle
        self.pid = pid
        self._desktop = desktop
        self._fds = opened_fds
        self.returncode = None

    def poll(self):
        if self.returncode is not None:
            return self.returncode
        code = wt.DWORD()
        if _k32.GetExitCodeProcess(self._handle, ctypes.byref(code)) and code.value != 259:
            self.returncode = code.value
        return self.returncode

    def wait(self, timeout: float | None = None):
        ms = 0xFFFFFFFF if timeout is None else int(timeout * 1000)
        _k32.WaitForSingleObject(self._handle, ms)
        self.poll()
        return self.returncode

    def terminate(self) -> None:
        if self.poll() is None:
            _k32.TerminateProcess(self._handle, 1)

    kill = terminate


def _std_handle(target, opened: list[int]) -> int:
    """把 stdout/stderr 参数变成一个可继承的 OS 句柄。"""
    if target == subprocess.DEVNULL:
        fd = os.open(os.devnull, os.O_WRONLY)
        opened.append(fd)
        return msvcrt.get_osfhandle(fd)
    if target is not None and hasattr(target, "fileno"):
        return msvcrt.get_osfhandle(target.fileno())
    if target is None:
        # 别往 %TEMP% 落 _portio-vd-app.log：没给输出就丢弃，磁盘上不留垃圾
        fd = os.open(os.devnull, os.O_WRONLY)
        opened.append(fd)
        return msvcrt.get_osfhandle(fd)
    raise TypeError(f"不认识的 stdout/stderr 参数：{target!r}")


def _env_block(env: dict | None) -> ctypes.c_void_p:
    items = sorted((env if env is not None else os.environ).items(), key=lambda kv: kv[0].upper())
    text = "\0".join(f"{k}={v}" for k, v in items) + "\0\0"
    buf = ctypes.create_unicode_buffer(text)
    addr = ctypes.addressof(buf)
    _keepalive.append(buf)  # 环境块要在 CreateProcess 期间一直活着
    return ctypes.c_void_p(addr)


_keepalive: list = []
_live: dict[int, "Desktop"] = {}


def desktop_for(pid: int) -> "Desktop | None":
    """这个 pid 被放进了哪个私有桌面（走的是默认桌面的进程就给 None）。"""
    return _live.get(pid)


def desktop_windows(pid: int) -> list[str]:
    """私有桌面上这个 pid 名下带标题的窗口。

    `EnumWindows` 只看得见调用线程所在的桌面，所以 A33/A50 那种「等窗口标题」的探针
    必须再走一遍 `EnumDesktopWindows`，否则进程明明起来了、窗口也画了，探针却数到 0。
    """
    if not enabled() or _user32 is None:
        return []
    d = desktop_for(pid)
    if d is None or not d.handle:
        return []
    out: list[str] = []
    visit_type = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def visit(hwnd, _lparam):
        owner = wt.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            n = _user32.GetWindowTextLengthW(hwnd)
            if n > 0:
                buf = ctypes.create_unicode_buffer(n + 1)
                _user32.GetWindowTextW(hwnd, buf, n + 1)
                if buf.value.strip():
                    out.append(buf.value.strip())
        return True

    _user32.EnumDesktopWindows.argtypes = [wt.HANDLE, visit_type, wt.LPARAM]
    _user32.EnumDesktopWindows(d.handle, visit_type(visit), 0)
    return out



_PROFILE_RELEASE_TRIES = 10
_PROFILE_RELEASE_SLEEP = 0.3
_PROFILE_STALE_HOURS = 3


def _kill_profile_procs(path: str) -> None:
    """收掉还占着这份 profile 的 WebView2 子进程（按命令行里的 user-data-dir 认）。"""
    if sys.platform != "win32":
        return
    q = path.replace("'", "''")
    script = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and "
              "$_.CommandLine.Contains('%s') } | ForEach-Object { "
              "Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" % q)
    try:
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    except (OSError, subprocess.SubprocessError):
        pass


def _remove_profile(path: str) -> bool:
    """删一份一次性 profile：库文件可能还占着，重试几次，真删不掉就报出来。"""
    for attempt in range(_PROFILE_RELEASE_TRIES):
        if not os.path.exists(path):
            return True
        try:
            shutil.rmtree(path, ignore_errors=False)
        except OSError:
            pass
        if not os.path.exists(path):
            return True
        if attempt == 0:
            _kill_profile_procs(path)
        time.sleep(_PROFILE_RELEASE_SLEEP)
    print(f"  ! 临时 profile 删不掉，仍在盘上：{path}", file=sys.stderr)
    return False


def _sweep_stale_profiles() -> None:
    """上一局被杀掉/删失败留下的 portio-wv2-*：只认自己的前缀，只清够旧的。"""
    root = tempfile.gettempdir()
    now = time.time()
    try:
        names = os.listdir(root)
    except OSError:
        return
    for name in names:
        if not name.startswith("portio-wv2-"):
            continue
        path = os.path.join(root, name)
        try:
            if not os.path.isdir(path):
                continue
            if (now - os.path.getmtime(path)) / 3600 < _PROFILE_STALE_HOURS:
                continue
        except OSError:
            continue
        _remove_profile(path)


def isolate_webview_profile(env: dict | None) -> dict | None:
    """把 WebView2 的浏览器 profile 换成一次性目录，再交给进程。

    为什么要这么做：被测应用与「你自己天天用的那份」共用同一个 profile
    （`%LOCALAPPDATA%\\io.portio.desktop\\EBWebView`）。上一轮跑挂、被 taskkill 掉的 run
    会在里面留下半截缓存，下一次启动的渲染进程就可能围着它空转。2026-12-23 实测：
    共用 profile 时，整份 alpha3_e2e 连跑 4 局，每局都在「刚 connect 上、准备读会话数」
    那一步把渲染主线程烧成单核 100%，Cdp 连 `Debugger.enable` 都不回、`Debugger.pause`
    也进不去（看着像界面死循环，其实 JS 一次都没执行）；换成一次性 profile 后，同一份
    装机产物一路跑过 queue / G4 全组，`Debugger.pause` 也能正常停住。
    所以「CDP 不回声」先怀疑 profile，不要把账算到界面代码上（台账 DT-1489 / DT-1505 / DT-1520）。

    需要复现用户真实 profile 的场景，设 `PORTIO_E2E_SHARED_PROFILE=1` 关掉隔离。
    """
    if env is None or os.environ.get("PORTIO_E2E_SHARED_PROFILE"):
        return env
    global _stale_swept
    if not _stale_swept:
        _stale_swept = True
        _sweep_stale_profiles()
    env = dict(env)
    env.setdefault("WEBVIEW2_USER_DATA_FOLDER", tempfile.mkdtemp(prefix="portio-wv2-"))
    _profiles.append(env["WEBVIEW2_USER_DATA_FOLDER"])
    return env


def _sweep_profiles() -> None:
    for path in _profiles:
        if path and os.path.isdir(path):
            _remove_profile(path)


_profiles: list[str] = []
_stale_swept = False
atexit.register(_sweep_profiles)


def popen(cmd, env=None, cwd=None, stdout=None, stderr=None, **_ignored) -> Proc | subprocess.Popen:
    env = isolate_webview_profile(env)
    if not enabled():
        return subprocess.Popen(cmd, env=env, cwd=cwd, stdout=stdout, stderr=stderr,
                                **_ignored)
    opened: list[int] = []
    desktop = Desktop()
    try:
        h_out = _std_handle(stdout, opened)
        h_err = _std_handle(stderr, opened)
        if h_err == h_out:
            h_err = h_out  # 同一个文件对象：两个槽指同一个句柄，Windows 允许
        fd_in = os.open(os.devnull, os.O_RDONLY)
        opened.append(fd_in)
        h_in = msvcrt.get_osfhandle(fd_in)
        for h in (h_out, h_err, h_in):
            _k32.SetHandleInformation(wt.HANDLE(h), _HANDLE_FLAG_INHERIT, _HANDLE_FLAG_INHERIT)
        si = _SI()
        si.cb = ctypes.sizeof(_SI)
        si.lpDesktop = desktop.name
        si.dwFlags = _STARTF_USESTDHANDLES
        si.hStdInput = h_in
        si.hStdOutput = h_out
        si.hStdError = h_err
        args = " ".join(f'"{a}"' if " " in str(a) else str(a) for a in (cmd if isinstance(cmd, (list, tuple)) else [cmd]))
        pi = _PI()
        ok = _k32.CreateProcessW(None, args, None, None, True, _CREATE_UNICODE_ENVIRONMENT,
                                 _env_block(env),
                                 str(cwd) if cwd else None, ctypes.byref(si), ctypes.byref(pi))
        if not ok:
            raise OSError(ctypes.get_last_error(), f"CreateProcessW({args}) 失败")
        _k32.CloseHandle(pi.hThread)
        _live[pi.dwProcessId] = desktop
        return Proc(pi.hProcess, pi.dwProcessId, desktop, opened)
    except Exception:
        desktop.close()
        for fd in opened:
            try:
                os.close(fd)
            except OSError:
                pass
        raise
