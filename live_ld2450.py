#!/usr/bin/env python3
"""HLK-LD2450 实时可视化：俯视图上显示雷达看到的人（最多 3 个）及其轨迹。

用法:
    pip install pyserial matplotlib
    python live_ld2450.py                 # 自动找 CH340 串口
    python live_ld2450.py --port /dev/cu.usbserial-110
    python live_ld2450.py --demo          # 不接雷达，用模拟数据看界面

图上：雷达在原点 (0,0)，朝上看；扇形是 ±60°、6 m 的视野。
每个目标一种颜色，带最近几秒的轨迹，旁边标距离/角度/速度。
"""

from __future__ import annotations

import argparse
import math
import sys
import threading
import time
from collections import deque

FRAME_HEADER = b"\xaa\xff\x03\x00"
FRAME_TAIL = b"\x55\xcc"
FRAME_LEN = 30
DEFAULT_BAUD = 256000
MAX_RANGE_M = 6.0
FOV_DEG = 60.0
TRAIL_SECONDS = 3.0
STALE_SECONDS = 0.6  # 超过这个时间没更新的目标就隐藏


def s15(lo: int, hi: int) -> int:
    """LD2450 的符号-幅值编码：高字节最高位 1=正，0=负。"""
    mag = ((hi & 0x7F) << 8) | lo
    return mag if (hi & 0x80) else -mag


def parse_frame(frame: bytes):
    """返回 [(slot, x_m, y_m, speed_cms), ...]，帧不合法返回 None。"""
    if len(frame) != FRAME_LEN or not (frame.startswith(FRAME_HEADER) and frame.endswith(FRAME_TAIL)):
        return None
    out = []
    for i in range(3):
        o = 4 + i * 8
        x = s15(frame[o], frame[o + 1])
        y = s15(frame[o + 2], frame[o + 3])
        v = s15(frame[o + 4], frame[o + 5])
        res = frame[o + 6] | (frame[o + 7] << 8)
        if x or y or res:
            out.append((i, x / 1000.0, y / 1000.0, v))
    return out


class RadarState:
    """后台线程写、界面线程读的共享状态。"""

    def __init__(self):
        self.lock = threading.Lock()
        self.latest: dict[int, tuple[float, float, float, int]] = {}  # slot -> (t, x, y, v)
        self.trails: dict[int, deque] = {i: deque() for i in range(3)}
        self.frames = 0
        self.bytes = 0
        self.frame_times: deque = deque(maxlen=50)
        self.error: str | None = None
        self.port: str | None = None
        self.last_frame = 0.0  # time.time()，给 radar_node.serial_loop 的卡死检测用

    def push(self, targets):
        now = time.monotonic()
        self.last_frame = time.time()
        self.error = None
        targets = [(t["id"] - 1, t["x"], t["y"], t["v"]) if isinstance(t, dict) else t for t in targets]
        with self.lock:
            self.frames += 1
            self.frame_times.append(now)
            for slot, x, y, v in targets:
                self.latest[slot] = (now, x, y, v)
                self.trails[slot].append((now, x, y))
            for tr in self.trails.values():
                while tr and now - tr[0][0] > TRAIL_SECONDS:
                    tr.popleft()

    def fps(self) -> float:
        with self.lock:
            ft = list(self.frame_times)
        if len(ft) < 2:
            return 0.0
        return (len(ft) - 1) / max(ft[-1] - ft[0], 1e-6)


def serial_reader(port: str, baud: int, state: RadarState, stop: threading.Event):
    """复用 radar_node.py 的串口循环：拔线、USB 重枚举、被占用、静默卡死都会自动重连。"""
    import os

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from radar_node import serial_loop

    serial_loop(state, port, baud)  # 不会返回；线程是 daemon，关窗口即退出


def demo_reader(state: RadarState, stop: threading.Event):
    """模拟两个人在雷达前走动，用来检查界面。"""
    t0 = time.monotonic()
    while not stop.is_set():
        t = time.monotonic() - t0
        a = (0, 1.2 * math.sin(t * 0.6), 2.5 + 0.8 * math.cos(t * 0.6), int(40 * math.cos(t * 0.6)))
        b = (1, -1.5 + 0.3 * math.sin(t), 4.0 + 1.0 * math.sin(t * 0.3), int(-20 * math.sin(t * 0.3)))
        state.bytes += 30
        state.push([a, b] if int(t) % 10 < 7 else [a])
        time.sleep(0.1)


def pick_port(requested: str | None) -> str:
    if requested:
        return requested
    from serial.tools import list_ports

    ports = [p for p in list_ports.comports() if not p.device.startswith("/dev/tty.")]
    if not ports:
        sys.exit("没找到串口。Mac 上插好 CH340 后应能看到 /dev/cu.usbserial-* 或 /dev/cu.wchusbserial-*；"
                 "运行 `ls /dev/cu.*` 确认。")
    keys = ("CH340", "CH341", "1A86:7523", "WCHUSBSERIAL", "USBSERIAL", "USB-SERIAL")
    cands = [p for p in ports if any(k in f"{p.device} {p.description} {p.hwid}".upper() for k in keys)]
    if len(cands) == 1:
        print(f"自动选择串口: {cands[0].device}")
        return cands[0].device
    if len(ports) == 1:
        print(f"自动选择串口: {ports[0].device}")
        return ports[0].device
    print("找到多个串口，请用 --port 指定其中一个：")
    for p in ports:
        print(f"  {p.device}  |  {p.description}  |  {p.hwid}")
    sys.exit(2)


