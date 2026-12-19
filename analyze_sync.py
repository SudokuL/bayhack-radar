#!/usr/bin/env python3
"""雷达 vs 摄像头：自动标定 + 漏检/鬼影统计 + 叠加视频。

模型（摄像头和雷达几乎同位、同朝向）:
  画面横坐标   u = cx + k * x/y          （x/y = 雷达角度的正切）
  人框高度     h ≈ a / y                 （人越远框越小，用于估计视觉目标的距离）
k、cx、a 都从数据里拟合，不需要手量。

用法: python3 analyze_sync.py captures/run1
"""

import json
import math
import os
import sys

import cv2
import numpy as np

MATCH_PX = 45          # 雷达点和人框中心横向差这么多像素以内算对上
RADAR_MAX_Y = 6.0      # LD2450 标称距离
CONF = 0.45


def load(run):
    radar = [json.loads(l) for l in open(os.path.join(run, "radar.jsonl"))]
    rt = np.array([r["t"] for r in radar])
    det = json.load(open(os.path.join(run, "detections.json")))
    frames = []
    for f in sorted(det):
        t = int(f[:-4]) / 1000
        i = int(np.argmin(np.abs(rt - t)))
        if abs(rt[i] - t) > 0.12:
            continue
        people = [d["box"] for d in det[f] if d["conf"] >= CONF]
        frames.append({"f": f, "t": t, "radar": radar[i]["targets"], "people": people})
    return frames


def fit_u(frames):
    """网格搜索 k（含正负号）和 cx，让最多的雷达点落在某个人框中心附近。"""
    pairs = []
    for fr in frames:
        us = [b[0] + b[2] / 2 for b in fr["people"]]
        for t in fr["radar"]:
            if t["y"] > 0.3:
                pairs.append((t["x"] / t["y"], us))
    best = (0, 0, 0)
    for k in list(range(-1000, -150, 10)) + list(range(150, 1000, 10)):
        for cx in range(300, 521, 5):
            n = sum(1 for tn, us in pairs if us and min(abs(cx + k * tn - u) for u in us) < MATCH_PX)
            if n > best[0]:
                best = (n, k, cx)
    return best, len(pairs)


def main():
    run = sys.argv[1]
    frames = load(run)
    W, H = json.load(open(os.path.join(run, "meta.json")))["size"]
    (nm, k, cx), npairs = fit_u(frames)
    print(f"标定: u = {cx} + {k} * x/y   （{nm}/{npairs} 个雷达点能对上人）")
    hfov = 2 * math.degrees(math.atan(W / 2 / abs(k)))
    print(f"  → 摄像头水平视场约 {hfov:.0f}°，雷达 x 轴方向与画面{'相同' if k > 0 else '相反'}")

    # 用对上的点拟合 h ≈ a / y
    hs = []
    for fr in frames:
        for t in fr["radar"]:
            if t["y"] < 0.3:
                continue
            u = cx + k * t["x"] / t["y"]
            c = [b for b in fr["people"] if abs(b[0] + b[2] / 2 - u) < MATCH_PX and b[1] + b[3] < H - 5]
            if len(c) == 1:
                hs.append(c[0][3] * t["y"])
    a = float(np.median(hs)) if hs else 900.0
    print(f"  人框高度 h ≈ {a:.0f} / 距离(米)   （{len(hs)} 个样本）")

    # 统计
    in_fov = matched = 0
    per_frame_radar, misses, people_close = [], 0, 0
    full = 0
    for fr in frames:
        n = len(fr["radar"])
        per_frame_radar.append(n)
        used = set()
        for t in fr["radar"]:
            u = cx + k * t["x"] / max(t["y"], 0.1)
            if 0 <= u < W:
                in_fov += 1
                d = [abs(b[0] + b[2] / 2 - u) for b in fr["people"]]
                if d and min(d) < MATCH_PX:
                    matched += 1
                    used.add(int(np.argmin(d)))
        for j, b in enumerate(fr["people"]):
            if b[1] + b[3] >= H - 5:     # 脚被画面切掉，距离估不准，跳过
                continue
            est = a / b[3]
            if est <= RADAR_MAX_Y:
                people_close += 1
                if j not in used:
                    misses += 1
                    if n == 3:
                        full += 1
    print("\n== 结果 ==")
    print(f"雷达每帧目标数分布: {dict(zip(*np.unique(per_frame_radar, return_counts=True)))}")
    print(f"雷达点（在画面内）能对上真人: {matched}/{in_fov} = {matched / max(in_fov, 1):.0%}  → 鬼影约 {1 - matched / max(in_fov, 1):.0%}")
    print(f"6 米内的人被雷达看到: {people_close - misses}/{people_close} = {1 - misses / max(people_close, 1):.0%}")
    print(f"  漏掉的人里，有 {full}/{misses} 次是雷达已经满 3 个目标")

    # 叠加视频
    out = cv2.VideoWriter(os.path.join(run, "overlay.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 8, (W, H))
    col = [(94, 63, 244), (191, 212, 45), (36, 191, 251)]
    for fr in frames:
        img = cv2.imread(os.path.join(run, "frames", fr["f"]))
        for b in fr["people"]:
            x, y, w, h = map(int, b)
            est = a / h
            cv2.rectangle(img, (x, y), (x + w, y + h), (200, 200, 200) if est > RADAR_MAX_Y else (255, 255, 255), 1)
        for t in fr["radar"]:
            u = int(cx + k * t["x"] / max(t["y"], 0.1))
            hh = int(a / max(t["y"], 0.3))
            c = col[(t["id"] - 1) % 3]
            cv2.line(img, (u, max(0, H // 2 - hh // 2)), (u, min(H - 1, H // 2 + hh // 2)), c, 3)
            cv2.putText(img, f"T{t['id']} {math.hypot(t['x'], t['y']):.1f}m", (u + 5, 30 + 22 * t["id"]),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, c, 2)
        cv2.putText(img, f"radar {len(fr['radar'])}  cam {len(fr['people'])}", (10, H - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        out.write(img)
    out.release()
    json.dump({"k": k, "cx": cx, "a": a, "W": W, "H": H}, open(os.path.join(run, "calib.json"), "w"))
    print("\n叠加视频:", os.path.join(run, "overlay.mp4"))


if __name__ == "__main__":
    main()
