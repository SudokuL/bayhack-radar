#!/usr/bin/env python3
"""HLK-LD6004 串口读取（TinyFrame 协议，115200 8N1）。

帧: 01 | id(2,BE) | len(2,BE) | type(2,BE) | hck | payload(len) | dck
    hck = ~XOR(前 7 字节)，dck = ~XOR(payload)；len=0 时没有 dck。
目标帧 0x0A04: uint32 个数 + 每个 20 字节 (float x, y, z, int32 dop_idx, int32 cluster_id)，单位米。
协议参考 ESPHome ld600x 组件（docs/esphome_ld6004/）。

用法: pip install pyserial
      python ld6004.py                 # 自动找 CH340，测 60 秒
      python ld6004.py COM5 --seconds 120
"""

from __future__ import annotations

import argparse
import struct
import sys
import time

TYPE_CONTROL = 0x0201
TYPE_TARGET = 0x0A04
TYPE_POINT_CLOUD = 0x0A08
TYPE_AREA = 0x0A0A
CMD_TARGET_ON = 0x08
CMD_CLOUD_ON = 0x06    # 原始点云上报（0x0A08，点格式同目标：x,y,z,dop,cluster）
CMD_CLOUD_OFF = 0x07


def _x(b: bytes) -> int:
    r = 0
    for c in b:
        r ^= c
    return (~r) & 0xFF


def encode(fid: int, typ: int, data: bytes = b"") -> bytes:
    h = b"\x01" + struct.pack(">HHH", fid, len(data), typ)
    return h + bytes([_x(h)]) + (data + bytes([_x(data)]) if data else b"")


class Parser:
    def __init__(self):
        self.buf = bytearray()

    def feed(self, chunk: bytes):
        """返回 [(type, payload), ...]"""
        self.buf.extend(chunk)
        out = []
        b = self.buf
        while True:
            i = b.find(b"\x01")
            if i < 0:
                b.clear()
                break
            del b[:i]
            if len(b) < 8:
                break
            if _x(b[:7]) != b[7]:
                del b[:1]
                continue
            n, typ = struct.unpack(">HH", b[3:7])
            if n > 4096:
                del b[:1]
                continue
            total = 8 + n + (1 if n else 0)
            if len(b) < total:
                break
            payload = bytes(b[8:8 + n])
            if n and _x(payload) != b[8 + n]:
                del b[:1]
                continue
            del b[:total]
            out.append((typ, payload))
        return out


def parse_targets(p: bytes):
    if len(p) < 4:
        return []
    n = min(struct.unpack("<I", p[:4])[0], (len(p) - 4) // 20)
    res = []
    for i in range(n):
        x, y, z, dop, cid = struct.unpack("<fffii", p[4 + 20 * i: 24 + 20 * i])
        res.append({"id": cid, "x": round(x, 3), "y": round(y, 3), "z": round(z, 3), "dop": dop})
    return res


def find_port() -> str | None:
    """优先找 CH340（VID 1a86），Windows 上是 COMx，Mac 是 /dev/cu.usbserial-*，Linux 是 /dev/ttyUSB*。"""
    from serial.tools import list_ports

    ports = list(list_ports.comports())
    for p in ports:
        if p.vid == 0x1A86 or "CH34" in (p.description or "").upper():
            return p.device
    usb = [p.device for p in ports if "usb" in p.device.lower() or "USB" in (p.description or "")]
    return usb[0] if usb else None


def main():
    ap = argparse.ArgumentParser(description="LD6004 测试：打印目标坐标，统计帧率和掉线次数")
    ap.add_argument("port", nargs="?", help="串口，如 COM5、/dev/cu.usbserial-1420；不填自动找 CH340")
    ap.add_argument("--seconds", type=float, default=60, help="测多久，默认 60 秒")
    a = ap.parse_args()
    try:
        import serial
        from serial.tools import list_ports  # noqa: F401
    except ImportError:
        sys.exit("缺少 pyserial，先运行: pip install pyserial")

    t0 = time.time()
    counts, times, drops, last_print = {}, [], [], 0
    waiting_msg = False
    while time.time() - t0 < a.seconds:
        port = a.port or find_port()
        if not port:
            if not waiting_msg:
                print("没找到 CH340 串口，等待插入…（Windows 请先装 CH340 驱动）")
                waiting_msg = True
            time.sleep(0.2)
            continue
        try:
            s = serial.Serial(port, 115200, timeout=0.05)
        except Exception as exc:  # noqa: BLE001
            if not waiting_msg:
                print(f"打开 {port} 失败: {exc}")
                waiting_msg = True
            time.sleep(0.3)
            continue
        waiting_msg = False
        opened = time.time()
        print(f"[{opened - t0:5.1f}s] 已打开 {port}")
        p = Parser()
        try:
            s.reset_input_buffer()
            s.write(encode(1, TYPE_CONTROL, struct.pack("<I", CMD_TARGET_ON)))  # 打开目标上报
            while time.time() - t0 < a.seconds:
                for typ, pl in p.feed(s.read(4096)):
                    counts[typ] = counts.get(typ, 0) + 1
                    if typ == TYPE_TARGET:
                        now = time.time()
                        times.append(now)
                        if now - last_print > 0.5:
                            last_print = now
                            tg = parse_targets(pl)
                            print(f"{now - t0:5.1f}s  {len(tg)} 个目标  " +
                                  "  ".join(f"#{t['id']}(x{t['x']:+.2f} y{t['y']:+.2f} z{t['z']:+.2f})" for t in tg))
            s.close()
        except Exception as exc:  # noqa: BLE001  # USB 掉线
            drops.append((time.time() - t0, time.time() - opened))
            print(f"[{time.time() - t0:5.1f}s] !!! 串口断开（连上后 {time.time() - opened:.1f}s）: {exc}")
            try:
                s.close()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.2)

    print("\n========== 结果 ==========")
    print(f"测试时长 {a.seconds:.0f} 秒，掉线 {len(drops)} 次" +
          ("" if not drops else "，时刻: " + ", ".join(f"{t:.1f}s" for t, _ in drops)))
    if len(times) > 1:
        dt = sorted(b - a_ for a_, b in zip(times, times[1:]) if b - a_ < 1)
        if dt:
            med = dt[len(dt) // 2]
            print(f"目标帧 {len(times)} 个，正常时每 {med * 1000:.0f} ms 一帧（约 {1 / med:.1f} Hz）")
    else:
        print("没收到目标帧：检查 TX/RX 是否交叉、雷达 3.3V 供电、插头方向（红线对 3V3）")
    print("各类帧计数:", {hex(k): v for k, v in counts.items()})
    print("结论:", "供电稳定 ✅" if not drops else "有掉线 ❌，多半是 USB 供电不够，换带电源的集线器或外接 AMS1117")


if __name__ == "__main__":
    main()
