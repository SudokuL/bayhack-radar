#!/usr/bin/env python3
"""根据雷达轨迹推断场地分区（通道 / 停留区 / 固定反射 / 无人区），输出给网页用的 zones.json 场景。

数据来源：树莓派上 traj_log.py 录的 ~/rec/traj_*.jsonl（每行 {"t", "targets":[{id,x,y,v}]}，约 5 Hz）。

用法:
  python3 infer_zones.py captures/traj1/traj.jsonl --scene bayhack --label "黑客松会场" --out zones.json
  python3 infer_zones.py traj.jsonl --png zones.png      # 另存一张诊断图（需要 matplotlib）

推断规则（格子 0.25 m）：
  - 每个点按同一编号前后帧算速度（1 秒窗口），>0.25 m/s 算"走动"，<0.12 m/s 算"停着"。
  - 通道：走动点多的格子（经过次数 ≥ pass_min 条不同的轨迹段）。
  - 停留区：停着的时间多（≥ dwell_min 秒）且有人进出（至少 2 段不同的停留）。
    但如果停留几乎全来自一整段连续时间、而且那里本来就是通道（走廊里几个人站着聊了几分钟），算临时停留，仍按通道。
  - 固定反射：几乎一直有目标、位置几乎不动（抖动 < 5 cm）、占录制时长 > 40%：多半是玻璃/柜子的反射，不是人。
  - 障碍（柜台?）：四周都有人走、中间没人进去的空洞（轨迹围起来的洞），多半是柜台、桌子、柱子。
  - 无人区：雷达视野内（±60°，max_range 内）从没人去过、也不被轨迹包围的大片区域。
多边形是区域轮廓（有 contourpy / matplotlib 时用轮廓，没有就退回凸包），名字是"通道 1""停留区 1"这类，
在 zones.json 里改成"走廊""柜台""茶歇区"就行；网页上可以显示/隐藏、切换场景。
"""
import argparse, json, math, os, sys
from collections import defaultdict

import numpy as np
from scipy import ndimage
from scipy.spatial import ConvexHull

CELL = 0.25
FOV = 60.0


def load(paths):
    rows = []
    for p in paths:
        with open(p) as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    rows.sort(key=lambda d: d["t"])
    return rows


def segments(rows, max_jump=0.6, max_gap=0.8):
    """把同一编号、位置连续的点串成轨迹段（LD2450 只有 3 个编号，会复用，所以按跳变切开）。"""
    open_seg, segs = {}, []
    for d in rows:
        t = d["t"]
        for tg in d["targets"]:
            k, x, y = tg["id"], tg["x"], tg["y"]
            s = open_seg.get(k)
            if s and (t - s[-1][0] > max_gap or math.hypot(x - s[-1][1], y - s[-1][2]) > max_jump):
                segs.append(s); s = None
            if s is None:
                s = open_seg[k] = []
            s.append((t, x, y))
    segs += [s for s in open_seg.values() if s]
    return [np.array(s) for s in segs if len(s) >= 3]


def speeds(seg, win=1.0):
    t, x, y = seg[:, 0], seg[:, 1], seg[:, 2]
    out = np.zeros(len(seg))
    for i in range(len(seg)):
        j0 = np.searchsorted(t, t[i] - win / 2); j1 = max(np.searchsorted(t, t[i] + win / 2) - 1, j0)
        dt = t[j1] - t[j0]
        out[i] = math.hypot(x[j1] - x[j0], y[j1] - y[j0]) / dt if dt > 0.3 else np.nan
    return out


def simplify(pts, eps):
    """Douglas-Peucker 简化折线。"""
    if len(pts) < 3:
        return pts
    a, b = np.array(pts[0]), np.array(pts[-1])
    ab = b - a; L = np.hypot(*ab)
    d = [abs(ab[0] * (p[1] - a[1]) - ab[1] * (p[0] - a[0])) / L if L > 1e-9 else math.hypot(p[0] - a[0], p[1] - a[1])
         for p in pts[1:-1]]
    i = int(np.argmax(d)) + 1
    if d[i - 1] > eps:
        return simplify(pts[:i + 1], eps)[:-1] + simplify(pts[i:], eps)
    return [pts[0], pts[-1]]


def contour_poly(mask, xs, ys):
    """取区域外轮廓（最长那条），简化到 ~8 cm 精度。"""
    try:
        import contourpy
    except ImportError:
        return hull_poly(mask, xs, ys)
    m = np.pad(ndimage.gaussian_filter(mask.astype(float), 0.7), 1)
    xx = np.concatenate([[xs[0] - CELL], xs, [xs[-1] + CELL]]); yy = np.concatenate([[ys[0] - CELL], ys, [ys[-1] + CELL]])
    lines = contourpy.contour_generator(xx, yy, m).lines(0.35)
    if not lines:
        return hull_poly(mask, xs, ys)
    ln = max(lines, key=len).tolist()
    if ln[0] == ln[-1]:   # 闭合环：从中间切成两半分别简化
        h = len(ln) // 2
        ln = simplify(ln[:h + 1], 0.08)[:-1] + simplify(ln[h:], 0.08)[:-1]
    else:
        ln = simplify(ln, 0.08)
    return [[round(x, 2), round(y, 2)] for x, y in ln] if len(ln) >= 3 else hull_poly(mask, xs, ys)


