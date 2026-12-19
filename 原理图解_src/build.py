#!/usr/bin/env python3
"""生成《看不见的眼睛：WiFi 与毫米波雷达感知原理图解》的 HTML（用 Chrome 打印成 PDF）。

颜色约定：蓝色 = WiFi，橙色 = 毫米波雷达。所有示意图都是内联 SVG，由本脚本计算生成。
"""
import math
import random
from pathlib import Path

OUT = Path(__file__).with_name("principles.html")

BLUE, BLUE_L, BLUE_D = "#2563eb", "#dbeafe", "#1e3a8a"
ORANGE, ORANGE_L, ORANGE_D = "#ea580c", "#ffedd5", "#9a3412"
INK, MUTED, LINE, BG = "#1e293b", "#64748b", "#cbd5e1", "#f8fafc"
WALL = "#94a3b8"
GREEN, AMBER, RED = "#15803d", "#b45309", "#b91c1c"


# ---------------------------------------------------------------- SVG 小工具
def f(v):
    return f"{v:.1f}"


def path_of(points):
    return "M" + " L".join(f"{f(x)},{f(y)}" for x, y in points)


def sine(x0, y0, length, wl, amp, step=0.5):
    n = int(length / step)
    return path_of([(x0 + i * step, y0 - amp * math.sin(2 * math.pi * i * step / wl)) for i in range(n + 1)])


def pt(cx, cy, r, deg):
    return cx + r * math.cos(math.radians(deg)), cy + r * math.sin(math.radians(deg))


def arc(cx, cy, r, a0, a1):
    x0, y0 = pt(cx, cy, r, a0)
    x1, y1 = pt(cx, cy, r, a1)
    return f"M{f(x0)},{f(y0)} A{f(r)},{f(r)} 0 0 1 {f(x1)},{f(y1)}"


def wedge(cx, cy, r, a0, a1):
    x0, y0 = pt(cx, cy, r, a0)
    x1, y1 = pt(cx, cy, r, a1)
    return f"M{f(cx)},{f(cy)} L{f(x0)},{f(y0)} A{f(r)},{f(r)} 0 0 1 {f(x1)},{f(y1)} Z"


def use(sym, x, y, w, h, **attrs):
    extra = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    return f'<use href="#{sym}" x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}" {extra}/>'


HALO = 'stroke="#ffffff" stroke-width="4" stroke-linejoin="round" paint-order="stroke"'


def text(x, y, s, size=13, fill=INK, anchor="start", weight="normal", extra=""):
    return (f'<text x="{f(x)}" y="{f(y)}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" font-weight="{weight}" {extra}>{s}</text>')


def line(x1, y1, x2, y2, stroke=INK, width=2, extra=""):
    return f'<line x1="{f(x1)}" y1="{f(y1)}" x2="{f(x2)}" y2="{f(y2)}" stroke="{stroke}" stroke-width="{width}" {extra}/>'


def tw(s, size):
    """粗略估算文字宽度：中日韩字符按 1 个字号，其余按 0.56。"""
    return sum(size if ord(c) > 0x2E80 else size * 0.56 for c in s)


def chip(x, y, label, color, size=13):
    w = tw(label, size) + 20
    return (f'<rect x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{size + 11}" rx="{(size + 11) / 2}" fill="{color}"/>'
            + text(x + w / 2, y + size + 3, label, size, "#ffffff", "middle", "bold"))


def svg(w, h, body, label):
    return f'<svg viewBox="0 0 {w} {h}" class="fig" role="img" aria-label="{label}">{"".join(body)}</svg>'


def antenna(x, y, color=INK):
    return (line(x, y, x, y - 20, color, 2.5, 'stroke-linecap="round"')
            + f'<circle cx="{f(x)}" cy="{f(y - 23)}" r="4.5" fill="{color}"/>'
            + f'<rect x="{f(x - 9)}" y="{f(y)}" width="18" height="6" rx="2" fill="{color}"/>')


DEFS = f"""
<svg width="0" height="0" style="position:absolute" aria-hidden="true">
  <defs>
    <symbol id="person" viewBox="0 0 40 80">
      <circle cx="20" cy="11" r="9"/>
      <path d="M7 25 Q20 19 33 25 L35 50 L29 50 L28 78 L21.5 78 L20 54 L18.5 78 L12 78 L11 50 L5 50 Z"/>
    </symbol>
    <symbol id="router" viewBox="0 0 60 44">
      <line x1="16" y1="22" x2="10" y2="3" stroke="{BLUE_D}" stroke-width="3" stroke-linecap="round"/>
      <line x1="44" y1="22" x2="50" y2="3" stroke="{BLUE_D}" stroke-width="3" stroke-linecap="round"/>
      <rect x="3" y="20" width="54" height="18" rx="5" fill="{BLUE}"/>
      <circle cx="14" cy="29" r="2" fill="#bbf7d0"/><circle cx="21" cy="29" r="2" fill="#bbf7d0"/>
    </symbol>
    <symbol id="esp" viewBox="0 0 50 30">
      <rect x="1" y="1" width="48" height="28" rx="3" fill="{INK}"/>
      <rect x="7" y="6" width="22" height="18" rx="2" fill="#94a3b8"/>
      <path d="M34 7 h10 v4 h-8 v4 h8 v4 h-8 v4 h8" stroke="#fbbf24" stroke-width="2" fill="none"/>
    </symbol>
    <symbol id="radar" viewBox="0 0 44 32">
      <rect x="1" y="1" width="42" height="30" rx="4" fill="#7c2d12"/>
      <g fill="#fbbf24">
        <rect x="7" y="7" width="7" height="7"/><rect x="18.5" y="7" width="7" height="7"/><rect x="30" y="7" width="7" height="7"/>
        <rect x="7" y="18" width="7" height="7"/><rect x="18.5" y="18" width="7" height="7"/><rect x="30" y="18" width="7" height="7"/>
      </g>
    </symbol>
    <marker id="arB" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{BLUE_D}"/></marker>
    <marker id="arO" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{ORANGE_D}"/></marker>
    <marker id="arK" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker>
    <marker id="arG" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{MUTED}"/></marker>
  </defs>
</svg>
"""


# ---------------------------------------------------------------- 各张示意图
def fig_cover():
    b = [line(320, 12, 320, 238, LINE, 1.5, 'stroke-dasharray="4 5"')]
    # 左：WiFi
    b.append(chip(18, 8, "WiFi 感知", BLUE))
    for r, op in ((45, .55), (78, .38), (111, .22)):
        b.append(f'<path d="{arc(56, 118, r, -55, 55)}" fill="none" stroke="{BLUE}" stroke-width="3" opacity="{op}"/>')
    b.append(use("router", 20, 96, 70, 51))
    b.append(use("person", 150, 58, 48, 96, fill="#475569"))
    b.append(use("esp", 240, 178, 60, 36))
    b.append(line(88, 136, 236, 190, BLUE, 1.6, 'stroke-dasharray="5 4" opacity="0.7" marker-end="url(#arB)"'))
    b.append(f'<path d="M88 122 L162 104 L238 182" fill="none" stroke="{BLUE_D}" stroke-width="2.6" marker-end="url(#arB)"/>')
    b.append(text(150, 186, "直射", 11.5, MUTED, "middle"))
    b.append(text(222, 128, "经过人的路", 11.5, BLUE_D, "start", "bold"))
    b.append(text(55, 166, "路由器（发）", 12, INK, "middle"))
    b.append(text(270, 230, "ESP32（收）", 12, INK, "middle"))
    b.append(text(160, 262, "听房间里的“回声”有没有变", 14, BLUE_D, "middle", "bold"))
    # 右：毫米波雷达
    b.append(chip(338, 8, "毫米波雷达", ORANGE))
    b.append(f'<path d="{wedge(414, 121, 180, -22, 22)}" fill="{ORANGE}" opacity="0.12"/>')
    for r, op in ((40, .7), (80, .5), (120, .3)):
        b.append(f'<path d="{arc(414, 121, r, -22, 22)}" fill="none" stroke="{ORANGE}" stroke-width="3" opacity="{op}"/>')
    b.append(use("radar", 358, 100, 56, 41))
    b.append(use("person", 545, 62, 48, 96, fill="#475569"))
    b.append(line(537, 150, 424, 150, ORANGE_D, 2, 'stroke-dasharray="6 4" marker-end="url(#arO)"'))
    b.append(text(480, 168, "回波", 11.5, ORANGE_D, "middle", "bold"))
    b.append(text(386, 162, "雷达", 12, INK, "middle"))
    b.append(text(386, 178, "发、收都在这块板上", 11, MUTED, "middle"))
    b.append(text(480, 262, "像蝙蝠：自己发、自己收", 14, ORANGE_D, "middle", "bold"))
    return svg(640, 272, b, "WiFi 感知与毫米波雷达的总体示意")


