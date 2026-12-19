#!/usr/bin/env python3
"""LD6004 坐标校准：用同时录下的 LD2450 和摄像头（YOLO 人框）当参照。

找出 LD6004 原始 (x,y,z) → 俯视图 (左右, 前方, 高度) 的轴映射和正负号，再拟合平移偏移。
输入是 rec_node.py 录的 events.jsonl（里面有 LD2450 targets、ld6004.targets[].raw、vision.people）。

用法: python3 calib6004.py captures/jump1
"""

import itertools
import json
import math
import os
import sys

import numpy as np

# 摄像头标定（网页里的 CAL，820x616 下标定；人框坐标是 0~1 归一化，换算一致）
CAL = {"CX": 347, "K": -324, "W": 820}


def load(run):
    ev = [json.loads(l) for l in open(os.path.join(run, "events.jsonl"))]
    rows = []
    for e in ev:
        l6 = e.get("ld6004") or {}
        rows.append({
            "t": e["t_rx"],
            "a": [(t["x"], t["y"]) for t in e.get("targets", [])],
            "b": [t["raw"] for t in l6.get("targets", [])],
            "people": [p["box"] for p in ((e.get("vision") or {}).get("people") or [])],
        })
    return rows


def mapper(perm, sign):
    def f(raw):
        return [raw[perm[i]] * sign[i] for i in range(3)]
    return f


def nn_pairs(rows, f, off=(0.0, 0.0)):
    """每条记录里，LD6004 每个目标和最近的 LD2450 目标配对，返回 (dx, dy) 列表。"""
    out = []
    for r in rows:
        if not r["a"] or not r["b"]:
            continue
        for raw in r["b"]:
            lat, fwd, _ = f(raw)
            lat += off[0]
            fwd += off[1]
            d = [(ax - lat, ay - fwd) for ax, ay in r["a"]]
            out.append(min(d, key=lambda v: math.hypot(*v)))
    return out


def cam_hits(rows, f, off=(0.0, 0.0)):
    n = hit = 0
    for r in rows:
        if not r["people"]:
            continue
        for raw in r["b"]:
            lat, fwd, _ = f(raw)
            lat += off[0]
            fwd += off[1]
            if fwd < 0.3:
                continue
            u = (CAL["CX"] + CAL["K"] * lat / fwd) / CAL["W"]
            if not 0 <= u <= 1:
                continue
            n += 1
            if min(abs(p[0] + p[2] / 2 - u) for p in r["people"]) < 0.08:
                hit += 1
    return hit, n


def main():
    run = sys.argv[1]
    rows = load(run)
    na = sum(1 for r in rows if r["a"])
    nb = sum(1 for r in rows if r["b"])
    npp = sum(1 for r in rows if r["people"])
    both = sum(1 for r in rows if r["a"] and r["b"])
    print(f"记录 {len(rows)} 条：LD2450 有目标 {na}，LD6004 有目标 {nb}，两者都有 {both}，摄像头看到人 {npp}")

    res = []
    for perm in itertools.permutations(range(3)):
        for sign in itertools.product((1, -1), repeat=3):
            if sign[2] == -1:          # 高度轴正负后面单独看
                continue
            f = mapper(perm, sign)
            pr = np.array(nn_pairs(rows, f))
            if len(pr) < 20:
                continue
            off = np.median(pr, axis=0)                 # 平移偏移（LD2450 - LD6004）
            pr2 = np.array(nn_pairs(rows, f, off))
            err = np.median(np.hypot(pr2[:, 0], pr2[:, 1]))
            hit, n = cam_hits(rows, f, off)
            res.append((err, perm, sign, off, hit, n, len(pr2)))
    res.sort(key=lambda r: r[0])
    names = "xyz"
    print("\n映射（左右,前方,高度 ← 原始轴）   和 LD2450 的中位误差   偏移(左右,前方)   摄像头对上")
    for err, perm, sign, off, hit, n, m in res[:6]:
        lab = ",".join(("-" if s < 0 else "") + names[p] for p, s in zip(perm, sign))
        print(f"  {lab:12s}  {err:5.2f} m   ({off[0]:+.2f},{off[1]:+.2f})   {hit}/{n} = {hit / max(n, 1):.0%}   [{m} 对]")

    err, perm, sign, off, *_ = res[0]
    f = mapper(perm, sign)
    h = np.array([f(raw)[2] for r in rows for raw in r["b"]])
    print(f"\n最佳映射下“高度”轴：中位 {np.median(h):+.2f} m，5%~95% 范围 {np.percentile(h, 5):+.2f} ~ {np.percentile(h, 95):+.2f} m")
    # 高度随时间：看跳跃
    ts = np.array([r["t"] for r in rows for _ in r["b"]])
    if len(ts):
        print("每 5 秒高度（取该段中最靠近雷达正前方的目标）:")
        t0 = ts.min()
        for k in range(0, int(ts.max() - t0) + 1, 5):
            sel = (ts >= t0 + k) & (ts < t0 + k + 5)
            if sel.any():
                hh = h[sel]
                print(f"  {k:3d}-{k + 5:3d}s  中位 {np.median(hh):+.2f}  最低 {hh.min():+.2f}  最高 {hh.max():+.2f}  ({sel.sum()} 点)")
    lab = ",".join(("-" if s < 0 else "") + names[p] for p, s in zip(perm, sign))
    json.dump({"axes": lab, "offset": [round(float(off[0]), 3), round(float(off[1]), 3)], "median_err": round(float(err), 3)},
              open(os.path.join(run, "calib6004.json"), "w"), ensure_ascii=False)
    print(f"\n建议参数: --ld6004-axes {lab} --ld6004-offset {off[0]:.2f},{off[1]:.2f}")


if __name__ == "__main__":
    main()