def hull_poly(mask, xs, ys, pad=CELL / 2):
    iy, ix = np.nonzero(mask)
    pts = []
    for a, b in zip(ix, iy):  # 每个格子的四个角，凸包才包住整个格子
        cx, cy = xs[a], ys[b]
        pts += [(cx - pad, cy - pad), (cx + pad, cy - pad), (cx + pad, cy + pad), (cx - pad, cy + pad)]
    pts = np.array(pts)
    try:
        h = ConvexHull(pts)
        return [[round(float(pts[i, 0]), 2), round(float(pts[i, 1]), 2)] for i in h.vertices]
    except Exception:  # noqa: BLE001
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--range", type=float, default=5.5)
    ap.add_argument("--scene", default="scene1")
    ap.add_argument("--label", default="")
    ap.add_argument("--out", help="写入/合并到这个 zones.json（已有的其它场景保留）")
    ap.add_argument("--png", help="另存诊断图")
    ap.add_argument("--pass-min", type=int, default=4, help="通道：至少几段不同轨迹走过，默认 4")
    ap.add_argument("--dwell-min", type=float, default=20, help="停留区：累计停留秒数，默认 20")
    ap.add_argument("--episode-gap", type=float, default=45, help="停留间隔超过这么多秒算另一段，默认 45")
    ap.add_argument("--transient-max", type=float, default=15,
                    help="临时停留最长这么多分钟；更久的连续停留（热闹时茶歇区一直有人）仍算停留区，默认 15")
    ap.add_argument("--transient-share", type=float, default=0.6,
                    help="停留块里最长一段连续停留占比 ≥ 这个值、且这块多半是通道 → 当作临时停留（走廊里站着聊天），默认 0.6")
    a = ap.parse_args()

    rows = load(a.files)
    if len(rows) < 10:
        sys.exit("数据太少")
    T = rows[-1]["t"] - rows[0]["t"]
    dt_frame = T / max(len(rows) - 1, 1)
    xs = np.arange(-a.range, a.range + 1e-6, CELL); ys = np.arange(0, a.range + 1e-6, CELL)
    nx, ny = len(xs), len(ys)
    ci = lambda x: int(round((x + a.range) / CELL)); cj = lambda y: int(round(y / CELL))
    walk = np.zeros((ny, nx)); stay = np.zeros((ny, nx)); allp = np.zeros((ny, nx))
    passes = defaultdict(set); stays = defaultdict(set)
    jitter = defaultdict(list); stay_t = defaultdict(list)
    segs = segments(rows)
    for si, s in enumerate(segs):
        sp = speeds(s)
        for (t, x, y), v in zip(s, sp):
            i, j = ci(x), cj(y)
            if not (0 <= i < nx and 0 <= j < ny):
                continue
            allp[j, i] += dt_frame
            jitter[(j, i)].append((x, y))
            if v > 0.25:
                walk[j, i] += dt_frame; passes[(j, i)].add(si)
            elif v < 0.12:
                stay[j, i] += dt_frame; stays[(j, i)].add(si); stay_t[(j, i)].append(t)
    npass = np.zeros((ny, nx)); nstay = np.zeros((ny, nx)); jit = np.full((ny, nx), np.nan)
    for (j, i), s in passes.items(): npass[j, i] = len(s)
    for (j, i), s in stays.items(): nstay[j, i] = len(s)
    for (j, i), p in jitter.items():
        if len(p) > 20: jit[j, i] = float(np.mean(np.std(np.array(p), axis=0)))

    # 视野
    X, Y = np.meshgrid(xs, ys)
    infov = (np.hypot(X, Y) <= a.range) & (np.abs(np.degrees(np.arctan2(X, Y))) <= FOV) & (Y > 0.2)

    # 平滑后分类（3x3 求和，补稀疏）
    k = np.ones((3, 3))
    npass_s = ndimage.maximum_filter(npass, size=3)
    stay_s = ndimage.uniform_filter(stay, size=3) * 9
    static = (allp > 0.4 * T) & (jit < 0.05)
    static = ndimage.binary_dilation(static, k)
    dwell = (stay_s >= a.dwell_min) & (ndimage.maximum_filter(nstay, size=3) >= 2) & ~static
    # 临时停留：停留时间大多来自一整段连续的时间（如几个人在走廊里站着聊了几分钟），且这块地方本身有很多人走过
    # → 不算停留区，按通道处理。真正的茶歇区是不同时间、不同的人反复来停。
    transient = []
    lab_d, nd = ndimage.label(ndimage.binary_closing(dwell, k))
    for c in range(1, nd + 1):
        mm = lab_d == c
        ts = sorted(t for (j, i), v in stay_t.items() if mm[j, i] for t in v)
        if not ts:
            continue
        eps, cur = [], [ts[0], ts[0]]
        for t in ts[1:]:
            if t - cur[1] > a.episode_gap:
                eps.append(cur); cur = [t, t]
            else:
                cur[1] = t
        eps.append(cur)
        cnt = [sum(e[0] <= t <= e[1] for t in ts) for e in eps]
        share = max(cnt) / len(ts)
        walked_frac = float(((npass_s >= a.pass_min) & mm).sum()) / mm.sum()
        e = eps[int(np.argmax(cnt))]
        cy, cx = [float(v.mean()) for v in np.nonzero(mm)]
        info = (f"停留块 @({xs[0] + cx * CELL:+.1f},{ys[0] + cy * CELL:.1f}) 停留 {stay[mm].sum():.0f}s，"
                f"最长连续一段占 {share:.0%}（{(e[0] - rows[0]['t']) / 60:.1f}–{(e[1] - rows[0]['t']) / 60:.1f} 分钟），"
                f"其中 {walked_frac:.0%} 的格子是通道")
        if share >= a.transient_share and walked_frac >= 0.5 and e[1] - e[0] <= a.transient_max * 60:
            dwell &= ~mm; transient.append(info); print("  [临时停留→按通道] " + info)
        else:
            print("  [停留区] " + info)
    path = (npass_s >= a.pass_min) & ~static & ~dwell
    visited = ndimage.binary_closing(ndimage.binary_dilation(allp > 0, k), k)
    walked = ndimage.binary_closing(ndimage.binary_dilation(npass >= 2, k), k, iterations=2)
    hole = ndimage.binary_fill_holes(walked) & ~ndimage.binary_dilation(allp > 0) & infov   # 被走动轨迹围住的空洞
    empty = infov & ~ndimage.binary_fill_holes(visited) & ~hole

    zones = []
    for name, kind, m, min_cells in (("通道", "walk", path, 6), ("停留区", "dwell", dwell, 4),
                                     ("障碍（柜台?）", "counter", hole, 6),
                                     ("固定反射", "static", static, 1), ("无人区", "empty", empty, 30)):
        m = ndimage.binary_closing(m, k) & infov if kind != "static" else m
        lab, n = ndimage.label(m)
        comps = sorted(((lab == c).sum(), c) for c in range(1, n + 1))[::-1]
        idx = 0
        for cnt, c in comps:
            if cnt < min_cells:
                continue
            poly = contour_poly(lab == c, xs, ys)
            if not poly:
                continue
            idx += 1
            mm = lab == c
            zones.append({"name": f"{name} {idx}", "kind": kind, "poly": poly,
                          "stats": {"cells": int(cnt), "walk_s": round(float(walk[mm].sum()), 1),
                                    "stay_s": round(float(stay[mm].sum()), 1), "tracks": int(npass[mm].max())}})
    print(f"数据 {T/60:.1f} 分钟，{len(rows)} 帧，{len(segs)} 段轨迹")
    for z in zones:
        print(f"  {z['name']:8s} {z['kind']:6s} 格子 {z['stats']['cells']:4d}  走动 {z['stats']['walk_s']:7.1f}s  停留 {z['stats']['stay_s']:7.1f}s")

    if a.png:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        fig, ax = plt.subplots(1, 3, figsize=(18, 6))
        ext = [xs[0] - CELL / 2, xs[-1] + CELL / 2, ys[0] - CELL / 2, ys[-1] + CELL / 2]
        for axi, (img, title) in zip(ax, ((np.log1p(walk), "walk (log s)"), (np.log1p(stay), "stay (log s)"), (npass, "distinct passes"))):
            axi.imshow(np.where(infov, img, np.nan), origin="lower", extent=ext, cmap="magma")
            axi.set_title(title); axi.invert_xaxis(); axi.set_aspect("equal")
            for z in zones:
                p = np.array(z["poly"] + [z["poly"][0]])
                axi.plot(p[:, 0], p[:, 1], {"walk": "lime", "dwell": "orange", "counter": "violet", "static": "gray", "empty": "cyan"}.get(z["kind"], "white"), lw=1.5)
        for s in segs[:400]:
            ax[0].plot(s[:, 1], s[:, 2], "w-", lw=0.3, alpha=0.3)
        fig.tight_layout(); fig.savefig(a.png, dpi=90)
        print("诊断图:", a.png)

    if a.out:
        cfg = {"active": a.scene, "scenes": {}}
        if os.path.exists(a.out):
            with open(a.out) as f:
                cfg = json.load(f)
        cfg.setdefault("scenes", {})[a.scene] = {"label": a.label or a.scene, "source": [os.path.basename(p) for p in a.files],
                                                 "minutes": round(T / 60, 1), "zones": zones}
        cfg["active"] = a.scene
        with open(a.out, "w") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
        print("已写入", a.out)


if __name__ == "__main__":
    main()
