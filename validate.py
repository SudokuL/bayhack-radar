#!/usr/bin/env python3
"""用已有标定检验一段新录像：标定还准不准、雷达漏检/鬼影多少。

用法: python3 validate.py captures/door1 captures/calib1/calib.json
"""

import json
import math
import sys

import numpy as np

import calibrate as C


def score(frames, cx, K, a):
    """返回 (人被看到, 人总数, 雷达点对上人, 雷达点总数, 横向误差列表, 按角度统计)"""
    d_ok = d_n = r_ok = r_n = 0
    errs, ang = [], {}
    for fr in frames:
        pred = [(cx + K * t["x"] / t["y"], a / t["y"]) for t in fr["radar"] if 0.3 < t["y"] < C.NEAR]
        for b in fr["full"]:
            q = (b[0] + b[2] / 2, b[3])
            if a / q[1] >= C.NEAR:
                continue
            hit = [p for p in pred if abs(p[0] - q[0]) < C.DU and abs(math.log(p[1] / q[1])) < C.DLOG]
            d_n += 1
            d_ok += bool(hit)
            if hit:
                errs.append(min(abs(p[0] - q[0]) for p in hit))
            g = math.degrees(math.atan((q[0] - cx) / K))
            key = "±15°内" if abs(g) < 15 else ("15~35°" if abs(g) < 35 else ">35°")
            ang.setdefault(key, [0, 0])
            ang[key][0] += bool(hit)
            ang[key][1] += 1
        for p in pred:
            if 0 <= p[0] < C.W_IMG:
                r_n += 1
                r_ok += any(abs(p[0] - (b[0] + b[2] / 2)) < C.DU for b in fr["people"])
    return d_ok, d_n, r_ok, r_n, errs, ang


def main():
    run, cpath = sys.argv[1], sys.argv[2]
    c = json.load(open(cpath))
    delay = c.get("radar_delay_s", 0.3)
    frames = C.load(run, delay)
    npeople = [len(f["people"]) for f in frames]
    print(f"帧 {len(frames)}，画面平均 {np.mean(npeople):.1f} 人（最多 {max(npeople)}）")
    nrad = [len(f["radar"]) for f in frames]
    print(f"雷达每帧目标数: {dict(zip(*np.unique(nrad, return_counts=True)))}")

    d_ok, d_n, r_ok, r_n, errs, ang = score(frames, c["cx"], c["K"], c["a"])
    print(f"\n【沿用旧标定】 u={c['cx']:.0f}{c['K']:+.0f}·x/y  h={c['a']:.0f}/y  延迟 {delay}s")
    print(f"  {C.NEAR} m 内的人被雷达看到: {d_ok}/{d_n} = {d_ok / max(d_n, 1):.0%}   横向误差中位 {np.median(errs) if errs else float('nan'):.0f}px")
    print(f"  雷达近处点对上人:         {r_ok}/{r_n} = {r_ok / max(r_n, 1):.0%}")
    print("  按角度:", {k: f"{v[0]}/{v[1]}={v[0] / max(v[1], 1):.0%}" for k, v in sorted(ang.items())})
    ctrl = []
    for sh in (15, 30, 45):
        q = score(C.load(run, delay + sh), c["cx"], c["K"], c["a"])
        ctrl.append((q[0] / max(q[1], 1), q[2] / max(q[3], 1)))
    print(f"  对照（雷达错开 15/30/45 s）: 人被看到 {np.mean([x[0] for x in ctrl]):.0%}，雷达点对上人 {np.mean([x[1] for x in ctrl]):.0%}")

    P = C.single_pairs(frames)
    if len(P) >= 40:
        cx, K, a, keep, ru, rh = C.robust_fit(P)
        print(f"\n【单人帧重新拟合】{len(P)} 帧，内点 {keep.sum()}: u={cx:.0f}{K:+.0f}·x/y  h={a:.0f}/y  残差 {np.median(ru[keep]):.0f}px")
    else:
        print(f"\n单人帧只有 {len(P)} 个，不够重新拟合，沿用旧标定")


if __name__ == "__main__":
    main()