def run_gui(state: RadarState, title: str, stop: threading.Event):
    import matplotlib

    for fam in ("PingFang SC", "Heiti SC", "Arial Unicode MS", "Microsoft YaHei", "Noto Sans CJK SC"):
        matplotlib.rcParams["font.sans-serif"] = [fam] + matplotlib.rcParams["font.sans-serif"]
    matplotlib.rcParams["axes.unicode_minus"] = False
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Wedge

    colors = ["#e63946", "#2a9d8f", "#f4a261"]
    fig, ax = plt.subplots(figsize=(8, 7))
    try:
        fig.canvas.manager.set_window_title(title)
    except Exception:  # noqa: BLE001
        pass
    ax.set_aspect("equal")
    lim_x = MAX_RANGE_M * math.sin(math.radians(FOV_DEG)) + 0.3
    ax.set_xlim(-lim_x, lim_x)
    ax.set_ylim(-0.3, MAX_RANGE_M + 0.3)
    ax.set_xlabel("X（米，左负右正）")
    ax.set_ylabel("Y（米，雷达正前方）")
    ax.add_patch(Wedge((0, 0), MAX_RANGE_M, 90 - FOV_DEG, 90 + FOV_DEG, color="#457b9d", alpha=0.08))
    for r in range(1, int(MAX_RANGE_M) + 1):
        ax.add_patch(Wedge((0, 0), r, 90 - FOV_DEG, 90 + FOV_DEG, width=0.005, color="#457b9d", alpha=0.35))
        ax.text(r * math.sin(math.radians(FOV_DEG)) + 0.05, r * math.cos(math.radians(FOV_DEG)),
                f"{r} m", fontsize=8, color="#457b9d")
    ax.plot([0], [0], marker="^", markersize=14, color="#1d3557")
    ax.grid(alpha=0.2)

    dots = [ax.plot([], [], "o", markersize=16, color=c, alpha=0.9)[0] for c in colors]
    trails = [ax.plot([], [], "-", lw=2, color=c, alpha=0.45)[0] for c in colors]
    labels = [ax.text(0, 0, "", fontsize=9, color=c, fontweight="bold") for c in colors]
    status = ax.text(0.01, 0.99, "", transform=ax.transAxes, va="top", fontsize=10,
                     family="monospace", bbox=dict(facecolor="white", alpha=0.8, edgecolor="#ccc"))

    def update(_):
        now = time.monotonic()
        with state.lock:
            latest = dict(state.latest)
            trail_pts = {k: list(v) for k, v in state.trails.items()}
            frames = state.frames
        n_live = 0
        for i in range(3):
            item = latest.get(i)
            if item and now - item[0] < STALE_SECONDS:
                _, x, y, v = item
                n_live += 1
                dots[i].set_data([x], [y])
                d = math.hypot(x, y)
                ang = math.degrees(math.atan2(x, y))
                labels[i].set_position((x + 0.15, y + 0.15))
                labels[i].set_text(f"T{i + 1}  {d:.2f}m  {ang:+.0f}°\n{v:+d} cm/s")
                pts = [p for p in trail_pts[i] if now - p[0] < TRAIL_SECONDS]
                trails[i].set_data([p[1] for p in pts], [p[2] for p in pts])
            else:
                dots[i].set_data([], [])
                trails[i].set_data([], [])
                labels[i].set_text("")
        if state.error:
            msg = state.error
        elif frames == 0:
            msg = (f"等待数据…  已收 {state.bytes} 字节\n"
                   + ("没有字节：查 TX/RX 交叉、5V 供电" if state.bytes == 0 else "有字节但无帧：查波特率"))
        else:
            msg = f"帧率 {state.fps():4.1f} Hz | 帧 {frames} | 目标 {n_live}"
        status.set_text(msg)
        return dots + trails + labels + [status]

    anim = FuncAnimation(fig, update, interval=50, blit=False, cache_frame_data=False)
    fig._anim = anim  # 防止被回收
    fig.canvas.mpl_connect("close_event", lambda _e: stop.set())
    plt.tight_layout()
    plt.show()


def main() -> int:
    ap = argparse.ArgumentParser(description="LD2450 实时俯视图")
    ap.add_argument("-p", "--port", help="串口，如 /dev/cu.usbserial-110、COM3、/dev/ttyUSB0")
    ap.add_argument("-b", "--baud", type=int, default=DEFAULT_BAUD)
    ap.add_argument("--demo", action="store_true", help="不接雷达，用模拟数据")
    args = ap.parse_args()

    state = RadarState()
    stop = threading.Event()
    if args.demo:
        th = threading.Thread(target=demo_reader, args=(state, stop), daemon=True)
        title = "LD2450 实时（模拟数据）"
    else:
        try:
            import serial  # noqa: F401
        except ImportError:
            sys.exit("缺少 pyserial：pip install pyserial matplotlib")
        port = pick_port(args.port)
        th = threading.Thread(target=serial_reader, args=(port, args.baud, state, stop), daemon=True)
        title = f"LD2450 实时 - {port}"
    th.start()
    try:
        run_gui(state, title, stop)
    except KeyboardInterrupt:
        pass
    stop.set()
    return 0


if __name__ == "__main__":
    sys.exit(main())
