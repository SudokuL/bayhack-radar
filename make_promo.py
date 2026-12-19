#!/usr/bin/env python3
"""宣传视频：左边雷达俯视图（只用雷达数据），右边同步摄像头画面。

用法: python3 make_promo.py captures/calib1 out.mp4 [开始秒 结束秒]
需要 imageio-ffmpeg（自带 H.264 编码器）、Pillow、OpenCV。
"""

import json
import math
import os
import subprocess
import sys

import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1080, 24
TOP = 96                       # 标题栏高度
FONT = "/var/lib/claude-us-1000/environment/fonts/NotoSansCJK-Bold.ttc"
FONT_R = "/var/lib/claude-us-1000/environment/fonts/NotoSansCJK-Regular.ttc"
BG = (11, 18, 32)
COL = [(244, 63, 94), (45, 212, 191), (251, 191, 36)]   # RGB，T1/T2/T3
RANGE, FOV, CAM_FOV = 6.0, 60, 51
SCALE = 142                    # 像素/米
OX, OY = 480, H - 46           # 雷达在左半屏的位置
TRAIL = 2.5


def font(sz, bold=True):
    return ImageFont.truetype(FONT if bold else FONT_R, sz)


def load(run):
    calib = json.load(open(os.path.join(run, "calib.json")))
    radar = [json.loads(l) for l in open(os.path.join(run, "radar.jsonl"))]
    for r in radar:   # 雷达比画面晚 0.3 s：把雷达时间往前挪，和画面对齐
        r["t"] -= calib.get("radar_delay_s", 0.3)
        r["targets"] = [t for t in r["targets"] if 0.2 < math.hypot(t["x"], t["y"]) <= calib.get("near", 5.5)]
    det = json.load(open(os.path.join(run, "detections.json")))
    frames = sorted((int(f[:-4]) / 1000, f) for f in det)
    return calib, radar, frames, det


def radar_at(radar, rt, t):
    """t 时刻的目标：同 id 在前后两帧之间线性插值，画面更顺。"""
    i = int(np.searchsorted(rt, t))
    if i <= 0:
        return radar[0]["targets"]
    if i >= len(rt):
        return radar[-1]["targets"]
    a, b = radar[i - 1], radar[i]
    w = (t - a["t"]) / max(b["t"] - a["t"], 1e-6)
    bt = {x["id"]: x for x in b["targets"]}
    out = []
    for x in a["targets"]:
        y = bt.get(x["id"])
        if y and math.hypot(x["x"] - y["x"], x["y"] - y["y"]) < 0.6:
            out.append({**x, "x": x["x"] + w * (y["x"] - x["x"]), "y": x["y"] + w * (y["y"] - x["y"])})
        else:
            out.append(x)
    return out


def P(x, y):
    # 画面里雷达 x 正方向在左侧，俯视图也按“观众视角”画：x 正 → 左
    return OX - x * SCALE, OY - y * SCALE


def static_layer():
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 0, W, TOP], fill=(17, 27, 46))
    d.text((40, 18), "毫米波雷达 · 隔空看见人", font=font(42), fill=(241, 245, 249))
    d.text((W - 40, 34), "HLK-LD2450  24 GHz  ·  树莓派 5  ·  实时", font=font(26, False),
           fill=(148, 163, 184), anchor="ra")
    # 雷达扇形
    r = RANGE * SCALE
    d.pieslice([OX - r, OY - r, OX + r, OY + r], -90 - FOV, -90 + FOV, fill=(30, 58, 95, 90))
    for k in range(1, int(RANGE) + 1):
        rr = k * SCALE
        d.arc([OX - rr, OY - rr, OX + rr, OY + rr], -90 - FOV, -90 + FOV, fill=(56, 189, 248, 70), width=2)
        d.text((OX + 8, OY - rr - 30), f"{k} m", font=font(22, False), fill=(125, 211, 252))
    for s in (-1, 1):   # 摄像头视野边界（虚线）
        for k in range(0, 40, 2):
            a = math.radians(CAM_FOV) * s
            p0 = (OX - math.sin(a) * k * 0.15 * SCALE, OY - math.cos(a) * k * 0.15 * SCALE)
            p1 = (OX - math.sin(a) * (k + 1) * 0.15 * SCALE, OY - math.cos(a) * (k + 1) * 0.15 * SCALE)
            d.line([p0, p1], fill=(148, 163, 184, 110), width=2)
    d.polygon([(OX, OY - 16), (OX - 12, OY + 6), (OX + 12, OY + 6)], fill=(226, 232, 240))
    d.text((OX, OY + 12), "雷达", font=font(20, False), fill=(203, 213, 225), anchor="ma")
    # 面板标题
    d.rounded_rectangle([24, TOP + 18, 400, TOP + 64], 12, fill=(15, 23, 42, 220))
    d.text((40, TOP + 24), "雷达俯视图（只用雷达数据）", font=font(26), fill=(226, 232, 240))
    d.rounded_rectangle([984, TOP + 18, 1330, TOP + 64], 12, fill=(15, 23, 42, 220))
    d.text((1000, TOP + 24), "同步摄像头（仅作对照）", font=font(26), fill=(226, 232, 240))
    d.line([(960, TOP), (960, H)], fill=(51, 65, 85), width=2)
    return img