def fig_wavelength():
    rows = [
        ("WiFi 2.4 GHz", "ESP32-S3、路由器", 100, "12.5 cm", "≈ 一部手机的长度", BLUE),
        ("WiFi 5 GHz", "ESP32-C5", 50, "6 cm", "≈ 一张银行卡的宽度", BLUE),
        ("毫米波 24 GHz", "LD2450", 21, "1.25 cm", "≈ 一个指甲盖", ORANGE),
        ("毫米波 60 GHz", "LD6004 / LD6002 / TI", 9, "5 mm", "≈ 一粒米", ORANGE),
    ]
    b = []
    for i, (name, sub, wl, val, desc, col) in enumerate(rows):
        y = 40 + i * 58
        b.append(text(8, y - 3, name, 14, INK, "start", "bold"))
        b.append(text(8, y + 15, sub, 11.5, MUTED))
        b.append(f'<path d="{sine(180, y + 2, 240, wl, 13)}" fill="none" stroke="{col}" stroke-width="2"/>')
        b.append(text(442, y - 1, f"波长 {val}", 14, INK, "start", "bold"))
        b.append(text(442, y + 17, desc, 12, MUTED))
    b.append(text(632, 262, "（波形为示意，未按比例）", 10.5, MUTED, "end"))
    return svg(640, 268, b, "四种频段的波长对比")


def fig_resolution():
    x0, ppm = 205, 50
    b = [f'<rect x="{x0}" y="28" width="{4 * ppm}" height="170" fill="#f1f5f9"/>',
         line(x0 + 4 * ppm, 28, x0 + 4 * ppm, 198, WALL, 1.5, 'stroke-dasharray="4 4"'),
         text(x0 + 2 * ppm, 20, "一个普通房间宽约 4 m", 12, MUTED, "middle")]
    bars = [
        ("WiFi（20 MHz 带宽）", "ESP32 常用", 7.5, BLUE, "7.5 m"),
        ("WiFi（40 MHz 带宽）", "ESP32 最大", 3.75, BLUE, "3.75 m"),
        ("LD2450（250 MHz）", "24 GHz 雷达", 0.6, ORANGE, "0.6 m"),
        ("TI IWR6843（4 GHz）", "60 GHz 点云雷达", 0.0375, ORANGE, "3.75 cm"),
    ]
    for i, (name, sub, val, col, lab) in enumerate(bars):
        y = 52 + i * 41
        w = max(val * ppm, 2.5)
        b.append(text(8, y - 1, name, 13, INK, "start", "bold"))
        b.append(text(8, y + 14, sub, 11, MUTED))
        b.append(f'<rect x="{x0}" y="{y - 11}" width="{f(w)}" height="22" rx="3" fill="{col}"/>')
        b.append(text(x0 + w + 8, y + 5, lab, 13, INK, "start", "bold", HALO))
    b.append(line(x0, 198, x0 + 8 * ppm, 198, MUTED, 1))
    for m in range(0, 9, 2):
        x = x0 + m * ppm
        b.append(line(x, 198, x, 203, MUTED, 1))
        b.append(text(x, 217, "0" if m == 0 else f"{m} m", 11, MUTED, "middle"))
    return svg(640, 224, b, "不同带宽对应的距离刻度")


def fig_antennas():
    b = [line(213, 10, 213, 228, LINE, 1.2), line(427, 10, 427, 228, LINE, 1.2)]
    # 面板 1：1 根天线
    b.append(text(106, 22, "1 根天线（ESP32）", 13, INK, "middle", "bold"))
    b.append(line(40, 62, 92, 138, MUTED, 2, 'marker-end="url(#arG)"'))
    b.append(line(172, 62, 120, 138, MUTED, 2, 'marker-end="url(#arG)"'))
    b.append(text(106, 105, "?", 30, MUTED, "middle", "bold"))
    b.append(antenna(106, 175, BLUE))
    b.append(text(106, 204, "只知道信号强弱", 12, INK, "middle"))
    b.append(text(106, 221, "不知道从哪个方向来", 12, INK, "middle"))
    # 面板 2：2 根天线，平面波斜着来
    b.append(text(320, 22, "2 根天线（LD2450）", 13, INK, "middle", "bold"))
    b.append('<clipPath id="clipP2"><rect x="216" y="30" width="208" height="150"/></clipPath>')
    ax, ay, bx, by = 285, 152, 355, 152
    p = (math.sin(math.radians(30)), math.cos(math.radians(30)))
    w = (p[1], -p[0])
    fronts = []
    for k in (0, 32, 64):
        cx, cy = ax - k * p[0], ay - k * p[1]
        fronts.append(line(cx - 80 * w[0], cy - 80 * w[1], cx + 80 * w[0], cy + 80 * w[1], ORANGE, 2, 'opacity="0.45"'))
    b.append(f'<g clip-path="url(#clipP2)">{"".join(fronts)}</g>')
    d = (bx - ax) * p[0]
    qx, qy = bx - d * p[0], by - d * p[1]
    b.append(line(qx, qy, bx, by, ORANGE_D, 4.5, 'stroke-linecap="round"'))
    b.append(text(366, 128, "多走的一小段", 11.5, ORANGE_D, "start", "bold"))
    b.append(line(232, 44, 232 + 52 * p[0], 44 + 52 * p[1], MUTED, 2, 'marker-end="url(#arG)"'))
    b.append(text(240, 44, "信号来的方向", 11, MUTED))
    b.append(antenna(ax, 175, ORANGE))
    b.append(antenna(bx, 175, ORANGE))
    b.append(text(320, 204, "先到一根、晚到另一根 → 算出角度", 12, INK, "middle"))
    b.append(text(320, 221, "只有一排 → 只能分左右", 12, INK, "middle"))
    # 面板 3：12 个虚拟天线
    b.append(text(533, 22, "12 个虚拟天线（TI 6843）", 13, INK, "middle", "bold"))
    for r in range(3):
        for c in range(4):
            b.append(f'<circle cx="{493 + c * 27}" cy="{78 + r * 30}" r="7" fill="{ORANGE}"/>')
    b.append(line(480, 160, 588, 160, INK, 1.8, 'marker-start="url(#arK)" marker-end="url(#arK)"'))
    b.append(text(534, 177, "左右", 11.5, INK, "middle"))
    b.append(line(466, 66, 466, 150, INK, 1.8, 'marker-start="url(#arK)" marker-end="url(#arK)"'))
    b.append(text(456, 112, "上下", 11.5, INK, "end"))
    b.append(text(533, 204, "左右、上下都能分", 12, INK, "middle"))
    b.append(text(533, 221, "→ 能画出 3D 点云", 12, INK, "middle"))
    return svg(640, 230, b, "天线数量与方向感")


