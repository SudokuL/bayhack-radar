#!/usr/bin/env python3
"""离线回放：把录下来的雷达数据喂给 radar_node.py 里同一份 FallDetector，统计会报几次警。

用途是让别人不接硬件也能复现我们的误报测试：
  python3 tools/replay_fall.py captures/vert2/events.jsonl captures/traj1/traj.jsonl ...

支持两种录制格式：
  - events.jsonl（record_sync.py / rec_node.py 录的 SSE 快照）：用竖装雷达的原始目标 e["vert"]["targets"]，
    和线上逐帧判定完全一致（SSE 快照会重复同一帧，重复帧被 FallDetector 当成"冻住"跳过，等价于去重）。
  - traj*.jsonl（traj_log.py 录的轨迹，约 5 Hz）：只有融合后的目标（水平坐标 + 配上的高度 h），
    这里用 r = hypot(x, y)、raw = (x, y) 近似竖装目标。帧率比线上低一半，属于近似回放，结论只作参考。

只用标准库；阈值参数和 radar_node.py 的命令行默认值一致。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from radar_node import FallDetector  # noqa: E402


def frames(path: str):
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            t = e.get("t")
            if t is None:
                continue
            if "vert" in e:                       # events.jsonl：竖装雷达原始目标
                v = e.get("vert") or {}
                yield t, "exact", [dict(x) for x in v.get("targets") or []]
            else:                                 # traj.jsonl：融合目标近似
                vts = [{"id": x["id"], "h": x["h"], "r": math.hypot(x["x"], x["y"]), "raw": [x["x"], x["y"]]}
                       for x in e.get("targets") or [] if "h" in x]
                yield t, "approx", vts


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--fall-low", type=float, default=0.45)
    ap.add_argument("--fall-hold", type=float, default=3.0)
    ap.add_argument("--fall-max-range", type=float, default=3.0)
    a = ap.parse_args()

    total_min = total_alarm = 0.0
    print(f"阈值：low={a.fall_low} m  hold={a.fall_hold} s  max_r={a.fall_max_range} m")
    print(f"{'文件':44s} {'方式':6s} {'时长(分)':>8s} {'报警':>4s}  报警详情")
    for path in a.files:
        det = FallDetector("replay", low=a.fall_low, hold=a.fall_hold, max_r=a.fall_max_range)
        det._notify = lambda *_: None            # 回放不推送
        t0 = t1 = None
        mode = "-"
        alarms = []
        for t, mode, vts in frames(path):
            t0 = t if t0 is None else t0
            t1 = t
            det.update(t, vts)
            if det.active and not det.active.get("_seen"):
                det.active["_seen"] = True
                alarms.append(f"+{t - t0:.0f}s h={det.active['h']} r={det.active['r']}")
                det.active = None                # 模拟立即确认，继续统计后面的
        dur = (t1 - t0) / 60 if t0 else 0
        total_min += dur
        total_alarm += len(alarms)
        print(f"{path:44s} {mode:6s} {dur:8.1f} {len(alarms):4d}  {'; '.join(alarms)}")
    print(f"合计 {total_min:.1f} 分钟，报警 {int(total_alarm)} 次")


if __name__ == "__main__":
    main()