def main():
    run, out = sys.argv[1], sys.argv[2]
    t_from = float(sys.argv[3]) if len(sys.argv) > 3 else 0
    t_to = float(sys.argv[4]) if len(sys.argv) > 4 else 1e9
    calib, radar, frames, det = load(run)
    rt = np.array([r["t"] for r in radar])
    ft = np.array([f[0] for f in frames])
    t0 = ft[0]
    t_start, t_end = t0 + t_from, min(t0 + t_to, ft[-1])
    base = static_layer()
    cam_w = 940
    cam_s = cam_w / calib["W"]
    cam_h = int(calib["H"] * cam_s)
    cam_x, cam_y = 970, TOP + 80 + (H - TOP - 80 - cam_h) // 2

    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", out]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    trails: dict = {}
    n = int((t_end - t_start) * FPS)
    for k in range(n):
        t = t_start + k / FPS
        img = base.copy()
        d = ImageDraw.Draw(img, "RGBA")
        tg = radar_at(radar, rt, t)
        # 轨迹
        for x in tg:
            trails.setdefault(x["id"], []).append((t, x["x"], x["y"]))
        for i in list(trails):
            trails[i] = [p for p in trails[i] if t - p[0] < TRAIL]
            pts = trails[i]
            for j in range(1, len(pts)):
                if math.hypot(pts[j][1] - pts[j - 1][1], pts[j][2] - pts[j - 1][2]) > 0.8:
                    continue
                al = int(200 * (1 - (t - pts[j][0]) / TRAIL))
                d.line([P(*pts[j - 1][1:]), P(*pts[j][1:])], fill=COL[(i - 1) % 3] + (al,), width=6)
        for x in tg:
            c = COL[(x["id"] - 1) % 3]
            px, py = P(x["x"], x["y"])
            for rr, al in ((34, 40), (24, 80)):
                d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=c + (al,))
            d.ellipse([px - 15, py - 15, px + 15, py + 15], fill=c)
            dist = math.hypot(x["x"], x["y"])
            d.text((px + 26, py - 30), f"T{x['id']}  {dist:.1f} m", font=font(28), fill=c)
        # 右边：摄像头画面 + 同色框
        fi = int(np.argmin(np.abs(ft - t)))
        fname = frames[fi][1]
        cam = Image.open(os.path.join(run, "frames", fname)).resize((cam_w, cam_h), Image.BILINEAR)
        img.paste(cam, (cam_x, cam_y))
        boxes = [b["box"] for b in det[fname] if b["conf"] >= 0.45]
        for x in radar_at(radar, rt, frames[fi][0]):
            u = calib["cx"] + calib["K"] * x["x"] / x["y"]
            hh = calib["a"] / x["y"]
            c = COL[(x["id"] - 1) % 3]
            m = [b for b in boxes if abs(b[0] + b[2] / 2 - u) < 60]
            if m:   # 和视觉人框对上了：用人框画，颜色跟雷达目标一致
                b = min(m, key=lambda b: abs(b[0] + b[2] / 2 - u))
                x0, y0, x1, y1 = b[0], b[1], b[0] + b[2], b[1] + b[3]
            else:
                x0, x1 = u - hh / 5, u + hh / 5
                y0, y1 = calib["H"] * 0.55 - hh * 0.55, calib["H"] * 0.55 + hh * 0.45
            box = [cam_x + x0 * cam_s, cam_y + y0 * cam_s, cam_x + x1 * cam_s, cam_y + y1 * cam_s]
            d.rectangle(box, outline=c, width=5)
            d.rectangle([box[0], box[1] - 36, box[0] + 150, box[1]], fill=c)
            d.text((box[0] + 8, box[1] - 34), f"T{x['id']} {math.hypot(x['x'], x['y']):.1f} m",
                   font=font(24), fill=(15, 23, 42))
        d.text((cam_x, cam_y + cam_h + 14), f"雷达 11 Hz · 最多同时 3 人 · 延迟 0.3 s 已对齐      {t - t0:5.1f} s",
               font=font(22, False), fill=(148, 163, 184))
        ff.stdin.write(np.asarray(img).tobytes())
        if k % 240 == 0:
            print(f"{k}/{n}", flush=True)
    ff.stdin.close()
    ff.wait()
    print("完成:", out)


if __name__ == "__main__":
    main()