def fig_multipath():
    b = [f'<rect x="30" y="20" width="580" height="215" rx="4" fill="{BG}" stroke="{WALL}" stroke-width="5"/>',
         f'<rect x="200" y="196" width="90" height="36" rx="3" fill="{LINE}"/>',
         text(245, 219, "柜子", 12, MUTED, "middle")]
    T, R = (110, 122), (538, 128)
    light = f'fill="none" stroke="{BLUE}" stroke-width="1.8" opacity="0.55" marker-end="url(#arB)"'
    b.append(f'<path d="M{T[0]} {T[1]} L320 23 L{R[0]} {R[1]}" {light}/>')
    b.append(f'<path d="M{T[0]} {T[1]} L245 196 L{R[0]} {R[1]}" {light}/>')
    b.append(line(T[0], T[1], R[0], R[1], BLUE, 1.8, 'stroke-dasharray="6 4" opacity="0.7" marker-end="url(#arB)"'))
    b.append(f'<path d="M{T[0]} {T[1]} L396 170 L{R[0]} {R[1]}" fill="none" stroke="{BLUE_D}" stroke-width="3.2" marker-end="url(#arB)"/>')
    b.append(use("person", 390, 140, 36, 72, fill="#475569"))
    b.append(line(338, 190, 380, 190, MUTED, 1.6, 'marker-start="url(#arG)" marker-end="url(#arG)"'))
    b.append(text(359, 207, "人一动", 11, MUTED, "middle"))
    b.append(text(320, 42, "墙面反射", 12, MUTED, "middle", extra=HALO))
    b.append(text(150, 176, "柜子反射", 12, MUTED, "middle", extra=HALO))
    b.append(text(300, 116, "直射", 12, MUTED, "middle", extra=HALO))
    b.append(text(436, 222, "经过人的那条路", 12.5, BLUE_D, "start", "bold"))
    b.append(use("router", 52, 100, 60, 44))
    b.append(use("esp", 540, 112, 52, 31))
    b.append(text(82, 162, "路由器（发）", 12, INK, "middle"))
    b.append(text(566, 162, "ESP32（收）", 12, INK, "middle"))
    return svg(640, 245, b, "WiFi 多径传播示意")


def csi_pattern():
    a = [55 + 22 * math.sin(k / 4.2) + 14 * math.sin(k / 1.7 + 0.8) + 6 * math.sin(k * 0.9) for k in range(52)]
    bb = [min(112, max(10, a[k] + 26 * math.sin(k / 3.1 + 2.2) + 10 * math.sin(k / 1.3))) for k in range(52)]
    return a, bb


def fig_csi():
    a, bb = csi_pattern()
    base, step, bw = 158, 5.4, 4
    b = []
    for x0, title, vals in ((22, "没人时", a), (342, "有人站在屋里时", bb)):
        b.append(text(x0, 22, title, 13.5, INK, "start", "bold"))
        b.append(text(x0, 40, "强度", 11, MUTED))
        for k, v in enumerate(vals):
            b.append(f'<rect x="{f(x0 + k * step)}" y="{f(base - v)}" width="{bw}" height="{f(v)}" rx="1.5" fill="{BLUE}"/>')
        b.append(line(x0, base, x0 + 52 * step, base, MUTED, 1))
        b.append(text(x0 + 26 * step, 176, "← 52 个子载波（“小频道”）→", 11, MUTED, "middle"))
    ghost = [(342 + k * step + bw / 2, base - v) for k, v in enumerate(a)]
    b.append(f'<path d="{path_of(ghost)}" fill="none" stroke="{INK}" stroke-width="1.5" stroke-dasharray="4 3" opacity="0.6"/>')
    b.append(text(342 + 52 * step, 22, "虚线 = 没人时的样子", 11, MUTED, "end"))
    return svg(640, 184, b, "CSI 指纹对比")


def walking(t, seed):
    rnd = random.Random(seed)
    ph = [rnd.uniform(0, 6.28) for _ in range(4)]
    fr = [rnd.uniform(0.6, 1.0), rnd.uniform(1.4, 2.0), rnd.uniform(0.25, 0.45), rnd.uniform(2.4, 3.0)]
    am = [20, 12, 9, 5]
    return sum(am[i] * math.sin(2 * math.pi * fr[i] * t + ph[i]) for i in range(4))


def fig_waveform():
    x0, x1, t_end = 52, 625, 40.0
    sx = (x1 - x0) / t_end
    segs = [(0, 7, "空房间", "几乎是直线", "#f8fafc"),
            (7, 17, "有人走动", "剧烈乱抖", "#ffffff"),
            (17, 28, "坐下不动", "缓慢起伏 = 呼吸", "#f8fafc"),
            (28, 31.5, "摔倒", "突然大跳", "#fee2e2"),
            (31.5, 40, "躺在地上", "又变平，只剩呼吸", "#f8fafc")]
    b = []
    for t0, t1, name, desc, fill in segs:
        xa, xb = x0 + t0 * sx, x0 + t1 * sx
        b.append(f'<rect x="{f(xa)}" y="32" width="{f(xb - xa)}" height="164" fill="{fill}"/>')
        b.append(text((xa + xb) / 2, 24, name, 12.5, INK, "middle", "bold"))
        b.append(text((xa + xb) / 2, 214, desc, 10.5 if t1 - t0 < 5 else 11.5, MUTED, "middle"))
    rnd = random.Random(3)
    pts = []
    for i in range(int(t_end * 20) + 1):
        t = i / 20
        if t < 7:
            v = rnd.gauss(0, 1.0)
        elif t < 17:
            v = walking(t, 11) + rnd.gauss(0, 2.5)
        elif t < 28:
            v = 12 + 7 * math.sin(2 * math.pi * 0.27 * t) + rnd.gauss(0, 0.8)
        elif t < 31.5:
            tau = t - 28
            v = 12 + 52 * math.exp(-((tau - 1.1) / 0.5) ** 2) * math.sin(2 * math.pi * 2.0 * tau) - 32 * min(1, max(0, (tau - 1.4) / 0.6))
        else:
            v = -20 + 5 * math.sin(2 * math.pi * 0.3 * t) + rnd.gauss(0, 0.8)
        pts.append((x0 + t * sx, 112 - v))
    b.append(f'<path d="{path_of(pts)}" fill="none" stroke="{BLUE}" stroke-width="2" stroke-linejoin="round"/>')
    b.append(line(x0, 196, x1, 196, MUTED, 1))
    b.append(text(30, 114, "某个子载波的强度", 11, MUTED, "middle", extra='transform="rotate(-90 30 114)"'))
    b.append(text(x1, 232, "时间 →", 11, MUTED, "end"))
    return svg(640, 238, b, "不同动作对应的 CSI 波形")


def mini_room(x, y, furniture, label):
    out = [f'<rect x="{x}" y="{y}" width="120" height="56" rx="3" fill="{BG}" stroke="{WALL}" stroke-width="3"/>']
    for fx, fy, fw, fh in furniture:
        out.append(f'<rect x="{x + fx}" y="{y + fy}" width="{fw}" height="{fh}" rx="2" fill="{LINE}"/>')
    out.append(use("router", x + 5, y + 18, 22, 16))
    out.append(use("esp", x + 97, y + 24, 18, 11))
    out.append(use("person", x + 54, y + 14, 12, 24, fill="#475569"))
    out.append(text(x + 135, y + 33, label, 12.5, INK, "start", "bold"))
    return "".join(out)


def fig_fingerprint():
    b = [mini_room(8, 6, [(12, 38, 36, 14), (84, 5, 30, 14)], "房间 A"),
         mini_room(8, 104, [(64, 36, 48, 16), (8, 5, 20, 18), (36, 5, 28, 9)], "房间 B")]
    for y0, seed in ((34, 21), (132, 57)):
        b.append(line(186, y0, 214, y0, MUTED, 1.8, 'marker-end="url(#arG)"'))
        pts = [(224 + i * 0.75, y0 - 0.62 * walking(i * 0.75 / 42, seed)) for i in range(int(400 / 0.75))]
        b.append(f'<path d="{path_of(pts)}" fill="none" stroke="{BLUE}" stroke-width="2"/>')
    b.append(text(330, 92, "≠", 26, RED, "middle", "bold"))
    b.append(text(350, 90, "同一个人、同样走一圈，波形却完全不一样", 12, INK, "start"))
    return svg(640, 168, b, "同一动作在不同房间的 CSI 波形不同")


