#!/usr/bin/env bash
# 树莓派雷达节点一键安装：雷达程序 + 开机自启 + Tailscale 远程访问
# 用法（在树莓派上）：bash setup_pi.sh [节点名，默认 radar-pi]
set -e
NAME="${1:-radar-pi}"
DIR="$HOME/radar"
echo "== 1/4 安装依赖 =="
sudo apt-get update -qq
sudo apt-get install -y -qq python3-serial curl
sudo usermod -aG dialout "$USER" || true

echo "== 2/4 写入雷达程序到 $DIR =="
mkdir -p "$DIR"
cat > "$DIR/radar_node.py" <<'PYEOF'
#!/usr/bin/env python3
"""雷达节点：在树莓派上读 LD2450（可选再加 LD6004、摄像头），通过网络把实时数据发出去。

只依赖 pyserial（树莓派上: sudo apt install python3-serial）。

启动后提供：
  http://<树莓派地址>:8000/            实时俯视图网页（Mac、手机浏览器直接打开）
  http://<树莓派地址>:8000/events      SSE 实时数据流（约 10 Hz，JSON）
  http://<树莓派地址>:8000/api/latest  最新一帧 JSON（给融合程序 / AI 工具调用）
  http://<树莓派地址>:8000/api/alarm   跌倒报警状态；POST /api/alarm/ack 确认，POST /api/alarm/test 测试
                                       （详见 docs/报警接口.md）
  http://<树莓派地址>:8000/api/zones   场地分区（走廊 / 柜台 / 茶歇区…，可存多个场景）；POST {"active": 场景名} 切换，
                                       POST {"scenes": {...}} 整体替换。文件默认 radar_node.py 同目录 zones.json，
                                       可用 infer_zones.py 从轨迹自动生成后再手改名字
  http://<树莓派地址>:8000/media/<文件> radar_node.py 同目录 media/ 下的静态文件（支持 Range，Safari 播视频要用）；
                                       网页侧栏的"场地推断动画"卡片循环 media/zone_anim.mp4（make_zone_anim.py 生成）；
                                       点开后弹层分三个标签：雷达扫描（zone_anim.mp4）、跌倒报警（fall_split.mp4，
                                       倒地实拍 | 墙后摄像头 + 报警叠加）、产品迭代（iter_1..4.jpg 图集：裸机 → 装盒 → 封装）
                                       "家属手机 App 演示"是 media/app_tour.mp4（平时循环）和 app_alarm.mp4（报警时切换），
                                       安卓模拟器录屏，见 family_care/README.md；手机下方的 media/app_qr.png 指向 App 下载页

用法:
  python3 radar_node.py                       # 自动找 /dev/ttyUSB*
  python3 radar_node.py --port /dev/ttyUSB0
  python3 radar_node.py --demo                # 不接雷达，模拟数据
  python3 radar_node.py --ld6004 /dev/ttyAMA0 # 再加一个 LD6004（树莓派 GPIO 串口）
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import os
import socket
import statistics
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FRAME_HEADER = b"\xaa\xff\x03\x00"
FRAME_TAIL = b"\x55\xcc"
FRAME_LEN = 30


def s15(lo: int, hi: int) -> int:
    mag = ((hi & 0x7F) << 8) | lo
    return mag if (hi & 0x80) else -mag


def parse_frame(frame: bytes):
    if len(frame) != FRAME_LEN or not (frame.startswith(FRAME_HEADER) and frame.endswith(FRAME_TAIL)):
        return None
    out = []
    for i in range(3):
        o = 4 + i * 8
        x, y, v = s15(frame[o], frame[o + 1]), s15(frame[o + 2], frame[o + 3]), s15(frame[o + 4], frame[o + 5])
        res = frame[o + 6] | (frame[o + 7] << 8)
        if x or y or res:
            out.append({"id": i + 1, "x": x / 1000.0, "y": y / 1000.0, "v": v})
    return out


class State:
    def __init__(self, name: str):
        self.name = name
        self.lock = threading.Lock()
        self.cond = threading.Condition(self.lock)
        self.targets: list = []
        self.frames = 0
        self.bytes = 0
        self.port = None
        self.error = None
        self.last_frame = 0.0
        self.times: deque = deque(maxlen=50)
        self.max_range = 0.0      # >0 时丢掉更远的目标（墙面、窗户的静态反射）
        self.dropped = 0          # 累计丢掉的远处目标数
        self.vision = None        # vision.Vision，可选
        self.aux = None           # Aux（LD6004），可选
        self.vert = None          # Vert（竖装 LD2450，测高度），可选
        self.fall = None          # FallDetector（跌倒报警），有竖装雷达时启用
        self.zones_path = None    # 场地分区 zones.json
        self.media_dir = None     # /media/ 静态文件目录

    def push(self, targets):
        if self.max_range > 0:
            keep = [t for t in targets if math.hypot(t["x"], t["y"]) <= self.max_range]
            self.dropped += len(targets) - len(keep)
            targets = keep
        with self.cond:
            now = time.time()
            self.targets = targets
            self.frames += 1
            self.last_frame = now
            self.times.append(now)
            self.error = None
            self.cond.notify_all()

    def snapshot(self) -> dict:
        with self.lock:
            ft = list(self.times)
            fps = (len(ft) - 1) / max(ft[-1] - ft[0], 1e-6) if len(ft) > 1 else 0.0
            stale = time.time() - self.last_frame > 1.0
            vert = self.vert.summary() if self.vert else None
            targets = [] if stale else self.targets
            if vert:
                targets = fuse_height(targets, vert["targets"])
            return {
                "node": self.name, "t": time.time(), "port": self.port,
                "fps": round(fps, 1), "frames": self.frames, "bytes": self.bytes,
                "targets": targets, "error": self.error, "vert": vert,
                "max_range": self.max_range, "dropped": self.dropped,
                "vision": self.vision.summary() if self.vision else None,
                "ld6004": self.aux.summary() if self.aux else None,
                "alarm": self.fall.summary() if self.fall else None,
            }


PORT_PATTERNS = (
    "/dev/serial/by-id/*1a86*",      # CH340/CH341，by-id 路径重新插拔后不变
    "/dev/serial/by-id/*CH34*",
    "/dev/cu.wchusbserial*",         # Mac + 沁恒官方驱动
    "/dev/cu.usbserial*",            # Mac 自带驱动
    "/dev/ttyUSB*",
    "/dev/ttyACM*",
)
STALL_SECONDS = 3.0      # 串口开着但这么久没有一帧合法数据 → 关掉重开
MAX_BUF = 4096


def find_port() -> str | None:
    for pat in PORT_PATTERNS:
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[0]
    return None


def log(msg: str):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def extract_frames(buf: bytearray):
    """从缓冲区里切出所有合法帧，原地删掉已处理的字节。"""
    out = []
    while True:
        s = buf.find(FRAME_HEADER)
        if s < 0:
            del buf[:max(0, len(buf) - 3)]
            return out
        if s:
            del buf[:s]
        if len(buf) < FRAME_LEN:
            return out
        parsed = parse_frame(bytes(buf[:FRAME_LEN]))
        if parsed is None:          # 包头是数据里的巧合，跳过 1 字节继续找
            del buf[:1]
            continue
        del buf[:FRAME_LEN]
        out.append(parsed)


def open_serial(port: str, baud: int):
    import serial

    try:   # exclusive：同一个串口被两个程序同时读是 “returned no data” 报错的头号原因
        ser = serial.Serial(port, baudrate=baud, timeout=0.5, exclusive=True)
    except (ValueError, TypeError):  # 老版本 pyserial 或 Windows 不支持 exclusive
        ser = serial.Serial(port, baudrate=baud, timeout=0.5)
    ser.reset_input_buffer()
    return ser


def serial_loop(state: State, port_arg: str | None, baud: int):
    """读串口，任何异常（拔线、USB 掉电重枚举、被占用、静默卡死）都自动重连。"""
    backoff = 1.0
    last_err = None

    def fail(msg: str):
        nonlocal last_err
        state.error = msg
        if msg != last_err:     # 同样的错误只打印一次，避免日志刷屏
            log(msg)
            last_err = msg

    while True:
        if port_arg:   # 指定了就只用它：多块 CH340 时自动查找可能打开别的雷达
            port = port_arg if glob.glob(port_arg) else None
        else:
            port = find_port()
        if not port:
            fail("没找到串口（CH340 插好了吗？）")
            time.sleep(2)
            continue
        try:
            ser = open_serial(port, baud)
        except Exception as exc:  # noqa: BLE001
            hint = "（可能被其它程序占用：pkill -f ld2450 后再试）" if "lock" in str(exc).lower() or "busy" in str(exc).lower() else ""
            fail(f"打开 {port} 失败: {exc}{hint}")
            time.sleep(backoff)
            backoff = min(backoff * 2, 8)
            continue

        state.port = port
        log(f"已打开 {port} @ {baud}")
        buf = bytearray()
        opened = time.time()
        got_frame_here = False
        nbytes = 0
        try:
            while True:
                chunk = ser.read(ser.in_waiting or 1)
                now = time.time()
                if chunk:
                    nbytes += len(chunk)
                    state.bytes += len(chunk)
                    buf.extend(chunk)
                    if len(buf) > MAX_BUF:
                        del buf[:-FRAME_LEN]
                    for parsed in extract_frames(buf):
                        state.push(parsed)
                        if not got_frame_here:
                            got_frame_here = True
                            backoff = 1.0
                            last_err = None
                            log("开始收到雷达数据")
                last_ok = max(state.last_frame, opened)
                if now - last_ok > STALL_SECONDS:
                    if nbytes == 0:
                        raise IOError("收不到任何字节：查 TX/RX 是否交叉、雷达 5V 供电")
                    if not got_frame_here:
                        raise IOError(f"有字节没有帧：查波特率（当前 {baud}）")
                    raise IOError(f"{STALL_SECONDS:.0f} 秒没有数据，重开串口")
        except Exception as exc:  # noqa: BLE001
            fail(f"串口异常: {exc}，重连中…")
        finally:
            try:
                ser.close()
            except Exception:  # noqa: BLE001
                pass
        time.sleep(backoff)
        backoff = min(backoff * 2, 8)


class Vert:
    """竖着装（转 90°）的 LD2450：它原来的左右轴 x 变成上下。输出 高度 h（离地，米）和 直线距离 r。"""

    def __init__(self, sign: float, height: float):
        self.sign, self.height = sign, height
        self.targets: list = []
        self.frames = 0
        self.port = None
        self.error = None
        self.last_frame = 0.0
        self.times: deque = deque(maxlen=50)

    def map(self, t: dict) -> dict:
        return {"id": t["id"], "h": round(self.height + self.sign * t["x"], 3),
                "r": round(math.hypot(t["x"], t["y"]), 3), "v": t["v"], "raw": [t["x"], t["y"]]}

    def summary(self) -> dict:
        ft = list(self.times)
        fps = (len(ft) - 1) / max(ft[-1] - ft[0], 1e-6) if len(ft) > 1 else 0.0
        stale = time.time() - self.last_frame > 1.0
        return {"port": self.port, "fps": round(fps, 1), "frames": self.frames, "height": self.height,
                "targets": [] if stale else self.targets, "error": self.error}


def fuse_height(targets: list, vert: list, gate: float = 0.8) -> list:
    """水平 LD2450 目标按直线距离和竖装目标配对，配上的加 h（高度）。贪心：距离差最小的先配。"""
    out = [dict(t) for t in targets]
    pairs = sorted((abs(math.hypot(t["x"], t["y"]) - v["r"]), i, j)
                   for i, t in enumerate(out) for j, v in enumerate(vert))
    used_t, used_v = set(), set()
    for d, i, j in pairs:
        if d > gate or i in used_t or j in used_v:
            continue
        out[i]["h"] = vert[j]["h"]
        used_t.add(i)
        used_v.add(j)
    return out


class FallDetector:
    """跌倒报警：只用竖装 LD2450 的重心高度。

    规则（同一个雷达目标编号）：
      1. 先看到它是"立着"的：1 秒中位高度 > upright；
      2. drop_window 秒内掉到 low 以下（快速变低，排除本来就很低的静止杂波）；
      3. 之后连续 hold 秒都还在低位（中途丢目标超过 gap 秒就作废，避免人走出视野被误判）。
    报警会一直保持，直到有人确认（网页按钮 / POST /api/alarm/ack），人起身只标记 recovered。
    阈值是 2026-12-18 按坐/蹲录像（captures/vert2）定的临时值，还没有真实跌倒数据。
    防误报（2026-12-18 上线后实测误报两次后加的）：
      - 只看 max_r 米以内：远处测角误差把高度放大，4.3 m 处坐着的人能读到 0.25 m；
      - 原始坐标和上一帧完全一样的帧不算看到（LD2450 丢目标后会冻住旧值）；
      - "立着"和"变低"必须在差不多的距离（< 0.6 m），编号被别的目标占用时不会接上。
    """

    def __init__(self, node: str, low: float = 0.45, hold: float = 3.0, upright: float = 0.85,
                 drop_window: float = 2.5, gap: float = 1.0, win: float = 1.0, max_r: float = 3.0, webhooks=()):
        self.node, self.low, self.hold, self.upright, self.max_r = node, low, hold, upright, max_r
        self.last_raw: dict = {}
        self.drop_window, self.gap, self.win = drop_window, gap, win
        self.webhooks = list(webhooks)
        self.lock = threading.Lock()
        self.tracks: dict = {}     # 目标编号 -> deque[(t, h, r, 1 秒中位高度)]
        self.cand: dict = {}       # 目标编号 -> {"t0","r","h_up"}
        self.active = None         # 当前报警（dict），确认后清空
        self.history: deque = deque(maxlen=30)
        self.seq = 0
        self.pending: list = []    # 正在计时的候选（给网页显示"疑似跌倒 x 秒"）

    def config(self) -> dict:
        return {"low": self.low, "hold": self.hold, "upright": self.upright,
                "drop_window": self.drop_window, "gap": self.gap, "max_r": self.max_r}

    def update(self, now: float, vts: list):
        fired = None
        with self.lock:
            seen = set()
            for v in vts:
                i = v["id"]
                raw = tuple(v.get("raw") or ())
                frozen = raw and self.last_raw.get(i) == raw
                self.last_raw[i] = raw
                if v["r"] > self.max_r or frozen:
                    continue
                seen.add(i)
                hist = self.tracks.setdefault(i, deque())
                if hist and (now - hist[-1][0] > self.gap or abs(v["r"] - hist[-1][2]) > 1.0):   # 断过 / 跳了：当成新目标
                    hist.clear()
                    self.cand.pop(i, None)
                med = statistics.median([h for t, h, _, _ in hist if now - t <= self.win] + [v["h"]])
                hist.append((now, v["h"], v["r"], med))
                while hist and now - hist[0][0] > self.drop_window + self.hold + 2:
                    hist.popleft()
                c = self.cand.get(i)
                if c is None:
                    if med < self.low:
                        ups = [m for t, _, r, m in hist if now - t <= self.drop_window and m > self.upright
                               and abs(r - v["r"]) < 0.6]
                        if ups:
                            self.cand[i] = {"t0": now, "r": v["r"], "h_up": max(ups)}
                elif med > self.low + 0.15:
                    self.cand.pop(i)
                elif now - c["t0"] >= self.hold and self.active is None:
                    self.cand.pop(i)
                    fired = self._fire_locked(now, "fall", h=round(med, 2), r=round(v["r"], 2),
                                              h_before=round(c["h_up"], 2), t_start=c["t0"])
                if self.active and not self.active["recovered"] and self.active.get("r") is not None \
                        and abs(v["r"] - self.active["r"]) < 0.8 and med > self.upright:
                    self.active["recovered"] = True
                    self.active["t_recovered"] = now
            for i in list(self.tracks):
                if i not in seen and now - self.tracks[i][-1][0] > self.gap:
                    del self.tracks[i]
                    self.cand.pop(i, None)
            cand = [{"id": i, "since": round(now - c["t0"], 1), "r": round(c["r"], 2)} for i, c in self.cand.items()]
            self.pending = cand
        if fired:
            self._notify("alarm", fired)

    def _fire_locked(self, now: float, kind: str, **info) -> dict:
        self.seq += 1
        a = {"id": self.seq, "type": kind, "node": self.node, "t": now, "acked": False,
             "recovered": False, "source": "ld2450-vert" if kind == "fall" else "manual", **info}
        self.active = a
        self.history.appendleft(a)
        log(f"报警 #{a['id']} {kind} {info}")
        return dict(a)

    def test(self) -> dict:
        with self.lock:
            a = self._fire_locked(time.time(), "test", h=None, r=None)
        self._notify("alarm", a)
        return a

    def ack(self, aid=None, who: str = "") -> dict | None:
        with self.lock:
            a = self.active
            if a is None or (aid is not None and aid != a["id"]):
                return None
            a["acked"], a["t_ack"], a["ack_by"] = True, time.time(), who
            self.active = None
            out = dict(a)
        log(f"报警 #{out['id']} 已确认 {who}")
        self._notify("ack", out)
        return out

    def summary(self) -> dict:
        with self.lock:
            return {"active": dict(self.active) if self.active else None,
                    "pending": list(self.pending), "config": self.config()}

    def _notify(self, event: str, alarm: dict):
        """报警推给外部（以后的手机 App 后端等）：POST JSON 到每个 --alarm-webhook。后台发，失败只记日志。"""
        body = json.dumps({"event": event, "alarm": alarm}, ensure_ascii=False).encode()

        def send(url):
            try:
                req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=5).close()
            except Exception as exc:  # noqa: BLE001
                log(f"报警推送失败 {url}: {exc}")
        for url in self.webhooks:
            threading.Thread(target=send, args=(url,), daemon=True).start()


def vert_loop(state, vert: Vert, port: str):
    """读竖装 LD2450，断线 / 卡死自动重连。"""
    last_err = None
    while True:
        try:
            if not glob.glob(port):
                raise IOError(f"找不到 {port}")
            ser = open_serial(port, 256000)
            vert.port = port
            log(f"竖装 LD2450 已打开 {port}")
            buf, opened = bytearray(), time.time()
            while True:
                buf.extend(ser.read(ser.in_waiting or 1))
                if len(buf) > MAX_BUF:
                    del buf[:-FRAME_LEN]
                for fr in extract_frames(buf):
                    now = time.time()
                    ts = [vert.map(t) for t in fr]
                    if state.max_range:
                        ts = [t for t in ts if t["r"] <= state.max_range]
                    vert.targets = ts
                    if state.fall:
                        state.fall.update(now, ts)
                    vert.frames += 1
                    vert.last_frame = now
                    vert.times.append(now)
                    if vert.error or last_err:
                        log("竖装 LD2450 开始收到数据")
                    vert.error = last_err = None
                    with state.cond:
                        state.cond.notify_all()
                if time.time() - max(vert.last_frame, opened) > STALL_SECONDS:
                    raise IOError(f"{STALL_SECONDS:.0f} 秒没有数据")
        except Exception as exc:  # noqa: BLE001
            msg = f"竖装 LD2450 串口异常: {exc}，重连中…"
            vert.error = msg
            if msg != last_err:
                log(msg)
                last_err = msg
            try:
                ser.close()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(2)


class Aux:
    """第二个雷达（LD6004）的状态。坐标已换算成俯视图用的 x=左右、y=前方、z=高度（米）。"""

    def __init__(self, axes: str, offset: str = "0,0,0", yaw: float = 0.0):
        self.axes = [(a.lstrip("-"), -1.0 if a.startswith("-") else 1.0) for a in axes.split(",")]
        off = [float(v) for v in offset.split(",")]
        self.offset = (off + [0.0, 0.0, 0.0])[:3]   # 左右, 前方, 高度 的平移（米），对齐到 LD2450
        self.cos, self.sin = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))   # 水平面内先转 yaw 度再平移
        self.targets: list = []
        self.cloud: list = []          # 原始点云（已换算），[[左右, 前方, 高度, 多普勒, 聚类号], ...]
        self.cloud_time = 0.0
        self.cloud_frames = 0
        self.cloud_on = False
        self.frames = 0
        self.port = None
        self.error = None
        self.last_frame = 0.0
        self.times: deque = deque(maxlen=50)

    def map_point(self, t: dict) -> list:
        m = self.map(t)
        return [round(m["x"], 2), round(m["y"], 2), round(m["z"], 2), t["dop"], t["id"]]

    def map(self, t: dict) -> dict:
        lat, fwd, hgt = (t[k] * sgn for k, sgn in self.axes)
        lat, fwd = self.cos * lat - self.sin * fwd, self.sin * lat + self.cos * fwd
        lat, fwd, hgt = lat + self.offset[0], fwd + self.offset[1], hgt + self.offset[2]
        return {"id": t["id"], "x": round(lat, 3), "y": round(fwd, 3), "z": round(hgt, 3),
                "raw": [t["x"], t["y"], t["z"]]}

    def summary(self) -> dict:
        ft = list(self.times)
        fps = (len(ft) - 1) / max(ft[-1] - ft[0], 1e-6) if len(ft) > 1 else 0.0
        stale = time.time() - self.last_frame > 1.0
        return {"port": self.port, "fps": round(fps, 1), "frames": self.frames,
                "targets": [] if stale else self.targets, "error": self.error,
                "cloud": self.cloud if time.time() - self.cloud_time < 0.5 else [],
                "cloud_frames": self.cloud_frames,
                "zref": self.offset[2]}


def ld6004_loop(state: State, aux: Aux, port: str):
    """读 LD6004（TinyFrame 协议，115200），断线 / 静默卡死都自动重连。"""
    import struct

    import serial
    from ld6004 import CMD_CLOUD_ON, CMD_TARGET_ON, TYPE_CONTROL, TYPE_POINT_CLOUD, TYPE_TARGET, Parser, encode, parse_targets

    last_err = None
    while True:
        try:
            ser = serial.Serial(port, 115200, timeout=0.2)
            ser.reset_input_buffer()
            ser.write(encode(1, TYPE_CONTROL, struct.pack("<I", CMD_TARGET_ON)))  # 打开目标上报
            if aux.cloud_on:
                time.sleep(0.1)
                ser.write(encode(2, TYPE_CONTROL, struct.pack("<I", CMD_CLOUD_ON)))   # 打开原始点云
            aux.port = port
            log(f"LD6004 已打开 {port}")
            p, opened = Parser(), time.time()
            while True:
                for typ, pl in p.feed(ser.read(ser.in_waiting or 1)):
                    if typ == TYPE_POINT_CLOUD:
                        pts = [aux.map_point(t) for t in parse_targets(pl)]
                        if state.max_range:
                            pts = [q for q in pts if math.hypot(q[0], q[1]) <= state.max_range]
                        aux.cloud, aux.cloud_time = pts, time.time()
                        aux.cloud_frames += 1
                        continue
                    if typ != TYPE_TARGET:
                        continue
                    now = time.time()
                    ts = [aux.map(t) for t in parse_targets(pl)]
                    if state.max_range:   # 和 LD2450 一样，太远的（多是反射鬼影）丢掉
                        ts = [t for t in ts if math.hypot(t["x"], t["y"]) <= state.max_range]
                    aux.targets = ts
                    aux.frames += 1
                    aux.last_frame = now
                    aux.times.append(now)
                    if aux.error or last_err:
                        log("LD6004 开始收到数据")
                    aux.error = last_err = None
                    with state.cond:
                        state.cond.notify_all()
                if time.time() - max(aux.last_frame, opened) > STALL_SECONDS:
                    raise IOError(f"{STALL_SECONDS:.0f} 秒没有数据（查 3.3V 供电、TX/RX、插头方向）")
        except Exception as exc:  # noqa: BLE001
            msg = f"LD6004 串口异常: {exc}，重连中…"
            aux.error = msg
            if msg != last_err:
                log(msg)
                last_err = msg
            try:
                ser.close()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(2)


def demo_loop(state: State):
    t0 = time.time()
    state.port = "demo"
    while True:
        t = time.time() - t0
        tg = [{"id": 1, "x": round(1.2 * math.sin(t * .6), 3), "y": round(2.5 + .8 * math.cos(t * .6), 3),
               "v": int(40 * math.cos(t * .6))}]
        if int(t) % 10 < 7:
            tg.append({"id": 2, "x": round(-1.5 + .3 * math.sin(t), 3), "y": round(4 + math.sin(t * .3), 3),
                       "v": int(-20 * math.sin(t * .3))})
        state.bytes += 30
        state.push(tg)
        time.sleep(0.1)


PAGE = r"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>毫米波感知 · __NODE__</title>
<style>
:root{--bg:#090d13;--card:#0f151d;--line:#1c2633;--t1:#e6edf3;--t2:#8b98a5;--t3:#566270;--a:#338ced;--b:#e76624;--ok:#0aac23;--bad:#eb6263}
*{box-sizing:border-box}
html,body{margin:0;height:100%}
body{display:flex;flex-direction:column;background:radial-gradient(1400px 700px at 25% -15%,#13233a 0%,var(--bg) 62%) fixed;color:var(--t1);
 font:14px/1.45 -apple-system,BlinkMacSystemFont,"SF Pro Text","PingFang SC","Microsoft YaHei",sans-serif;-webkit-font-smoothing:antialiased}
header{display:flex;align-items:center;gap:10px;padding:14px 20px 12px;flex-wrap:wrap}
.brand{display:flex;align-items:baseline;gap:8px;margin-right:10px}
.brand b{font-size:17px;font-weight:650;letter-spacing:.4px}
.brand span{color:var(--t2);font-size:13px}
.pill{display:inline-flex;align-items:center;gap:8px;height:30px;padding:0 12px;border:1px solid var(--line);border-radius:999px;background:#0e141bcc;color:var(--t2);font-size:12.5px;white-space:nowrap}
.pill b{color:var(--t1);font-weight:600;font-variant-numeric:tabular-nums}
.pill.err{color:var(--bad);border-color:#eb626355}
.dot{width:8px;height:8px;border-radius:50%;background:var(--t3);flex:none}
.dot.live{background:var(--ok);box-shadow:0 0 0 0 #0aac2366;animation:pulse 2s infinite}
@keyframes pulse{0%{box-shadow:0 0 0 0 #0aac2380}70%{box-shadow:0 0 0 7px #0aac2300}100%{box-shadow:0 0 0 0 #0aac2300}}
.sw{width:10px;height:10px;flex:none}
.sw.a{border-radius:50%;background:var(--a)}
.sw.b{background:var(--b);transform:rotate(45deg) scale(.85);border-radius:2px}
.sw.c{border:2px solid var(--t1);border-radius:2px;width:12px;height:9px}
main{flex:1;min-height:0;display:grid;grid-template-columns:minmax(0,1fr) minmax(340px,410px);gap:14px;padding:0 20px 20px}
.card{background:linear-gradient(180deg,#111924 0%,#0d131b 100%);border:1px solid var(--line);border-radius:16px;display:flex;flex-direction:column;min-height:0;overflow:hidden;box-shadow:0 10px 30px #0006}
.card h3{margin:0;padding:13px 16px 4px;font-size:12.5px;font-weight:600;color:var(--t2);letter-spacing:.6px;display:flex;justify-content:space-between;align-items:center;gap:10px}
.legend{display:flex;gap:14px;font-weight:400;letter-spacing:0;flex-wrap:wrap}
.legend span{display:inline-flex;align-items:center;gap:6px}
.legend i.l{width:16px;border-top:1.5px dashed var(--t2)}
.side{display:flex;flex-direction:column;gap:14px;min-height:0;overflow:auto}
.cv{position:relative;flex:1;min-height:0}
.cv canvas{position:absolute;inset:0;width:100%;height:100%;display:block}
#radar{min-height:420px}
#cam{display:none}
#vw{position:relative;margin:6px 12px 12px;aspect-ratio:4/3;border-radius:10px;overflow:hidden;background:#000}
#vid,#ov{position:absolute;inset:0;width:100%;height:100%}
#vid{object-fit:cover}
#hcv{height:170px;flex:none;margin:0 4px 8px}
#hcard{flex:none}
.note{color:var(--t3);font-size:11.5px;font-weight:400;letter-spacing:0}
table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
th{color:var(--t3);font-weight:500;font-size:11.5px;text-align:right;padding:6px 16px 4px}
td{padding:7px 16px;text-align:right;border-top:1px solid #18212c}
th:first-child,td:first-child{text-align:left}
td:first-child{display:flex;align-items:center;gap:8px;color:var(--t1);font-weight:600}
td{color:#c9d3dc}
#tlist{padding-bottom:8px}
.empty{color:var(--t3);text-align:center!important;padding:18px}
#tip{position:fixed;pointer-events:none;z-index:9;display:none;background:#0b1118f2;border:1px solid #2a3646;border-radius:10px;padding:8px 11px;font-size:12px;color:var(--t2);box-shadow:0 8px 24px #000a;font-variant-numeric:tabular-nums;white-space:nowrap}
#tip b{color:var(--t1)}
#tip .h{display:flex;align-items:center;gap:7px;color:var(--t1);font-weight:600;margin-bottom:3px}
@media (max-width:1000px){html,body{height:auto}main{grid-template-columns:1fr}#radar{height:auto;min-height:0}#radar .cv{flex:none;aspect-ratio:1.3}header{padding:12px 14px 10px}main{padding:0 12px 16px}.side{overflow:visible}}
/* 展示屏模式（树莓派接显示屏，/?kiosk=1）：一屏放下、不滚动、不显示鼠标 */
html.kiosk,html.kiosk body{height:100%;overflow:hidden;cursor:none}
html.kiosk header{padding:8px 12px;gap:6px}
html.kiosk main{grid-template-columns:minmax(0,1fr) minmax(250px,min(410px,34vw));gap:10px;padding:0 12px 12px}
html.kiosk #radar{min-height:0;height:auto}
html.kiosk #radar .cv{flex:1;aspect-ratio:auto}
html.kiosk .side{overflow:hidden;gap:10px}
@media (max-height:820px){html.kiosk #tcard{display:none}}
@media (max-height:560px){html.kiosk #hcv{height:120px}}
/* 跌倒报警：屏幕四周红光呼吸 + 顶部横幅 */
#alarm{position:fixed;inset:0;pointer-events:none;z-index:40;display:none;
 box-shadow:inset 0 0 0 3px #ff3b30,inset 0 0 70px 18px rgba(255,59,48,.75),inset 0 0 220px 60px rgba(255,59,48,.30);animation:aglow 1s ease-in-out infinite alternate}
@keyframes aglow{from{opacity:.35}to{opacity:1}}
#abar{position:fixed;top:14px;left:50%;transform:translateX(-50%);z-index:41;display:none;align-items:center;gap:16px;max-width:calc(100vw - 24px);
 padding:12px 14px 12px 18px;border-radius:14px;background:linear-gradient(180deg,#3a0d0d,#250808);border:1px solid #ff3b3088;box-shadow:0 12px 40px #000a,0 0 30px #ff3b3044}
#abar .ic{width:34px;height:34px;flex:none;border-radius:50%;background:#ff3b30;display:grid;place-items:center;color:#fff;font-weight:800;font-size:20px;animation:aglow .5s ease-in-out infinite alternate}
#abar b{display:block;color:#fff;font-size:17px;letter-spacing:.5px}
#abar small{display:block;color:#ffb4ae;font-size:12.5px;margin-top:2px}
/* 浏览器规定点过页面才能出声：没点过时底部常驻提示，报警时变红闪 */
#sndhint{position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:42;display:none;padding:10px 18px;border-radius:999px;
 background:#2a1f0bcc;border:1px solid #f2b84b88;color:#f2b84b;font-size:13.5px;box-shadow:0 8px 24px #0008;pointer-events:none;white-space:nowrap}
body.sndoff.hasalarm #sndhint{display:block}
body.sndoff.alarming #sndhint{background:#ff3b30;border-color:#ff3b30;color:#fff;font-weight:700;font-size:16px;animation:aglow .5s ease-in-out infinite alternate}
html.kiosk #sndhint{display:none!important}
#abar button{height:34px;padding:0 14px;border-radius:9px;border:1px solid #ffffff40;background:#ffffff14;color:#fff;font-size:13px;cursor:pointer;white-space:nowrap}
#abar button.main{background:#ff3b30;border-color:#ff3b30;font-weight:700}
body.alarming #alarm,body.alarming #abar{display:flex}
button.pill{cursor:pointer;font:inherit;font-size:12.5px}
button.pill:hover{border-color:#2d3b4d;color:var(--t1)}
.pill.warn{color:#f2b84b;border-color:#f2b84b66}
select.pill{cursor:pointer;font:inherit;font-size:12.5px;color:var(--t1);appearance:none;-webkit-appearance:none;padding-right:26px;
 background:#0e141bcc url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6'%3E%3Cpath d='M1 1l4 4 4-4' stroke='%238b98a5' fill='none' stroke-width='1.5'/%3E%3C/svg%3E") no-repeat right 10px center}
#pzone .zi{width:12px;height:10px;border-radius:3px;border:1.5px solid #3fb950;background:#3fb95033;flex:none}
#pzone.off{color:var(--t3)}#pzone.off .zi{border-color:var(--t3);background:none}
/* 场地推断动画：侧栏小卡片自动循环，点击全屏弹层 */
#animcard{display:none;flex:none;cursor:zoom-in;transition:border-color .2s,box-shadow .2s}
#animcard:hover{border-color:#22d3ee66;box-shadow:0 10px 30px #0006,0 0 0 1px #22d3ee33,0 0 24px #22d3ee22}
#aw{position:relative;margin:6px 12px 12px;aspect-ratio:16/9;border-radius:10px;overflow:hidden;background:#05090f;border:1px solid #16324a}
#aw video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block;transition:opacity .5s}
#aw .scan{position:absolute;inset:0;pointer-events:none;background:linear-gradient(180deg,transparent 0,#22d3ee14 50%,transparent 100%);
 height:40%;animation:awscan 3.2s linear infinite;mix-blend-mode:screen}
@keyframes awscan{from{transform:translateY(-100%)}to{transform:translateY(250%)}}
#amodal{position:fixed;inset:0;z-index:60;display:none;align-items:center;justify-content:center;background:#02060bdd;backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px)}
#amodal.on{display:flex;animation:amin .25s ease-out}
@keyframes amin{from{opacity:0}to{opacity:1}}
#amodal .mwrap{display:flex;flex-direction:column;gap:10px;width:min(92vw,calc((88vh - 56px)*16/9))}
#mtabs{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
#mtabs button[data-i]{padding:8px 16px;border-radius:999px;border:1px solid #22d3ee33;background:#0b1118cc;color:#8b98a5;
 font:600 14px -apple-system,"PingFang SC","Noto Sans CJK SC",sans-serif;cursor:pointer;transition:color .2s,border-color .2s,background .2s}
#mtabs button[data-i]:hover{color:#e6edf3;border-color:#22d3ee88}
#mtabs button.on,#mtabs button.on:hover{color:#02121a;background:#22d3ee;border-color:#22d3ee}
#amodal .box{position:relative;width:100%;aspect-ratio:16/9;border-radius:14px;overflow:hidden;border:1px solid #22d3ee55;background:#000;
 box-shadow:0 30px 80px #000c,0 0 40px #22d3ee22}
#amodal video{position:absolute;inset:0;width:100%;height:100%;display:block;background:#000}
#aclose{margin-left:auto;flex:none;width:36px;height:36px;border-radius:50%;border:1px solid #ffffff33;background:#0b1118cc;color:#e6edf3;font-size:16px;cursor:pointer}
#aclose:hover{border-color:#22d3ee;color:#22d3ee}
/* 产品迭代图集：上方大图（模糊底），下方说明 + 缩略图 */
#gal{position:absolute;inset:0;display:none;overflow:hidden}
#gbg{position:absolute;inset:-40px;background:center/cover no-repeat;filter:blur(28px) brightness(.32)}
#gimg{position:absolute;left:0;top:0;width:100%;height:calc(100% - 86px);object-fit:contain;animation:gin .35s ease-out}
@keyframes gin{from{opacity:.2}to{opacity:1}}
#gbar{position:absolute;left:0;right:0;bottom:0;height:86px;display:flex;align-items:center;gap:16px;padding:0 18px;background:#05090fe6;border-top:1px solid #16324a}
#gcap{flex:1;min-width:0}#gcap b{display:block;color:#22d3ee;font-size:15px;margin-bottom:4px}#gcap span{color:#c9d4de;font-size:14px;line-height:1.4}
#gthumbs{display:flex;gap:6px;flex:none}
#gthumbs button{width:46px;height:58px;border-radius:6px;border:2px solid transparent;background:#111 center/cover no-repeat;cursor:pointer;opacity:.55;padding:0;transition:opacity .2s,border-color .2s}
#gthumbs button:hover{opacity:.9}#gthumbs button.on{opacity:1;border-color:#22d3ee}
#gal .nav{position:absolute;top:calc(50% - 43px);transform:translateY(-50%);width:44px;height:44px;border-radius:50%;border:1px solid #ffffff33;
 background:#0b1118b0;color:#e6edf3;font-size:24px;line-height:1;cursor:pointer}
#gal .nav:hover{border-color:#22d3ee;color:#22d3ee}#gprev{left:14px}#gnext{right:14px}
@media (max-width:760px){#gthumbs{display:none}#gbar{height:76px}#gimg{height:calc(100% - 76px)}}
html.kiosk #animcard,html.kiosk #amodal{display:none!important}
/* 手机 App 演示：平时循环播 App 导览视频，雷达报警时切到报警流程视频（都是模拟器里录好的，不接真实数据） */
#phonecard{display:none;flex:none;align-items:center;padding-bottom:14px;--ph:540px}
#phonecard h3{align-self:stretch;white-space:nowrap}
main.ph3{grid-template-columns:minmax(0,1fr) minmax(330px,400px) auto}
.phone{position:relative;height:var(--ph);width:calc((var(--ph) - 20px)*.45 + 20px);margin:14px 24px 0;padding:10px;border-radius:calc(var(--ph)*.07);cursor:pointer;isolation:isolate;
 background:linear-gradient(150deg,#465061 0%,#161a21 35%,#0b0e13 100%);box-shadow:inset 0 0 0 1.5px #5a6577,inset 0 0 0 4px #0b0e13,0 26px 60px #000b,0 0 0 1px #000;transition:box-shadow .35s}
.phone::before,.phone::after{content:"";position:absolute;width:3px;border-radius:3px;background:linear-gradient(90deg,#596476,#2a313c)}
.phone::before{right:-3px;top:22%;height:9%}
.phone::after{left:-3px;top:16%;height:14%}
.phone .scr{position:relative;width:100%;height:100%;border-radius:calc(var(--ph)*.055);overflow:hidden;background:#f4f4f4}
.phone video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block;transition:opacity .4s}
.phone .glare{position:absolute;inset:0;pointer-events:none;background:linear-gradient(115deg,#ffffff14 0%,#ffffff00 32%)}
.phone.alarm{box-shadow:inset 0 0 0 1.5px #ff6a60,inset 0 0 0 4px #0b0e13,0 26px 60px #000b;animation:pshake .55s ease-in-out 2}
/* 报警红光：屏幕四周向内的红光 + 手机外圈红色光晕，一起呼吸闪 */
.phone .redge,.phone .halo{position:absolute;pointer-events:none;opacity:0}
.phone .redge{inset:0;z-index:3;border-radius:inherit;box-shadow:inset 0 0 0 3px #ff3b30,inset 0 0 30px 9px rgba(255,59,48,.85),inset 0 0 80px 18px rgba(255,59,48,.22)}
.phone .halo{inset:-10px;z-index:-1;border-radius:calc(var(--ph)*.085);box-shadow:0 0 0 2px #ff3b30,0 0 44px 16px rgba(255,59,48,.75),0 0 110px 34px rgba(255,59,48,.32)}
.phone.alarm .redge,.phone.alarm .halo{animation:aglow .5s ease-in-out infinite alternate}
#phonecard.alarm{border-color:#ff3b3099;animation:pcard 1s ease-in-out infinite alternate}
@keyframes pcard{from{box-shadow:0 10px 30px #0006,0 0 0 1px #ff3b3022}to{box-shadow:0 10px 30px #0006,0 0 0 1px #ff3b30aa,0 0 38px #ff3b3055}}
#phonecard.alarm #pnote{color:#fff;background:#ff3b30;border-radius:999px;padding:1px 9px;font-weight:700;animation:aglow .5s ease-in-out infinite alternate}
@keyframes pshake{0%,100%{transform:translateX(0)}20%{transform:translateX(-5px) rotate(-1deg)}40%{transform:translateX(5px) rotate(1deg)}60%{transform:translateX(-3px)}80%{transform:translateX(3px)}}
#phonecard.alarm h3>span:first-child{color:#ff6a60}
#pcap{align-self:stretch;margin:14px 18px 0;min-height:54px;text-align:center}
#pcap b{display:block;font-size:14px;color:var(--t1);letter-spacing:.4px}
#pcap small{display:block;margin-top:3px;font-size:12.5px;color:var(--t2);line-height:1.45}
#pcap.fade b,#pcap.fade small{animation:pfade .45s ease-out}
@keyframes pfade{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
#pdots{display:flex;justify-content:center;gap:6px;margin-top:10px}
#pdots i{width:6px;height:6px;border-radius:3px;background:#2a3646;transition:all .3s}
#pdots i.on{width:18px;background:#22d3ee}
#phonecard.alarm #pdots i.on{background:#ff3b30}
/* 扫码下载 App：白底二维码 + 青色取景角 + 扫描线，配网页的仪表风 */
#pqr{align-self:stretch;display:flex;align-items:center;gap:15px;margin:14px 16px 0;padding:12px 14px;border:1px solid #22d3ee2e;border-radius:14px;
 background:linear-gradient(135deg,#0f1c27 0%,#0b1118 70%);box-shadow:inset 0 1px 0 #ffffff08,0 0 26px #22d3ee0d}
#pqr .qrf{position:relative;flex:none;width:104px;height:104px;margin:5px;padding:5px;background:#fff;border-radius:10px;box-shadow:0 0 18px #22d3ee26}
#pqr .qrf img{width:100%;height:100%;display:block}
#pqr .qrf::after{content:"";position:absolute;inset:-6px;pointer-events:none;--c:#22d3ee;
 background:linear-gradient(var(--c),var(--c)) 0 0/15px 2px,linear-gradient(var(--c),var(--c)) 0 0/2px 15px,
  linear-gradient(var(--c),var(--c)) 100% 0/15px 2px,linear-gradient(var(--c),var(--c)) 100% 0/2px 15px,
  linear-gradient(var(--c),var(--c)) 0 100%/15px 2px,linear-gradient(var(--c),var(--c)) 0 100%/2px 15px,
  linear-gradient(var(--c),var(--c)) 100% 100%/15px 2px,linear-gradient(var(--c),var(--c)) 100% 100%/2px 15px;background-repeat:no-repeat}
#pqr .qrf i{position:absolute;left:3px;right:3px;top:6px;height:2px;border-radius:2px;pointer-events:none;opacity:.5;
 background:linear-gradient(90deg,#22d3ee00,#22d3ee,#22d3ee00);box-shadow:0 0 8px #22d3ee;animation:qscan 2.4s ease-in-out infinite alternate}
@keyframes qscan{to{top:calc(100% - 8px)}}
#pqr .qt{min-width:0}
#pqr .qt b{display:block;font-size:15px;color:var(--t1);letter-spacing:.6px;white-space:nowrap}
#pqr .qt small{display:block;margin-top:5px;font-size:12px;color:var(--t2);line-height:1.55}
#pqr .qt .tag{display:inline-flex;align-items:center;gap:5px;margin-top:8px;font-size:11px;color:#22d3ee;border:1px solid #22d3ee4d;border-radius:999px;padding:1px 9px;background:#22d3ee0f}
#pqr .qt .tag::before{content:"";width:5px;height:5px;border-radius:50%;background:#22d3ee;box-shadow:0 0 6px #22d3ee}
#pphone .pi{width:8px;height:13px;border-radius:2.5px;border:1.5px solid #22d3ee;flex:none}
#pphone.off{color:var(--t3)}#pphone.off .pi{border-color:var(--t3)}
html.kiosk main.ph3{grid-template-columns:minmax(0,1fr) minmax(250px,min(380px,30vw)) auto}
</style></head><body>
<div id="alarm"></div>
<div id="sndhint">点一下页面任意处，开启跌倒报警声音</div>
<div id="abar"><div class="ic">!</div><div><b id="atitle">检测到跌倒</b><small id="asub"></small></div>
 <button id="amute">静音</button><button class="main" id="aack">确认解除</button></div>
<header>
 <div class="brand"><b>毫米波人体感知</b><span>节点 __NODE__</span></div>
 <span class="pill" id="conn"><i class="dot"></i>连接中…</span>
 <span class="pill" id="pa"><i class="sw a"></i>LD2450 · 24 GHz</span>
 <span class="pill" id="pb" style="display:none"><i class="sw b"></i>LD6004 · 60 GHz</span>
 <span class="pill" id="pv" style="display:none"><i class="sw a"></i>竖装 LD2450</span>
 <span class="pill" id="pc" style="display:none"><i class="sw c"></i>摄像头</span>
 <span class="pill warn" id="ppend" style="display:none"></span>
 <button class="pill" id="psnd" style="display:none">点击开启报警声音</button>
 <button class="pill" id="ptest" style="display:none">测试报警</button>
 <button class="pill" id="pzone" style="display:none" title="在俯视图上显示 / 隐藏走廊、柜台等场地分区"></button>
 <select class="pill" id="pscene" style="display:none" title="切换场景（换了地方要换一套分区）"></select>
 <button class="pill" id="pphone" style="display:none" title="显示 / 隐藏手机 App 演示"></button>
</header>
<main>
 <section class="card" id="radar">
  <h3><span>俯视图 · 雷达位于底部中心</span><span class="legend"><span><i class="sw a"></i>LD2450</span><span id="lgb" style="display:none"><i class="sw b"></i>LD6004</span><span id="lgc" style="display:none"><i class="l"></i>摄像头视野</span></span></h3>
  <div class="cv"><canvas id="rc"></canvas></div>
 </section>
 <div class="side">
  <section class="card" id="cam"><h3><span>摄像头 · YOLO</span><span class="legend"><span><i class="sw c" style="border-color:#ffffffaa"></i>YOLO 人框</span><span><i class="sw a"></i>雷达目标</span></span></h3>
   <div id="vw"><img id="vid" alt=""><canvas id="ov"></canvas></div></section>
  <section class="card" id="animcard" title="点击放大"><h3><span>场地推断 · 40 分钟轨迹回放</span><span class="note">点开看更多演示 ⤢</span></h3>
   <div id="aw"><video id="animv" muted loop playsinline preload="metadata"></video><div class="scan"></div></div></section>
  <section class="card" id="hcard"><h3><span id="htitle">高度 · 最近 15 秒</span><span class="note" id="zref">相对雷达</span></h3>
   <div class="cv" id="hcv"><canvas id="hc"></canvas></div></section>
  <section class="card" id="tcard"><h3><span>目标列表</span><span class="note" id="tcount"></span></h3>
   <table><thead><tr><th>目标</th><th>距离</th><th>方位</th><th id="th4">姿态 / 高度</th></tr></thead><tbody id="tlist"></tbody></table></section>
 </div>
 <section class="card" id="phonecard"><h3><span id="ptitle">家属手机 · App 演示</span><span class="note" id="pnote">点手机看报警流程</span></h3>
  <div class="phone" id="phone" title="点一下预览报警流程"><div class="scr">
   <video id="pv1" muted loop playsinline preload="auto" poster="media/app_tour.jpg"></video>
   <video id="pv2" muted playsinline preload="auto" style="opacity:0"></video><div class="glare"></div><div class="redge"></div></div><div class="halo"></div></div>
  <div id="pcap"><b></b><small></small><div id="pdots"></div></div>
  <div id="pqr"><div class="qrf"><img src="media/app_qr.png" alt="下载二维码"><i></i></div>
   <div class="qt"><b>扫码下载 App 体验</b><small>安卓手机扫码安装<br>连上展台 WiFi 即可登录</small><span class="tag">Android · 演示版</span></div></div></section>
</main>
<div id="tip"></div>
<div id="amodal"><div class="mwrap">
 <div id="mtabs"><button data-i="0">雷达扫描 · 场地推断</button><button data-i="1">跌倒报警 · 实拍对照</button><button data-i="2">产品迭代</button>
  <button id="aclose" title="关闭（Esc）">✕</button></div>
 <div class="box"><video id="animbig" muted loop playsinline controls></video>
  <div id="gal"><div id="gbg"></div><img id="gimg" alt=""><button class="nav" id="gprev" title="上一张（←）">‹</button><button class="nav" id="gnext" title="下一张（→）">›</button>
   <div id="gbar"><div id="gcap"><b id="gstep"></b><span id="gtxt"></span></div><div id="gthumbs"></div></div></div></div>
</div></div>
<script>
// 摄像头标定（820x616 画面）：u = CX + K·x/y，人框高 h = A/y；雷达 x 正方向 = 画面左侧
const CAL={CX:344,K:-295,A:648,W:820,H:616},CAMFOV=51;   // 2026-12-19 装盒后用 captures/calib2/step1 重新拟合（旧值 347/-324/683）
const R=6,FOV=60,TRAIL=3500,HWIN=15000,LIVE=700,FADE=500;
const CA="#338ced",CB="#e76624",T1="#e6edf3",T2="#8b98a5",T3="#566270",SURF="#0b1118";
const $=id=>document.getElementById(id);
const KIOSK=new URLSearchParams(location.search).has("kiosk");if(KIOSK)document.documentElement.classList.add("kiosk");
const rc=$('rc'),ctx=rc.getContext('2d'),hc=$('hc'),hx=hc.getContext('2d'),ov=$('ov'),oc=ov.getContext('2d'),tip=$('tip');
let data=null,lastMsg=0,camOn=false,prev=performance.now(),mouse=null,hmouse=null,zref=0,hasB=false,lastTable=0;
const tracks={};   // "a1" = LD2450 目标 1，"b1" = LD6004 目标 1
const NAME={a:"LD2450",b:"LD6004"},COLOR={a:CA,b:CB};

function fit(c){const r=c.getBoundingClientRect(),d=devicePixelRatio;const w=Math.round(r.width*d),h=Math.round(r.height*d);if(c.width!==w||c.height!==h){c.width=w;c.height=h}}
function geo(){const d=devicePixelRatio,W=rc.width,H=rc.height,pad=30*d,top=34*d,half=Math.sin(FOV*Math.PI/180);
 const s=Math.min((W-2*pad)/(2*R*half),(H-top-pad)/(R*1.0));const oy=Math.min(H-pad,(H+R*s)/2+top/2);return{s,ox:W/2,oy,d}}
function P(g,x,y){return [g.ox-x*g.s,g.oy-y*g.s]}   // x 正 → 左，和摄像头画面一致
const dist=o=>Math.hypot(o.x,o.y);
const bearing=o=>{const a=Math.atan2(o.x,o.y)*180/Math.PI;return Math.abs(a)<1.5?"正前":(a>0?"左 ":"右 ")+Math.abs(a).toFixed(0)+"°"};
const sg=v=>(v>=0?"+":"")+v.toFixed(2);

function ingest(key,list,now){for(const t of list){const k=key+t.id;let o=tracks[k];
  if(!o)o=tracks[k]={k,s:key,id:t.id,pts:[],dx:t.x,dy:t.y};
  const z=t.z!==undefined?t.z:t.h;
  o.x=t.x;o.y=t.y;o.z=z;o.v=t.v;o.raw=t.raw;o.last=now;o.pts.push({t:now,x:t.x,y:t.y,z});posture(o)}}
// 姿态：高度做指数平滑，0.90~1.00 m 之间保持上一个状态，避免来回跳
const POST={stand:"站立",sit:"坐 / 蹲",low:"很低"};
function hasH(o){return o.hs!=null&&Date.now()-o.zt<1500}
function posture(o){if(o.z==null||o.s!=="a")return;o.zt=Date.now();o.hs=o.hs==null?o.z:o.hs*0.7+o.z*0.3;const h=o.hs;
 if(h>1.0)o.post=POST.stand;else if(h<0.40)o.post=POST.low;else if(h<0.90)o.post=POST.sit;else if(!o.post)o.post=h>=0.95?POST.stand:POST.sit}
function alive(o,now){const age=now-o.last;return age<LIVE?1:Math.max(0,1-(age-LIVE)/FADE)}

function wedge(c,g,a0,a1,r){c.beginPath();c.moveTo(g.ox,g.oy);c.arc(g.ox,g.oy,r,a0,a1);c.closePath()}
let placed=[];
function label(c,x,y,col,l1,l2,d,W){c.font=`600 ${12*d}px -apple-system,"PingFang SC",sans-serif`;const w1=c.measureText(l1).width;
 c.font=`${11*d}px -apple-system,"PingFang SC",sans-serif`;const w2=c.measureText(l2).width;const w=Math.max(w1,w2)+18*d,h=38*d;
 const cand=[[x+16*d,y-h/2],[x-16*d-w,y-h/2],[x+14*d,y-h-10*d],[x+14*d,y+10*d],[x-14*d-w,y-h-10*d],[x-14*d-w,y+10*d],[x+16*d,y-h*1.6-14*d],[x+16*d,y+h*0.6+14*d]];
 const hit=(a,b)=>a[0]<b[0]+b[2]+4*d&&b[0]<a[0]+a[2]+4*d&&a[1]<b[1]+b[3]+4*d&&b[1]<a[1]+a[3]+4*d;
 let lx,ly;for(const [cx,cy] of cand){if(cx<4*d||cx+w>W-4*d)continue;const rr=[cx,cy,w,h];if(!placed.some(p=>hit(p,rr))){lx=cx;ly=cy;break}}
 if(lx===undefined){lx=x+16*d;ly=y-h/2;if(lx+w>W-6*d)lx=x-16*d-w}
 if(Math.hypot(lx+(lx<x?w:0)-x,ly+h/2-y)>30*d){c.strokeStyle=col+"66";c.lineWidth=d;c.beginPath();c.moveTo(x,y);c.lineTo(lx<x?lx+w:lx,Math.max(ly+6*d,Math.min(ly+h-6*d,y)));c.stroke()}
 placed.push([lx,ly,w,h]);
 c.fillStyle="#0a0f16e6";c.strokeStyle=col+"88";c.lineWidth=d;c.beginPath();c.roundRect(lx,ly,w,h,7*d);c.fill();c.stroke();
 c.fillStyle=col;c.fillRect(lx,ly+8*d,2.5*d,h-16*d);
 c.fillStyle=T1;c.font=`600 ${12*d}px -apple-system,"PingFang SC",sans-serif`;c.fillText(l1,lx+10*d,ly+16*d);
 c.fillStyle=T2;c.font=`${11*d}px -apple-system,"PingFang SC",sans-serif`;c.fillText(l2,lx+10*d,ly+30*d)}

function drawRadar(now,dt){fit(rc);const g=geo(),d=g.d,s=g.s,W=rc.width,H=rc.height,A=FOV*Math.PI/180,a0=-Math.PI/2-A,a1=-Math.PI/2+A,Rp=R*s;
 ctx.clearRect(0,0,W,H);
 // 扇形底色
 let gr=ctx.createRadialGradient(g.ox,g.oy,0,g.ox,g.oy,Rp);gr.addColorStop(0,"rgba(51,140,237,.20)");gr.addColorStop(.6,"rgba(51,140,237,.07)");gr.addColorStop(1,"rgba(51,140,237,.02)");
 ctx.fillStyle=gr;wedge(ctx,g,a0,a1,Rp);ctx.fill();
 // 距离环（每 0.5 m 一条细线，整米加粗）
 for(let r=0.5;r<=R+1e-6;r+=0.5){const whole=Math.abs(r-Math.round(r))<1e-6;ctx.strokeStyle=whole?"rgba(148,163,184,.22)":"rgba(148,163,184,.08)";ctx.lineWidth=d;
  ctx.beginPath();ctx.arc(g.ox,g.oy,r*s,a0,a1);ctx.stroke()}
 ctx.strokeStyle="rgba(148,163,184,.30)";ctx.beginPath();ctx.arc(g.ox,g.oy,Rp,a0,a1);ctx.stroke();
 // 方位线
 for(let deg=-60;deg<=60;deg+=15){const a=-Math.PI/2+deg*Math.PI/180;ctx.strokeStyle=deg%30?"rgba(148,163,184,.06)":"rgba(148,163,184,.14)";
  ctx.beginPath();ctx.moveTo(g.ox,g.oy);ctx.lineTo(g.ox+Math.cos(a)*Rp,g.oy+Math.sin(a)*Rp);ctx.stroke();
  if(deg%30===0){ctx.fillStyle=T3;ctx.font=`${11*d}px -apple-system,sans-serif`;ctx.textAlign="center";
   ctx.fillText(Math.abs(deg)+"°",g.ox+Math.cos(a)*(Rp+(Math.abs(deg)===60?26:15)*d),g.oy+Math.sin(a)*(Rp+15*d)+4*d)}}
 // 距离数字沿右侧边
 ctx.fillStyle=T3;ctx.font=`${11*d}px -apple-system,sans-serif`;ctx.textAlign="left";
 for(let r=1;r<=R;r++){ctx.fillText(r+" m",g.ox+Math.cos(a1)*r*s+6*d,g.oy+Math.sin(a1)*r*s+4*d)}
 ctx.textAlign="left";
 drawZones(g,a0,a1,Rp);
 // 摄像头视野
 if(camOn){ctx.setLineDash([5*d,5*d]);ctx.strokeStyle="rgba(230,237,243,.28)";ctx.lineWidth=d;for(const sgn of[-1,1]){const a=-Math.PI/2+sgn*CAMFOV/2*Math.PI/180;
  ctx.beginPath();ctx.moveTo(g.ox,g.oy);ctx.lineTo(g.ox+Math.cos(a)*Rp,g.oy+Math.sin(a)*Rp);ctx.stroke()}ctx.setLineDash([])}
 // 扫描光束（装饰，往返扫）
 const ph=(now%5000)/5000,tri=ph<.5?ph*2:2-ph*2,dir=ph<.5?1:-1,sa=a0+(a1-a0)*tri,tw=0.28;
 for(let i=0;i<14;i++){const f=i/14,b0=sa-dir*tw*(1-f),b1=sa-dir*tw*(1-f-1/14);
  ctx.fillStyle=`rgba(96,170,255,${0.075*f*f})`;wedge(ctx,g,Math.min(b0,b1),Math.max(b0,b1),Rp);ctx.fill()}
 ctx.strokeStyle="rgba(130,190,255,.35)";ctx.lineWidth=1.2*d;ctx.beginPath();ctx.moveTo(g.ox,g.oy);ctx.lineTo(g.ox+Math.cos(sa)*Rp,g.oy+Math.sin(sa)*Rp);ctx.stroke();
 // 跌倒位置（只知道距离，画一整段红弧）
 const AL=data&&data.alarm&&data.alarm.active;
 if(AL&&AL.r!=null&&AL.r<=R){const p=0.55+0.45*Math.sin(now/160);ctx.lineWidth=10*d;ctx.strokeStyle=`rgba(255,59,48,${0.25*p})`;ctx.beginPath();ctx.arc(g.ox,g.oy,AL.r*s,a0,a1);ctx.stroke();
  ctx.lineWidth=2*d;ctx.strokeStyle=`rgba(255,59,48,${0.6+0.4*p})`;ctx.beginPath();ctx.arc(g.ox,g.oy,AL.r*s,a0,a1);ctx.stroke();
  ctx.fillStyle="#ff6b61";ctx.font=`600 ${12*d}px -apple-system,"PingFang SC",sans-serif`;ctx.textAlign="center";
  ctx.fillText(`跌倒位置 ≈ ${AL.r.toFixed(1)} m`,g.ox,g.oy-AL.r*s-10*d);ctx.textAlign="left"}
 // 雷达本体
 let og=ctx.createRadialGradient(g.ox,g.oy,0,g.ox,g.oy,26*d);og.addColorStop(0,"rgba(120,180,255,.45)");og.addColorStop(1,"rgba(120,180,255,0)");
 ctx.fillStyle=og;ctx.beginPath();ctx.arc(g.ox,g.oy,26*d,0,7);ctx.fill();
 ctx.fillStyle=T1;ctx.beginPath();ctx.roundRect(g.ox-11*d,g.oy-4*d,22*d,8*d,3*d);ctx.fill();
 // 轨迹 + 目标
 const k=1-Math.exp(-dt/90),hover=[];placed=[];
 const list=Object.values(tracks).sort((p,q)=>p.s<q.s?-1:1);
 for(const o of list){const al=alive(o,now);o.pts=o.pts.filter(p=>now-p.t<HWIN);if(al<=0){if(!o.pts.length)delete tracks[o.k];continue}
  o.dx+=(o.x-o.dx)*k;o.dy+=(o.y-o.dy)*k;const c=COLOR[o.s];
  const tr=o.pts.filter(p=>now-p.t<TRAIL);ctx.lineCap="round";ctx.lineWidth=(o.s==="a"?2.5:2)*d;
  for(let i=1;i<tr.length;i++){const f=1-(now-tr[i].t)/TRAIL;if(tr[i].t-tr[i-1].t>600)continue;const [x0,y0]=P(g,tr[i-1].x,tr[i-1].y),[x1,y1]=P(g,tr[i].x,tr[i].y);
   ctx.strokeStyle=c;ctx.globalAlpha=al*0.55*f*f;ctx.beginPath();ctx.moveTo(x0,y0);ctx.lineTo(x1,y1);ctx.stroke()}
  ctx.globalAlpha=al;const [x,y]=P(g,o.dx,o.dy),r=(o.s==="a"?8:8.5)*d;
  let hg=ctx.createRadialGradient(x,y,0,x,y,r*3.4);hg.addColorStop(0,c+"70");hg.addColorStop(1,c+"00");ctx.fillStyle=hg;ctx.beginPath();ctx.arc(x,y,r*3.4,0,7);ctx.fill();
  const pp=((now+(o.s==="b"?800:0))%1800)/1800;ctx.strokeStyle=c;ctx.globalAlpha=al*(1-pp)*0.6;ctx.lineWidth=1.5*d;ctx.beginPath();ctx.arc(x,y,r*(1.2+pp*2.2),0,7);ctx.stroke();
  ctx.globalAlpha=al;ctx.fillStyle=c;ctx.strokeStyle=SURF;ctx.lineWidth=2.5*d;ctx.beginPath();
  if(o.s==="a")ctx.arc(x,y,r,0,7);else{ctx.moveTo(x,y-r*1.25);ctx.lineTo(x+r*1.25,y);ctx.lineTo(x,y+r*1.25);ctx.lineTo(x-r*1.25,y);ctx.closePath()}
  ctx.fill();ctx.stroke();
  const pt={x:o.dx,y:o.dy};hover.push({o,x,y,al,c,pt});ctx.globalAlpha=1}
 for(const {o,x,y,al,c,pt} of hover){ctx.globalAlpha=al;
  label(ctx,x,y,c,`${o.s==="a"?"T":"L6-"}${o.id}  ${dist(pt).toFixed(2)} m`,o.s==="a"?(hasH(o)?`${o.post||""} · 重心 ${o.hs.toFixed(2)} m`:`${bearing(pt)} · ${o.v>=0?"+":""}${o.v} cm/s`):`${bearing(pt)} · 高 ${sg(o.z)} m`,d,W);ctx.globalAlpha=1}
 if(!hover.length){ctx.fillStyle=T3;ctx.font=`${13*d}px -apple-system,"PingFang SC",sans-serif`;ctx.textAlign="center";ctx.fillText(data?"暂无目标":"等待数据…",g.ox,g.oy-Rp*0.45);ctx.textAlign="left"}
 // 悬停提示
 let best=null;if(mouse){for(const h of hover){const dd=Math.hypot(h.x-mouse.x*d,h.y-mouse.y*d);if(dd<28*d&&(!best||dd<best.dd))best={...h,dd}}}
 if(best){const o=best.o,pt={x:o.x,y:o.y};tip.style.display="block";tip.style.left=(mouse.cx+16)+"px";tip.style.top=(mouse.cy+12)+"px";
  tip.innerHTML=`<div class="h"><i class="sw ${o.s}"></i>${NAME[o.s]} · 目标 ${o.id}</div>距离 <b>${dist(pt).toFixed(2)} m</b> · 方位 <b>${bearing(pt)}</b><br>左右 <b>${sg(o.x)}</b> m · 前方 <b>${o.y.toFixed(2)}</b> m`+
   (o.s==="a"?`<br>径向速度 <b>${o.v} cm/s</b>${hasH(o)?`<br>姿态 <b>${o.post}</b> · 重心离地 <b>${o.hs.toFixed(2)} m</b>`:""}`:`<br>高度 <b>${sg(o.z)} m</b>${o.raw?` · 原始 ${o.raw.map(v=>v.toFixed(2)).join(", ")}`:""}`)}
 else if(!hmouse)tip.style.display="none"}

function drawHeight(now){fit(hc);const d=devicePixelRatio,W=hc.width,H=hc.height,L=44*d,Rr=54*d,T=10*d,B=22*d;hx.clearRect(0,0,W,H);
 const src=data&&data.vert?"a":"b",bs=Object.values(tracks).filter(o=>o.s===src&&o.pts.some(p=>p.z!=null));let lo=zref?0:-0.5,hi=zref?2:1.5;
 for(const o of bs)for(const p of o.pts)if(p.z!=null){lo=Math.min(lo,p.z);hi=Math.max(hi,p.z)}
 const CC=COLOR[src],NM=src==="a"?"T":"L6-";
 const step=hi-lo>4?1:0.5;if(src==="a"){lo=0;hi=Math.max(2,Math.ceil(hi/step)*step)}else{lo=Math.floor((lo-0.1)/step)*step;hi=Math.ceil((hi+0.1)/step)*step}
 const X=t=>L+(W-L-Rr)*(1-(now-t)/HWIN),Y=z=>T+(H-T-B)*(hi-z)/(hi-lo);
 hx.font=`${10.5*d}px -apple-system,sans-serif`;hx.lineWidth=d;
 for(let z=lo;z<=hi+1e-6;z+=step){hx.strokeStyle=Math.abs(z)<1e-6?"rgba(148,163,184,.35)":"rgba(148,163,184,.10)";hx.beginPath();hx.moveTo(L,Y(z));hx.lineTo(W-Rr,Y(z));hx.stroke();
  hx.fillStyle=T3;hx.textAlign="right";hx.fillText(Math.abs(z)<1e-6?(zref?"地面":"雷达"):(z>0&&!zref?"+":"")+z.toFixed(1),L-7*d,Y(z)+3.5*d)}
 hx.textAlign="left";
 if(src==="a"){hx.setLineDash([4*d,4*d]);hx.strokeStyle="rgba(230,237,243,.35)";hx.beginPath();hx.moveTo(L,Y(0.95));hx.lineTo(W-Rr,Y(0.95));hx.stroke();hx.setLineDash([]);
  hx.fillStyle=T2;hx.fillText("站 ↑ / 坐蹲 ↓",L+6*d,Y(0.95)-5*d);
  const FL=data.alarm&&data.alarm.config?data.alarm.config.low:null;
  if(FL!=null){hx.setLineDash([4*d,4*d]);hx.strokeStyle="rgba(255,59,48,.55)";hx.beginPath();hx.moveTo(L,Y(FL));hx.lineTo(W-Rr,Y(FL));hx.stroke();hx.setLineDash([]);
   hx.fillStyle="#ff6b61";hx.fillText("倒地线",L+6*d,Y(FL)-5*d)}}
 hx.fillStyle=T3;hx.textAlign="center";for(let s=15;s>=0;s-=5)hx.fillText(s?`-${s} s`:"现在",X(now-s*1000),H-6*d);hx.textAlign="left";
 if(!bs.length){hx.fillStyle=T3;hx.font=`${12*d}px -apple-system,"PingFang SC",sans-serif`;hx.textAlign="center";hx.fillText(src==="a"?"暂无测到高度的目标":hasB?"暂无 LD6004 目标":"未接 LD6004",(L+W-Rr)/2,src==="a"?Y(0.45):(T+H-B)/2);hx.textAlign="left";return}
 const ends=[];for(const o of bs){const pts=o.pts;if(!pts.length)continue;
  // 面积
  let gg=hx.createLinearGradient(0,T,0,H-B);gg.addColorStop(0,CC+"40");gg.addColorStop(1,CC+"00");
  hx.lineJoin="round";hx.lineCap="round";hx.lineWidth=2*d;hx.strokeStyle=CC;
  let seg=[];const segs=[];for(let i=0;i<pts.length;i++){if(pts[i].z==null||(i&&pts[i].t-pts[i-1].t>600)){if(seg.length)segs.push(seg);seg=[];if(pts[i].z==null)continue}seg.push(pts[i])}segs.push(seg);
  for(const sgm of segs){if(sgm.length<2)continue;hx.beginPath();sgm.forEach((p,i)=>{i?hx.lineTo(X(p.t),Y(p.z)):hx.moveTo(X(p.t),Y(p.z))});
   hx.stroke();hx.lineTo(X(sgm[sgm.length-1].t),Y(Math.max(lo,Math.min(0,hi))));hx.lineTo(X(sgm[0].t),Y(Math.max(lo,Math.min(0,hi))));hx.closePath();hx.fillStyle=gg;hx.fill()}
  const zp=pts.filter(p=>p.z!=null),lp=zp[zp.length-1],al=alive(o,now);if(lp&&al>0){hx.globalAlpha=al;hx.fillStyle=CC;hx.strokeStyle=SURF;hx.lineWidth=2*d;hx.beginPath();hx.arc(X(lp.t),Y(lp.z),4.5*d,0,7);hx.fill();hx.stroke();
   ends.push({o,y:Y(lp.z),x:X(lp.t),z:lp.z,al});hx.globalAlpha=1}}
 ends.sort((p,q)=>p.y-q.y);for(let i=1;i<ends.length;i++)ends[i].y=Math.max(ends[i].y,ends[i-1].y+13*d);
 for(const e of ends){hx.globalAlpha=e.al;hx.fillStyle=T1;hx.font=`600 ${11*d}px -apple-system,sans-serif`;hx.fillText(`${NM}${e.o.id} ${e.z.toFixed(2)}`,e.x+8*d,e.y+4*d);hx.globalAlpha=1}
 if(hmouse&&hmouse.x*d>L&&hmouse.x*d<W-Rr){const t=now-(1-(hmouse.x*d-L)/(W-L-Rr))*HWIN;hx.strokeStyle="rgba(230,237,243,.35)";hx.lineWidth=d;hx.beginPath();hx.moveTo(hmouse.x*d,T);hx.lineTo(hmouse.x*d,H-B);hx.stroke();
  let rows=[];for(const o of bs){let bp=null;for(const p of o.pts)if(p.z!=null&&(!bp||Math.abs(p.t-t)<Math.abs(bp.t-t)))bp=p;
   if(bp&&Math.abs(bp.t-t)<400){rows.push(`<i class="sw ${src}"></i> ${NM}${o.id} 高 <b>${bp.z.toFixed(2)} m</b> · 距离 <b>${dist(bp).toFixed(2)} m</b>`);hx.fillStyle=CC;hx.beginPath();hx.arc(X(bp.t),Y(bp.z),4*d,0,7);hx.fill()}}
  tip.style.display="block";tip.style.left=(hmouse.cx+14)+"px";tip.style.top=(hmouse.cy+12)+"px";
  tip.innerHTML=`<div class="h">${((now-t)/1000).toFixed(1)} 秒前</div>`+(rows.length?rows.join("<br>"):"没有目标")}}

function drawOverlay(now){fit(ov);const d=devicePixelRatio,W=ov.width,H=ov.height;oc.clearRect(0,0,W,H);
 const v=data&&data.vision;if(!v)return;const people=v.people||[];
 for(const p of people){const [x,y,w,h]=p.box;oc.strokeStyle="rgba(255,255,255,.75)";oc.lineWidth=1.5*d;oc.setLineDash([4*d,3*d]);oc.beginPath();oc.roundRect(x*W,y*H,w*W,h*H,4*d);oc.stroke();oc.setLineDash([]);
  oc.fillStyle="rgba(255,255,255,.85)";oc.font=`${10.5*d}px -apple-system,"PingFang SC",sans-serif`;oc.fillText(`人 ${Math.round(p.conf*100)}%`,x*W+4*d,(y+h)*H-5*d)}
 for(const o of Object.values(tracks)){const al=alive(o,now);if(al<=0||o.dy<0.3)continue;
  const u=(CAL.CX+CAL.K*o.dx/o.dy)/CAL.W,hh=CAL.A/o.dy/CAL.H,c=COLOR[o.s];if(u<0||u>1)continue;
  const m=people.filter(p=>Math.abs(p.box[0]+p.box[2]/2-u)<0.08).sort((a,b)=>Math.abs(a.box[0]+a.box[2]/2-u)-Math.abs(b.box[0]+b.box[2]/2-u))[0];
  const bx=m?m.box:[u-hh/6,0.55-hh*0.55,hh/3,hh];oc.globalAlpha=al;
  if(o.s==="a"){oc.strokeStyle=c;oc.lineWidth=2.5*d;oc.beginPath();oc.roundRect(bx[0]*W,bx[1]*H,bx[2]*W,bx[3]*H,5*d);oc.stroke();
   const txt=`T${o.id} ${dist({x:o.dx,y:o.dy}).toFixed(1)} m`;oc.font=`600 ${11.5*d}px -apple-system,sans-serif`;const tw=oc.measureText(txt).width+12*d;
   oc.fillStyle=c;oc.beginPath();oc.roundRect(bx[0]*W,bx[1]*H-20*d,tw,18*d,4*d);oc.fill();oc.fillStyle="#fff";oc.fillText(txt,bx[0]*W+6*d,bx[1]*H-7*d)}
  else{const cx=u*W,cy=(bx[1]+bx[3]*0.15)*H,r=7*d;oc.fillStyle=c;oc.strokeStyle="#fff";oc.lineWidth=1.5*d;oc.beginPath();oc.moveTo(cx,cy-r);oc.lineTo(cx+r,cy);oc.lineTo(cx,cy+r);oc.lineTo(cx-r,cy);oc.closePath();oc.fill();oc.stroke();
   const lt=`L6-${o.id} 高 ${sg(o.z)}`;oc.font=`600 ${11*d}px -apple-system,sans-serif`;const lw=oc.measureText(lt).width+10*d;
   oc.fillStyle="#0a0f16cc";oc.beginPath();oc.roundRect(cx+r+4*d,cy-9*d,lw,18*d,4*d);oc.fill();oc.fillStyle="#fff";oc.fillText(lt,cx+r+9*d,cy+4*d)}
  oc.globalAlpha=1}}

function table(now){const rows=Object.values(tracks).filter(o=>now-o.last<LIVE).sort((p,q)=>(p.s+p.id)<(q.s+q.id)?-1:1);
 $('tcount').textContent=rows.length?`${rows.length} 个`:"";
 $('tlist').innerHTML=rows.length?rows.map(o=>`<tr><td><i class="sw ${o.s}"></i>${o.s==="a"?"T":"L6-"}${o.id}</td><td>${dist(o).toFixed(2)} m</td><td>${bearing(o)}</td><td>${o.s==="a"?(hasH(o)?`<b style="color:#e6edf3">${o.post||""}</b> ${o.hs.toFixed(2)} m`:`${o.v>=0?"+":""}${o.v} cm/s`):`高 ${sg(o.z)} m`}</td></tr>`).join(""):
  `<tr><td class="empty" colspan="4">暂无目标</td></tr>`}

let lastDraw=0;
function frame(){const pn=performance.now();if(KIOSK&&pn-lastDraw<31){requestAnimationFrame(frame);return}lastDraw=pn;  // 展示屏限 30 帧，给 YOLO 留 CPU
 const now=Date.now(),dt=Math.min(100,pn-prev);prev=pn;
 drawRadar(now,dt);drawHeight(now);if(camOn)drawOverlay(now);if(now-lastTable>200){lastTable=now;table(now)}requestAnimationFrame(frame)}
requestAnimationFrame(frame);

// ===== 跌倒报警：声音（浏览器要求先点一下页面才能出声）、横幅、确认 =====
let AC=null,armed=0,muted=false,sirenT=null,curAlarm=null,ackedId=0;const TITLE=document.title;
function audioOn(){if(!AC){try{AC=new(window.AudioContext||window.webkitAudioContext)()}catch(e){return}}
 if(AC.state!=="running")AC.resume().then(()=>{armed=Date.now();updSnd();if(sirenWant)sirenStart()});updSnd()}
addEventListener('pointerdown',audioOn,true);addEventListener('keydown',audioOn,true);
function tone(f,t0,dur,vol){const o=AC.createOscillator(),g=AC.createGain();o.type="square";o.frequency.value=f;
 g.gain.setValueAtTime(0,t0);g.gain.linearRampToValueAtTime(vol,t0+0.02);g.gain.setValueAtTime(vol,t0+dur-0.04);g.gain.linearRampToValueAtTime(0,t0+dur);
 o.connect(g);g.connect(AC.destination);o.start(t0);o.stop(t0+dur+0.01)}
// 警报声：在音频引擎里连续播放（988/740 Hz 每 0.3 秒交替），不靠定时器，标签页切到后台也不会被拖慢
let sirenWant=false,sirenNodes=null;
function sirenStart(){if(sirenNodes||!AC||AC.state!=="running")return;
 const o=AC.createOscillator(),l=AC.createOscillator(),lg=AC.createGain(),g=AC.createGain();
 o.type="square";o.frequency.value=864;l.type="square";l.frequency.value=1/0.6;lg.gain.value=124;l.connect(lg);lg.connect(o.frequency);
 g.gain.value=muted?0:0.1;o.connect(g);g.connect(AC.destination);o.start();l.start();sirenNodes={o,l,g}}
function sirenStop(){if(!sirenNodes)return;try{sirenNodes.o.stop();sirenNodes.l.stop()}catch(e){}sirenNodes.g.disconnect();sirenNodes=null}
function siren(on){sirenWant=on;
 if(on){sirenStart();if(!sirenT){const vib=()=>{if(!muted&&navigator.vibrate)navigator.vibrate([250,80,250])};vib();sirenT=setInterval(vib,600)}}
 else{sirenStop();if(sirenT){clearInterval(sirenT);sirenT=null}}}
function updSnd(){const ok=AC&&AC.state==="running",p=$('psnd');if(sirenNodes)sirenNodes.g.gain.value=muted?0:0.1;
 document.body.classList.toggle("sndoff",!ok);
 p.textContent=!ok?"点击开启报警声音":muted?"报警声音：已静音":"报警声音：开";p.classList.toggle("err",!ok);p.classList.toggle("warn",ok&&muted);
 $('amute').textContent=muted?"取消静音":"静音"}
$('psnd').onclick=()=>{if(Date.now()-armed<600){tone(880,AC.currentTime,0.12,0.08)}else if(AC&&AC.state==="running"){muted=!muted}updSnd()};
$('amute').onclick=()=>{muted=!muted;updSnd()};
updSnd();if(KIOSK)audioOn();   // 展示屏的 Chromium 带 --autoplay-policy=no-user-gesture-required，不用点就能出声
function post(u,b){return fetch(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{})}).then(r=>r.json()).catch(()=>null)}
$('aack').onclick=()=>{if(!curAlarm)return;ackedId=curAlarm.id;post('api/alarm/ack',{id:curAlarm.id,by:"网页"});document.body.classList.remove("alarming");siren(false);curAlarm=null;document.title=TITLE};
$('ptest').onclick=()=>post('api/alarm/test',{by:"网页"});
function hms(t){const x=new Date(t*1000);return x.toTimeString().slice(0,8)}
function showAlarm(A,tnow){$('psnd').style.display=A?"":"none";document.body.classList.toggle("hasalarm",!!A);$('ptest').style.display=A?"":"none";
 const a=A&&A.active&&A.active.id!==ackedId?A.active:null;document.body.classList.toggle("alarming",!!a);siren(!!a);curAlarm=a||null;phoneAlarm(!!a);
 if(a){$('atitle').textContent=a.type==="test"?"测试报警（模拟跌倒）":"检测到跌倒";
  const p=[`${hms(a.t)} 触发`,`已 ${Math.max(0,Math.round(tnow-a.t))} 秒`];if(a.r!=null)p.push(`距雷达约 ${a.r.toFixed(1)} m`);if(a.h!=null)p.push(`重心 ${a.h.toFixed(2)} m`);
  if(a.recovered)p.push("人已起身");$('asub').textContent=p.join(" · ");document.title=(Math.floor(Date.now()/600)%2?"⚠ 跌倒报警 · ":"⚠ ")+TITLE}
 else document.title=TITLE;
 const pd=A&&!a&&A.pending&&A.pending.length?A.pending.reduce((m,c)=>c.since>m.since?c:m):null;
 $('ppend').style.display=pd?"":"none";if(pd)$('ppend').textContent=`疑似倒地 ${pd.since.toFixed(1)} / ${A.config.hold} 秒 · ${pd.r.toFixed(1)} m`}
// ===== 场地分区（走廊 / 柜台 / 茶歇区…）：/api/zones，可显示/隐藏、切换场景 =====
const ZSTYLE={walk:["#3fb950","通道"],dwell:["#d29922","停留区"],counter:["#a371f7","柜台"],door:["#39c5cf","出入口"],
 static:["#6e7681","固定反射"],empty:["#6e7681","无人区"],other:["#8b98a5","区域"]};
const QZ=new URLSearchParams(location.search).get("zones");
let ZC=null,zShow=QZ!=null?QZ!=="0":localStorage.getItem("zoneShow")!=="0";
function zScene(){return ZC&&ZC.active&&ZC.scenes[ZC.active]}
function zUI(){const sc=ZC?Object.keys(ZC.scenes):[],pz=$('pzone'),ps=$('pscene');
 pz.style.display=sc.length?"":"none";pz.classList.toggle("off",!zShow);pz.innerHTML=`<i class="zi"></i>场地分区：${zShow?"显示":"隐藏"}`;
 ps.style.display=sc.length>1&&zShow?"":"none";
 ps.innerHTML=sc.map(k=>`<option value="${k}"${k===ZC.active?" selected":""}>${(ZC.scenes[k].label||k).replace(/</g,"&lt;")}</option>`).join("")}
function loadZones(){fetch('api/zones',{cache:"no-store"}).then(r=>r.json()).then(c=>{ZC=c;zUI()}).catch(()=>{})}
$('pzone').onclick=()=>{zShow=!zShow;localStorage.setItem("zoneShow",zShow?"1":"0");zUI()};
$('pscene').onchange=e=>post('api/zones',{active:e.target.value}).then(c=>{if(c&&c.ok){ZC=c;zUI()}});
loadZones();setInterval(loadZones,30000);   // 别的设备切了场景，30 秒内跟上
function drawZones(g,a0,a1,Rp){const S=zShow&&zScene();if(!S||!S.zones)return;const d=g.d;
 ctx.save();wedge(ctx,g,a0,a1,Rp);ctx.clip();
 const order={empty:0,static:1,walk:2,door:3,dwell:4,counter:5,other:6};
 const zs=[...S.zones].sort((p,q)=>(order[p.kind]??9)-(order[q.kind]??9));
 for(const z of zs){const [col]=ZSTYLE[z.kind]||ZSTYLE.other,pts=z.poly.map(p=>P(g,p[0],p[1]));
  ctx.beginPath();pts.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));ctx.closePath();
  if(z.kind==="empty"){ctx.fillStyle="rgba(110,118,129,.07)";ctx.fill();
   ctx.save();ctx.clip();ctx.strokeStyle="rgba(110,118,129,.16)";ctx.lineWidth=d;const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]),x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
    ctx.beginPath();for(let k=x0-(y1-y0);k<x1;k+=9*d){ctx.moveTo(k,y1);ctx.lineTo(k+(y1-y0),y0)}ctx.stroke();ctx.restore()}
  else{ctx.fillStyle=col+(z.kind==="static"?"14":"26");ctx.fill()}
  ctx.setLineDash(z.kind==="static"||z.kind==="empty"?[4*d,4*d]:[]);ctx.strokeStyle=col+(z.kind==="empty"?"55":"aa");ctx.lineWidth=1.3*d;ctx.stroke();ctx.setLineDash([])}
 // 名字写在区域中心（多边形顶点平均，够用）
 ctx.textAlign="center";ctx.textBaseline="middle";
 for(const z of zs){if(z.hidelabel)continue;const [col,def]=ZSTYLE[z.kind]||ZSTYLE.other,pts=z.poly.map(p=>P(g,p[0],p[1]));
  const lp=z.label_at?P(g,z.label_at[0],z.label_at[1]):[pts.reduce((a,p)=>a+p[0],0)/pts.length,pts.reduce((a,p)=>a+p[1],0)/pts.length];
  ctx.font=`600 ${12*d}px -apple-system,"PingFang SC",sans-serif`;const t=z.name||def,w=ctx.measureText(t).width+12*d;
  ctx.fillStyle="#0a0f16b0";ctx.beginPath();ctx.roundRect(lp[0]-w/2,lp[1]-10*d,w,20*d,5*d);ctx.fill();
  ctx.fillStyle=z.kind==="empty"||z.kind==="static"?T2:col;ctx.fillText(t,lp[0],lp[1]+0.5*d)}
 ctx.textAlign="left";ctx.textBaseline="alphabetic";ctx.restore()}
// ===== 场地推断动画卡片 + 演示弹层（展示屏上不加载）=====
// 卡片平时只循环 media/zone_anim.mp4；点开后弹层三个标签：雷达扫描、跌倒报警（fall_split.mp4）、产品迭代（iter_N.jpg 图集）
if(!KIOSK){const v=$('animv'),big=$('animbig'),md=$('amodal'),gal=$('gal'),
 VID=['media/zone_anim.mp4','media/fall_split.mp4?v=2'],
 IT=[['裸机原型','树莓派 5、毫米波雷达和摄像头直接固定在纸箱上，搬到会场里实测'],
     ['装盒','树莓派、两块 LD2450（一横一竖测高度）和摄像头装进外壳'],
     ['理线与固定','雷达和摄像头固定在前面板内侧，排线收进盒内'],
     ['完整封装','合盖完成，贴墙一放、插电即用']];
 let tab=0,gi=0,gt=null;
 v.addEventListener('loadeddata',()=>{$('animcard').style.display="flex";v.play().catch(()=>{})},{once:true});
 v.src=VID[0];   // 文件不存在就加载失败，卡片保持隐藏
 const tabs=[...document.querySelectorAll('#mtabs button[data-i]')],th=$('gthumbs');
 IT.forEach((it,i)=>{const b=document.createElement('button');b.title=it[0];b.style.backgroundImage=`url(media/iter_${i+1}.jpg?v=2)`;
  b.onclick=e=>{e.stopPropagation();gshow(i)};th.appendChild(b)});
 const gshow=i=>{gi=(i+IT.length)%IT.length;const u=`media/iter_${gi+1}.jpg?v=2`,im=$('gimg');
  im.style.animation="none";im.offsetWidth;im.style.animation="";im.src=u;$('gbg').style.backgroundImage=`url(${u})`;
  $('gstep').textContent=`${gi+1} / ${IT.length} · ${IT[gi][0]}`;$('gtxt').textContent=IT[gi][1];
  [...th.children].forEach((b,j)=>b.classList.toggle('on',j===gi));
  clearInterval(gt);gt=setInterval(()=>gshow(gi+1),5000)};   // 5 秒自动翻页，手动翻页后重新计时
 const setTab=i=>{tab=i;tabs.forEach((b,j)=>b.classList.toggle('on',j===i));clearInterval(gt);
  if(i<2){gal.style.display="none";big.style.display="block";big.src=VID[i];big.currentTime=0;big.play().catch(()=>{})}
  else{big.pause();big.style.display="none";gal.style.display="block";gshow(gi)}};
 const open=()=>{md.classList.add("on");v.pause();setTab(0)};
 const close=()=>{md.classList.remove("on");big.pause();clearInterval(gt);v.play().catch(()=>{})};
 tabs.forEach(b=>b.onclick=e=>{e.stopPropagation();setTab(+b.dataset.i)});
 $('gprev').onclick=e=>{e.stopPropagation();gshow(gi-1)};$('gnext').onclick=e=>{e.stopPropagation();gshow(gi+1)};
 $('animcard').onclick=open;$('aclose').onclick=e=>{e.stopPropagation();close()};
 md.addEventListener('click',e=>{if(e.target===md)close()});
 addEventListener('keydown',e=>{if(!md.classList.contains("on"))return;if(e.key==="Escape")close();
  else if(tab===2&&e.key==="ArrowLeft")gshow(gi-1);else if(tab===2&&e.key==="ArrowRight")gshow(gi+1)})}
// ===== 家属手机 App 演示（media/app_tour.mp4 / app_alarm.mp4，模拟器录屏）=====
// 平时循环播导览；雷达报警（或点一下手机）就切到报警流程，至少播完一遍；报警还在就重播，解除后回到导览。
// 展示屏默认不加载，?phone=1 强制显示、?phone=0 强制隐藏。
const PCUE={tour:[[0,"首页","看护天数、房间、最近提醒，一屏看全"],[5,"区域","没装终端的房间也说得清清楚楚"],[7.8,"客厅","每个房间一张大图，状态一目了然"],
  [10,"倒地提醒","圆环拨时长，日间 / 夜间分开设"],[14.8,"提醒规则","什么情况才会提醒，写得明明白白"],[18.8,"生效时段","日间、夜间按时间自动切换"],
  [23.6,"看护终端","在线、心跳、规则版本都看得到"],[29.6,"共同看护","全家一起看护，按顺序联系"],[34.6,"看护记录","看护时长和每一次提醒"],
  [39.6,"处理结果","谁接手、谁确认，全程留痕"],[45.6,"隐私设置","只收结论，不传画面"],[48.8,"首页","简洁、温暖、好上手"]],
 alarm:[[0,"雷达判定倒地","家属手机立刻弹出提醒"],[2.5,"提醒详情","哪个房间、几点，一键联系妈妈"],[4.5,"我来处理","家人看到你在处理，不会重复奔波"]]};
const QP=new URLSearchParams(location.search).get("phone");
const PH={ready:false,mode:"tour",want:false,cue:-1,show:QP!=null?QP!=="0":localStorage.getItem("phoneShow")!=="0"};
function phoneOn(){return PH.ready&&PH.show&&(!KIOSK||QP==="1")}
function phoneLayout(){const c=$('phonecard'),m=document.querySelector('main'),on=phoneOn();
 c.style.display=on?"flex":"none";
 const wide=on&&matchMedia('(min-width:1360px)').matches;   // 宽屏单独一列，窄屏放侧栏最上面
 if(wide){if(c.parentNode!==m)m.appendChild(c)}else if(c.parentNode!==document.querySelector('.side'))document.querySelector('.side').prepend(c);
 m.classList.toggle("ph3",wide);phoneSize();
 const b=$('pphone');b.style.display=PH.ready&&!(KIOSK&&QP!=="1")?"":"none";b.classList.toggle("off",!PH.show);
 b.innerHTML=`<i class="pi"></i>手机演示：${PH.show?"显示":"隐藏"}`;
 const v=PH.mode==="alarm"?$('pv2'):$('pv1');if(on)v.play().catch(()=>{});else{$('pv1').pause();$('pv2').pause()}}
// 宽屏时手机高度 = 主区域高度减去卡片标题和字幕（顶栏按钮多了会折行，不能按 100vh 估）
function phoneSize(){const c=$('phonecard'),m=document.querySelector('main');
 if(!m.classList.contains("ph3")){c.style.removeProperty("--ph");return}
 const ph=m.clientHeight-20-c.querySelector('h3').offsetHeight-$('pcap').offsetHeight-$('pqr').offsetHeight-14-14-14-14-2;
 c.style.setProperty("--ph",Math.round(Math.max(360,Math.min(720,ph)))+"px")}
function phoneMode(m){if(!PH.ready)return;PH.mode=m;PH.cue=-1;const al=m==="alarm",v=al?$('pv2'):$('pv1'),o=al?$('pv1'):$('pv2');
 v.currentTime=0;if(phoneOn())v.play().catch(()=>{});v.style.opacity=1;o.style.opacity=0;setTimeout(()=>{if(PH.mode===m)o.pause()},450);
 const ph=$('phone');ph.classList.remove("alarm");if(al){void ph.offsetWidth;ph.classList.add("alarm")}
 $('phonecard').classList.toggle("alarm",al);
 $('ptitle').textContent=al?"检测到倒地 · 家属手机同步提醒":"家属手机 · App 演示";$('pnote').textContent=al?"报警中":"点手机看报警流程";
 $('pdots').innerHTML=PCUE[m].map(()=>"<i></i>").join("");phoneCue()}
function phoneCue(){const v=PH.mode==="alarm"?$('pv2'):$('pv1'),cs=PCUE[PH.mode];let i=0;
 while(i+1<cs.length&&v.currentTime>=cs[i+1][0])i++;
 if(i===PH.cue)return;PH.cue=i;const cap=$('pcap');
 cap.querySelector('b').textContent=cs[i][1];cap.querySelector('small').textContent=cs[i][2];
 cap.classList.remove("fade");void cap.offsetWidth;cap.classList.add("fade");
 [...$('pdots').children].forEach((d,k)=>d.classList.toggle("on",k===i))}
function phoneAlarm(on){if(on===PH.want)return;PH.want=on;if(on&&PH.mode!=="alarm")phoneMode("alarm")}
if(!KIOSK||QP==="1"){const v1=$('pv1'),v2=$('pv2');
 v1.addEventListener('loadeddata',()=>{if(PH.ready)return;PH.ready=true;phoneMode(PH.want?"alarm":"tour");phoneLayout()});
 v1.src='media/app_tour.mp4';v2.src='media/app_alarm.mp4';   // 文件不存在就加载失败，卡片保持隐藏
 for(const v of[v1,v2])v.addEventListener('timeupdate',()=>{if((v===v2)===(PH.mode==="alarm"))phoneCue()});
 v2.addEventListener('ended',()=>{if(PH.want){v2.currentTime=0;v2.play().catch(()=>{})}else phoneMode("tour")});
 $('phone').onclick=()=>{if(PH.mode!=="alarm")phoneMode("alarm")};
 $('pphone').onclick=()=>{PH.show=!PH.show;localStorage.setItem("phoneShow",PH.show?"1":"0");phoneLayout()};
 matchMedia('(min-width:1360px)').addEventListener('change',phoneLayout);
 new ResizeObserver(phoneSize).observe(document.querySelector('main'))}
function pill(el,ok,html){el.innerHTML=html;el.classList.toggle("err",!ok)}
function connect(){const es=new EventSource('events');
 es.onopen=()=>pill($('conn'),true,'<i class="dot live"></i>实时');
 es.onmessage=e=>{data=JSON.parse(e.data);const now=Date.now();lastMsg=now;
  ingest("a",data.targets,now);
  pill($('pa'),!data.error,data.error?`<i class="sw a"></i>${data.error}`:`<i class="sw a"></i>LD2450 <b>${data.fps.toFixed(1)}</b> Hz · <b>${data.targets.length}</b> 目标`);
  const L6=data.ld6004;
  if(L6){hasB=true;$('pb').style.display="";$('lgb').style.display="";zref=L6.zref||0;$('zref').textContent=zref?"离地高度":"相对雷达高度";
   ingest("b",L6.targets,now);
   pill($('pb'),!L6.error,L6.error?`<i class="sw b"></i>${L6.error}`:`<i class="sw b"></i>LD6004 <b>${L6.fps.toFixed(1)}</b> Hz · <b>${L6.targets.length}</b> 目标`)}
  const VT=data.vert;
  if(VT){zref=1;$('zref').textContent="离地高度 · 竖装 LD2450";$('pv').style.display="";$('hcard').style.display="";
   pill($('pv'),!VT.error,VT.error?`<i class="sw a"></i>${VT.error}`:`<i class="sw a"></i>竖装 LD2450 <b>${VT.fps.toFixed(1)}</b> Hz · 测高`)}
  else if(!L6)$('hcard').style.display="none";
  showAlarm(data.alarm,data.t);
  const v=data.vision;
  if(v&&!camOn){camOn=true;$('cam').style.display="flex";$('pc').style.display="";$('lgc').style.display="";camLoop()}
  if(v)pill($('pc'),!v.error,v.error?`<i class="sw c"></i>${v.error}`:`<i class="sw c"></i>摄像头 <b>${v.fps}</b> fps · YOLO <b>${v.infer_ms}</b> ms · <b>${v.people.length}</b> 人`)};
 es.onerror=()=>pill($('conn'),false,'<i class="dot"></i>断开，重连中…')}
connect();
function track(el,set){el.addEventListener('mousemove',e=>{const r=el.getBoundingClientRect();set({x:e.clientX-r.left,y:e.clientY-r.top,cx:e.clientX,cy:e.clientY})});
 el.addEventListener('mouseleave',()=>{set(null);tip.style.display="none"})}
track(rc,v=>mouse=v);track(hc,v=>hmouse=v);
// 摄像头画面：逐帧取图（以前用 MJPEG 长连接，网络抖一下或标签页切后台后会卡住不动、也不报错）
let camSeq=-1,camUrl=null;const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function camLoop(){for(;;){const ac=new AbortController(),to=setTimeout(()=>ac.abort(),5000);
 try{const r=await fetch(`frame.jpg?after=${camSeq}&_=${Date.now()}`,{signal:ac.signal,cache:"no-store"});
  if(!r.ok){await sleep(1000);continue}
  const sq=+r.headers.get("X-Seq"),b=await r.blob();
  if(sq!==camSeq){camSeq=sq;const u=URL.createObjectURL(b),old=camUrl;camUrl=u;$('vid').src=u;if(old)setTimeout(()=>URL.revokeObjectURL(old),1000)}}
 catch(e){await sleep(500)}finally{clearTimeout(to)}}}
</script></body></html>"""


