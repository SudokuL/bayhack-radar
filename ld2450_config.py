#!/usr/bin/env python3
"""LD2450 配置工具：区域过滤、单/多目标模式、查询。

运行前先停掉占用串口的服务：sudo systemctl stop radar-node

用法:
  python3 ld2450_config.py show                         # 版本、目标模式、区域过滤
  python3 ld2450_config.py region-only X1 Y1 X2 Y2      # 只检测这个矩形（米），如 -6 0 6 5.5
  python3 ld2450_config.py region-off                   # 关闭区域过滤
  python3 ld2450_config.py single | multi               # 单目标 / 多目标追踪
"""

from __future__ import annotations

import glob
import struct
import sys
import time

import serial

HEAD, TAIL = b"\xfd\xfc\xfb\xfa", b"\x04\x03\x02\x01"


def find_port():
    for pat in ("/dev/serial/by-id/*1a86*", "/dev/ttyUSB*", "/dev/cu.wchusbserial*", "/dev/cu.usbserial*"):
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[0]
    sys.exit("没找到串口")


class LD2450:
    def __init__(self, port, baud=256000):
        self.s = serial.Serial(port, baud, timeout=0.3)

    def cmd(self, word: int, value: bytes = b"") -> bytes:
        body = struct.pack("<H", word) + value
        pkt = HEAD + struct.pack("<H", len(body)) + body + TAIL
        for _ in range(3):
            self.s.reset_input_buffer()
            self.s.write(pkt)
            deadline = time.time() + 1.0
            buf = bytearray()
            while time.time() < deadline:
                buf += self.s.read(64)
                i = buf.find(HEAD)
                if i >= 0 and len(buf) >= i + 6:
                    n = struct.unpack_from("<H", buf, i + 4)[0]
                    if len(buf) >= i + 6 + n + 4:
                        ack = bytes(buf[i + 6:i + 6 + n])
                        if struct.unpack_from("<H", ack)[0] == word | 0x0100:
                            status = struct.unpack_from("<H", ack, 2)[0]
                            if status != 0:
                                raise RuntimeError(f"指令 0x{word:04x} 失败，状态 {status}")
                            return ack[4:]
                        del buf[:i + 1]
        raise RuntimeError(f"指令 0x{word:04x} 没有应答")

    def __enter__(self):
        self.cmd(0x00FF, b"\x01\x00")   # 进入配置模式
        return self

    def __exit__(self, *exc):
        try:
            self.cmd(0x00FE)             # 退出配置模式，恢复上报
        finally:
            self.s.close()


def mm(v: float) -> bytes:
    return struct.pack("<h", int(round(v * 1000)))


def show(r: LD2450):
    v = r.cmd(0x00A0)
    if len(v) >= 8:
        print(f"固件: V{v[3]}.{v[2]:02d}.{struct.unpack_from('<I', v, 4)[0]:08x}")
    mode = struct.unpack_from("<H", r.cmd(0x0091))[0]
    print("目标模式:", {1: "单目标", 2: "多目标"}.get(mode, mode))
    z = r.cmd(0x00C1)
    kind = struct.unpack_from("<H", z)[0]
    print("区域过滤:", {0: "关闭", 1: "只检测区域内", 2: "不检测区域内"}.get(kind, kind))
    for k in range(3):
        x1, y1, x2, y2 = struct.unpack_from("<4h", z, 2 + 8 * k)
        if x1 or y1 or x2 or y2:
            print(f"  区域{k + 1}: x {x1 / 1000:+.2f}~{x2 / 1000:+.2f} m, y {y1 / 1000:.2f}~{y2 / 1000:.2f} m")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    op = sys.argv[1]
    with LD2450(find_port()) as r:
        if op == "region-only":
            x1, y1, x2, y2 = map(float, sys.argv[2:6])
            r.cmd(0x00C2, struct.pack("<H", 1) + mm(x1) + mm(y1) + mm(x2) + mm(y2) + bytes(16))
        elif op == "region-off":
            r.cmd(0x00C2, struct.pack("<H", 0) + bytes(24))
        elif op == "single":
            r.cmd(0x0080)
        elif op == "multi":
            r.cmd(0x0090)
        elif op != "show":
            sys.exit(__doc__)
        show(r)


if __name__ == "__main__":
    main()