def fig_fmcw():
    O = (60, 215)
    b = [line(O[0], O[1], 618, O[1], MUTED, 1.5, 'marker-end="url(#arG)"'),
         line(O[0], O[1], O[0], 22, MUTED, 1.5, 'marker-end="url(#arG)"'),
         text(68, 30, "频率", 12, MUTED), text(616, 234, "时间", 12, MUTED, "end")]
    T, lo, hi, D = 165, 195, 55, 38
    for s in (75, 240, 405):
        b.append(line(s, lo, s + T, hi, ORANGE, 2.6))
        if s + T + D <= 612:
            b.append(line(s + D, lo, s + D + T, hi, ORANGE_D, 2.6, 'stroke-dasharray="7 5"'))
        else:
            xe = 612
            ye = lo - (xe - s - D) / T * (lo - hi)
            b.append(line(s + D, lo, xe, ye, ORANGE_D, 2.6, 'stroke-dasharray="7 5"'))
        b.append(line(s + T, hi, s + T, lo, ORANGE, 1, 'stroke-dasharray="2 3" opacity="0.6"'))
    # Δt：同一频率，回波晚到
    yy = 160
    xt = 75 + (lo - yy) / (lo - hi) * T
    b.append(line(xt + 2, yy, xt + D - 2, yy, INK, 1.6, 'marker-start="url(#arK)" marker-end="url(#arK)"'))
    b.append(text(xt - 6, yy + 4, "晚到", 12, INK, "end", "bold", HALO))
    # Δf：同一时刻，频率差
    xx = 200
    y_tx = lo - (xx - 75) / T * (lo - hi)
    y_rx = lo - (xx - 75 - D) / T * (lo - hi)
    b.append(line(xx, y_tx + 2, xx, y_rx - 2, INK, 1.6, 'marker-start="url(#arK)" marker-end="url(#arK)"'))
    b.append(text(xx + 8, (y_tx + y_rx) / 2 + 5, "频率差", 12.5, INK, "start", "bold", HALO))
    # 图例
    b.append(line(300, 30, 330, 30, ORANGE, 2.6))
    b.append(text(338, 35, "发出去的“啾”（频率一直往上升）", 12, INK))
    b.append(line(300, 50, 330, 50, ORANGE_D, 2.6, 'stroke-dasharray="7 5"'))
    b.append(text(338, 55, "收回来的回波（晚到一点点）", 12, INK))
    return svg(640, 240, b, "FMCW 雷达测距原理")


def fig_doppler():
    b = [line(213, 10, 213, 222, LINE, 1.2), line(427, 10, 427, 222, LINE, 1.2)]
    for px in (0, 214, 428):
        b.append(use("radar", px + 8, 96, 40, 29))
        for r, op in ((24, .7), (44, .45)):
            b.append(f'<path d="{arc(px + 48, 110, r, -25, 25)}" fill="none" stroke="{ORANGE}" stroke-width="2.5" opacity="{op}"/>')
    # 1 走动的人
    b.append(text(106, 22, "走动的人", 13, INK, "middle", "bold"))
    b.append(use("person", 125, 58, 42, 84, fill="#475569"))
    b.append(line(186, 150, 128, 150, MUTED, 2, 'marker-end="url(#arG)"'))
    b.append(text(106, 178, "有速度", 12, INK, "middle"))
    b.append(text(106, 198, "→ 认出来是人 ✓", 12.5, GREEN, "middle", "bold"))
    # 2 家具
    b.append(text(320, 22, "家具", 13, INK, "middle", "bold"))
    b.append(f'<rect x="300" y="96" width="70" height="18" rx="5" fill="{LINE}"/>')
    b.append(f'<rect x="296" y="112" width="78" height="28" rx="6" fill="{LINE}"/>')
    b.append(f'<rect x="384" y="62" width="30" height="80" rx="3" fill="{LINE}"/>')
    b.append(text(320, 178, "速度 = 0", 12, INK, "middle"))
    b.append(text(320, 198, "→ 当成背景减掉", 12.5, MUTED, "middle", "bold"))
    # 3 静止的人
    b.append(text(534, 22, "站着不动的人", 13, INK, "middle", "bold"))
    b.append(use("person", 553, 58, 42, 84, fill="#94a3b8", opacity="0.55"))
    b.append(f'<path d="{sine(598, 88, 24, 8, 3)}" fill="none" stroke="{ORANGE}" stroke-width="2"/>')
    b.append(text(610, 76, "呼吸", 10.5, ORANGE_D, "middle"))
    b.append(text(534, 172, "LD2450：也被减掉 ✗", 12.5, RED, "middle", "bold"))
    b.append(text(534, 194, "60 GHz：看到呼吸起伏", 12, INK, "middle"))
    b.append(text(534, 213, "→ 知道人还在 ✓", 12.5, GREEN, "middle", "bold"))
    return svg(640, 224, b, "雷达靠速度区分人和家具")


JOINTS = {"head": (0, -108), "neck": (0, -84), "ls": (-25, -80), "rs": (25, -80), "le": (-37, -47), "re": (37, -47),
          "lw": (-43, -15), "rw": (43, -15), "pel": (0, -14), "lh": (-13, -10), "rh": (13, -10),
          "lk": (-15, 42), "rk": (15, 42), "la": (-16, 96), "ra": (16, 96)}
BONES = [("neck", "pel"), ("ls", "rs"), ("ls", "le"), ("le", "lw"), ("rs", "re"), ("re", "rw"), ("lh", "rh"),
         ("lh", "lk"), ("lk", "la"), ("rh", "rk"), ("rk", "ra")]


def fig_pointcloud():
    rnd = random.Random(5)
    cx, cy = 150, 136
    pts = []

    def seg(a, c, n, jit=5):
        (x1, y1), (x2, y2) = JOINTS[a], JOINTS[c]
        for _ in range(n):
            t = rnd.random()
            pts.append((x1 + (x2 - x1) * t + rnd.gauss(0, jit), y1 + (y2 - y1) * t + rnd.gauss(0, jit)))

    for _ in range(38):
        pts.append((rnd.uniform(-20, 20), rnd.uniform(-80, -16)))
    for _ in range(6):
        pts.append((rnd.gauss(0, 6), -108 + rnd.gauss(0, 6)))
    seg("ls", "le", 5); seg("rs", "re", 5); seg("le", "lw", 2); seg("re", "rw", 2)
    seg("lh", "lk", 7); seg("rh", "rk", 7); seg("lk", "la", 3); seg("rk", "ra", 3)
    for _ in range(7):
        pts.append((rnd.uniform(-70, 70), rnd.uniform(-115, 105)))
    b = []
    for x, y in pts:
        b.append(f'<circle cx="{f(cx + x)}" cy="{f(cy + y)}" r="3.3" fill="{ORANGE}" opacity="{rnd.uniform(0.5, 0.95):.2f}"/>')
    b.append(line(262, 136, 372, 136, MUTED, 2.5, 'marker-end="url(#arG)"'))
    b.append(text(317, 124, "神经网络", 13, INK, "middle", "bold"))
    b.append(text(317, 156, "把点“连”成人", 11.5, MUTED, "middle"))
    sx = 490
    for j in ("lw", "rw", "la", "ra"):
        x, y = JOINTS[j]
        b.append(f'<circle cx="{sx + x}" cy="{cy + y}" r="15" fill="{RED}" fill-opacity="0.12" stroke="{RED}" stroke-dasharray="3 3"/>')
    for a, c in BONES:
        (x1, y1), (x2, y2) = JOINTS[a], JOINTS[c]
        b.append(line(sx + x1, cy + y1, sx + x2, cy + y2, INK, 3, 'stroke-linecap="round"'))
    b.append(f'<circle cx="{sx}" cy="{cy - 108}" r="13" fill="#ffffff" stroke="{INK}" stroke-width="3"/>')
    for name, (x, y) in JOINTS.items():
        if name != "head":
            b.append(f'<circle cx="{sx + x}" cy="{cy + y}" r="4.3" fill="#ffffff" stroke="{INK}" stroke-width="2"/>')
    b.append(text(sx + 38, cy + 96, "手腕、脚踝：", 11.5, RED, "start", "bold"))
    b.append(text(sx + 38, cy + 112, "点最少、误差最大", 11.5, RED))
    b.append(text(150, 262, "毫米波点云：每个点 = 一个反射点", 12, INK, "middle"))
    b.append(text(490, 262, "估计出来的骨架", 12, INK, "middle"))
    return svg(640, 270, b, "毫米波点云到骨架")