MEDIA_TYPES = {".mp4": "video/mp4", ".webm": "video/webm", ".gif": "image/gif", ".png": "image/png",
               ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
ZONE_KINDS = {"walk", "dwell", "counter", "static", "empty", "door", "other"}


def zones_load(path) -> dict:
    try:
        with open(path) as f:
            cfg = json.load(f)
    except (OSError, ValueError, TypeError):
        cfg = {}
    cfg.setdefault("scenes", {})
    if cfg.get("active") not in cfg["scenes"]:
        cfg["active"] = next(iter(cfg["scenes"]), None)
    return cfg


def zones_post(path, body: dict):
    """{"active": 名字} 切换场景；{"scenes": {...}, "active": ...} 整体替换。写盘用临时文件 + rename，断电也不会写坏。"""
    if not path:
        return 404, {"ok": False, "error": "没有配置 zones 文件"}
    cfg = zones_load(path)
    if "scenes" in body:
        sc = body["scenes"]
        if not isinstance(sc, dict):
            return 400, {"ok": False, "error": "scenes 必须是对象"}
        for name, scene in sc.items():
            for z in (scene or {}).get("zones", []):
                poly = z.get("poly")
                if not (isinstance(poly, list) and len(poly) >= 3 and all(isinstance(p, list) and len(p) == 2 for p in poly)):
                    return 400, {"ok": False, "error": f"场景 {name} 的分区 {z.get('name')} 多边形不对"}
                if z.get("kind") not in ZONE_KINDS:
                    z["kind"] = "other"
        cfg["scenes"] = sc
    if "active" in body:
        if body["active"] is not None and body["active"] not in cfg["scenes"]:
            return 400, {"ok": False, "error": f"没有场景 {body['active']}"}
        cfg["active"] = body["active"]
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return 200, {"ok": True, **cfg}


def make_handler(state: State):
    page = PAGE.replace("__NODE__", state.name).encode()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # 不刷屏
            pass

        def _send(self, code, ctype, body: bytes):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):  # 给以后的 App / 别的网页跨域调 POST
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def _json(self, code, obj):
            self._send(code, "application/json; charset=utf-8", json.dumps(obj, ensure_ascii=False).encode())

        def do_POST(self):
            path = self.path.split("?")[0]
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            except (ValueError, OSError):
                return self._json(400, {"ok": False, "error": "body 不是 JSON"})
            if path == "/api/zones":
                return self._json(*zones_post(state.zones_path, body))
            fd = state.fall
            if fd is None:
                return self._json(404, {"ok": False, "error": "没有启用跌倒报警（需要 --ld2450-vert）"})
            if path == "/api/alarm/ack":
                a = fd.ack(body.get("id"), str(body.get("by") or self.client_address[0]))
                self._json(200, {"ok": a is not None, "alarm": a})
            elif path == "/api/alarm/test":
                self._json(200, {"ok": True, "alarm": fd.test()})
            else:
                return self._json(404, {"ok": False, "error": "not found"})
            with state.cond:
                state.cond.notify_all()

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/api/alarm":
                if state.fall is None:
                    return self._json(404, {"ok": False, "error": "没有启用跌倒报警（需要 --ld2450-vert）"})
                with state.fall.lock:
                    hist = [dict(a) for a in state.fall.history]
                return self._json(200, {"ok": True, **state.fall.summary(), "history": hist})
            if path == "/api/zones":
                return self._json(200, zones_load(state.zones_path))
            if path == "/":
                self._send(200, "text/html; charset=utf-8", page)
            elif path == "/api/latest":
                self._send(200, "application/json; charset=utf-8",
                           json.dumps(state.snapshot(), ensure_ascii=False).encode())
            elif path == "/events":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                last = -1
                try:
                    while True:
                        with state.cond:
                            state.cond.wait(timeout=1.0)
                        snap = state.snapshot()
                        al = snap["alarm"]
                        key = (snap["frames"], snap["ld6004"]["frames"] if snap["ld6004"] else 0,
                               snap["vert"]["frames"] if snap["vert"] else 0,
                               al and al["active"] and (al["active"]["id"], al["active"]["recovered"]))
                        if key == last and not snap["error"]:
                            self.wfile.write(b": ping\n\n")  # 保活
                        else:
                            last = key
                            self.wfile.write(f"data: {json.dumps(snap, ensure_ascii=False)}\n\n".encode())
                        self.wfile.flush()
                except OSError:   # 浏览器关掉、网络切换、Tailscale 断开
                    pass
            elif path == "/frame.jpg" and state.vision:
                # 逐帧取图：?after=<上一帧编号> 时等到有新帧（最多 3 秒）再回，网页靠它代替 MJPEG 长连接
                v, q = state.vision, self.path.partition("?")[2]
                after = next((p[6:] for p in q.split("&") if p.startswith("after=")), None)
                if after is not None:
                    try:
                        after = int(after)
                        with v.cond:
                            v.cond.wait_for(lambda: v.seq != after, timeout=3)
                    except ValueError:
                        pass
                jpg, seq = v.jpeg, v.seq
                if not jpg:
                    return self._send(503, "text/plain; charset=utf-8", "摄像头还没有画面".encode())
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(jpg)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Seq", str(seq))
                self.send_header("Access-Control-Expose-Headers", "X-Seq")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(jpg)
            elif path == "/frame-legacy.jpg" and state.vision and state.vision.jpeg:
                self._send(200, "image/jpeg", state.vision.jpeg)
            elif path == "/video.mjpg" and state.vision:
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                v, last = state.vision, -1
                try:
                    while True:
                        with v.cond:
                            v.cond.wait_for(lambda: v.seq != last, timeout=5)
                        if v.seq == last or not v.jpeg:
                            continue
                        last, jpg = v.seq, v.jpeg
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n")
                        self.wfile.flush()
                except OSError:
                    pass
            elif path.startswith("/media/"):
                self._media(path[7:])
            else:
                self._send(404, "text/plain; charset=utf-8", b"not found")

        def _media(self, name, head=False):
            name = urllib.parse.unquote(name)
            if not state.media_dir or not name or "/" in name or name.startswith("."):
                return self._send(404, "text/plain; charset=utf-8", b"not found")
            fp = os.path.join(state.media_dir, name)
            if not os.path.isfile(fp):
                return self._send(404, "text/plain; charset=utf-8", b"not found")
            size = os.path.getsize(fp)
            ctype = MEDIA_TYPES.get(os.path.splitext(name)[1].lower(), "application/octet-stream")
            start, end, code = 0, size - 1, 200
            rng = self.headers.get("Range", "")
            if rng.startswith("bytes="):
                a_, _, b_ = rng[6:].split(",")[0].partition("-")
                try:
                    if a_:
                        start = int(a_); end = int(b_) if b_ else size - 1
                    else:
                        start = max(size - int(b_), 0)
                    end = min(end, size - 1)
                    if start > end:
                        raise ValueError
                    code = 206
                except ValueError:
                    self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.end_headers()
                    return
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Cache-Control", "max-age=300")
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if head:
                return
            try:
                with open(fp, "rb") as f:
                    f.seek(start); left = end - start + 1
                    while left > 0:
                        chunk = f.read(min(65536, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk); left -= len(chunk)
            except OSError:   # 浏览器拖进度条时会中途断开
                pass

        def do_HEAD(self):
            path = self.path.split("?")[0]
            if path.startswith("/media/"):
                return self._media(path[7:], head=True)
            self.send_response(404); self.end_headers()

    return H


def main():
    ap = argparse.ArgumentParser(description="LD2450 网络雷达节点")
    ap.add_argument("-p", "--port", help="串口，默认自动找 /dev/ttyUSB*")
    ap.add_argument("-b", "--baud", type=int, default=256000)
    ap.add_argument("--http", type=int, default=8000, help="网页端口，默认 8000")
    ap.add_argument("--name", default=socket.gethostname(), help="节点名，默认主机名")
    ap.add_argument("--max-range", type=float, default=5.5,
                    help="超过这个距离（米）的目标丢掉，默认 5.5；0 表示不过滤")
    ap.add_argument("--camera", action="store_true", help="同时开摄像头 + YOLO 人像检测（需 vision.py）")
    ap.add_argument("--cam-fps", type=float, default=4, help="视频帧率，默认 4")
    ap.add_argument("--cam-size", default="640x480", help="视频分辨率，默认 640x480")
    ap.add_argument("--model", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "yolov8n.onnx"))
    ap.add_argument("--ld6004", metavar="PORT", help="同时读 LD6004，如 /dev/ttyAMA0（树莓派 GPIO14/15）")
    ap.add_argument("--ld6004-axes", default="x,z,y",
                    help="LD6004 原始轴 → 俯视图 左右,前方,高度；前面加 - 表示反向。默认 x,z,y：雷达按官方方向标识"
                         "贴墙朝前装、固件设成吊顶模式（0x13）时，z 是天线正前方，y 和侧装模式的 z 同号（实测，和官方图 Y+ 朝下相反）。"
                         "固件侧装模式（0x14）时用 x,y,z")
    ap.add_argument("--ld6004-yaw", type=float, default=12.7,
                    help="LD6004 相对 LD2450 的水平偏转角（度），先转再平移。默认 12.7（2026-12-18 侧装后标定）")
    ap.add_argument("--ld6004-offset", default="0.09,0.10,1.35",
                    help="LD6004 转完后再平移 左右,前方,高度（米），对齐到 LD2450。默认 0.09,0.10,1.35（雷达离地约 1.35 m）"
                         "（2026-12-18 侧装后用 4.5 m 远处和 0.3~2 m 近处两段数据标定）。"
                         "高度一项填雷达离地高度，网页就显示离地高度")
    ap.add_argument("--ld6004-cloud", action=argparse.BooleanOptionalAction, default=False,
                    help="同时打开 LD6004 原始点云（默认关：打开后 LD6004 自己降到约 5 Hz）")
    ap.add_argument("--ld2450-vert", metavar="PORT",
                    help="再读一块竖着装（转 90°）的 LD2450 测高度，建议用 /dev/serial/by-path/... 固定 USB 口")
    ap.add_argument("--vert-sign", type=float, default=-1.0,
                    help="竖装 LD2450 的 x 朝上为 +1、朝下为 -1。默认 -1（2026-12-18 坐/蹲实测：坐下时 x 变大）")
    ap.add_argument("--vert-height", type=float, default=1.37,
                    help="竖装 LD2450 离地高度（米），默认 1.37（2026-12-19 装进盒子后实测 137 cm）")
    ap.add_argument("--fall-low", type=float, default=0.45,
                    help="跌倒：重心低于这个高度（米）算倒地，默认 0.45（2026-12-19 用户要求从 0.40 调高，更容易报；代价是深蹲可能误报）")
    ap.add_argument("--fall-hold", type=float, default=3.0, help="跌倒：倒地持续这么多秒就报警，默认 3（12-19 曾改成 2，误报多又改回 3）")
    ap.add_argument("--fall-max-range", type=float, default=3.0,
                    help="跌倒：只判断这个距离（米）以内的人，默认 3；更远处高度误差太大")
    ap.add_argument("--alarm-webhook", action="append", default=[], metavar="URL",
                    help="报警时 POST JSON 到这个地址（可写多次），给以后的手机 App 后端用")
    ap.add_argument("--zones", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "zones.json"),
                    help="场地分区文件（网页上可开关、切换场景），默认和本程序同目录的 zones.json")
    ap.add_argument("--media", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "media"),
                    help="/media/ 静态文件目录（网页侧栏的场地推断动画 zone_anim.mp4 放这里），默认同目录 media/")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args()

    state = State(a.name)
    state.zones_path = a.zones
    state.media_dir = a.media
    state.max_range = a.max_range
    if a.camera:
        try:
            from vision import Vision
            w, h = map(int, a.cam_size.split("x"))
            state.vision = Vision(a.model, fps=a.cam_fps, size=(w, h))
        except Exception as exc:  # noqa: BLE001  # 摄像头功能坏了也不影响雷达
            log(f"摄像头功能没启用: {exc}")
    if a.ld2450_vert:
        state.vert = Vert(a.vert_sign, a.vert_height)
        state.fall = FallDetector(a.name, low=a.fall_low, hold=a.fall_hold,
                                  max_r=a.fall_max_range, webhooks=a.alarm_webhook)
        threading.Thread(target=vert_loop, args=(state, state.vert, a.ld2450_vert), daemon=True).start()
    if a.ld6004:
        state.aux = Aux(a.ld6004_axes, a.ld6004_offset, a.ld6004_yaw)
        state.aux.cloud_on = a.ld6004_cloud
        threading.Thread(target=ld6004_loop, args=(state, state.aux, a.ld6004), daemon=True).start()
    target = demo_loop if a.demo else serial_loop
    args = (state,) if a.demo else (state, a.port, a.baud)
    threading.Thread(target=target, args=args, daemon=True).start()

    srv = ThreadingHTTPServer(("0.0.0.0", a.http), make_handler(state))
    srv.daemon_threads = True
    print(f"雷达节点 {a.name} 已启动：浏览器打开 http://<本机IP或Tailscale名>:{a.http}/")
    srv.serve_forever()


if __name__ == "__main__":
    main()
PYEOF

echo "== 3/4 设置开机自启（systemd 服务 radar-node）=="
sudo tee /etc/systemd/system/radar-node.service >/dev/null <<EOF
[Unit]
Description=LD2450 radar node
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=0

[Service]
User=$USER
SupplementaryGroups=dialout
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 $DIR/radar_node.py --name $NAME --http 8000
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now radar-node
sleep 2
systemctl --no-pager --lines=3 status radar-node || true

echo "== 4/4 安装 Tailscale =="
if ! command -v tailscale >/dev/null; then
  curl -fsSL https://tailscale.com/install.sh | sh
fi
echo ">>> 下面会打印一个登录链接，用浏览器打开并登录（和 Mac 用同一个账号）"
sudo tailscale up --ssh --hostname "$NAME"

IP=$(tailscale ip -4 2>/dev/null | head -1)
echo
echo "================ 完成 ================"
echo "实时画面：  http://$NAME:8000/    或  http://$IP:8000/"
echo "数据接口：  http://$NAME:8000/api/latest"
echo "远程登录：  ssh $USER@$NAME     （走 Tailscale，换网络也能连）"
echo "查看日志：  journalctl -u radar-node -f"
