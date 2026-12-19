#!/usr/bin/env python3
"""HLK-LD2450 24GHz mmWave radar quick verification script.

Works on Windows (COMx) and Linux/WSL2 (/dev/ttyUSBx).
Requires: pyserial (`pip install pyserial`)
"""

from __future__ import annotations

import argparse
import math
import sys
import time
from dataclasses import dataclass

try:
    import serial
    from serial.tools import list_ports
except ImportError:
    print("缺少依赖 pyserial，请先运行: pip install pyserial", file=sys.stderr)
    sys.exit(1)


FRAME_HEADER = b"\xaa\xff\x03\x00"
FRAME_TAIL = b"\x55\xcc"
FRAME_LEN = 30
DEFAULT_BAUD = 256000


@dataclass
class Target:
    slot: int
    x_mm: int
    y_mm: int
    speed_cms: int
    dist_res_mm: int

    @property
    def distance_m(self) -> float:
        return math.hypot(self.x_mm, self.y_mm) / 1000.0

    @property
    def angle_deg(self) -> float:
        # 0 deg is straight ahead (+Y), negative is left (-X), positive is right (+X)
        return math.degrees(math.atan2(self.x_mm, self.y_mm))


def decode_signed_15bit(lo: int, hi: int) -> int:
    """Decode LD2450 little-endian sign-magnitude 16-bit value.

    Bit 15 (MSB of high byte): 1 = positive, 0 = negative.
    Bits 14..0: magnitude.
    """
    magnitude = ((hi & 0x7F) << 8) | lo
    return magnitude if (hi & 0x80) else -magnitude


def parse_frame(frame: bytes) -> list[Target] | None:
    """Validate and parse a 30-byte LD2450 target report frame."""
    if len(frame) != FRAME_LEN:
        return None
    if not (frame.startswith(FRAME_HEADER) and frame.endswith(FRAME_TAIL)):
        return None

    targets: list[Target] = []
    for idx in range(3):
        offset = 4 + idx * 8
        x = decode_signed_15bit(frame[offset], frame[offset + 1])
        y = decode_signed_15bit(frame[offset + 2], frame[offset + 3])
        speed = decode_signed_15bit(frame[offset + 4], frame[offset + 5])
        dist_res = frame[offset + 6] | (frame[offset + 7] << 8)
        if x != 0 or y != 0 or dist_res != 0:
            targets.append(
                Target(
                    slot=idx + 1,
                    x_mm=x,
                    y_mm=y,
                    speed_cms=speed,
                    dist_res_mm=dist_res,
                )
            )
    return targets


def extract_frames(buf: bytearray) -> list[list[Target]]:
    """Extract all complete LD2450 frames from a streaming byte buffer."""
    results: list[list[Target]] = []
    while True:
        start = buf.find(FRAME_HEADER)
        if start < 0:
            # Keep last 3 bytes in case header splits across reads
            if len(buf) > 3:
                del buf[:-3]
            break
        if start > 0:
            del buf[:start]
        if len(buf) < FRAME_LEN:
            break

        candidate = bytes(buf[:FRAME_LEN])
        parsed = parse_frame(candidate)
        if parsed is not None:
            results.append(parsed)
            del buf[:FRAME_LEN]
        else:
            # False header match; advance by 1 byte and resync
            del buf[:1]
    return results


def pick_port(requested: str | None) -> str:
    """Select serial port from CLI arg or auto-detect CH340/USB serial ports."""
    if requested:
        return requested

    ports = list(list_ports.comports())
    if not ports:
        print("未检测到任何串口设备。")
        print("排查建议：")
        print("  1. Windows 下请确认已安装 CH340 驱动 (CH341SER)，并在设备管理器看到 COM 口。")
        print("  2. 如果你在 WSL2 里运行此脚本，WSL 默认看不到 Windows USB，请直接在 Windows 终端运行，")
        print("     或者先在管理员 PowerShell 中用 usbipd 把 CH340 挂载到 WSL2。")
        sys.exit(2)

    print("检测到以下串口：")
    ch340_candidates = []
    for i, p in enumerate(ports):
        desc = f"{p.device} | {p.description} | {p.hwid}"
        print(f"  [{i}] {desc}")
        if p.device.startswith("/dev/tty."):
            continue
        text = f"{p.device} {p.description} {p.hwid}".upper()
        if any(k in text for k in ("CH340", "CH341", "1A86:7523", "WCHUSBSERIAL", "USBSERIAL", "USB")):
            ch340_candidates.append(p.device)

    if len(ports) == 1:
        chosen = ports[0].device
        print(f"\n自动选择唯一串口: {chosen}")
        return chosen

    if len(ch340_candidates) == 1:
        chosen = ch340_candidates[0]
        print(f"\n自动选择疑似 CH340 串口: {chosen}")
        return chosen

    print("\n检测到多个串口，请用 --port 指定，例如:")
    print(f"  python {sys.argv[0]} --port {ports[0].device}")
    sys.exit(2)


