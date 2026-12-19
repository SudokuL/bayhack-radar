#!/usr/bin/env python3
"""用单人片段标定雷达↔画面，再评估漏检/鬼影，并估计雷达相对摄像头的延迟。

只取“画面里恰好 1 个完整的人 + 雷达恰好 1 个近处目标”的帧做一一对应：
  u = cx + K * (x/y)      画面横坐标 vs 雷达角度正切
  h = a / y               人框高度 vs 雷达距离
用法: python3 calibrate.py captures/calib1
"""

import json
import math
import os
import sys

import numpy as np

H_IMG = 616
W_IMG = 820
NEAR = 5.5           # 超过这个距离的雷达点先不当成人（房间尽头墙面反射）
DU, DLOG = 60, 0.35  # 评估时算“对上”的容差：横向像素、框高比例(对数)


def load(run, shift=0.0):
    radar = [json.loads(l) for l in open(os.path.join(run, "radar.jsonl"))]
    rt = np.array([r["t"] for r in radar]) - shift
    det = json.load(open(os.path.join(run, "detections.json")))
    out = []
    for f in sorted(det):
        t = int(f[:-4]) / 1000
        i = int(np.argmin(np.abs(rt - t)))
        if abs(rt[i] - t) > 0.12:
            continue
        ppl = [d["box"] for d in det[f] if d["conf"] >= 0.45]
        full = [b for b in ppl if b[1] + b[3] < H_IMG - 5 and b[0] > 3 and b[0] + b[2] < W_IMG - 3]
        out.append({"f": f, "t": t, "radar": radar[i]["targets"], "people": ppl, "full": full})
    return out


def single_pairs(frames):
    P = []
    for fr in frames:
        near = [t for t in fr["radar"] if 0.3 < t["y"] < NEAR]
        if len(fr["full"]) == 1 and len(fr["people"]) == 1 and len(near) == 1:
            b, t = fr["full"][0], near[0]
            P.append((t["x"] / t["y"], b[0] + b[2] / 2, t["y"], b[3]))
    return np.array(P)


def robust_fit(P):
    tn, u, y, h = P.T
    keep = np.ones(len(P), bool)
    for _ in range(5):
        A = np.c_[np.ones(keep.sum()), tn[keep]]
        (cx, K), *_ = np.linalg.lstsq(A, u[keep], rcond=None)
        la = np.median(np.log(h[keep] * y[keep]))
        r_u = np.abs(cx + K * tn - u)
        r_h = np.abs(np.log(h * y) - la)
        keep = (r_u < 3 * np.median(r_u[keep]) + 10) & (r_h < 3 * np.median(r_h[keep]) + 0.05)
    return cx, K, math.exp(la), keep, r_u, r_h


def evaluate(frames, cx, K, a):
    det_ok = det_n = rad_ok = rad_n = far = 0
    for fr in frames:
        rs = [t for t in fr["radar"] if t["y"] > 0.3]
        far += sum(t["y"] >= NEAR for t in rs)
        rs = [t for t in rs if t["y"] < NEAR]
        pred = [(cx + K * t["x"] / t["y"], a / t["y"]) for t in rs]
        boxes = [(b[0] + b[2] / 2, b[3]) for b in fr["full"]]

        def hit(p, q):
            return abs(p[0] - q[0]) < DU and abs(math.log(p[1] / q[1])) < DLOG

        for q in boxes:
            if a / q[1] < NEAR:
                det_n += 1
                det_ok += any(hit(p, q) for p in pred)
        for p in pred:
            if 0 <= p[0] < W_IMG:
                rad_n += 1
                # 画面里人被切掉一半时 full 里没有它，这里放宽到所有人框
                rad_ok += any(abs(p[0] - (b[0] + b[2] / 2)) < DU for b in fr["people"])
    return det_ok, det_n, rad_ok, rad_n, far


def main():
    run = sys.argv[1]
    frames = load(run)
    P = single_pairs(frames)
    cx, K, a, keep, r_u, r_h = robust_fit(P)
    hfov = 2 * math.degrees(math.atan(W_IMG / 2 / abs(K)))
    print(f"单人配对帧 {len(P)}，内点 {keep.sum()}")
    print(f"标定: u = {cx:.0f} {K:+.0f}·x/y    h = {a:.0f}/y")
    print(f"  横向残差中位数 {np.median(r_u[keep]):.0f} px，框高比例误差中位数 {np.median(r_h[keep]) * 100:.0f}%")
    print(f"  等效水平视场 ≈ {hfov:.0f}°；雷达 x 正方向 = 画面{'右' if K > 0 else '左'}侧")

    print("\n延迟扫描（雷达时间整体平移，看哪个平移让对得最准）:")
    best = None
    for sh in np.arange(-0.6, 0.61, 0.1):
        Q = single_pairs(load(run, sh))
        tn, u, y, h = Q.T
        err = np.median(np.abs(cx + K * tn - u))
        print(f"  平移 {sh:+.1f}s  配对 {len(Q):3d}  横向误差中位 {err:5.1f}px")
        if best is None or err < best[1]:
            best = (sh, err)
    print(f"  → 最佳平移 {best[0]:+.1f}s（正数表示雷达比画面晚）")

    d_ok, d_n, r_ok, r_n, far = evaluate(frames, cx, K, a)
    print("\n== 评估（全部帧）==")
    print(f"画面里 {NEAR} m 内的完整人框被雷达看到: {d_ok}/{d_n} = {d_ok / max(d_n, 1):.0%}")
    print(f"雷达近处目标能对上画面里的人:       {r_ok}/{r_n} = {r_ok / max(r_n, 1):.0%}")
    print(f"雷达 ≥{NEAR} m 的远处目标总数: {far}（{far / len(frames):.2f} 个/帧）")
    sh = load(run, 30.0)
    d2, n2, r2, m2, _ = evaluate(sh, cx, K, a)
    print(f"对照（雷达错开 30s）: 人被看到 {d2 / max(n2, 1):.0%}，雷达点对上人 {r2 / max(m2, 1):.0%}")
    json.dump({"cx": cx, "K": K, "a": a, "W": W_IMG, "H": H_IMG, "near": NEAR},
              open(os.path.join(run, "calib.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