def fig_limits():
    C = (58, 141)
    b = [f'<clipPath id="clipRoom"><rect x="22" y="22" width="536" height="246"/></clipPath>',
         f'<rect x="20" y="20" width="540" height="250" rx="3" fill="{BG}" stroke="{WALL}" stroke-width="4"/>',
         f'<g clip-path="url(#clipRoom)"><path d="{wedge(C[0], C[1], 700, -60, 60)}" fill="{ORANGE}" opacity="0.1" stroke="{ORANGE}" stroke-width="1.5" stroke-dasharray="6 4"/></g>',
         text(600, 40, "墙外", 12, MUTED, "middle"),
         text(128, 236, "±60° 扇形视野", 11.5, ORANGE_D, "start", "bold")]
    # 视场外的人
    b.append(use("person", 74, 28, 22, 44, fill="#475569"))
    b.append(text(104, 46, "✗ 视场外：看不见", 11.5, RED, "start", "bold"))
    # 正常检测
    b.append(use("person", 178, 104, 26, 52, fill="#475569"))
    b.append(f'<rect x="172" y="99" width="38" height="62" rx="4" fill="none" stroke="{GREEN}" stroke-width="2"/>')
    b.append(text(191, 177, "✓ 检测到", 11.5, GREEN, "middle", "bold"))
    # 同距离挨着的两个人
    b.append(use("person", 243, 146, 26, 52, fill="#475569"))
    b.append(use("person", 230, 202, 26, 52, fill="#475569"))
    b.append(f'<rect x="222" y="140" width="56" height="120" rx="5" fill="none" stroke="{ORANGE_D}" stroke-width="2" stroke-dasharray="5 4"/>')
    b.append(text(288, 196, "✗ 离雷达一样远又挨得近", 11.5, RED, "start", "bold"))
    b.append(text(288, 213, "→ 被当成一个人", 11.5, INK))
    # 鬼影
    G, Bp = (615, 121), (505, 121)
    t = (560 - C[0]) / (G[0] - C[0])
    W = (560, C[1] + (G[1] - C[1]) * t)
    b.append(f'<path d="M{C[0]} {C[1]} L{f(W[0])} {f(W[1])} L{Bp[0]} {Bp[1]}" fill="none" stroke="{MUTED}" stroke-width="1.4" stroke-dasharray="3 4"/>')
    b.append(line(W[0], W[1], G[0], G[1], MUTED, 1.2, 'stroke-dasharray="2 4" opacity="0.6"'))
    b.append(use("person", 492, 95, 26, 52, fill="#475569"))
    b.append(use("person", 602, 95, 26, 52, fill="none", stroke=MUTED, stroke_width="1.6", stroke_dasharray="3 2"))
    b.append(text(600, 168, "✗ 鬼影", 11.5, RED, "middle", "bold"))
    b.append(text(600, 184, "墙像镜子", 11, MUTED, "middle"))
    b.append(use("radar", 22, 128, 36, 26))
    return svg(640, 276, b, "毫米波雷达的常见局限")


# ---------------------------------------------------------------- 页面
Y, M, N = '<span class="y">✓</span>', '<span class="m">△</span>', '<span class="n">✗</span>'

CSS = f"""
@page {{ size: A4; margin: 15mm 15mm 15mm 15mm;
  @bottom-center {{ content: counter(page); font-size: 9pt; color: #94a3b8; }} }}
* {{ box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
body {{ margin: 0; font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
  color: {INK}; font-size: 10.5pt; line-height: 1.72; background: #fff; }}
p {{ margin: 4px 0 6px; }}
b, strong {{ font-weight: 700; }}
.chapter {{ break-before: page; }}
h1.ch {{ display: flex; align-items: center; gap: 10px; font-size: 19pt; margin: 0 0 2px; line-height: 1.3; }}
h1.ch .no {{ flex: none; width: 34px; height: 34px; border-radius: 50%; background: {INK}; color: #fff;
  display: flex; align-items: center; justify-content: center; font-size: 14pt; }}
h1.ch.wifi .no {{ background: {BLUE}; }} h1.ch.radar .no {{ background: {ORANGE}; }}
.lead {{ color: {MUTED}; font-size: 11pt; margin: 2px 0 10px; }}
h2 {{ font-size: 13pt; margin: 14px 0 4px; padding-left: 9px; border-left: 4px solid {INK}; line-height: 1.35;
  break-after: avoid; }}
h2.wifi {{ border-color: {BLUE}; }} h2.radar {{ border-color: {ORANGE}; }}
figure {{ margin: 6px 0 6px; break-inside: avoid; }}
svg.fig {{ width: 100%; height: auto; display: block; }}
figcaption {{ font-size: 9pt; color: {MUTED}; text-align: center; margin-top: 2px; }}
.box {{ border-radius: 10px; padding: 8px 13px; margin: 8px 0; break-inside: avoid; }}
.box .tag {{ display: inline-block; font-size: 9pt; font-weight: 700; border-radius: 999px; padding: 0 9px;
  margin-right: 6px; color: #fff; }}
.analogy {{ background: #fefce8; border: 1px solid #fde68a; }} .analogy .tag {{ background: #ca8a04; }}
.key {{ background: #eff6ff; border: 1px solid #bfdbfe; }} .key .tag {{ background: {BLUE}; }}
.key.radar {{ background: #fff7ed; border-color: #fed7aa; }} .key.radar .tag {{ background: {ORANGE}; }}
.note {{ background: #f8fafc; border: 1px solid #e2e8f0; }} .note .tag {{ background: {MUTED}; }}
ul.ck {{ list-style: none; padding: 0; margin: 4px 0; }}
ul.ck li {{ padding-left: 22px; position: relative; margin: 3px 0; }}
ul.ck li > .y, ul.ck li > .n, ul.ck li > .m {{ position: absolute; left: 2px; top: 0; }}
.y {{ color: {GREEN}; font-weight: 700; }} .m {{ color: {AMBER}; font-weight: 700; }} .n {{ color: {RED}; font-weight: 700; }}
.why {{ color: {MUTED}; }}
.two {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
table {{ width: 100%; border-collapse: collapse; font-size: 9.2pt; line-height: 1.45; break-inside: avoid; }}
th, td {{ padding: 5px 6px; border-bottom: 1px solid #e2e8f0; vertical-align: top; text-align: left; }}
th {{ background: #f1f5f9; font-size: 9pt; }}
th.wifi {{ border-top: 3px solid {BLUE}; }} th.radar {{ border-top: 3px solid {ORANGE}; }} th.cam {{ border-top: 3px solid {MUTED}; }}
td:first-child {{ font-weight: 700; white-space: nowrap; }}
.small {{ font-size: 9pt; color: {MUTED}; }}
.cover h1 {{ font-size: 34pt; margin: 6px 0 0; letter-spacing: 2px; line-height: 1.2; }}
.cover .kicker {{ font-size: 10pt; color: {MUTED}; letter-spacing: 2px; margin-top: 6mm; }}
.cover .subtitle {{ font-size: 15pt; color: #334155; margin: 6px 0 14px; }}
.cover .oneline {{ font-size: 12pt; background: #f8fafc; border: 1px solid #e2e8f0; }}
.legend-row span.sw {{ display: inline-block; width: 12px; height: 12px; border-radius: 3px; vertical-align: -1px; margin-right: 4px; }}
.rules {{ background: {INK}; color: #fff; border-radius: 12px; padding: 12px 16px; }}
.rules ol {{ margin: 4px 0; padding-left: 20px; }} .rules li {{ margin: 6px 0; font-size: 11pt; }}
.rules b {{ color: #fde68a; }}
dl.gl {{ display: grid; grid-template-columns: 112px 1fr; gap: 3px 10px; margin: 6px 0; font-size: 9.8pt; }}
dl.gl dt {{ font-weight: 700; }} dl.gl dd {{ margin: 0; color: #334155; }}
.toc {{ margin-top: 14px; border-top: 2px solid {INK}; padding-top: 8px; }}
.toc-title {{ font-weight: 700; font-size: 12pt; margin-bottom: 2px; }}
.toc ol {{ margin: 0; padding-left: 22px; }}
.toc li {{ margin: 5px 0; font-size: 11pt; }}
.toc li span {{ font-weight: 700; }} .toc li span.tw {{ color: {BLUE_D}; }} .toc li span.tr {{ color: {ORANGE_D}; }}
.toc li em {{ font-style: normal; color: {MUTED}; font-size: 9.5pt; margin-left: 10px; }}
"""


