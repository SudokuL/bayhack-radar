#!/usr/bin/env python3
"""在树莓派上同步录制：摄像头帧 + LD2450 雷达数据，用同一个时钟打时间戳。

雷达数据从正在运行的 radar_node 服务（/events）读取，不占用串口。

用法:
  python3 record_sync.py --seconds 60 --fps 8 --out ~/rec/run1
输出:
  run1/frames/<毫秒时间戳>.jpg     画面（已按 --rotate 转正）
  run1/radar.jsonl                每行 {"t": 秒, "targets": [...]}
  run1/meta.json                  分辨率、旋转、起止时间
"""

from __future__ import annotations

import argparse
import json
import os
import threading
import time
import urllib.request


def radar_thread(url: str, path: str, stop: threading.Event, stats: dict):
    with open(path, "w") as f:
        while not stop.is_set():
            try:
                with urllib.request.urlopen(url, timeout=5) as r:
                    for raw in r:
                        if stop.is_set():
                            return
                        line = raw.decode("utf-8", "ignore").strip()
                        if not line.startswith("data:"):
                            continue
                        d = json.loads(line[5:])
                        f.write(json.dumps({"t": time.time(), "fps": d.get("fps"),
                                            "targets": d.get("targets", []),
                                            "error": d.get("error")}, ensure_ascii=False) + "\n")
                        stats["radar"] += 1
            except Exception as exc:  # noqa: BLE001
                stats["radar_err"] = str(exc)
                time.sleep(0.5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--fps", type=float, default=8)
    ap.add_argument("--size", default="820x616")
    ap.add_argument("--rotate", type=int, default=180, choices=[0, 180])
    ap.add_argument("--radar", default="http://127.0.0.1:8000/events")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    from libcamera import Transform
    from picamera2 import Picamera2

    out = os.path.expanduser(a.out)
    os.makedirs(os.path.join(out, "frames"), exist_ok=True)
    w, h = map(int, a.size.split("x"))
    stats = {"radar": 0, "frames": 0}
    stop = threading.Event()
    th = threading.Thread(target=radar_thread, args=(a.radar, os.path.join(out, "radar.jsonl"), stop, stats),
                          daemon=True)
    th.start()

    cam = Picamera2()
    tf = Transform(hflip=1, vflip=1) if a.rotate == 180 else Transform()
    cam.configure(cam.create_still_configuration(main={"size": (w, h)}, transform=tf, buffer_count=3))
    cam.start()
    time.sleep(1.0)  # 等自动曝光稳定
    t0 = time.time()
    period = 1.0 / a.fps
    nxt = t0
    while time.time() - t0 < a.seconds:
        req = cam.capture_request()
        # SensorTimestamp 是曝光时刻的单调时钟（ns），换算成 time.time()
        md = req.get_metadata()
        ts_mono = md.get("SensorTimestamp", time.monotonic_ns()) / 1e9
        t = time.time() - (time.monotonic() - ts_mono)
        req.save("main", os.path.join(out, "frames", f"{int(t * 1000)}.jpg"))
        req.release()
        stats["frames"] += 1
        nxt += period
        time.sleep(max(0.0, nxt - time.time()))
    t1 = time.time()
    cam.stop()
    stop.set()
    meta = {"t0": t0, "t1": t1, "size": [w, h], "rotate": a.rotate, "fps": a.fps, **stats}
    with open(os.path.join(out, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
