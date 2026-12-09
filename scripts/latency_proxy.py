"""延迟垫片：把本机的假 SSH 服务端包住，给每个方向加一段固定延迟。

为什么要有它：128 KB 与 256 KB 分片差多少，只在高 RTT 上看得见，
而手上没有可以实测的远端（本机到云主机那条路不通，见台账 DT-647）。
这里不造带宽、不造丢包，只做一件事——把每个方向的字节延迟固定时间投递，
于是「一片一次往返」的代价就和真链路一样，量出来的分片差异才是真的。

用法：
    python scripts/latency_proxy.py --rtt-ms 50            # 监听 2228，转发 2225
    python scripts/latency_proxy.py --delay-ms 25 --jitter-ms 5
    python scripts/latency_proxy.py --listen 2228 --upstream 127.0.0.1:2225 --rtt-ms 100

口径：
  * `--rtt-ms` 指客户端到服务端的往返，两个方向各分一半；`--delay-ms` 指单个方向。
  * 延迟按「字节到了就排队、到点才交给对面」实现，不按片计价，
    所以它不会给自己引入带宽上限——慢只慢在往返，不慢在搬运。
"""

import argparse
import asyncio
import json
import random
import signal
import sys
import time

READ_SIZE = 65536  # 一次搬这么多；比它小的包也会各自排队，顺序不变


async def _pump(reader, writer, delay, jitter, stats, tag):
    """一个方向：读到什么就排队，到点才写给对面。"""
    q = asyncio.Queue()

    async def read_side():
        try:
            while True:
                data = await reader.read(READ_SIZE)
                if not data:
                    break
                d = delay
                if jitter > 0:
                    d += random.uniform(-jitter, jitter)
                q.put_nowait((time.monotonic() + max(0.0, d), data))
        except (ConnectionResetError, OSError):
            pass
        finally:
            q.put_nowait(None)

    async def write_side():
        while True:
            item = await q.get()
            if item is None:
                break
            at, data = item
            gap = at - time.monotonic()
            if gap > 0:
                await asyncio.sleep(gap)
            try:
                writer.write(data)
                await writer.drain()
            except (ConnectionResetError, OSError):
                break
            stats[tag] += len(data)
        try:
            writer.write_eof()
        except (ConnectionResetError, OSError, AttributeError):
            pass

    await asyncio.gather(read_side(), write_side())


async def _handle(cr, cw, up_host, up_port, delay, jitter, stats):
    try:
        sr, sw = await asyncio.open_connection(up_host, up_port)
    except OSError as e:
        print(f"[shim] 连不上上游 {up_host}:{up_port}：{e}", file=sys.stderr, flush=True)
        cw.close()
        return
    stats["conns"] += 1
    await asyncio.gather(
        _pump(cr, sw, delay, jitter, stats, "c2s"),
        _pump(sr, cw, delay, jitter, stats, "s2c"),
        return_exceptions=True,
    )
    for w in (cw, sw):
        try:
            w.close()
        except Exception:
            pass


async def _serve(args, delay, jitter, stats):
    host, port = args.upstream.split(":")[0], int(args.upstream.split(":")[1])
    server = await asyncio.start_server(
        lambda r, w: _handle(r, w, host, port, delay, jitter, stats),
        "127.0.0.1", args.listen, reuse_address=True,
    )
    print(f"[shim] 监听 127.0.0.1:{args.listen} → {args.upstream} "
          f"单向 {delay * 1000:.0f} ms（往返约 {delay * 2000:.0f} ms）"
          + (f" ± {jitter * 1000:.0f} ms" if jitter else ""),
          flush=True)
    async with server:
        await server.serve_forever()


def _fine_timer():
    """Windows 默认定时器粒度是 15.6 ms，25 ms 的延迟会被量成 30+ ms。

    这里把系统定时器精度临时提到 1 ms，量出来的往返才贴着设定值；
    非 Windows 直接返回一个空钩子。
    """
    if sys.platform != "win32":
        return lambda: None
    try:
        import ctypes

        winmm = ctypes.WinDLL("winmm")
        winmm.timeBeginPeriod(1)
        return lambda: winmm.timeEndPeriod(1)
    except Exception:
        return lambda: None


def main():
    ap = argparse.ArgumentParser(description="给假 SSH 服务端加固定延迟（分片实测用）")
    ap.add_argument("--listen", type=int, default=2228, help="本地监听端口（默认 2228）")
    ap.add_argument("--upstream", default="127.0.0.1:2225", help="上游 host:port（默认本机 2225）")
    ap.add_argument("--rtt-ms", type=float, default=None, help="目标往返毫秒（两个方向各一半）")
    ap.add_argument("--delay-ms", type=float, default=None, help="单方向毫秒（与 --rtt-ms 二选一）")
    ap.add_argument("--jitter-ms", type=float, default=0.0, help="每个方向再加 ±N ms 抖动")
    ap.add_argument("--stats", metavar="PATH", help="退出时把搬运字节数写成 JSON")
    args = ap.parse_args()

    if args.rtt_ms is not None and args.delay_ms is not None:
        raise SystemExit("--rtt-ms 与 --delay-ms 只能给一个")
    if args.rtt_ms is not None:
        delay = args.rtt_ms / 2000.0
    elif args.delay_ms is not None:
        delay = args.delay_ms / 1000.0
    else:
        delay = 25.0 / 1000.0  # 默认 50 ms 往返
    jitter = max(0.0, args.jitter_ms) / 1000.0

    stats = {"c2s": 0, "s2c": 0, "conns": 0}
    _restore_timer = _fine_timer()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def _stop(*_):
        raise KeyboardInterrupt

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _stop)
        except (NotImplementedError, RuntimeError):
            pass  # Windows 的 Proactor 不支持 add_signal_handler

    try:
        loop.run_until_complete(_serve(args, delay, jitter, stats))
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        if args.stats:
            with open(args.stats, "w", encoding="utf-8") as f:
                json.dump(stats, f, ensure_ascii=False, indent=2)
        print(f"[shim] 关闭 · 连接 {stats['conns']} 条 · "
              f"客户端→服务端 {stats['c2s']} B · 反向 {stats['s2c']} B", flush=True)
        loop.close()
        _restore_timer()


if __name__ == "__main__":
    main()
