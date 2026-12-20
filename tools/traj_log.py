#!/usr/bin/env python3
"""录轨迹：从正在运行的 radar_node 服务的 /events 读数据，按约 5 Hz 存成 jsonl，给 infer_zones.py / replay_fall.py 用。

每行 {"t": 秒, "targets": [{id, x, y, v, h?}], "people": [...]}；h 只有接了竖装雷达且配对成功时才有，
people 是开了 --camera 时 YOLO 的人框（只是框坐标，不含画面）。

用法（树莓派上，长录制建议用 systemd-run --user 跑，避免 SSH 断开被杀）：
  python3 tools/traj_log.py 2400 --out ~/rec/traj_$(date +%m%d_%H%M).jsonl
  python3 tools/traj_log.py 600 --url http://lrd-pi:8000/events --out traj.jsonl

说明：比赛时用的是树莓派上的同名脚本，这一份按 captures/*/traj*.jsonl 的格式重写，输出字段一致。
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("seconds", type=float, help="录多少秒")
    ap.add_argument("--url", default="http://127.0.0.1:8000/events")
    ap.add_argument("--hz", type=float, default=5.0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    t_end = time.time() + a.seconds
    last = 0.0
    n = 0
    with open(a.out, "w", encoding="utf-8") as f:
        while time.time() < t_end:
            try:
                with urllib.request.urlopen(a.url, timeout=5) as r:
                    for raw in r:
                        if time.time() >= t_end:
                            break
                        if not raw.startswith(b"data:"):
                            continue
                        e = json.loads(raw[5:])
                        t = e.get("t") or time.time()
                        if t - last < 1.0 / a.hz:
                            continue
                        last = t
                        row = {"t": t, "targets": e.get("targets") or []}
                        people = (e.get("vision") or {}).get("people")
                        if people is not None:
                            row["people"] = people
                        f.write(json.dumps(row, ensure_ascii=False) + "\n")
                        n += 1
            except Exception as exc:  # noqa: BLE001  # 服务重启等，稍后重连
                print(f"连接中断：{exc}，1 秒后重连")
                time.sleep(1)
    print(f"写入 {n} 行 -> {a.out}")


if __name__ == "__main__":
    main()
