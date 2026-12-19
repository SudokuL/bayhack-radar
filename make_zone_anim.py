#!/usr/bin/env python3
"""动画：40 分钟雷达轨迹快速回放 → 运动分析（走动 / 停留热力）→ 逐个推断出场地分区。

用法:
  python3 make_zone_anim.py captures/traj1/traj.jsonl zones.json promo/场地推断.mp4 [--gif promo/场地推断.gif]
  python3 make_zone_anim.py ... --stills 150,330,450,560 /tmp/dir   # 只存这几帧 PNG（调画面用，不出视频）
需要 numpy、scipy、opencv-python、Pillow、imageio-ffmpeg；轨迹切段/测速复用 infer_zones.py。
"""
import argparse, json, math, os, subprocess, sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import infer_zones as IZ  # noqa: E402

W, H, FPS = 1920, 1080, 30
S = 150.0                       # 像素/米
OX, OY = 770, 1010              # 雷达在画面上的位置
RMAX, FOV = 5.5, 60
FONT_B = "/var/lib/claude-us-1000/environment/fonts/NotoSansCJK-Bold.ttc"
FONT_R = "/var/lib/claude-us-1000/environment/fonts/NotoSansCJK-Regular.ttc"
MONO = "/mnt/c/Windows/Fonts/consolab.ttf"

# 时间轴（秒）
T_INTRO, T_REPLAY, T_HEAT, T_ZONE, T_HOLD = 1.6, 9.0, 3.2, 6.4, 3.6
T0_REP = T_INTRO
T0_HEAT = T0_REP + T_REPLAY
T0_ZONE = T0_HEAT + T_HEAT
T0_HOLD = T0_ZONE + T_ZONE
TOTAL = T0_HOLD + T_HOLD

BG = np.array([0.020, 0.035, 0.060], np.float32)       # 深海军蓝
CYAN = np.array([0.13, 0.83, 0.93], np.float32)
ICE = np.array([0.75, 0.95, 1.0], np.float32)
AMBER = np.array([1.0, 0.62, 0.10], np.float32)
KIND_COL = {"walk": (0.25, 0.85, 0.45), "dwell": (1.0, 0.70, 0.15), "counter": (0.70, 0.48, 1.0),
            "door": (0.22, 0.77, 0.81), "other": (0.6, 0.65, 0.7)}

_fonts = {}


def F(sz, kind="b"):
    k = (sz, kind)
    if k not in _fonts:
        _fonts[k] = ImageFont.truetype({"b": FONT_B, "r": FONT_R, "m": MONO}[kind], sz)
    return _fonts[k]


def P(x, y):
    return OX - x * S, OY - y * S