def run_test(port: str, baud: int, duration: float, raw: bool) -> int:
    print(f"\n正在打开串口 {port} (波特率 {baud}) ...")
    try:
        ser = serial.Serial(port, baudrate=baud, timeout=0.2)
    except serial.SerialException as exc:
        print(f"打开串口失败: {exc}", file=sys.stderr)
        print("常见原因：串口被其他上位机/串口助手占用，或 Linux 下无权限 (需要 dialout 组)。", file=sys.stderr)
        return 1

    buf = bytearray()
    frame_count = 0
    non_empty_frames = 0
    raw_bytes_total = 0
    start_ts = time.monotonic()
    last_stat_ts = start_ts
    fps_counter = 0

    print("开始监听 LD2450 数据... 请在雷达正前方挥手或走动 (按 Ctrl+C 停止)\n")
    try:
        while True:
            now = time.monotonic()
            if duration > 0 and (now - start_ts) >= duration:
                break

            chunk = ser.read(256)
            if chunk:
                raw_bytes_total += len(chunk)
                if raw:
                    print(f"[RAW {len(chunk):3d}B] {chunk.hex(' ')}")
                buf.extend(chunk)
                for targets in extract_frames(buf):
                    frame_count += 1
                    fps_counter += 1
                    if targets:
                        non_empty_frames += 1
                        parts = []
                        for t in targets:
                            parts.append(
                                f"T{t.slot}: X={t.x_mm:+5d}mm Y={t.y_mm:5d}mm "
                                f"距离={t.distance_m:.2f}m 角度={t.angle_deg:+5.1f}° 速度={t.speed_cms:+4d}cm/s"
                            )
                        print(f"[{frame_count:04d}] " + " | ".join(parts))
                    elif frame_count % 10 == 0:
                        print(f"[{frame_count:04d}] 帧正常 (当前无移动目标)")

            if now - last_stat_ts >= 3.0:
                dt = now - last_stat_ts
                fps = fps_counter / dt
                if frame_count == 0:
                    if raw_bytes_total == 0:
                        print(
                            "[提示] 3秒内未收到任何字节 -> 请检查: 1) TX/RX 是否交叉接 (雷达TX->CH340 RX); "
                            "2) 雷达是否接 5V 供电; 3) 线是否插紧。"
                        )
                    else:
                        print(
                            f"[提示] 收到了 {raw_bytes_total} 字节但未解析出 AA FF 03 00 帧头 -> "
                            f"可能是波特率不对(当前 {baud})或 TX/RX 虚焊/干扰，可加 --raw 查看原始十六进制。"
                        )
                else:
                    print(f"--- 实时帧率: {fps:.1f} Hz (理论 ~10 Hz) | 累计有效帧: {frame_count} ---")
                last_stat_ts = now
                fps_counter = 0
    except KeyboardInterrupt:
        print("\n已手动停止。")
    finally:
        ser.close()

    elapsed = max(time.monotonic() - start_ts, 1e-6)
    print("\n================ 测试总结 ================")
    print(f"串口: {port} @ {baud} bps | 时长: {elapsed:.1f} s")
    print(f"原始字节数: {raw_bytes_total} B | 成功解析帧数: {frame_count} (平均 {frame_count / elapsed:.1f} Hz)")
    print(f"检测到目标帧数: {non_empty_frames}")
    if frame_count >= 5:
        print("结论: ✅ LD2450 硬件与串口通信正常！")
        return 0
    print("结论: ❌ 未能稳定收到有效帧，请按上方提示检查接线、供电或波特率。")
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="HLK-LD2450 串口测试工具")
    parser.add_argument("-p", "--port", help="串口号，如 COM3 或 /dev/ttyUSB0（不填则自动检测）")
    parser.add_argument("-b", "--baud", type=int, default=DEFAULT_BAUD, help=f"波特率，默认 {DEFAULT_BAUD}")
    parser.add_argument("-d", "--duration", type=float, default=0.0, help="测试时长（秒），0 表示持续运行直到 Ctrl+C")
    parser.add_argument("--raw", action="store_true", help="同时打印原始十六进制串口数据，用于排错")
    args = parser.parse_args()

    port = pick_port(args.port)
    return run_test(port, args.baud, args.duration, args.raw)


if __name__ == "__main__":
    sys.exit(main())