def fig(svg_markup, caption):
    return f"<figure>{svg_markup}<figcaption>{caption}</figcaption></figure>"


BODY = f"""
<section class="cover">
  <div class="kicker">黑客松选题 · 原理入门</div>
  <h1>看不见的眼睛</h1>
  <div class="subtitle">WiFi 和毫米波雷达，是怎么“看见”人的？</div>
  {fig(fig_cover(), "左：WiFi 感知是“旁听者”，靠信号变化猜发生了什么；右：雷达是“提问者”，主动测距离、速度和方向")}
  <div class="box oneline"><b>一句话版本：</b>两者都是用电磁波“照”人。<b style="color:{BLUE_D}">WiFi</b> 是听房间里的回声有没有变化；<b style="color:{ORANGE_D}">毫米波雷达</b> 像蝙蝠一样主动发声，直接量出人在哪、往哪走、走多快。</div>
  <div class="two">
    <div class="box note"><span class="tag">读完你会知道</span>
      <ul style="margin:4px 0 0; padding-left:18px">
        <li>决定“能不能看清”的三把尺子</li>
        <li>WiFi 能做什么、不能做什么，以及为什么</li>
        <li>毫米波雷达能做什么、不能做什么，以及为什么</li>
        <li>想做某个功能时该选谁</li>
      </ul>
    </div>
    <div class="box note"><span class="tag">怎么看图</span>
      <div class="legend-row" style="margin-top:4px"><span class="sw" style="background:{BLUE}"></span>蓝色 = WiFi
        <span class="sw" style="background:{ORANGE}"></span>橙色 = 毫米波雷达</div>
      <div style="margin-top:4px">{Y} 能做　{M} 勉强 / 有条件　{N} 做不了</div>
      <div class="small" style="margin-top:4px">数字来源见同目录《WiFi感知选题调研.md》。图都是示意图，不按比例。</div>
    </div>
  </div>
  <div class="toc">
    <div class="toc-title">目录</div>
    <ol>
      <li><span>先认识三把“尺子”</span><em>波长、带宽、天线数分别决定了什么</em></li>
      <li><span class="tw">WiFi 感知：听房间的“回声”</span><em>多径、CSI、为什么它说不清人在哪</em></li>
      <li><span class="tr">毫米波雷达：像蝙蝠一样主动探测</span><em>测距、测速、测方向、点云、局限</em></li>
      <li><span>一张表看懂区别</span><em>WiFi / 三种雷达 / 摄像头横向对比</em></li>
      <li><span>从原理推出“能不能做”</span><em>想做的功能 → 要测的量 → 选谁</em></li>
      <li><span>记住三句话</span><em>加一个小词典</em></li>
    </ol>
  </div>
</section>

<section class="chapter">
  <h1 class="ch"><span class="no">1</span>先认识三把“尺子”</h1>
  <p class="lead">WiFi 和雷达本质上都是发出电磁波，碰到人以后再收回来。人体大部分是水，对这些电磁波来说就像一面镜子。能看清多少，由下面三把尺子决定。</p>

  <h2>尺子 ①　波长：看多细、穿多透</h2>
  <p>频率越高，波长越短。<b>波长越长越能穿墙，但只感觉得到“大动作”；波长越短越容易被墙挡住，但连胸口几毫米的起伏都能看到。</b></p>
  {fig(fig_wavelength(), "上面两行是 WiFi，下面两行是毫米波雷达。“毫米波”这个名字就来自它只有几毫米的波长")}

  <h2>尺子 ②　带宽：测距离的“刻度”</h2>
  <p>带宽是设备一次能用多宽的一段频率。<b>带宽越宽，测距离的刻度越细。</b>刻度的意思是：两个东西离你的距离至少要差这么多，设备才能分出“这是两个不同的距离”。</p>
  {fig(fig_resolution(), "WiFi 的刻度（7.5 m）比一个房间还宽，所以 WiFi 基本没法知道人离它多远")}
  <p class="small">想知道怎么算的：刻度 = 光速 ÷（2 × 带宽）。例如 3 亿米/秒 ÷（2 × 2000 万赫兹）= 7.5 米。</p>

  <h2>尺子 ③　天线数：方向感</h2>
  <p>就像人要有两只耳朵才听得出声音来自左边还是右边。信号先到一根天线、稍晚到另一根，用这个微小的时间差就能算出方向。<b>天线越多，方向分得越准；天线排成两个方向，就能同时分左右和上下。</b></p>
  {fig(fig_antennas(), "ESP32 只有 1 根天线，LD2450 有 2 根，TI IWR6843 是 3 发 4 收，相当于 12 根“虚拟天线”")}

  <div class="box key"><span class="tag">速记</span>
    <table style="margin-top:4px">
      <tr><th>尺子</th><th>决定了什么</th><th class="wifi">WiFi（ESP32）</th><th class="radar">毫米波雷达</th></tr>
      <tr><td>波长</td><td>看多细 / 穿多透</td><td>6–12.5 cm：穿墙强、看得粗</td><td>5 mm–1.25 cm：穿墙弱、看得细</td></tr>
      <tr><td>带宽</td><td>距离刻度</td><td>3.75–7.5 m：基本测不了距离</td><td>0.6 m（LD2450）到 3.75 cm（TI）</td></tr>
      <tr><td>天线数</td><td>方向感</td><td>1 根：没有方向感</td><td>2 根到 12 根（虚拟）：能测角度</td></tr>
    </table>
  </div>
</section>

<section class="chapter">
  <h1 class="ch wifi"><span class="no">2</span>WiFi 感知：听房间的“回声”</h1>
  <p class="lead">WiFi 感知不需要额外的雷达，只用路由器（或一块 ESP32）发信号、另一块 ESP32 收信号。它测的不是“人在哪”，而是“信号变没变、怎么变的”。</p>

  <h2 class="wifi">2.1　信号会走很多条路（多径）</h2>
  <p>路由器发出的信号不只走直线，还会被墙、柜子、人反射，走很多条路到达接收器。接收器收到的是所有路叠在一起的“合奏”。<b>人一动，经过人的那条路就变了，合奏也跟着变。</b></p>
  {fig(fig_multipath(), "俯视图：深蓝粗线是经过人的那条路，其余是直射和各种反射")}

  <h2 class="wifi">2.2　CSI：这间屋子此刻的“信号指纹”</h2>
  <p>WiFi 会把一个频道切成很多个“小频道”（叫<b>子载波</b>：ESP32-S3 约 52 个，ESP32-C5 用 Wi-Fi 6 时有 242 个），每个小频道都报告“收到多强、相位多少”。这一串数字就叫 <b>CSI（信道状态信息）</b>。屋里有人和没人时，这串数字长得不一样。</p>
  {fig(fig_csi(), "每根柱子是一个子载波的强度。有人进来后，整体形状变了（虚线是原来的样子）")}

  <h2 class="wifi">2.3　看波形，猜动作</h2>
  <p>盯住某个子载波的强度随时间怎么变，不同动作会留下不同的“笔迹”。简单的用规则判断，复杂的交给机器学习去认。</p>
  {fig(fig_waveform(), "示意波形：空房间很平，走动时乱抖，静坐时随呼吸缓慢起伏，摔倒时突然大跳")}

  <div class="two">
    <div class="box key"><span class="tag">WiFi 能做的</span>
      <ul class="ck">
        <li>{Y}<b>有没有人在动</b>：最可靠，有现成代码</li>
        <li>{Y}<b>呼吸</b>：人静止时看缓慢起伏</li>
        <li>{M}<b>走/坐/躺/摔</b>：先在同一房间采数据训练</li>
        <li>{Y}<b>穿墙、整屋覆盖</b>：波长长，墙挡不住</li>
        <li>{Y}<b>几乎零成本</b>：复用 WiFi，ESP32 几十元</li>
      </ul>
    </div>
    <div class="box analogy"><span class="tag">打个比方</span>
      WiFi 感知就像<b>闭着眼睛站在一个有回声的房间里</b>听：能听出“有人在走”“有人在喘气”，甚至能听出“好像有人摔了”，但说不清他在哪、长什么样、摆什么姿势。
    </div>
  </div>

  <h2 class="wifi">2.4　为什么 WiFi 做不了“精确”的事</h2>
  <ul class="ck">
    <li>{N}<b>不知道人在哪</b> <span class="why">← 带宽太窄（刻度 7.5 m），ESP32 又只有 1 根天线（没有方向感）。它只知道“变了”，不知道“哪里变了”。多放几块板子，也只能粗略分出区域。</span></li>
    <li>{N}<b>换个房间就要重新学</b> <span class="why">← CSI 是整间屋子所有反射路线的合奏。挪个柜子、换个房间，指纹就全变了（见下图）。</span></li>
    <li>{N}<b>多个人分不清</b> <span class="why">← 所有人的影响都混在同一串数字里。</span></li>
    <li>{N}<b>很难估骨架</b> <span class="why">← 要先拿摄像头当“老师”，教它哪种指纹对应哪种姿势。即使用专业的多天线设备，换个房间误差也在 30 cm 左右。</span></li>
    <li>{M}<b>ESP32 的相位不可靠</b> <span class="why">← 每块板子的“时钟”各走各的，相位一直在漂，所以主要只能用强度。</span></li>
  </ul>
  {fig(fig_fingerprint(), "WiFi 学到的是“这间屋子的指纹”：在房间 A 训练好的模型，到房间 B 就不认识了。比赛现场就是一个新房间")}
</section>

<section class="chapter">
  <h1 class="ch radar"><span class="no">3</span>毫米波雷达：像蝙蝠一样主动探测</h1>
  <p class="lead">雷达自己发、自己收，发射和接收都在同一块小板子上。它会主动“问”：前面有东西吗？多远？在哪个方向？往哪走、走多快？</p>

  <h2 class="radar">3.1　测距离：发一声“啾”</h2>
  <p>雷达发出的不是一个固定频率，而是<b>频率从低到高一直上升的“啾”</b>（英文叫 Chirp）。回波回来时晚到了一点点，这时雷达正在发的频率已经升高了一点。<b>两者的频率差就代表距离：差得越多，人离得越远。</b>毫米波雷达的带宽有几百 MHz 到几 GHz，所以距离刻度能细到几十厘米甚至几厘米。</p>
  {fig(fig_fmcw(), "实线是发出去的“啾”，虚线是晚到的回波。同一时刻两者的频率差 → 换算成距离")}

  <h2 class="radar">3.2　测速度：靠“动”区分人和家具</h2>
  <p>雷达每秒连续发很多声“啾”，比较每次回波之间的细微变化（<b>多普勒效应</b>），就知道目标在靠近还是远离、速度多快。<b>雷达正是靠“动不动”来区分人和家具的</b>：不动的东西一律当背景减掉。</p>
  {fig(fig_doppler(), "左：在动的人被认出来；中：家具速度为 0，被减掉；右：站着不动的人，24 GHz 的 LD2450 会把他一起减掉")}
  <div class="box key radar"><span class="tag">关键</span>
    这就是 <b>LD2450 看不到静止的人</b>的原因：人完全不动时，在它眼里和沙发没有区别。60 GHz 的 LD6004 / LD6002 波长只有 5 mm，能看出呼吸带来的几毫米胸口起伏，所以知道“人还在”，LD6002 还能数呼吸。
  </div>

  <h2 class="radar">3.3　测方向：回到尺子 ③</h2>
  <p>LD2450 是 1 发 2 收，只能分左右，而且在同一个距离上只能定出一个方向。所以<b>两个人离雷达差不多远、又站得近，就会被合成一个</b>。TI IWR6843 是 3 发 4 收，左右、上下都能分。</p>

  <h2 class="radar">3.4　点云：从“一个点”到“一个人形”</h2>
  <p>天线多的雷达能同时测出每个反射点的距离、左右、上下和速度，人身上的几十个反射点就组成了<b>点云</b>。再用神经网络把点云“连”成骨架。点比较稀疏，手腕、脚踝这种细小部位的点最少，误差也最大。对没见过的人，论文里的整体误差约 <b>6.5–12 cm</b>，比 WiFi（约 30 cm）好一个数量级。</p>
  {fig(fig_pointcloud(), "左：一帧点云；右：神经网络估出来的骨架。红圈处误差最大")}

  <h2 class="radar">3.5　雷达的局限</h2>
  {fig(fig_limits(), "俯视图：雷达装在左墙上，能看的只有橙色扇形里的区域")}
  <ul class="ck">
    <li>{N}<b>穿墙差</b> <span class="why">← 波长短，容易被墙吸收。薄木板、石膏板还行，砖墙和混凝土基本穿不过去。</span></li>
    <li>{N}<b>只看一个扇形</b> <span class="why">← 视野大约左右各 60°、6 m 远。要覆盖整个房子，就得装好几个。</span></li>
    <li>{N}<b>多个雷达会打架</b> <span class="why">← 同款雷达发出的“啾”会被对方收到，所以不能面对面安装。</span></li>
    <li>{N}<b>鬼影</b> <span class="why">← 墙和金属像镜子，会在“镜子后面”变出一个假人。多个雷达交叉验证可以去掉。</span></li>
    <li>{N}<b>不知道你是谁</b> <span class="why">← 它只看到“一个会动的反射体”。</span></li>
  </ul>
</section>

<section class="chapter">
  <h1 class="ch"><span class="no">4</span>一张表看懂区别</h1>
  <p class="lead">先记住最根本的三点区别，再看下面的大表。</p>
  <div class="two">
    <div class="box key"><span class="tag">WiFi</span><b>被动地“听”。</b>发和收分开放，测的是整间屋子的信号有没有变。学到的是这间屋子的指纹，换环境要重新学。<b>胜在穿墙和覆盖，而且几乎免费。</b></div>
    <div class="box key radar"><span class="tag">毫米波雷达</span><b>主动地“问”。</b>发和收在一起，直接测距离、角度、速度这些几何量，换个房间基本照样工作。<b>胜在精确：位置、静止的人、呼吸、骨架。</b></div>
  </div>
  <table style="margin-top:10px">
    <tr><th>能力</th><th class="wifi">WiFi CSI<br>（ESP32）</th><th class="radar">24 GHz 雷达<br>（LD2450）</th><th class="radar">60 GHz 雷达<br>（LD6004 / LD6002）</th><th class="radar">60 GHz 点云雷达<br>（TI IWR6843）</th><th class="cam">摄像头</th></tr>
    <tr><td>原理一句话</td><td>听整屋信号的变化</td><td>测运动目标的距离、角度、速度</td><td>同左，还能看毫米级微动</td><td>多天线测出 3D 点云</td><td>拍画面</td></tr>
    <tr><td>人在哪</td><td>{N} 只能粗分区域</td><td>{Y} 平面坐标</td><td>{Y} 3D 坐标（LD6004）</td><td>{Y} 3D</td><td>{Y}</td></tr>
    <tr><td>静止的人</td><td>{M} 靠呼吸，难</td><td>{N} 会消失</td><td>{Y}</td><td>{Y}</td><td>{Y}</td></tr>
    <tr><td>呼吸</td><td>{M} 人静止时可以</td><td>{N}</td><td>{Y} LD6002（1.5 m 内单人）</td><td>{Y}</td><td>{N}</td></tr>
    <tr><td>四肢骨架</td><td>{N} 换房间约 30 cm 误差</td><td>{N}</td><td>{N}</td><td>{M} 约 6.5–12 cm 误差</td><td>{Y} 最准</td></tr>
    <tr><td>穿墙</td><td>{Y} 强</td><td>{M} 只能穿薄墙</td><td>{N}</td><td>{N}</td><td>{N}</td></tr>
    <tr><td>覆盖范围</td><td>整屋、跨房间</td><td>扇形 ±60°、约 6 m</td><td>约 6 m（LD6004）<br>约 1.5 m（LD6002）</td><td>扇形</td><td>视野内</td></tr>
    <tr><td>换个环境</td><td>{N} 要重新训练</td><td>{Y} 即插即用</td><td>{Y} 即插即用</td><td>{Y} 基本可用</td><td>{Y}</td></tr>
    <tr><td>多人</td><td>{N} 混在一起</td><td>{M} 最多 3 人</td><td>{M} 最多 3 人</td><td>{Y} 多人</td><td>{Y} 多人</td></tr>
    <tr><td>隐私</td><td>{Y} 没有画面</td><td>{Y}</td><td>{Y}</td><td>{Y}</td><td>{N}</td></tr>
    <tr><td>参考单价</td><td>几十元（可复用路由器）</td><td>约 $7.5</td><td>约 $7–14 / 约 ¥78</td><td>约 $172–206</td><td>约 ¥100</td></tr>
  </table>
  <p class="small" style="margin-top:6px">价格是调研时查到的参考价，下单前以实际为准。</p>
</section>

<section class="chapter">
  <h1 class="ch"><span class="no">5</span>从原理推出“能不能做”</h1>
  <p class="lead">遇到一个新点子，先问自己：<b>它需要测出什么物理量？</b>再看哪种设备能测这个量。</p>
  <table>
    <tr><th style="width:28%">我想知道……</th><th style="width:30%">需要测出</th><th>选谁</th></tr>
    <tr><td>屋里有没有人在动</td><td>信号有没有变化</td><td>WiFi {Y}　任何雷达 {Y}</td></tr>
    <tr><td>隔着墙、整套房子有没有动静</td><td>穿透力</td><td>WiFi（2.4 GHz）</td></tr>
    <tr><td>人具体在哪</td><td>距离 + 方向</td><td>雷达（LD2450 / LD6004）</td></tr>
    <tr><td>站着不动的人还在不在</td><td>毫米级的微动</td><td>60 GHz 雷达（LD6004）</td></tr>
    <tr><td>呼吸快慢</td><td>胸口几毫米的起伏</td><td>60 GHz 雷达（LD6002）比 WiFi 稳</td></tr>
    <tr><td>站、坐、躺，还是摔倒了</td><td>高度（上下方向）+ 突然变化</td><td>3D 雷达（LD6004）；WiFi 只能靠学波形</td></tr>
    <tr><td>四肢在做什么</td><td>3D 点云</td><td>点云雷达（TI）；最准的还是摄像头</td></tr>
    <tr><td>这个人是谁</td><td>身份</td><td>都很难。要么用摄像头，要么让人带手机或 UWB 标签</td></tr>
  </table>

  <div class="box note" style="margin-top:12px"><span class="tag">别搞混两种“定位”</span>
    <p><b>设备定位</b>（UWB、蓝牙、手机）：人身上要带一个东西，测的是“那个东西”在哪。参考视频里的 UWB 就是用来定位“拿 AR 设备的那个人自己”的。</p>
    <p><b>无设备感知</b>（WiFi、雷达）：人什么都不用带，系统靠电磁波的反射或变化去“看”。我们的项目做的是这一种。</p>
  </div>

  <h2>对应到我们的方案</h2>
  <ul class="ck">
    <li>{Y}<b>LD2450 × 5</b>：负责“在动的人在哪”。多台交叉验证，既能去掉鬼影，也能突破单台只能跟踪 3 人的限制。</li>
    <li>{Y}<b>LD6004 × 2</b>：负责“静止的人还在不在”，并根据高度判断站、坐、躺、倒地。</li>
    <li>{Y}<b>手机 AR</b>：手机自带 AR 定位，知道自己在哪、朝哪看，再把雷达坐标叠加到摄像头画面上。</li>
    <li>{Y}<b>ESP32</b>：把每个雷达的数据通过无线送到电脑。</li>
    <li>{M}<b>WiFi CSI（可选）</b>：补充“整屋、隔墙有没有动静”这类粗信息。</li>
  </ul>
</section>

<section class="chapter">
  <h1 class="ch"><span class="no">6</span>记住三句话</h1>
  <div class="rules">
    <ol>
      <li><b>波长</b>决定看多细、穿多透；<b>带宽</b>决定距离刻度；<b>天线数</b>决定方向感。</li>
      <li>雷达靠<b>“动”</b>认人，静止的人要靠呼吸的微动；WiFi 靠<b>“变”</b>认人，它学到的是房间指纹。</li>
      <li>WiFi 胜在<b>穿墙和覆盖</b>，雷达胜在<b>精确</b>。想要又酷又稳，就让雷达负责精确，WiFi 负责兜底覆盖。</li>
    </ol>
  </div>

  <h2>小词典</h2>
  <dl class="gl">
    <dt>CSI</dt><dd>信道状态信息。WiFi 每收到一个包，都报告每个小频道“收到多强、相位多少”。</dd>
    <dt>子载波</dt><dd>一个 WiFi 频道被切成的很多个“小频道”。</dd>
    <dt>多径</dt><dd>信号同时走直射、墙反射、人反射等很多条路。</dd>
    <dt>带宽</dt><dd>一次能用多宽的频率范围。越宽，测距离越细。</dd>
    <dt>FMCW / Chirp</dt><dd>毫米波雷达的工作方式：发出频率不断上升的“啾”，用回波的频率差算距离。</dd>
    <dt>多普勒效应</dt><dd>目标在动时，回波会发生细微变化，从中能算出速度。救护车由近到远时音调变低，也是这个原理。</dd>
    <dt>1 发 2 收（1T2R）</dt><dd>1 根发射天线、2 根接收天线。接收天线越多，方向分得越准。</dd>
    <dt>点云</dt><dd>雷达测到的一堆反射点，每个点带着位置和速度。</dd>
    <dt>视场（FOV）</dt><dd>雷达能看到的扇形范围。</dd>
    <dt>鬼影</dt><dd>信号经墙或金属反射后，雷达误以为“镜子后面”有个人。</dd>
    <dt>无设备感知</dt><dd>被感知的人不需要佩戴任何设备。</dd>
  </dl>
</section>
"""

HTML = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>看不见的眼睛：WiFi 与毫米波雷达感知原理图解</title>
<style>{CSS}</style></head>
<body>{DEFS}{BODY}</body></html>
"""

OUT.write_text(HTML, encoding="utf-8")
print(f"wrote {OUT} ({len(HTML) // 1024} KB)")