def ease(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def ease_out(t):
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 3


def glow(img, sigmas=(3, 9, 22), gains=(0.9, 0.6, 0.35)):
    out = np.zeros_like(img)
    for s, g in zip(sigmas, gains):
        out += cv2.GaussianBlur(img, (0, 0), s) * g
    return out


def poly_len(pts):
    seg = np.hypot(*np.diff(pts, axis=0).T)
    return np.concatenate([[0], np.cumsum(seg)])


def partial_poly(pts, frac):
    """沿闭合多边形走 frac（0~1）长度，返回折线点和头部位置。"""
    pts = np.vstack([pts, pts[:1]])
    L = poly_len(pts); target = L[-1] * frac
    i = int(np.searchsorted(L, target))
    if i <= 0:
        return pts[:1], pts[0]
    if i >= len(pts):
        return pts, pts[-1]
    f = (target - L[i - 1]) / max(L[i] - L[i - 1], 1e-9)
    head = pts[i - 1] + (pts[i] - pts[i - 1]) * f
    return np.vstack([pts[:i], head]), head


# ---------------------------------------------------------------- 静态底图
def make_base():
    img = np.ones((H, W, 3), np.float32) * BG
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    # 背景暗角 + 点阵网格
    vign = 1 - 0.55 * (((xx - W * 0.42) / W) ** 2 + ((yy - H * 0.55) / H) ** 2) * 2.2
    img *= np.clip(vign, 0.35, 1)[..., None]
    dots = ((xx.astype(int) % 32 == 0) & (yy.astype(int) % 32 == 0)).astype(np.float32)
    img += dots[..., None] * 0.06
    # 扇形
    dx, dy = (OX - xx) / S, (OY - yy) / S           # 米（x 正 = 左）
    r = np.hypot(dx, dy); ang = np.degrees(np.arctan2(dx, dy))
    fan = (r <= RMAX) & (np.abs(ang) <= FOV) & (dy > 0)
    shade = np.where(fan, 1 - r / RMAX * 0.55, 0).astype(np.float32)
    img += shade[..., None] * np.array([0.012, 0.045, 0.085], np.float32)
    return img, fan, r, ang


def draw_grid(img, alpha):
    if alpha <= 0:
        return
    lay = np.zeros_like(img)
    a0, a1 = -90 - FOV, -90 + FOV
    for k in range(1, 12):
        rr = k * 0.5
        if rr > RMAX + 1e-6:
            break
        whole = abs(rr - round(rr)) < 1e-6
        c = (0.13, 0.27, 0.40) if whole else (0.06, 0.12, 0.19)
        cv2.ellipse(lay, (int(OX * 4), int(OY * 4)), (int(rr * S * 4), int(rr * S * 4)), 0, a0, a1, c, 2 if whole else 1, cv2.LINE_AA, 2)
    cv2.ellipse(lay, (int(OX * 4), int(OY * 4)), (int(RMAX * S * 4), int(RMAX * S * 4)), 0, a0, a1, (0.18, 0.42, 0.62), 2, cv2.LINE_AA, 2)
    for deg in range(-60, 61, 15):
        a = math.radians(deg)
        x1, y1 = OX - math.sin(a) * RMAX * S, OY - math.cos(a) * RMAX * S
        c = (0.10, 0.20, 0.29) if deg % 30 == 0 else (0.05, 0.10, 0.15)
        cv2.line(lay, (int(OX * 4), int(OY * 4)), (int(x1 * 4), int(y1 * 4)), c, 1, cv2.LINE_AA, 2)
    img += lay * alpha


# ---------------------------------------------------------------- 文字层
def text_layer(t, st):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    a_hdr = ease(t / 0.8)
    A = lambda a: int(255 * a)
    # 标题
    d.text((56, 34), "毫米波轨迹 → 场地语义推断", font=F(40), fill=(230, 245, 255, A(a_hdr)))
    d.text((58, 88), "LD2450 · 24 GHz  ·  只用雷达，不用摄像头  ·  2026-12-19 11:50–12:30 黑客松会场", font=F(20, "r"), fill=(120, 160, 190, A(a_hdr)))
    d.line((58, 124, 58 + 520 * a_hdr, 124), fill=(34, 211, 238, A(a_hdr * 0.8)), width=2)
    # 距离刻度
    ga = ease((t - 0.2) / 1.0)
    for k in range(1, 6):
        x, y = OX - math.sin(math.radians(-60)) * k * S + 8, OY - math.cos(math.radians(-60)) * k * S
        d.text((x, y - 10), f"{k} m", font=F(16, "m"), fill=(90, 130, 160, A(ga)))
    d.rounded_rectangle((OX - 22, OY - 6, OX + 22, OY + 6), 3, fill=(200, 235, 255, A(ga)))
    d.text((OX - 24, OY + 12), "RADAR", font=F(14, "m"), fill=(120, 180, 210, A(ga)))

    # 右侧 HUD
    px, py = 1530, 170
    steps = [("01", "轨迹采集", "40 分钟 · 逐段回放", T0_REP, T0_HEAT),
             ("02", "运动分析", "速度 > 0.25 m/s 走动 · < 0.12 m/s 停留", T0_HEAT, T0_ZONE),
             ("03", "区域推断", "通行带 / 空洞 / 停留聚集", T0_ZONE, T0_ZONE + T_ZONE * 0.55),
             ("04", "语义标注", "走廊 · 柜台 · 茶歇区", T0_ZONE + T_ZONE * 0.55, TOTAL + 1)]
    ha = ease((t - 0.4) / 0.8)
    d.text((px, py - 46), "PIPELINE", font=F(18, "m"), fill=(34, 211, 238, A(ha * 0.9)))
    for i, (num, name, sub, s0, s1) in enumerate(steps):
        y = py + i * 92
        active = s0 <= t < s1; done = t >= s1 or (i == 3 and t >= s0)
        on = active or done
        col = (34, 211, 238) if active else ((120, 200, 160) if done else (70, 90, 110))
        if active:
            pulse = 0.5 + 0.5 * math.sin(t * 6)
            d.rounded_rectangle((px - 14, y - 10, px + 360, y + 70), 10, outline=(34, 211, 238, A(ha * (0.35 + 0.35 * pulse))), width=2,
                                fill=(10, 40, 60, A(ha * 0.55)))
        d.text((px, y), num, font=F(30, "m"), fill=col + (A(ha),))
        d.text((px + 56, y + 2), name, font=F(24), fill=((235, 245, 255) if on else (110, 125, 140)) + (A(ha),))
        d.text((px + 56, y + 36), sub, font=F(15, "r"), fill=((140, 175, 200) if on else (70, 85, 100)) + (A(ha),))
        if done and not active:
            d.text((px + 330, y + 4), "✓", font=F(24), fill=(120, 220, 160, A(ha)))
    # 计数器
    cy = py + 4 * 92 + 20
    d.line((px - 14, cy, px + 360, cy), fill=(40, 70, 95, A(ha)), width=1)
    rows = [("轨迹段", f"{st['segs']:>4d}"), ("采样点", f"{st['pts']:>6,d}"), ("回放时钟", st["clock"])]
    for i, (k, v) in enumerate(rows):
        d.text((px, cy + 18 + i * 44), k, font=F(17, "r"), fill=(110, 140, 165, A(ha)))
        v = v.strip(); d.text((px + 330 - d.textlength(v, font=F(30, "m")), cy + 10 + i * 44), v, font=F(30, "m"), fill=(220, 240, 255, A(ha)))
    # 分区清单
    zy = cy + 170
    for i, (name, col, a) in enumerate(st["zlist"]):
        if a <= 0:
            continue
        y = zy + i * 34
        c = tuple(int(v * 255) for v in col)
        d.rounded_rectangle((px, y + 6, px + 18, y + 22), 4, fill=c + (A(a * 0.5),), outline=c + (A(a),), width=2)
        d.text((px + 30, y), name, font=F(19), fill=(225, 238, 250, A(a)))
    # 运动分析图例
    la = st["legend"]
    if la > 0:
        lx, ly = 70, 960
        d.ellipse((lx, ly + 6, lx + 14, ly + 20), fill=(34, 211, 238, A(la)))
        d.text((lx + 24, ly), "走动", font=F(20), fill=(200, 235, 245, A(la)))
        d.ellipse((lx + 110, ly + 6, lx + 124, ly + 20), fill=(255, 158, 26, A(la)))
        d.text((lx + 134, ly), "停留", font=F(20), fill=(255, 220, 170, A(la)))
    # 分区标签
    for lab in st["labels"]:
        a = lab["a"]
        if a <= 0:
            continue
        x, y = lab["xy"]; c = tuple(int(v * 255) for v in lab["col"])
        t1, t2 = lab["name"], lab["sub"]
        w = max(d.textlength(t1, font=F(24)), d.textlength(t2, font=F(15, "r"))) + 30
        hgt = 62 if t2 else 40
        yy = y - hgt / 2 + (1 - ease_out(a)) * 14
        d.rounded_rectangle((x - w / 2, yy, x + w / 2, yy + hgt), 9, fill=(6, 14, 24, A(a * 0.82)), outline=c + (A(a * 0.9),), width=2)
        d.rectangle((x - w / 2 + 8, yy + 10, x - w / 2 + 11, yy + hgt - 10), fill=c + (A(a),))
        d.text((x - w / 2 + 20, yy + 6), t1, font=F(24), fill=(240, 248, 255, A(a)))
        if t2:
            d.text((x - w / 2 + 20, yy + 38), t2, font=F(15, "r"), fill=c + (A(a * 0.95),))
    # 结尾字幕
    ea = st["end"]
    if ea > 0:
        msg = f"{st['minutes']:.0f} 分钟  ·  {st['nseg_all']} 段轨迹  ·  {st['nzones']} 个区域  ·  0 个摄像头"
        d.text((60, 968), msg, font=F(26), fill=(34, 211, 238, A(ea)))
    return im


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("traj"); ap.add_argument("zones"); ap.add_argument("out")
    ap.add_argument("--scene", default="hackathon")
    ap.add_argument("--gif")
    ap.add_argument("--stills", nargs=2, metavar=("FRAMES", "DIR"))
    a = ap.parse_args()

    rows = IZ.load([a.traj]); segs = IZ.segments(rows)
    t_first, t_last = rows[0]["t"], rows[-1]["t"]
    span = t_last - t_first
    segs = [s for s in segs if np.all(np.hypot(s[:, 1], s[:, 2]) <= RMAX + 0.1)]
    spd = [IZ.speeds(s) for s in segs]
    allp = np.concatenate([s[:, 1:3] for s in segs]); allv = np.concatenate(spd)
    zones = json.load(open(a.zones))["scenes"][a.scene]["zones"]

    # 每个分区的统计，写进标签
    from matplotlib.path import Path
    walk_m = allv > 0.25; stay_m = allv < 0.12
    zinfo = []
    for z in zones:
        inside = Path(z["poly"]).contains_points(allp)
        zinfo.append({"pts": int(inside.sum()), "walk": float(walk_m[inside].sum() / max(walk_m.sum(), 1)),
                      "stay": float(stay_m[inside].sum() / max(stay_m.sum(), 1)), "frac": float(inside.mean())})
    SUB = {"走廊": lambda s: f"主通行带 · {s['walk'] * 100:.0f}% 的走动",
           "柜台（推断）": lambda s: f"只有 {s['frac'] * 100:.1f}% 轨迹点 · 人绕着走",
           "茶歇区（推断）": lambda s: f"停留最密 · {s['stay'] * 100:.0f}% 的停留",
           "停留点": lambda s: "间歇停留"}
    NAME = {"柜台（推断）": "柜台", "茶歇区（推断）": "茶歇区"}

    # 底图、热力图
    base, fan, rpix, apix = make_base()
    heat_w = np.zeros((H, W), np.float32); heat_s = np.zeros((H, W), np.float32)
    for (x, y), v in zip(allp, allv):
        px, py = P(x, y); ix, iy = int(px), int(py)
        if 0 <= ix < W and 0 <= iy < H:
            if v > 0.25: heat_w[iy, ix] += 1
            elif v < 0.12: heat_s[iy, ix] += 1
    heat_w = cv2.GaussianBlur(heat_w, (0, 0), 9); heat_s = cv2.GaussianBlur(heat_s, (0, 0), 7)
    heat_w /= np.percentile(heat_w[heat_w > 0], 99.3); heat_s /= np.percentile(heat_s[heat_s > 0], 99.5)
    heat_w = np.clip(heat_w, 0, 1.3) ** 0.8; heat_s = np.clip(heat_s, 0, 1.3) ** 0.9
    heat_img = heat_w[..., None] * CYAN * 0.55 + (heat_w[..., None] ** 3) * ICE * 0.35 + heat_s[..., None] * AMBER * 0.75

    # 轨迹时间轴（压缩：40 分钟 → T_REPLAY 秒）；每段的屏幕坐标
    seg_t = [(s[:, 0] - t_first) / span * T_REPLAY for s in segs]
    seg_px = [np.array([P(x, y) for x, y in s[:, 1:3]], np.float32) for s in segs]
    trail_acc = np.zeros((H, W, 3), np.float32); stay_acc = np.zeros((H, W, 3), np.float32)
    drawn = [0] * len(segs)          # 每段已经画进累积层的点数
    TAIL = 0.45                      # 彗星尾巴长度（回放秒）

    # 分区出场时间
    order = ["走廊", "右侧通道", "左侧通道", "右侧外通道", "后侧通道", "柜台（推断）", "茶歇区（推断）", "停留点"]
    zs = sorted(range(len(zones)), key=lambda i: order.index(zones[i]["name"]) if zones[i]["name"] in order else 99)
    dz = T_ZONE * 0.82 / len(zs)
    z_t0 = {zi: T0_ZONE + k * dz for k, zi in enumerate(zs)}
    zpx = {i: np.array([P(x, y) for x, y in z["poly"]], np.float32) for i, z in enumerate(zones)}

    fanm = cv2.dilate(fan.astype(np.float32), np.ones((7, 7), np.uint8))[..., None]   # 分区只画在雷达视野里
    yy = np.mgrid[0:H, 0:W][0]
    stripes = (0.55 + 0.45 * ((yy // 3) % 2 == 0)).astype(np.float32)

    def render(fi):
        t = fi / FPS
        img = base.copy()
        draw_grid(img, ease((t - 0.1) / 1.2))
        # 开场：雷达脉冲波纹
        if t < T0_REP + 1.0:
            for k in range(3):
                rr = ((t * 0.9 + k / 3) % 1.0) * RMAX
                ring = np.exp(-((rpix - rr) / 0.06) ** 2) * fan * (1 - rr / RMAX) * 0.35 * (1 - ease((t - T0_REP) / 1.0))
                img += ring[..., None] * CYAN
        # 扫描光束（回放期间）
        if t < T0_HEAT + 0.6:
            ph = (t % 3.0) / 3.0; tri = ph * 2 if ph < 0.5 else 2 - ph * 2; sa = -FOV + 2 * FOV * tri
            dirn = 1 if ph < 0.5 else -1
            dd = (apix - sa) * dirn
            dd = np.clip(dd, -60, 60); beam = np.where(dd < 0, np.exp(dd / 9), np.exp(-dd / 0.8)) * fan * 0.10
            k = ease(t / 1.2) * (1 - ease((t - T0_HEAT) / 0.6))
            img += (beam * k)[..., None] * np.array([0.35, 0.7, 1.0], np.float32)

        tr = t - T0_REP              # 回放时间
        heads = np.zeros((H, W, 3), np.float32)
        nseg = npts = 0
        if tr > 0:
            new = np.zeros((H, W, 3), np.float32)
            for i, (ts, pp, sp) in enumerate(zip(seg_t, seg_px, spd)):
                if ts[0] > tr:
                    continue
                n = int(np.searchsorted(ts, tr, side="right"))
                nseg += 1; npts += n
                if n > drawn[i]:   # 新出现的点加进累积层
                    j0 = max(drawn[i] - 1, 0)
                    seg = (pp[j0:n] * 16).astype(np.int32)
                    if len(seg) > 1:
                        cv2.polylines(new, [seg], False, (0.10, 0.42, 0.55), 1, cv2.LINE_AA, 4)
                    for j in range(max(drawn[i], 0), n):
                        if sp[j] < 0.12:
                            cv2.circle(stay_acc, (int(pp[j][0] * 16), int(pp[j][1] * 16)), int(2.6 * 16), tuple(float(c) * 0.30 for c in AMBER), -1, cv2.LINE_AA, 4)
                    drawn[i] = n
                # 正在走的段：亮头 + 彗星尾
                if tr <= ts[-1] + 0.15 and n > 0:
                    k0 = int(np.searchsorted(ts, tr - TAIL))
                    tail = pp[k0:n]
                    for j in range(1, len(tail)):
                        f = (j / max(len(tail) - 1, 1))
                        cv2.line(heads, tuple((tail[j - 1] * 16).astype(int)), tuple((tail[j] * 16).astype(int)),
                                 tuple(float(c) * (0.25 + 0.75 * f) for c in ICE), 2, cv2.LINE_AA, 4)
                    hx, hy = pp[n - 1]
                    c = AMBER if sp[n - 1] < 0.12 else ICE
                    cv2.circle(heads, (int(hx * 16), int(hy * 16)), 5 * 16, tuple(float(v) for v in c), -1, cv2.LINE_AA, 4)
            np.add(trail_acc, new, out=trail_acc)
        # 热力过渡
        hk = ease((t - T0_HEAT) / (T_HEAT * 0.75))
        trail_vis = np.clip(trail_acc, 0, 1.2)
        fade_tr = 1 - 0.55 * hk - 0.25 * ease((t - T0_ZONE) / 2)
        img += trail_vis * fade_tr + stay_acc * (1 - 0.6 * hk)
        if hk > 0:
            hz = 1 - 0.45 * ease((t - T0_ZONE - 1.5) / 2.5)
            img += heat_img * hk * hz
        img += heads + glow(heads)

        # 分区
        labels = []; zlist = []
        zl = np.zeros((H, W, 3), np.float32)
        for zi in zs:
            z = zones[zi]; col = np.array(KIND_COL.get(z["kind"], KIND_COL["other"]), np.float32)
            t0 = z_t0[zi]; u = (t - t0) / 0.9
            name = NAME.get(z["name"], z["name"])
            zlist.append((name, col, ease((t - t0 - 0.2) / 0.5)))
            if u <= 0:
                continue
            pts = zpx[zi]
            line, head = partial_poly(pts, ease_out(u))
            cv2.polylines(zl, [(line * 16).astype(np.int32)], False, tuple(float(c) for c in col), 3, cv2.LINE_AA, 4)
            if u < 1:
                cv2.circle(zl, (int(head[0] * 16), int(head[1] * 16)), 7 * 16, (1, 1, 1), -1, cv2.LINE_AA, 4)
            fa = ease((t - t0 - 0.6) / 0.7)
            if fa > 0:
                m = np.zeros((H, W), np.float32)
                cv2.fillPoly(m, [(pts * 16).astype(np.int32)], 1.0, cv2.LINE_AA, 4)
                # 扫描线填充纹理（科技感）
                m *= fanm[..., 0]
                img += (m * stripes * fa * (0.13 if z["kind"] != "counter" else 0.2))[..., None] * col
                if fa < 1:   # 填充时的一道亮闪
                    img += (m * (1 - fa) * 0.25)[..., None] * col
            if not z.get("hidelabel"):
                lx, ly = P(*z["label_at"]) if z.get("label_at") else zpx[zi].mean(axis=0)
                labels.append({"xy": (lx, ly), "name": name, "sub": SUB.get(z["name"], lambda s: "")(zinfo[zi]),
                               "col": col, "a": ease((t - t0 - 0.75) / 0.5)})
        zl *= fanm
        img += zl * 0.85 + glow(zl, (2.5, 8), (0.7, 0.4))

        # 结尾慢扫
        if t > T0_HOLD:
            ph = ((t - T0_HOLD) % 2.4) / 2.4; rr = ph * RMAX
            ring = np.exp(-((rpix - rr) / 0.05) ** 2) * fan * (1 - ph) * 0.18
            img += ring[..., None] * CYAN

        out = np.clip(img, 0, 1)
        clock_min = min(max(tr, 0), T_REPLAY) / T_REPLAY * span / 60
        hh, mm = divmod(int(11 * 60 + 50 + clock_min), 60)
        st = {"segs": nseg, "pts": npts, "clock": f"{hh:02d}:{mm:02d}", "zlist": zlist, "labels": labels,
              "legend": ease((t - T0_HEAT) / 0.6) * (1 - ease((t - T0_ZONE - 0.5) / 0.8)),
              "end": ease((t - T0_HOLD - 0.3) / 0.8), "minutes": span / 60, "nseg_all": len(segs), "nzones": len(zones)}
        rgb = Image.fromarray((out * 255).astype(np.uint8))
        rgb = Image.alpha_composite(rgb.convert("RGBA"), text_layer(t, st)).convert("RGB")
        return rgb

    nframes = int(TOTAL * FPS)
    if a.stills:
        want = sorted(int(v) for v in a.stills[0].split(","))
        os.makedirs(a.stills[1], exist_ok=True)
        for fi in range(want[-1] + 1):   # 轨迹累积层要从第 0 帧画起
            im = render(fi)
            if fi in want:
                im.save(os.path.join(a.stills[1], f"f{fi:04d}.png")); print("saved", fi, flush=True)
        return

    import imageio_ffmpeg
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "17",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", a.out]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fi in range(nframes):
        pr.stdin.write(render(fi).tobytes())
        if fi % 60 == 0:
            print(f"{fi}/{nframes}", flush=True)
    pr.stdin.close(); pr.wait()
    print("视频:", a.out)
    if a.gif:
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        vf = "fps=15,scale=960:-1:flags=lanczos"
        pal = a.gif + ".palette.png"
        subprocess.run([ff, "-y", "-loglevel", "error", "-i", a.out, "-vf", vf + ",palettegen=max_colors=200:stats_mode=full", pal], check=True)
        subprocess.run([ff, "-y", "-loglevel", "error", "-i", a.out, "-i", pal, "-lavfi", vf + "[x];[x][1:v]paletteuse=dither=sierra2_4a", a.gif], check=True)
        os.remove(pal)
        print("动图:", a.gif, f"{os.path.getsize(a.gif) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
