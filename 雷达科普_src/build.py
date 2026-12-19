#!/usr/bin/env python3
"""生成《雷达是怎么“看见”人的？》图解科普的 HTML（render.sh 用 Chrome 打印成 PDF）。

颜色约定：橙 = LD2450（24 GHz），紫 = 60 GHz（LD6004），绿 = 激光雷达，蓝 = UWB / 无线定位，
青 = 水，灰 = 金属。所有示意图都是本脚本生成的内联 SVG。
"""
import math
import random
from pathlib import Path

OUT = Path(__file__).with_name("radar.html")

ORANGE, ORANGE_L, ORANGE_D = "#ea580c", "#ffedd5", "#9a3412"
PURPLE, PURPLE_L, PURPLE_D = "#7c3aed", "#ede9fe", "#4c1d95"
GREEN, GREEN_L, GREEN_D = "#16a34a", "#dcfce7", "#14532d"
BLUE, BLUE_L, BLUE_D = "#2563eb", "#dbeafe", "#1e3a8a"
CYAN, CYAN_L, CYAN_D = "#0891b2", "#cffafe", "#155e75"
METAL, METAL_L, METAL_D = "#64748b", "#e2e8f0", "#334155"
INK, MUTED, LINE = "#1e293b", "#64748b", "#cbd5e1"
FAINT = "#cbd5e1"
RED = "#dc2626"


# ---------------------------------------------------------------- SVG 小工具
def f(v):
    return f"{v:.1f}"


def path_of(points):
    return "M" + " L".join(f"{f(x)},{f(y)}" for x, y in points)


def sine(x0, y0, length, wl, amp, step=0.5, phase=0.0):
    n = max(1, int(length / step))
    return path_of([(x0 + i * step, y0 - amp * math.sin(2 * math.pi * i * step / wl + phase)) for i in range(n + 1)])


def pt(cx, cy, r, deg):
    return cx + r * math.cos(math.radians(deg)), cy + r * math.sin(math.radians(deg))


def arc(cx, cy, r, a0, a1):
    x0, y0 = pt(cx, cy, r, a0)
    x1, y1 = pt(cx, cy, r, a1)
    large = 1 if (a1 - a0) % 360 > 180 else 0
    return f"M{f(x0)},{f(y0)} A{f(r)},{f(r)} 0 {large} 1 {f(x1)},{f(y1)}"


def wedge(cx, cy, r, a0, a1):
    x0, y0 = pt(cx, cy, r, a0)
    x1, y1 = pt(cx, cy, r, a1)
    return f"M{f(cx)},{f(cy)} L{f(x0)},{f(y0)} A{f(r)},{f(r)} 0 0 1 {f(x1)},{f(y1)} Z"


def tw(s, size):
    """粗略估算文字宽度：中日韩字符按 1 个字号，其余按 0.56。"""
    return sum(size if ord(c) > 0x2E80 else size * 0.56 for c in s)


HALO = 'stroke="#ffffff" stroke-width="4" stroke-linejoin="round" paint-order="stroke"'


def T(x, y, s, size=13, fill=INK, anchor="start", weight="normal", halo=False, extra=""):
    h = HALO if halo else ""
    return (f'<text x="{f(x)}" y="{f(y)}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" font-weight="{weight}" {h} {extra}>{s}</text>')


def TL(x, y, lines, size=12, fill=INK, anchor="start", weight="normal", gap=1.4, halo=False):
    """多行文字。"""
    return "".join(T(x, y + i * size * gap, s, size, fill, anchor, weight, halo) for i, s in enumerate(lines))


def L(x1, y1, x2, y2, stroke=INK, width=2, extra=""):
    return (f'<line x1="{f(x1)}" y1="{f(y1)}" x2="{f(x2)}" y2="{f(y2)}" stroke="{stroke}" '
            f'stroke-width="{width}" stroke-linecap="round" {extra}/>')


def P(d, stroke=INK, width=2, fill="none", extra=""):
    return f'<path d="{d}" stroke="{stroke}" stroke-width="{width}" fill="{fill}" stroke-linecap="round" stroke-linejoin="round" {extra}/>'


def R(x, y, w, h, fill="none", stroke="none", rx=0, width=1.5, extra=""):
    return (f'<rect x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}" rx="{rx}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{width}" {extra}/>')


def C(cx, cy, r, fill=INK, stroke="none", width=1.5, extra=""):
    return f'<circle cx="{f(cx)}" cy="{f(cy)}" r="{f(r)}" fill="{fill}" stroke="{stroke}" stroke-width="{width}" {extra}/>'


def use(sym, x, y, w, h, **attrs):
    extra = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    return f'<use href="#{sym}" x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}" {extra}/>'


def person(x, y, h=70, fill=INK, **attrs):
    """x 是人的中心，y 是脚底。"""
    w = h / 2
    return use("person", x - w / 2, y - h, w, h, fill=fill, **attrs)


def radar(x, y, w=40, kind="ld2450"):
    """x, y 是雷达中心。"""
    h = w * 0.72
    return use(kind, x - w / 2, y - h / 2, w, h)


def chip(x, y, label, color, size=12, anchor="start"):
    w = tw(label, size) + 18
    if anchor == "middle":
        x -= w / 2
    return (R(x, y, w, size + 10, color, rx=(size + 10) / 2)
            + T(x + w / 2, y + size + 2.5, label, size, "#ffffff", "middle", "bold"))


def arrow(x1, y1, x2, y2, color=INK, width=2, marker=None, dash=False):
    m = marker or {INK: "arK", ORANGE: "arO", ORANGE_D: "arO", GREEN: "arG", GREEN_D: "arG", BLUE: "arB",
                   BLUE_D: "arB", MUTED: "arM", METAL: "arM", PURPLE: "arP", RED: "arR", CYAN: "arC"}.get(color, "arK")
    d = 'stroke-dasharray="5 4"' if dash else ""
    return L(x1, y1, x2, y2, color, width, f'marker-end="url(#{m})" {d}')


def waves(cx, cy, a0, a1, radii, color=ORANGE, width=2, opacity=1.0, dash=False):
    d = 'stroke-dasharray="4 4"' if dash else ""
    return "".join(P(arc(cx, cy, r, a0, a1), color, width, extra=f'opacity="{opacity}" {d}') for r in radii)


def svg(w, h, body, label):
    return f'<svg viewBox="0 0 {w} {h}" class="fig" role="img" aria-label="{label}">{"".join(body)}</svg>'


def fig(svg_markup, caption):
    return f"<figure>{svg_markup}<figcaption>{caption}</figcaption></figure>"


def panel(x, y, w, h, title=None, color=INK, fill="#f8fafc"):
    out = [R(x, y, w, h, fill, "#e2e8f0", rx=10, width=1)]
    if title:
        out.append(T(x + 10, y + 19, title, 12.5, color, weight="bold"))
    return "".join(out)


def bad(x, y, r=11):
    return (C(x, y, r, RED) + L(x - r * 0.45, y - r * 0.45, x + r * 0.45, y + r * 0.45, "#fff", 2.4)
            + L(x + r * 0.45, y - r * 0.45, x - r * 0.45, y + r * 0.45, "#fff", 2.4))


def good(x, y, r=11):
    return C(x, y, r, GREEN) + P(f"M{f(x - r * .45)},{f(y)} L{f(x - r * .1)},{f(y + r * .4)} L{f(x + r * .5)},{f(y - r * .4)}", "#fff", 2.4)


def maybe(x, y, r=11):
    return C(x, y, r, "#d97706") + T(x, y + r * 0.45, "!", r * 1.3, "#fff", "middle", "bold")


def dot_target(x, y, color=ORANGE, r=7):
    return C(x, y, r + 6, color, extra='opacity="0.18"') + C(x, y, r, color, "#fff", 2)


DEFS = f"""
<svg width="0" height="0" style="position:absolute" aria-hidden="true">
  <defs>
    <symbol id="person" viewBox="0 0 40 80">
      <circle cx="20" cy="11" r="9"/>
      <path d="M7 25 Q20 19 33 25 L35 50 L29 50 L28 78 L21.5 78 L20 54 L18.5 78 L12 78 L11 50 L5 50 Z"/>
    </symbol>
    <symbol id="ld2450" viewBox="0 0 44 32">
      <rect x="1" y="1" width="42" height="30" rx="4" fill="#7c2d12"/>
      <rect x="6" y="9" width="8" height="14" rx="1.5" fill="#fbbf24"/>
      <rect x="21" y="9" width="6" height="14" rx="1.5" fill="#fde68a"/>
      <rect x="31" y="9" width="6" height="14" rx="1.5" fill="#fde68a"/>
    </symbol>
    <symbol id="ld6004" viewBox="0 0 44 32">
      <rect x="1" y="1" width="42" height="30" rx="4" fill="{PURPLE_D}"/>
      <rect x="7" y="7" width="7" height="7" fill="#fbbf24"/><rect x="7" y="18" width="7" height="7" fill="#fbbf24"/>
      <rect x="25" y="7" width="7" height="7" fill="#fde68a"/><rect x="32" y="18" width="7" height="7" fill="#fde68a"/>
    </symbol>
    <symbol id="lidar" viewBox="0 0 44 32">
      <rect x="4" y="18" width="36" height="13" rx="3" fill="{GREEN_D}"/>
      <rect x="10" y="3" width="24" height="17" rx="6" fill="#1f2937"/>
      <rect x="13" y="8" width="18" height="6" rx="3" fill="#4ade80"/>
    </symbol>
    <pattern id="hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width="7" height="7" fill="#f1f5f9"/><line x1="0" y1="0" x2="0" y2="7" stroke="#cbd5e1" stroke-width="3"/>
    </pattern>
    <pattern id="brick" width="24" height="12" patternUnits="userSpaceOnUse">
      <rect width="24" height="12" fill="#fca5a5"/>
      <path d="M0 0.5 H24 M0 6.5 H24 M12 0.5 V6.5 M0 6.5 V12 M24 6.5 V12" stroke="#fff" stroke-width="1"/>
    </pattern>
    <pattern id="concrete" width="14" height="14" patternUnits="userSpaceOnUse">
      <rect width="14" height="14" fill="#a8a29e"/>
      <circle cx="3" cy="4" r="1.2" fill="#78716c"/><circle cx="10" cy="9" r="1.5" fill="#78716c"/><circle cx="6" cy="12" r="0.9" fill="#d6d3d1"/>
    </pattern>
    <linearGradient id="spec" x1="0" x2="1" y1="0" y2="0">
      <stop offset="0" stop-color="#fde68a"/><stop offset="0.35" stop-color="#fed7aa"/>
      <stop offset="0.55" stop-color="#e9d5ff"/><stop offset="0.8" stop-color="#bbf7d0"/>
      <stop offset="1" stop-color="#bfdbfe"/>
    </linearGradient>
    <linearGradient id="waterG" x1="0" x2="0" y1="0" y2="1">
      <stop offset="0" stop-color="#a5f3fc"/><stop offset="1" stop-color="#22d3ee"/>
    </linearGradient>
    <marker id="arK" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker>
    <marker id="arO" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{ORANGE}"/></marker>
    <marker id="arG" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{GREEN}"/></marker>
    <marker id="arB" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{BLUE}"/></marker>
    <marker id="arM" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{MUTED}"/></marker>
    <marker id="arP" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{PURPLE}"/></marker>
    <marker id="arR" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{RED}"/></marker>
    <marker id="arC" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{CYAN}"/></marker>
  </defs>
</svg>
"""


# ---------------------------------------------------------------- 小图标
def bat(cx, cy, s=1.0, fill=INK):
    d = ("M0,0 Q-20,-18 -42,-10 Q-34,-2 -36,8 Q-24,2 -18,10 Q-10,2 0,6 "
         "Q10,2 18,10 Q24,2 36,8 Q34,-2 42,-10 Q20,-18 0,0 Z")
    return (f'<g transform="translate({f(cx)},{f(cy)}) scale({s})">'
            f'<path d="{d}" fill="{fill}"/><ellipse cx="0" cy="-2" rx="6" ry="9" fill="{fill}"/>'
            f'<path d="M-4,-9 L-6,-17 L-1,-11 M4,-9 L6,-17 L1,-11" fill="{fill}" stroke="{fill}" stroke-width="2"/></g>')


def moth(cx, cy, fill=MUTED):
    return (f'<g transform="translate({f(cx)},{f(cy)})"><ellipse cx="-7" cy="-4" rx="8" ry="6" fill="{fill}" opacity="0.7"/>'
            f'<ellipse cx="7" cy="-4" rx="8" ry="6" fill="{fill}" opacity="0.7"/><ellipse cx="0" cy="0" rx="2.5" ry="8" fill="{INK}"/></g>')


def phone(x, y, w=18, color=BLUE_D):
    h = w * 1.8
    return R(x - w / 2, y - h / 2, w, h, color, rx=3) + R(x - w / 2 + 2.5, y - h / 2 + 4, w - 5, h - 9, "#bfdbfe", rx=1.5)


def anchor_box(x, y, color=BLUE):
    return R(x - 11, y - 8, 22, 16, color, rx=3) + L(x, y - 8, x, y - 17, color, 2.5) + C(x, y - 19, 3, color)


def fish_tank(x, y, w, h):
    out = [R(x, y, w, h, "url(#waterG)", CYAN_D, rx=3, width=2)]
    out.append(P(f"M{x + w * .25},{y + h * .45} q8,-7 16,0 q-8,7 -16,0 m16,0 l6,-5 v10 z", CYAN_D, 1.5, "#fef3c7"))
    out.append(P(f"M{x + w * .5},{y + h * .72} q7,-6 14,0 q-7,6 -14,0 m14,0 l5,-4 v8 z", CYAN_D, 1.5, "#fef3c7"))
    for i in range(3):
        out.append(C(x + w * .75, y + h * (.2 + .12 * i), 2 + i * .6, "none", "#ecfeff", 1.2))
    return "".join(out)


def fan(cx, cy, r=18, color=METAL):
    out = [C(cx, cy, r, "none", color, 2)]
    for a in (0, 120, 240):
        x0, y0 = pt(cx, cy, r * .85, a)
        x1, y1 = pt(cx, cy, r * .85, a + 50)
        out.append(P(f"M{f(cx)},{f(cy)} Q{f(x0)},{f(y0)} {f(x1)},{f(y1)} Z", color, 1, color))
    out.append(C(cx, cy, 3, INK))
    return "".join(out)


def satellite(x, y):
    return (R(x - 6, y - 6, 12, 12, METAL_D, rx=2) + R(x - 26, y - 4, 18, 8, BLUE, rx=1) + R(x + 8, y - 4, 18, 8, BLUE, rx=1)
            + L(x, y + 6, x, y + 12, METAL_D, 2) + C(x, y + 14, 3, METAL_D))


def camera(x, y, color=INK):
    return R(x - 15, y - 10, 30, 20, color, rx=4) + C(x, y, 6.5, "#93c5fd", "#fff", 2) + R(x - 6, y - 14, 12, 5, color, rx=1)


def pir(x, y):
    return P(f"M{x - 13},{y} A13,13 0 0 1 {x + 13},{y} Z", METAL_D, 1, "#f8fafc") + R(x - 16, y, 32, 6, METAL_D, rx=2)


def router(x, y):
    return (L(x - 10, y - 4, x - 15, y - 18, BLUE_D, 2.5) + L(x + 10, y - 4, x + 15, y - 18, BLUE_D, 2.5)
            + R(x - 20, y - 6, 40, 14, BLUE, rx=4) + C(x - 11, y + 1, 1.8, "#bbf7d0") + C(x - 5, y + 1, 1.8, "#bbf7d0"))


# ---------------------------------------------------------------- 封面
def fig_cover():
    b = []
    b.append(panel(8, 8, 322, 200, "蝙蝠：叫一声，听回声", INK))
    b.append(bat(62, 112, 0.9))
    b.append(waves(62, 112, -28, 28, [40, 62, 84, 106, 128], MUTED, 2))
    b.append(moth(262, 112))
    b.append(waves(262, 112, 160, 200, [30, 52, 74, 96], MUTED, 1.6, dash=True))
    b.append(TL(24, 180, ["回声回来得越晚，虫子越远；", "左右耳朵听到的先后，告诉它虫子在哪边"], 11, MUTED))
    b.append(panel(350, 8, 322, 200, "LD2450：发一束看不见的电磁波", ORANGE_D))
    b.append(radar(400, 112, 42))
    b.append(waves(400, 112, -28, 28, [40, 62, 84, 106, 128], ORANGE, 2))
    b.append(person(610, 152, 84, INK))
    b.append(waves(596, 112, 160, 200, [30, 52, 74, 96], ORANGE, 1.6, dash=True))
    b.append(TL(366, 180, ["原理一样，只是把“声音”换成了“电磁波”；", "电磁波看不见、跑得极快，碰到人也会弹回来"], 11, MUTED))
    return svg(680, 216, b, "蝙蝠回声定位和雷达的类比")


# ---------------------------------------------------------------- 第 1 章
def fig_wavelength():
    """按真实比例画出四种波长：380 px = 25 cm。"""
    b = []
    x0, W = 196, 380
    px_cm = W / 25
    rows = [
        ("WiFi / 蓝牙", "2.4 GHz", 12.5, "12.5 cm", "≈ 一部手机长", BLUE, "分米波"),
        ("LD2450", "24 GHz", 1.25, "1.25 cm", "≈ 一个指甲盖", ORANGE, "厘米波"),
        ("LD6004", "60 GHz", 0.5, "5 mm", "≈ 一粒米", PURPLE, "毫米波"),
        ("激光雷达", "红外光", None, "0.0009 mm", "比头发丝细一百倍", GREEN, "光"),
    ]
    for i, (name, freq, wl, wl_s, obj, color, band) in enumerate(rows):
        y = 44 + i * 62
        b.append(T(14, y - 4, name, 14, color, weight="bold"))
        b.append(T(14, y + 15, f"{freq} · {obj}", 11, MUTED))
        b.append(chip(x0 - 72, y - 18, band, color, 11))
        if wl and wl >= 1:
            b.append(P(sine(x0, y, W, wl * px_cm, 13), color, 2.2))
            # 标一个波长
            xa, xb = x0 + wl * px_cm * 0.25, x0 + wl * px_cm * 1.25
            b.append(L(xa, y - 21, xb, y - 21, color, 1.3, 'marker-start="url(#arM)" marker-end="url(#arM)"'))
        elif wl:
            b.append(P(sine(x0, y, W, wl * px_cm, 13), color, 1.6))
        else:
            b.append(R(x0, y - 13, W, 26, GREEN_L, rx=3) + P(sine(x0, y, W, 1.2, 12, 0.25), GREEN, 0.6, extra='opacity="0.8"'))
            b.append(T(x0 + W / 2, y + 5, "密到画不出来", 12, GREEN_D, "middle", "bold", halo=True))
        b.append(T(x0 + W + 10, y + 5, wl_s, 13, color, weight="bold"))
    # 尺子
    yr = 44 + 4 * 62 - 16
    b.append(L(x0, yr, x0 + W, yr, INK, 1.5))
    for c in range(26):
        h = 8 if c % 5 == 0 else 4
        b.append(L(x0 + c * px_cm, yr, x0 + c * px_cm, yr + h, INK, 1))
        if c % 5 == 0:
            b.append(T(x0 + c * px_cm, yr + 20, f"{c} cm", 10.5, MUTED, "middle"))
    b.append(T(x0 - 8, yr + 4, "真实比例：", 11, MUTED, "end"))
    return svg(680, yr + 28, b, "WiFi、LD2450、LD6004、激光的波长按真实比例对比")


def fig_chirp():
    b = []
    # 左：场景
    b.append(panel(8, 8, 300, 226, "近处的人和远处的人", INK))
    for j, (dist, col, lab) in enumerate([(70, ORANGE, "近：2 米"), (200, RED, "远：5 米")]):
        y = 78 + j * 92
        b.append(radar(40, y - 20, 34))
        b.append(person(64 + dist, y + 10, 58, INK))
        b.append(arrow(62, y - 30, 50 + dist, y - 30, col, 2))
        b.append(arrow(50 + dist, y - 14, 62, y - 14, col, 2, dash=True))
        b.append(T(68, y + 6, lab, 12, col, weight="bold"))
    b.append(T(18, 226, "实线：发出去　虚线：弹回来", 10.5, MUTED))
    # 右：音调-时间图
    X0, Y0, X1, Y1 = 380, 200, 660, 40
    b.append(panel(320, 8, 352, 226, "它发的是一段“越来越尖”的滑音", INK))
    b.append(arrow(X0, Y0, X1 + 4, Y0, INK, 1.5))
    b.append(arrow(X0, Y0, X0, Y1 - 6, INK, 1.5))
    b.append(T(X1, Y0 + 18, "时间 →", 11, MUTED, "end"))
    b.append(T(X0 - 6, Y1 + 4, "音调", 11, MUTED, "end"))
    b.append(T(X0 - 6, Y1 + 18, "高", 10, MUTED, "end"))
    b.append(T(X0 - 6, Y0 - 4, "低", 10, MUTED, "end"))

    def ramp(dx, col, width, dash=""):
        x_a, x_b = X0 + 10 + dx, X0 + 200 + dx
        return P(f"M{f(x_a)},{f(Y0 - 10)} L{f(x_b)},{f(Y1 + 14)}", col, width, extra=dash)

    b.append(ramp(0, INK, 3))
    b.append(ramp(18, ORANGE, 2.5, 'stroke-dasharray="6 4"'))
    b.append(ramp(46, RED, 2.5, 'stroke-dasharray="6 4"'))
    slope = (Y0 - 10 - (Y1 + 14)) / 190

    def yat(x, dx):
        return Y0 - 10 - (x - (X0 + 10 + dx)) * slope

    xs = 540
    y_e, y_n, y_f = yat(xs, 0), yat(xs, 18), yat(xs, 46)
    b.append(L(xs, Y1 + 4, xs, Y0, LINE, 1, 'stroke-dasharray="2 3"'))
    def bracket(xb, ya, yb, col):
        return (L(xb, ya, xb, yb, col, 2.5) + L(xb - 4, ya, xb + 4, ya, col, 2.5) + L(xb - 4, yb, xb + 4, yb, col, 2.5))

    b.append(C(xs, y_e, 3.5, INK))
    b.append(bracket(xs + 10, y_e, y_n, ORANGE))
    b.append(bracket(xs + 24, y_e, y_f, RED))
    b.append(L(xs, y_e, xs + 28, y_e, LINE, 1, 'stroke-dasharray="2 2"'))
    b.append(T(xs + 34, y_n + 4, "差一点 → 近", 11.5, ORANGE_D, weight="bold", halo=True))
    b.append(T(xs + 34, y_f + 4, "差得多 → 远", 11.5, RED, weight="bold", halo=True))
    b.append(L(X0 + 150, Y0 - 44, X0 + 170, Y0 - 44, INK, 3))
    b.append(T(X0 + 176, Y0 - 40, "正在发的", 10.5, INK))
    b.append(L(X0 + 150, Y0 - 26, X0 + 170, Y0 - 26, ORANGE, 2.5, 'stroke-dasharray="6 4"'))
    b.append(T(X0 + 176, Y0 - 22, "近处 / 远处的回声", 10.5, MUTED))
    return svg(680, 242, b, "滑音测距：回声和正在发的音调差越大，人越远")


def fig_direction():
    b = []
    th = math.radians(38)
    u = (-math.sin(th), -math.cos(th))
    A, B = (250, 200), (320, 200)
    mid = ((A[0] + B[0]) / 2, (A[1] + B[1]) / 2)
    src = (mid[0] + 175 * u[0], mid[1] + 175 * u[1])
    b.append(person(src[0], src[1] + 30, 60, INK))
    # 波前（垂直于传播方向的线）
    perp = (math.cos(th), -math.sin(th))
    for k in range(0, 5):
        s = 18 + k * 26
        c = (A[0] + s * u[0], A[1] + s * u[1])
        c = (c[0] + 36 * perp[0], c[1] + 36 * perp[1])
        b.append(L(c[0] - 70 * perp[0], c[1] - 70 * perp[1], c[0] + 70 * perp[0], c[1] + 70 * perp[1], ORANGE, 2, 'opacity="0.55"'))
    # 两条到达线
    for p in (A, B):
        b.append(arrow(p[0] + 130 * u[0], p[1] + 130 * u[1], p[0] + 8 * u[0], p[1] + 8 * u[1], ORANGE_D, 1.8))
    # 多走的一段
    s = (B[0] - A[0]) * math.sin(th)
    q = (B[0] + s * u[0], B[1] + s * u[1])
    b.append(L(q[0], q[1], B[0], B[1], RED, 4.5))
    b.append(L(A[0], A[1], q[0], q[1], RED, 1.2, 'stroke-dasharray="3 3"'))
    b.append(T(q[0] + 10, q[1] + 2, "右边要多走这一小段", 11.5, RED, weight="bold", halo=True))
    # 天线
    b.append(R(A[0] - 40, A[1] + 4, 150, 26, "#7c2d12", rx=5))
    for p, lab in ((A, "接收 1"), (B, "接收 2")):
        b.append(R(p[0] - 7, p[1] - 6, 14, 18, "#fde68a", rx=2))
        b.append(T(p[0], p[1] + 42, lab, 11, MUTED, "middle"))
    b.append(T(A[0] - 30, A[1] + 22, "LD2450", 10, "#fde68a", weight="bold"))
    # 右侧说明
    x = 430
    b.append(panel(x, 14, 242, 216, "就像人的两只耳朵", INK))
    b.append(TL(x + 12, 58, ["人从左前方来，信号先到“左耳”，",
                             "稍晚一点点才到“右耳”。",
                             "",
                             "先到哪边 → 人在哪一边",
                             "早多少 → 偏多少度"], 11.5, INK))
    b.append(L(x + 12, 150, x + 230, 150, "#e2e8f0", 1))
    b.append(TL(x + 12, 172, ["LD2450 只有一排（2 根）：只分左右，",
                              "所以给的是平面坐标 x、y。",
                              "天线排成横竖两排，才能再分上下。"], 11, MUTED))
    return svg(680, 250, b, "两根接收天线靠信号到达的先后判断方向")


def mini_room(x, y, w, h, title, step_color=INK):
    return R(x, y, w, h, "#ffffff", "#94a3b8", rx=6, width=2) + T(x + w / 2, y + h + 18, title, 11.5, step_color, "middle", "bold")


def fig_motion():
    b = []
    W, H = 196, 150
    xs = [12, 242, 472]
    titles = ["① 收到的回声：墙、家具、人全都有", "② 减掉“没在动”的：只剩走动的人", "③ 人一动不动太久：也被减掉"]
    for k, x in enumerate(xs):
        y = 14
        b.append(mini_room(x, y, W, H, titles[k], ORANGE_D if k == 1 else (RED if k == 2 else INK)))
        rx, ry = x + W / 2, y + H - 4
        b.append(radar(rx, ry - 6, 30))
        sofa = R(x + 14, y + 16, 64, 26, "#cbd5e1" if k else "#94a3b8", rx=6)
        table = C(x + 150, y + 46, 18, "#cbd5e1" if k else "#94a3b8")
        plant = C(x + 26, y + 104, 10, "#86efac" if k == 0 else "#dcfce7")
        if k:
            sofa = sofa.replace('fill="#cbd5e1"', 'fill="#f1f5f9" stroke-dasharray="4 3" stroke="#cbd5e1"')
            table = table.replace('fill="#cbd5e1"', 'fill="#f1f5f9" stroke="#cbd5e1" stroke-dasharray="4 3"')
        b += [sofa, table, plant]
        if k == 0:
            for (ex, ey) in [(x + 46, y + 44), (x + 150, y + 66), (x + 26, y + 116), (x + 6, y + 70), (x + W - 6, y + 90),
                             (x + W / 2, y + 4), (x + 118, y + 92)]:
                b.append(C(ex, ey, 4.5, ORANGE, extra='opacity="0.75"'))
            b.append(C(x + 118, y + 92, 9, INK))
            b.append(arrow(x + 118, y + 92, x + 92, y + 80, INK, 1.6))
        elif k == 1:
            b.append(dot_target(x + 118, y + 92))
            b.append(arrow(x + 112, y + 89, x + 86, y + 77, ORANGE, 2))
            b.append(T(x + 126, y + 116, "在走", 11, ORANGE_D, weight="bold"))
        else:
            b.append(C(x + 118, y + 92, 9, "none", RED, 2, 'stroke-dasharray="3 3"'))
            b.append(T(x + 118, y + 97, "?", 12, RED, "middle", "bold"))
            b.append(T(x + 132, y + 118, "站着不动", 11, RED, weight="bold"))
        if k < 2:
            b.append(arrow(x + W + 6, y + H / 2, x + W + 28, y + H / 2, MUTED, 2))
    return svg(680, 190, b, "雷达把不动的东西当背景减掉，只留下在动的人")


def fig_output():
    b = []
    cx, cy, R0 = 400, 238, 210
    b.append(P(wedge(cx, cy, R0, -150, -30), "none", 0, "#fff7ed"))
    for r, lab in ((70, "2 m"), (140, "4 m"), (210, "6 m")):
        b.append(P(arc(cx, cy, r, -150, -30), "#fdba74", 1, extra='stroke-dasharray="3 4"'))
        x, y = pt(cx, cy, r, -30)
        b.append(T(x + 6, y + 4, lab, 10, ORANGE_D))
    for a in (-150, -30):
        x, y = pt(cx, cy, R0, a)
        b.append(L(cx, cy, x, y, "#fdba74", 1.2))
    b.append(T(cx - 150, cy - 6, "左 60°", 10, ORANGE_D))
    b.append(T(cx + 118, cy - 6, "右 60°", 10, ORANGE_D))
    b.append(radar(cx, cy - 4, 30))
    random.seed(4)
    targets = [((-1.4, 2.0), (0.5, 0.15), "1"), ((0.4, 3.7), (-0.25, 0.35), "2"), ((1.9, 2.5), (0.0, -0.4), "3")]
    s = R0 / 6
    for (tx, ty), (vx, vy), lab in targets:
        X, Y = cx + tx * s, cy - ty * s
        for i in range(1, 6):
            b.append(C(X - vx * s * i * 0.35, Y + vy * s * i * 0.35, 3, ORANGE, extra=f'opacity="{0.55 - i * 0.09:.2f}"'))
        b.append(dot_target(X, Y))
        b.append(T(X, Y + 4, lab, 9.5, "#fff", "middle", "bold"))
    b.append(T(cx - 1.4 * s + 4, cy - 2.0 * s + 30, "① 左 1.4 m、前 2.0 m、每秒 0.5 m", 10.5, ORANGE_D, "middle", halo=True))
    # 左侧说明
    b.append(panel(8, 10, 200, 214, "它最后只告诉你这些", INK))
    b.append(TL(20, 52, ["每个人一个点：", "· 左右多远（x）", "· 前方多远（y）", "· 走多快、往哪走", "",
                         "最多同时 3 个人", "每秒更新约 10 次", "看到 6 米远，左右各 60°"], 11.5, INK))
    return svg(680, 248, b, "LD2450 的输出：俯视扇形里最多三个点")


# ---------------------------------------------------------------- 第 2 章
def fig_materials():
    b = []
    mats = [
        ("布 / 塑料", "几乎不挡", 9, "#e0e7ff", None),
        ("木板 / 石膏板", "能穿过", 7, "#fde68a", None),
        ("普通玻璃", "能穿过", 6, "#e0f2fe", None),
        ("砖墙", "弱很多", 3, "url(#brick)", None),
        ("厚混凝土墙", "基本过不去", 1, "url(#concrete)", None),
        ("一层水", "吸掉+弹回", 0, "url(#waterG)", "water"),
        ("金属", "全弹回来", 0, "#94a3b8", "metal"),
    ]
    cw = 94
    b.append(radar(30, 22, 30))
    b.append(T(52, 27, "雷达波从上往下照，看看穿过去还剩多少（示意）", 12, MUTED))
    for i, (name, verdict, wout, fill, kind) in enumerate(mats):
        x = 16 + i * cw + cw / 2
        b.append(L(x, 50, x, 92, ORANGE, 9, 'opacity="0.85"'))
        b.append(P(f"M{x - 9},88 L{x},100 L{x + 9},88 Z", "none", 0, ORANGE))
        b.append(R(x - 38, 102, 76, 30, fill, "#94a3b8", rx=3, width=1))
        if wout:
            b.append(L(x, 136, x, 182, ORANGE, wout, f'opacity="{0.35 + wout / 15:.2f}"'))
            b.append(P(f"M{x - wout - 3},178 L{x},{190} L{x + wout + 3},178 Z", "none", 0, ORANGE))
        if kind == "metal":
            b.append(P(f"M{x + 6},100 Q{x + 30},80 {x + 26},54", ORANGE, 6, extra='marker-end="url(#arO)"'))
            b.append(bad(x, 160))
        if kind == "water":
            b.append(P(f"M{x + 6},100 Q{x + 28},84 {x + 24},64", ORANGE, 3.5, extra='marker-end="url(#arO)"'))
            b.append(bad(x, 160))
        if wout == 1:
            b.append(maybe(x + 22, 160, 9))
        b.append(T(x, 212, name, 12, INK, "middle", "bold"))
        col = GREEN_D if wout >= 6 else ("#b45309" if wout >= 1 else RED)
        b.append(T(x, 230, verdict, 11.5, col, "middle"))
    return svg(680, 240, b, "雷达波穿过不同材料后剩下多少")


def fig_water():
    b = []
    W = 160
    for k in range(4):
        b.append(panel(8 + k * 168, 8, W, 214))
    # (a) 人是一袋水
    x = 8
    b.append(T(x + 10, 27, "人体 ≈ 一袋水", 12.5, CYAN_D, weight="bold"))
    b.append(person(x + 104, 160, 110, CYAN_L, stroke=CYAN_D, stroke_width=1.2))
    b.append(T(x + 104, 102, "水", 16, CYAN_D, "middle", "bold"))
    b.append(radar(x + 24, 96, 26))
    b.append(arrow(x + 38, 90, x + 80, 90, ORANGE, 2.5))
    b.append(arrow(x + 82, 102, x + 40, 102, ORANGE, 2.5, dash=True))
    b.append(TL(x + 10, 184, ["回声很强 → 人很好认", "但只照到皮肤表面"], 11, INK))
    # (b) 鱼缸
    x = 176
    b.append(T(x + 10, 27, "鱼缸挡在中间", 12.5, CYAN_D, weight="bold"))
    b.append(radar(x + 22, 96, 26))
    b.append(arrow(x + 36, 96, x + 60, 96, ORANGE, 3))
    b.append(fish_tank(x + 62, 62, 40, 70))
    b.append(person(x + 132, 140, 76, FAINT))
    b.append(bad(x + 132, 74, 10))
    b.append(TL(x + 10, 184, ["后面的人完全看不见", "（水几毫米就吃光了）"], 11, INK))
    # (c) 雷达表面挂水/结露
    x = 344
    b.append(T(x + 10, 27, "雷达表面挂水、结露", 12.5, CYAN_D, weight="bold"))
    b.append(radar(x + 40, 96, 44))
    random.seed(7)
    for _ in range(14):
        dx, dy = random.uniform(-20, 22), random.uniform(-14, 14)
        b.append(f'<ellipse cx="{f(x + 40 + dx)}" cy="{f(96 + dy)}" rx="2.6" ry="3.4" fill="#a5f3fc" stroke="{CYAN_D}" stroke-width="0.8"/>')
    b.append(waves(x + 40, 96, -25, 25, [34, 46], ORANGE, 2, opacity=0.5))
    b.append(waves(x + 40, 96, -25, 25, [58, 70], ORANGE, 1.4, opacity=0.18))
    b.append(TL(x + 10, 184, ["一层水膜 = 戴了副脏眼镜", "浴室、户外、冷凝要注意"], 11, INK))
    # (d) 晃动的水
    x = 512
    b.append(T(x + 10, 27, "流动、晃动的水", 12.5, CYAN_D, weight="bold"))
    b.append(R(x + 104, 44, 30, 8, METAL, rx=3))
    for i in range(6):
        xx = x + 108 + i * 4.5
        b.append(L(xx, 56, xx - 4 + i * 1.2, 140, CYAN, 1.6, 'stroke-dasharray="7 5"'))
    b.append(dot_target(x + 118, 112, ORANGE, 6))
    b.append(T(x + 118, 158, "“有人在动！”", 11, ORANGE_D, "middle", "bold"))
    b.append(radar(x + 26, 120, 26))
    b.append(arrow(x + 40, 116, x + 92, 112, ORANGE, 2))
    b.append(TL(x + 10, 184, ["淋浴、喷泉、雨、鱼缸气泡", "都可能变成“假人”"], 11, INK))
    return svg(680, 230, b, "水对雷达的四种影响")


def fig_water_depth():
    b = []
    rows = [("WiFi 2.4 GHz", 17.1, BLUE), ("LD2450 24 GHz", 0.36, ORANGE), ("LD6004 60 GHz", 0.18, PURPLE)]
    x0, scale = 150, 400 / 17.1
    b.append(T(10, 20, "雷达波钻进水里，钻多深能量就只剩约 1/3？（常温水，估算）", 12, INK, weight="bold"))
    for i, (name, d, col) in enumerate(rows):
        y = 50 + i * 36
        b.append(T(x0 - 10, y + 5, name, 12, col, "end", "bold"))
        b.append(R(x0, y - 10, 400, 20, "#ecfeff", "#a5f3fc", rx=3, width=1))
        b.append(R(x0, y - 10, max(d * scale, 2.5), 20, col, rx=2))
        if d > 5:
            b.append(T(x0 + 10, y + 5, f"{d:.0f} mm（约一根手指粗）", 12, "#ffffff", weight="bold"))
        else:
            b.append(T(x0 + max(d * scale, 2.5) + 8, y + 5, f"{d:.1f} mm", 12, col, weight="bold"))
    b.append(T(x0 + 70, 50 + 1 * 36 + 5, "← 比 4 张 A4 纸叠起来还薄", 11, MUTED))
    b.append(T(x0 + 60, 50 + 2 * 36 + 5, "← 大约 2 张 A4 纸", 11, MUTED))
    b.append(T(10, 168, "另外：碰到水面时，大约一半的能量直接被弹回来。所以“人”看得很清楚，“水后面”什么都看不到。", 11, MUTED))
    return svg(680, 178, b, "不同频率在水中的穿透深度对比")


def fig_metal():
    b = []
    W = 216
    for k in range(3):
        b.append(panel(8 + k * 224, 8, W, 222))
    # (a) 金属挡住
    x = 8
    b.append(T(x + 10, 27, "① 金属后面是盲区", 12.5, METAL_D, weight="bold"))
    b.append(radar(x + 28, 110, 28))
    b.append(P(f"M{x + 104},70 L{x + 206},40 L{x + 206},180 L{x + 104},150 Z", "none", 0, "url(#hatch)"))
    b.append(R(x + 98, 64, 8, 92, METAL, rx=2))
    b.append(person(x + 166, 150, 64, FAINT))
    b.append(arrow(x + 44, 100, x + 94, 92, ORANGE, 2.5))
    b.append(arrow(x + 94, 118, x + 46, 124, ORANGE, 2.5, dash=True))
    b.append(T(x + 160, 172, "看不见", 11.5, RED, "middle", "bold"))
    b.append(TL(x + 10, 196, ["铁门、铁皮柜、冰箱、电梯、", "金属外壳都会挡死"], 11, INK))
    # (b) 镜子假人（俯视）
    x = 232
    b.append(T(x + 10, 27, "② 金属当镜子，变出假人", 12.5, METAL_D, weight="bold"))
    wall_x = x + 150
    b.append(R(wall_x, 40, 8, 140, METAL, rx=2))
    b.append(T(wall_x + 4, 192, "铁柜", 10.5, METAL_D, "middle"))
    rad = (x + 30, 160)
    real = (x + 110, 70)
    ghost = (2 * wall_x - real[0], real[1])
    b.append(radar(rad[0], rad[1], 28))
    # 反射点：雷达 -> 墙 -> 人
    t = (wall_x - rad[0]) / (ghost[0] - rad[0])
    hit = (wall_x, rad[1] + t * (ghost[1] - rad[1]))
    b.append(L(rad[0], rad[1] - 8, hit[0], hit[1], ORANGE, 2))
    b.append(arrow(hit[0], hit[1], real[0] + 8, real[1] + 6, ORANGE, 2))
    b.append(L(hit[0], hit[1], ghost[0], ghost[1], ORANGE, 1.4, 'stroke-dasharray="4 4" opacity="0.6"'))
    b.append(dot_target(real[0], real[1], ORANGE, 7))
    b.append(T(real[0], real[1] - 16, "真人", 11, ORANGE_D, "middle", "bold"))
    b.append(C(ghost[0], ghost[1], 8, "none", ORANGE, 2, 'stroke-dasharray="3 3"'))
    b.append(T(ghost[0] - 2, ghost[1] - 16, "假人", 11, RED, "middle", "bold"))
    b.append(TL(x + 10, 206, ["雷达以为柜子后面也有个人"], 11, INK))
    # (c) 网眼
    x = 456
    b.append(T(x + 10, 27, "③ 金属网：看孔有多大", 12.5, METAL_D, weight="bold"))
    gx, gy = x + 104, 40
    b.append(P(sine(x + 14, gy + 26, 86, 20, 8), ORANGE, 2.2))
    b.append(R(gx, gy, 30, 52, "#fff", METAL, rx=2, width=1))
    for i in range(1, 7):
        b.append(L(gx, gy + i * 7.4, gx + 30, gy + i * 7.4, METAL, 1.2))
    for i in range(1, 4):
        b.append(L(gx + i * 7.5, gy, gx + i * 7.5, gy + 52, METAL, 1.2))
    b.append(bad(gx + 58, gy + 26, 10))
    b.append(T(x + 14, gy + 70, "孔比波长小 → 像墙一样挡住", 11, INK, weight="bold"))
    b.append(T(x + 14, gy + 85, "纱窗、微波炉门上的小孔网", 10.5, MUTED))
    b.append(L(x + 12, 136, x + W - 12, 136, "#e2e8f0", 1))
    gy2 = 166
    b.append(T(x + 110, 152, "钢筋", 10.5, METAL_D, "middle"))
    for i in range(3):
        b.append(C(x + 110, gy2 - 8 + i * 13, 3.2, METAL_D))
    b.append(P(sine(x + 14, gy2 + 5, 98, 20, 8), ORANGE, 2.2))
    b.append(P(sine(x + 124, gy2 + 5, 80, 20, 5), ORANGE, 1.6, extra='opacity="0.6"'))
    b.append(T(x + 14, gy2 + 40, "孔比波长大（钢筋隔 10–20 cm）", 11, INK, weight="bold"))
    b.append(T(x + 14, gy2 + 55, "→ 大部分漏过去，但会被打散", 10.5, MUTED))
    return svg(680, 238, b, "金属的三种影响：挡住、镜像假目标、网眼")


def fig_walls():
    b = []
    walls = [
        ("石膏板 / 木板隔墙", 10, "#fde68a", None, "清楚", GREEN_D, 7),
        ("砖墙", 26, "url(#brick)", None, "时有时无", "#b45309", 3),
        ("钢筋混凝土墙", 38, "url(#concrete)", "rebar", "基本看不到", RED, 1),
    ]
    W = 216
    for k, (name, thick, fill, kind, verdict, col, w) in enumerate(walls):
        x = 8 + k * 224
        b.append(panel(x, 8, W, 166))
        b.append(T(x + 10, 27, name, 12.5, INK, weight="bold"))
        b.append(radar(x + 26, 98, 28))
        wx = x + 100
        b.append(R(wx, 44, thick, 104, fill, "#78716c", rx=2, width=1))
        if kind:
            for i in range(5):
                b.append(C(wx + thick * 0.3, 56 + i * 20, 2.8, METAL_D))
                b.append(C(wx + thick * 0.72, 66 + i * 20, 2.8, METAL_D))
        b.append(L(x + 42, 98, wx - 4, 98, ORANGE, 7, 'opacity="0.85"'))
        b.append(L(wx + thick + 4, 98, x + 160, 98, ORANGE, w, f'opacity="{0.3 + w / 12:.2f}"'))
        if kind:
            for dy in (-22, 18):
                b.append(P(f"M{wx - 2},98 Q{wx - 22},{98 + dy} {x + 54},{98 + dy * 1.6}", ORANGE, 1.4, extra='opacity="0.6" stroke-dasharray="3 3"'))
        b.append(person(x + 182, 136, 66, ORANGE if w >= 6 else (ORANGE_L if w >= 3 else FAINT)))
        b.append(T(x + W / 2, 166, f"墙后的人：{verdict}", 12, col, "middle", "bold"))
    return svg(680, 180, b, "隔墙材质决定能不能看到墙后的人")


def card(x, y, w, h, title, line1, color=INK):
    return (R(x, y, w, h, "#f8fafc", "#e2e8f0", rx=10, width=1)
            + T(x + 10, y + h - 30, title, 12.5, color, weight="bold")
            + T(x + 10, y + h - 12, line1, 11, MUTED))


def fig_failures():
    b = []
    W, H = 216, 132
    pos = [(8 + c * 224, 8 + r * 140) for r in range(2) for c in range(3)]
    # 1 风扇
    x, y = pos[0]
    b.append(card(x, y, W, H, "风扇、空调叶片", "转动的东西 → 假人", RED))
    b.append(radar(x + 30, y + 46, 26))
    b.append(waves(x + 30, y + 46, -20, 20, [26, 40], ORANGE, 1.6))
    b.append(fan(x + 130, y + 46, 20))
    b.append(dot_target(x + 168, y + 30, ORANGE, 5))
    # 2 窗帘
    x, y = pos[1]
    b.append(card(x, y, W, H, "被风吹动的窗帘、门、绿植", "晃动的东西 → 假人", RED))
    b.append(radar(x + 30, y + 46, 26))
    b.append(P(f"M{x + 110},{y + 14} q8,14 0,28 q-8,14 0,28 q8,14 0,22", "#a78bfa", 7))
    b.append(P(f"M{x + 128},{y + 14} q8,14 0,28 q-8,14 0,28 q8,14 0,22", "#c4b5fd", 7))
    b.append(arrow(x + 146, y + 46, x + 172, y + 46, MUTED, 1.6))
    b.append(dot_target(x + 186, y + 32, ORANGE, 5))
    # 3 站着不动
    x, y = pos[2]
    b.append(card(x, y, W, H, "人长时间一动不动", "会“消失”（LD2450 的老问题）", RED))
    b.append(radar(x + 30, y + 46, 26))
    b.append(person(x + 140, y + 84, 70, FAINT))
    b.append(T(x + 140, y + 30, "?", 22, RED, "middle", "bold"))
    # 4 两人靠太近
    x, y = pos[3]
    b.append(card(x, y, W, H, "两个人靠得太近", "并成 1 个点（约要隔 1 米）", RED))
    b.append(radar(x + 30, y + 46, 26))
    b.append(person(x + 128, y + 84, 64, INK))
    b.append(person(x + 150, y + 84, 64, "#475569"))
    b.append(dot_target(x + 192, y + 44, ORANGE, 6))
    b.append(T(x + 192, y + 68, "×1", 12, ORANGE_D, "middle", "bold"))
    # 5 两台雷达对着
    x, y = pos[4]
    b.append(card(x, y, W, H, "两台雷达面对面", "互相“喊话”，互相干扰", RED))
    b.append(radar(x + 34, y + 46, 26))
    b.append(radar(x + 182, y + 46, 26))
    b.append(waves(x + 34, y + 46, -18, 18, [24, 40, 56], ORANGE, 1.6))
    b.append(waves(x + 182, y + 46, 162, 198, [24, 40, 56], ORANGE, 1.6))
    b.append(T(x + 108, y + 52, "⚡", 18, RED, "middle"))
    # 6 超出范围
    x, y = pos[5]
    b.append(card(x, y, W, H, "超出范围", "6 米外、侧面 60° 外看不到", RED))
    cx, cy = x + 30, y + 50
    b.append(P(wedge(cx, cy, 118, -21, 21), "none", 0, "#ffedd5"))
    b.append(radar(cx, cy, 24))
    b.append(person(x + 118, y + 80, 50, INK))
    b.append(person(x + 190, y + 80, 50, FAINT))
    b.append(T(x + 118, y + 22, "✓", 14, GREEN_D, "middle", "bold"))
    b.append(T(x + 190, y + 22, "✗", 14, RED, "middle", "bold"))
    return svg(680, 290, b, "六种常见误判情况")


# ---------------------------------------------------------------- 第 3 章
def fig_spectrum():
    b = []
    x0, x1, y = 24, 656, 112

    def X(lam_m):
        return x0 + (0.3 - math.log10(lam_m)) / 6.9 * (x1 - x0)

    b.append(R(x0, y - 12, x1 - x0, 24, "url(#spec)", rx=12))
    b.append(T(x0, y - 66, "← 波越长：越能穿过东西，但看得越粗", 12, "#b45309", weight="bold"))
    b.append(T(x1, y - 66, "波越短：看得越细，但越容易被挡 →", 12, GREEN_D, "end", weight="bold"))
    items = [
        (1.0, "收音机", "约 1 米以上", MUTED, -1),
        (0.125, "WiFi / 蓝牙", "12 cm", BLUE, 1),
        (0.05, "UWB 定位", "约 5 cm", BLUE, -1),
        (0.0125, "LD2450", "1.25 cm", ORANGE, 1),
        (0.005, "LD6004", "5 mm", PURPLE, -1),
        (1e-5, "人体热红外", "（红外感应器靠它）", "#b45309", 1),
        (9e-7, "激光雷达", "近红外光", GREEN, -1),
        (5e-7, "可见光", "（摄像头、眼睛）", INK, 1),
    ]
    for lam, name, sub, col, side in items:
        x = X(lam)
        b.append(C(x, y, 6, col, "#fff", 2))
        if side < 0:
            b.append(L(x, y - 14, x, y - 30, col, 1.2))
            b.append(T(x, y - 46, name, 12, col, "middle", "bold"))
            b.append(T(x, y - 33, sub, 10, MUTED, "middle"))
        else:
            b.append(L(x, y + 14, x, y + 30, col, 1.2))
            b.append(T(x, y + 44, name, 12, col, "middle", "bold"))
            b.append(T(x, y + 58, sub, 10, MUTED, "middle"))
    b.append(T(340, 196, "它们全都是“电磁波”，光也是，只是波长不同。超声波是声音，不在这条线上。", 11, MUTED, "middle"))
    return svg(680, 204, b, "从收音机到可见光的波长谱，标出各种技术的位置")


def fig_tag():
    b = []
    b.append(panel(8, 8, 330, 200, "人身上什么都不用带", ORANGE_D))
    b.append(person(173, 150, 84, INK))
    sensors = [(52, 70, "ld2450"), (296, 70, "lidar"), (60, 150, "cam"), (290, 150, "pir")]
    for sx, sy, kind in sensors:
        if kind in ("ld2450", "lidar"):
            b.append(radar(sx, sy, 30, kind))
        elif kind == "cam":
            b.append(camera(sx, sy))
        else:
            b.append(pir(sx, sy))
        a = math.degrees(math.atan2(105 - sy, 173 - sx))
        b.append(waves(sx, sy, a - 18, a + 18, [26, 40], ORANGE if kind == "ld2450" else (GREEN if kind == "lidar" else MUTED), 1.6))
    b.append(T(173, 196, "雷达、激光雷达、摄像头、红外、超声波、WiFi 感知", 11, MUTED, "middle"))
    b.append(panel(346, 8, 326, 200, "人要带一个“会说话”的东西", BLUE_D))
    b.append(person(500, 150, 84, INK))
    b.append(phone(516, 118, 13))
    for ax, ay in ((380, 60), (640, 60), (640, 160)):
        b.append(anchor_box(ax, ay))
        b.append(L(516, 118, ax, ay, BLUE, 1.6, 'stroke-dasharray="5 4"'))
    b.append(satellite(400, 160))
    b.append(L(516, 118, 400, 160, BLUE, 1.2, 'stroke-dasharray="2 4"'))
    b.append(T(509, 196, "UWB、GPS/北斗、蓝牙信标、WiFi 定位", 11, MUTED, "middle"))
    return svg(680, 216, b, "两大类：不用带设备的和要带设备的")


def fig_24_60():
    b = []
    specs = [
        ("LD2450 · 24 GHz", ORANGE, ORANGE_D, "ld2450", "1 发 2 收（排成一排）", "平面：左右 x、前后 y"),
        ("LD6004 · 60 GHz", PURPLE, PURPLE_D, "ld6004", "2 发 2 收（横竖都有）", "立体：x、y，再加高度 z"),
    ]
    for k, (name, col, dcol, kind, ant, out) in enumerate(specs):
        x = 8 + k * 336
        b.append(panel(x, 8, 328, 262, None))
        b.append(T(x + 12, 30, name, 14, col, weight="bold"))
        b.append(radar(x + 46, 76, 60, kind))
        b.append(TL(x + 90, 70, ["天线：" + ant, "看到的：" + out], 11.5, INK))
        # 输出图
        ox, oy = x + 40, 190
        if k == 0:
            b.append(P(f"M{ox},{oy} L{ox + 150},{oy} L{ox + 200},{oy - 50} L{ox + 50},{oy - 50} Z", "#fdba74", 1.2, "#fff7ed"))
            b.append(dot_target(ox + 110, oy - 25, col, 6))
            b.append(T(ox + 210, oy - 18, "一张平面地图", 11, dcol))
        else:
            b.append(P(f"M{ox},{oy} L{ox + 150},{oy} L{ox + 200},{oy - 50} L{ox + 50},{oy - 50} Z", "#c4b5fd", 1.2, "#f5f3ff"))
            b.append(L(ox + 110, oy - 25, ox + 110, oy - 85, PURPLE, 1.5, 'stroke-dasharray="3 3"'))
            b.append(C(ox + 110, oy - 25, 3, PURPLE))
            b.append(dot_target(ox + 110, oy - 85, col, 6))
            b.append(T(ox + 118, oy - 56, "高度", 10.5, dcol))
            b.append(T(ox + 210, oy - 18, "多了“上下”", 11, dcol))
        # 三条小条
        bars = [("看得细", 0.35 if k == 0 else 0.8), ("穿得透", 0.75 if k == 0 else 0.4), ("怕水", 0.6 if k == 0 else 0.85)]
        for j, (lab, v) in enumerate(bars):
            yy = 212 + j * 18
            b.append(T(x + 12, yy + 4, lab, 11, MUTED))
            b.append(R(x + 64, yy - 5, 150, 9, "#f1f5f9", rx=4))
            b.append(R(x + 64, yy - 5, 150 * v, 9, col, rx=4))
    b.append(T(x + 230, 228, "示意，不是测量值", 9.5, MUTED))
    return svg(680, 278, b, "24 GHz 和 60 GHz 雷达对比")


def person_dots(x, y, h, color, spacing=4.2, clip_id="pc"):
    """在人形里铺满点，模拟激光雷达点云。"""
    w = h / 2
    dots = []
    gx = x - w / 2
    while gx < x + w / 2:
        gy = y - h
        while gy < y:
            dots.append(f'<circle cx="{f(gx)}" cy="{f(gy)}" r="1.25" fill="{color}"/>')
            gy += spacing
        gx += spacing
    tr = f'transform="translate({f(x - w / 2)},{f(y - h)}) scale({f(w / 40)},{f(h / 80)})"'
    shape = (f'<circle cx="20" cy="11" r="9" {tr}/>'
             f'<path d="M7 25 Q20 19 33 25 L35 50 L29 50 L28 78 L21.5 78 L20 54 L18.5 78 L12 78 L11 50 L5 50 Z" {tr}/>')
    return (f'<clipPath id="{clip_id}" clipPathUnits="userSpaceOnUse">{shape}</clipPath>'
            f'<g clip-path="url(#{clip_id})">{"".join(dots)}</g>')


def fig_lidar_radar():
    b = []
    W, H = 328, 150
    cells = [(8, 30), (344, 30), (8, 188), (344, 188)]
    b.append(T(8 + W / 2, 20, "激光雷达", 14, GREEN_D, "middle", "bold"))
    b.append(T(344 + W / 2, 20, "LD2450（24 GHz 雷达）", 14, ORANGE_D, "middle", "bold"))
    for (x, y) in cells:
        b.append(R(x, y, W, H, "#f8fafc", "#e2e8f0", rx=10, width=1))
    # 左上：激光雷达，空旷
    x, y = cells[0]
    b.append(radar(x + 34, y + 72, 34, "lidar"))
    for k in range(-5, 6):
        b.append(L(x + 50, y + 70, x + 190, y + 70 + k * 10, GREEN, 0.6, 'opacity="0.5"'))
    b.append(person_dots(x + 210, y + 128, 104, GREEN_D, 3.6, "pcA"))
    b.append(TL(x + 240, y + 54, ["几千个点", "画出人的", "轮廓"], 11.5, GREEN_D, weight="bold"))
    b.append(T(x + 10, y + H - 10, "空旷处：看得非常细", 11, MUTED))
    # 右上：雷达，空旷
    x, y = cells[1]
    b.append(radar(x + 34, y + 72, 34))
    b.append(waves(x + 34, y + 72, -22, 22, [36, 60, 84, 108, 132], ORANGE, 1.8))
    b.append(person(x + 210, y + 128, 104, "#e2e8f0"))
    b.append(dot_target(x + 210, y + 70, ORANGE, 8))
    b.append(TL(x + 240, y + 54, ["只有 1 个点", "位置 + 速度"], 11.5, ORANGE_D, weight="bold"))
    b.append(T(x + 10, y + H - 10, "空旷处：只知道“这里有个人在动”", 11, MUTED))
    # 左下：激光雷达，隔布帘
    x, y = cells[2]
    b.append(radar(x + 34, y + 72, 34, "lidar"))
    for k in range(-5, 6):
        b.append(L(x + 50, y + 70, x + 150, y + 70 + k * 8, GREEN, 0.6, 'opacity="0.5"'))
    b.append(P(f"M{x + 156},{y + 18} q8,14 0,28 q-8,14 0,28 q8,14 0,28 q-8,14 0,28", "#a78bfa", 6))
    for k in range(-5, 6):
        b.append(C(x + 152, y + 72 + k * 8, 1.6, GREEN_D))
    b.append(person(x + 230, y + 128, 104, FAINT))
    b.append(bad(x + 230, y + 30, 10))
    b.append(T(x + 10, y + H - 10, "隔一层布帘 / 浓烟 / 大雾：被挡住", 11, MUTED))
    # 右下：雷达，隔布帘
    x, y = cells[3]
    b.append(radar(x + 34, y + 72, 34))
    b.append(waves(x + 34, y + 72, -22, 22, [36, 60, 84, 108, 132, 156], ORANGE, 1.8))
    b.append(P(f"M{x + 156},{y + 18} q8,14 0,28 q-8,14 0,28 q8,14 0,28 q-8,14 0,28", "#a78bfa", 6, extra='opacity="0.7"'))
    b.append(person(x + 230, y + 128, 104, "#e2e8f0"))
    b.append(dot_target(x + 230, y + 70, ORANGE, 8))
    b.append(good(x + 230, y + 30, 10))
    b.append(T(x + 10, y + H - 10, "隔一层布帘 / 浓烟 / 黑暗：照样看到", 11, MUTED))
    return svg(680, 346, b, "激光雷达和 LD2450 在空旷处和有遮挡时的对比")


def iso(x, y, z, ox, oy, s=1.0):
    """简单斜二测投影：x 向右，y 向里，z 向上。"""
    return ox + (x + y * 0.55) * s, oy - (z + y * 0.4) * s


def fig_3dscan():
    b = []
    random.seed(11)
    W = 328
    b.append(panel(8, 8, W, 258, "① 3D 扫描（激光雷达 / 深度相机）", GREEN_D))
    b.append(panel(344, 8, W, 258, "② LD2450 盯着房间", ORANGE_D))
    for k, ox in enumerate((40, 376)):
        oy = 214
        RW, RD, RH = 200, 150, 120

        def Pp(x, y, z):
            return iso(x, y, z, ox, oy)

        if k == 0:
            pts = []

            def grid(fn, nu, nv, jit=1.2):
                for a in range(nu + 1):
                    for c in range(nv + 1):
                        pts.append(fn(a / nu, c / nv, random.uniform(-jit, jit)))

            grid(lambda a, c, j: Pp(a * RW + j, c * RD, 0), 26, 18)                       # 地面
            grid(lambda a, c, j: Pp(a * RW + j, RD, c * RH), 26, 15)                      # 后墙
            grid(lambda a, c, j: Pp(0, a * RD + j, c * RH), 18, 15)                       # 左墙
            grid(lambda a, c, j: Pp(20 + a * 90, 104, c * 34 + j * .3), 22, 8, .6)          # 沙发正面
            grid(lambda a, c, j: Pp(20 + a * 90, 104 + c * 30, 34), 22, 7, .6)              # 沙发坐垫
            grid(lambda a, c, j: Pp(20 + a * 90, 134, 34 + c * 30), 22, 7, .6)              # 沙发靠背
            for _ in range(220):                                                         # 圆桌面
                a = random.uniform(0, 2 * math.pi)
                r = 24 * math.sqrt(random.random())
                pts.append(Pp(150 + r * math.cos(a), 48 + r * math.sin(a), 40))
            for zz in range(0, 40, 3):
                pts.append(Pp(150, 48, zz))
            for (px, py) in pts:
                b.append(f'<circle cx="{f(px)}" cy="{f(py)}" r="0.95" fill="{GREEN_D}" opacity="0.8"/>')
            for (lx, ly, lz, lab) in ((65, 104, 46, "沙发"), (150, 48, 50, "桌子"), (110, 150, 104, "墙")):
                tx, ty = Pp(lx, ly, lz)
                b.append(T(tx, ty, lab, 11, GREEN_D, "middle", "bold", halo=True))
            # 手机绕行路径
            path = [Pp(30 + 150 * t, -20 + 20 * math.sin(t * 6), 70) for t in [i / 20 for i in range(21)]]
            b.append(P(path_of(path), GREEN, 1.6, extra='stroke-dasharray="5 4" marker-end="url(#arG)"'))
            px, py = path[-1]
            b.append(phone(px + 12, py + 4, 14, GREEN_D))
            b.append(T(ox - 22, 252, "拿着设备绕一圈，房间每个表面都打满点", 11, MUTED))
        else:
            corners = [Pp(0, 0, 0), Pp(RW, 0, 0), Pp(RW, RD, 0), Pp(0, RD, 0)]
            b.append(P(path_of(corners) + " Z", "#e2e8f0", 1.2, "#fafafa"))
            b.append(P(path_of([Pp(0, RD, 0), Pp(0, RD, RH), Pp(RW, RD, RH), Pp(RW, RD, 0)]), "#e2e8f0", 1.2))
            b.append(P(path_of([Pp(0, 0, 0), Pp(0, 0, RH), Pp(0, RD, RH)]), "#e2e8f0", 1.2))
            sofa = [Pp(20, 110, 0), Pp(110, 110, 0), Pp(110, 110, 34), Pp(20, 110, 34)]
            b.append(P(path_of(sofa) + " Z", "#e2e8f0", 1, "#f8fafc", 'stroke-dasharray="3 3"'))
            rx, ry = Pp(RW / 2, 0, 30)
            b.append(radar(rx, ry, 26))
            trail = [Pp(40 + 12 * i, 40 + 5 * i, 0) for i in range(9)]
            for i, (tx, ty) in enumerate(trail[:-1]):
                b.append(C(tx, ty, 2.6, ORANGE, extra=f'opacity="{0.15 + i * 0.08:.2f}"'))
            b.append(dot_target(*trail[-1], ORANGE, 6))
            b.append(T(trail[-1][0] + 12, trail[-1][1] - 8, "走动的人", 11, ORANGE_D, weight="bold", halo=True))
            b.append(T(ox - 22, 252, "房间本身看不到，只有走动的人（最多 3 个点）", 11, MUTED))
    return svg(680, 274, b, "3D 扫描生成整个房间的点云，LD2450 只给出走动的人")


def fig_uwb():
    b = []
    b.append(panel(8, 8, 330, 230, "UWB：像“点名”", BLUE_D))
    anchors = [(52, 58), (296, 64), (236, 172)]
    tag = (170, 112)
    b.append('<clipPath id="uwbclip"><rect x="8" y="8" width="330" height="230" rx="10"/></clipPath><g clip-path="url(#uwbclip)">')
    for ax, ay in anchors:
        r = math.hypot(tag[0] - ax, tag[1] - ay)
        b.append(C(ax, ay, r, "none", BLUE, 1.2, 'opacity="0.45" stroke-dasharray="5 4"'))
    b.append("</g>")
    b.append(R(8, 8, 330, 230, "none", "#e2e8f0", rx=10, width=1))
    for ax, ay in anchors:
        b.append(anchor_box(ax, ay))
    b.append(phone(tag[0], tag[1], 14))
    b.append(C(tag[0], tag[1], 16, "none", RED, 2))
    b.append(T(tag[0] + 20, tag[1] - 14, "你在这", 11.5, RED, weight="bold", halo=True))
    b.append(R(14, 190, 318, 42, "#ffffff", "#e2e8f0", rx=6, width=1, extra='opacity="0.95"'))
    b.append(T(22, 207, "方块（基站）：“你在哪？”　手机：“我在！”", 11, INK))
    b.append(T(22, 224, "按来回时间算出三段距离，三个圆交在你身上", 10.5, MUTED))
    b.append(panel(346, 8, 326, 230, "UWB + 雷达：一个管“谁”，一个管“在哪”", INK))
    cx, cy = 510, 214
    b.append(P(wedge(cx, cy, 150, -150, -30), "none", 0, "#fff7ed"))
    b.append(radar(cx, cy - 6, 26))
    for (dx, dy, lab, col) in ((-70, -90, "?", ORANGE), (10, -130, "?", ORANGE), (75, -70, "小明", BLUE)):
        b.append(dot_target(cx + dx, cy + dy, col, 7))
        b.append(T(cx + dx, cy + dy - 14, lab, 11.5, col if col == BLUE else ORANGE_D, "middle", "bold", halo=True))
    b.append(phone(cx + 75 + 16, cy - 70 + 2, 10))
    b.append(TL(358, 60, ["雷达：有 3 个人，", "各在哪、怎么走"], 11, ORANGE_D))
    b.append(TL(560, 196, ["UWB：带手机的", "那个是小明"], 11, BLUE_D))
    return svg(680, 246, b, "UWB 用三个基站定位手机，和雷达配合区分身份")


def fig_accuracy():
    b = []
    x0, x1 = 170, 640

    def X(m):
        return x0 + (math.log10(m) + 2.3) / 3.6 * (x1 - x0)  # 5 mm .. 20 m

    rows = [
        ("激光雷达", 0.005, 0.03, GREEN),
        ("超声波", 0.01, 0.05, METAL),
        ("UWB", 0.1, 0.3, BLUE),
        ("LD2450", 0.3, 1.0, ORANGE),
        ("蓝牙 / WiFi 定位", 1.0, 5.0, BLUE),
        ("GPS / 北斗（室外）", 2.0, 10.0, METAL),
    ]
    for tick, lab in ((0.01, "1 cm"), (0.1, "10 cm"), (1, "1 m"), (10, "10 m")):
        b.append(L(X(tick), 20, X(tick), 186, "#e2e8f0", 1))
        b.append(T(X(tick), 200, lab, 10.5, MUTED, "middle"))
    for i, (name, lo, hi, col) in enumerate(rows):
        y = 34 + i * 28
        b.append(T(x0 - 10, y + 4, name, 12, col, "end", "bold"))
        b.append(R(X(lo), y - 7, X(hi) - X(lo), 14, col, rx=7, extra='opacity="0.85"'))
    b.append(T(x1, 222, "← 越靠左越准（常见量级，示意）", 10.5, MUTED, "end"))
    b.append(T(x0 - 10, 246, "红外感应（PIR）", 12, "#b45309", "end", "bold"))
    b.append(T(x0, 246, "不在这把尺子上：只能说“有人在动 / 没有”，给不出位置", 11, "#b45309"))
    return svg(680, 256, b, "各种技术的定位精度量级")


def box(x, y, w, h, lines, fill, stroke, size=11.5, color=INK, bold_first=True):
    out = [R(x, y, w, h, fill, stroke, rx=8, width=1.4)]
    n = len(lines)
    top = y + h / 2 - (n - 1) * size * 0.7 + size * 0.36
    for i, s in enumerate(lines):
        out.append(T(x + w / 2, top + i * size * 1.4, s, size, color, "middle", "bold" if (bold_first and i == 0) else "normal"))
    return "".join(out)


def fig_decision():
    b = []
    Q = ("#f1f5f9", "#94a3b8")
    b.append(box(250, 8, 180, 44, ["人身上能带个设备吗？"], *Q))
    # 左支：能带
    b.append(P("M250,30 H120 V70", MUTED, 1.6, extra='marker-end="url(#arM)"'))
    b.append(T(180, 24, "能", 12, BLUE_D, "middle", "bold"))
    b.append(box(40, 72, 160, 40, ["在室内吗？"], *Q))
    b.append(P("M80,112 V140", MUTED, 1.6, extra='marker-end="url(#arM)"'))
    b.append(P("M160,112 V140", MUTED, 1.6, extra='marker-end="url(#arM)"'))
    b.append(T(70, 130, "否", 11, MUTED, "end"))
    b.append(T(170, 130, "是", 11, MUTED))
    b.append(box(14, 142, 112, 50, ["GPS / 北斗", "几米，室外用"], BLUE_L, BLUE))
    b.append(box(134, 142, 112, 50, ["要多准？"], *Q))
    b.append(P("M160,192 V214", MUTED, 1.6, extra='marker-end="url(#arM)"'))
    b.append(P("M220,192 V214", MUTED, 1.6, extra='marker-end="url(#arM)"'))
    b.append(box(76, 216, 112, 52, ["蓝牙 / WiFi", "知道在哪个房间"], BLUE_L, BLUE, 11))
    b.append(box(196, 216, 100, 52, ["UWB", "准到十几厘米"], BLUE_L, BLUE, 11))
    # 右支：不能带
    b.append(P("M430,30 H560 V70", MUTED, 1.6, extra='marker-end="url(#arM)"'))
    b.append(T(500, 24, "不能 / 不想", 12, ORANGE_D, "middle", "bold"))
    b.append(box(470, 72, 180, 40, ["要什么？"], *Q))
    for xx in (380, 500, 620):
        b.append(P(f"M560,112 V124 H{xx} V140", MUTED, 1.6, extra='marker-end="url(#arM)"'))
    b.append(box(318, 142, 124, 72, ["只要知道有没有人", "→ 红外感应", "最便宜"], "#fef3c7", "#d97706", 11))
    b.append(box(448, 142, 104, 72, ["要看清形状、", "给房间建模", "→ 激光雷达"], GREEN_L, GREEN, 11))
    b.append(box(558, 142, 118, 72, ["要隐私、怕黑、", "有遮挡、隔薄墙", "→ 雷达"], ORANGE_L, ORANGE, 11))
    b.append(P("M617,214 V230 H560 V244", MUTED, 1.4, extra='marker-end="url(#arM)"'))
    b.append(P("M617,214 V230 H660 V244", MUTED, 1.4, extra='marker-end="url(#arM)"'))
    b.append(box(498, 246, 110, 40, ["跟踪多人位置", "→ 24 GHz LD2450"], ORANGE_L, ORANGE, 10.5))
    b.append(box(612, 246, 64, 40, ["高度/呼吸", "→ 60 GHz"], PURPLE_L, PURPLE, 10))
    return svg(680, 294, b, "按需求选择感知或定位技术的流程图")


# ---------------------------------------------------------------- 正文
Y = f'<span class="y">✓</span>'
N = f'<span class="n">✗</span>'
M = f'<span class="m">◐</span>'


def icon_svg(inner, w=56, h=40):
    return f'<svg viewBox="0 0 {w} {h}" class="ico">{inner}</svg>'


OTHERS = [
    ("GPS / 北斗", icon_svg(satellite(28, 18)), "手机听好几颗卫星报时间，算出自己在哪。",
     "室外几米", "进了屋、地下、高楼之间就不灵"),
    ("蓝牙 / WiFi 定位", icon_svg(phone(16, 20, 14) + router(40, 24)), "看信号有多强，猜离发射器多远。",
     "1–5 米", "信号强弱受人、墙影响很大，只能估个大概"),
    ("摄像头", icon_svg(camera(28, 20)), "拍画面，再用 AI 认出人和动作。",
     "看清细节", "要有光、不能挡、隐私顾虑最大"),
    ("红外人体感应（PIR）", icon_svg(pir(28, 22)), "感应人身上散发的热量有没有在变。",
     "只有“有/没有”", "人不动就以为没人；给不出位置"),
    ("超声波", icon_svg(P(arc(14, 20, 10, -40, 40), MUTED, 2) + P(arc(14, 20, 18, -40, 40), MUTED, 2) + P(arc(14, 20, 26, -40, 40), MUTED, 2) + R(4, 12, 8, 16, METAL_D, rx=2)),
     "像蝙蝠一样发出人耳听不到的声音，听回声。", "几厘米", "只能测几米、只测一个方向；软的东西会吸音"),
    ("WiFi 感知", icon_svg(router(16, 24) + R(36, 16, 16, 10, INK, rx=2)), "看房间里的 WiFi 信号被人搅得怎么变。",
     "粗略", "能知道“有人在动”，很难说清人在哪"),
]


def others_cards():
    out = ['<div class="cards">']
    for name, ico, how, acc, weak in OTHERS:
        out.append(f'<div class="cardx">{ico}<div><div class="cn">{name}</div><div class="ch">{how}</div>'
                   f'<div class="cm"><b>精度：</b>{acc}　<b>怕：</b>{weak}</div></div></div>')
    out.append("</div>")
    return "".join(out)


BIG_TABLE = f"""
<table class="big">
  <colgroup><col style="width:13%"><col style="width:15%"><col style="width:14%"><col style="width:16%"><col style="width:14%"><col style="width:14%"><col style="width:14%"></colgroup>
  <tr><th></th><th class="c-or">24 GHz 雷达<br>LD2450</th><th class="c-pu">60 GHz 雷达<br>LD6004</th>
      <th class="c-gr">激光雷达 /<br>3D 扫描</th><th class="c-bl">UWB</th><th class="c-gy">摄像头</th><th class="c-gy">红外 PIR</th></tr>
  <tr><td>用什么“看”</td><td>1.25 cm 的电磁波</td><td>5 mm 的电磁波</td><td>激光（光）</td><td>无线电“点名”</td><td>可见光</td><td>人体热量</td></tr>
  <tr><td>人要带设备吗</td><td>{Y} 不用</td><td>{Y} 不用</td><td>{Y} 不用</td><td>{N} 要带标签/手机</td><td>{Y} 不用</td><td>{Y} 不用</td></tr>
  <tr><td>得到什么</td><td>每人 1 个点（x、y、速度）</td><td>每人 1 个点，多个高度</td><td>成千上万个点，物体形状</td><td>标签的位置</td><td>整张画面</td><td>有人/没人</td></tr>
  <tr><td>静止的东西</td><td>{N} 减掉（人不动也会丢）</td><td>{M} 能看出静止的人</td><td>{Y} 全都看到</td><td>—</td><td>{Y} 全都看到</td><td>{N} 看不到</td></tr>
  <tr><td>隔布帘 / 薄板</td><td>{Y}</td><td>{M} 弱一些</td><td>{N}</td><td>{Y}</td><td>{N}</td><td>{N}</td></tr>
  <tr><td>黑暗 / 烟雾</td><td>{Y}</td><td>{Y}</td><td>{M} 黑暗行，浓烟不行</td><td>{Y}</td><td>{N}</td><td>{Y}</td></tr>
  <tr><td>最怕</td><td>金属、水、晃动的东西</td><td>同左，更怕水</td><td>遮挡、雾、镜子、玻璃、黑色表面</td><td>没带标签</td><td>暗、挡、隐私</td><td>人不动</td></tr>
  <tr><td>隐私</td><td>{Y} 看不到长相</td><td>{Y} 看不到长相</td><td>{M} 能看出体形</td><td>{M} 知道你在哪</td><td>{N} 看得到长相</td><td>{Y}</td></tr>
</table>
"""

CSS = f"""
@page {{ size: A4; margin: 14mm 14mm 14mm 14mm; }}
* {{ box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
body {{ margin: 0; font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
  color: {INK}; font-size: 10.5pt; line-height: 1.72; background: #fff; }}
p {{ margin: 4px 0 6px; }}
.chapter {{ break-before: page; }}
h1.ch {{ display: flex; align-items: center; gap: 10px; font-size: 19pt; margin: 0 0 2px; line-height: 1.3; }}
h1.ch .no {{ flex: none; width: 34px; height: 34px; border-radius: 50%; background: {INK}; color: #fff;
  display: flex; align-items: center; justify-content: center; font-size: 14pt; }}
h1.ch.or .no {{ background: {ORANGE}; }} h1.ch.rd .no {{ background: {RED}; }} h1.ch.bl .no {{ background: {BLUE}; }}
.lead {{ color: {MUTED}; font-size: 11pt; margin: 2px 0 10px; }}
h2 {{ font-size: 13pt; margin: 14px 0 4px; padding-left: 9px; border-left: 4px solid {INK}; line-height: 1.35; break-after: avoid; }}
h2.or {{ border-color: {ORANGE}; }} h2.cy {{ border-color: {CYAN}; }} h2.mt {{ border-color: {METAL}; }}
h2.pu {{ border-color: {PURPLE}; }} h2.gr {{ border-color: {GREEN}; }} h2.bl {{ border-color: {BLUE}; }} h2.rd {{ border-color: {RED}; }}
figure {{ margin: 6px 0 8px; break-inside: avoid; }}
svg.fig {{ width: 100%; height: auto; display: block; }}
figcaption {{ font-size: 9pt; color: {MUTED}; text-align: center; margin-top: 3px; }}
.box {{ border-radius: 10px; padding: 8px 13px; margin: 8px 0; break-inside: avoid; }}
.box .tag {{ display: inline-block; font-size: 9pt; font-weight: 700; border-radius: 999px; padding: 0 9px; margin-right: 6px; color: #fff; }}
.analogy {{ background: #fefce8; border: 1px solid #fde68a; }} .analogy .tag {{ background: #ca8a04; }}
.key {{ background: #fff7ed; border: 1px solid #fed7aa; }} .key .tag {{ background: {ORANGE}; }}
.note {{ background: #f8fafc; border: 1px solid #e2e8f0; }} .note .tag {{ background: {MUTED}; }}
.warn {{ background: #fef2f2; border: 1px solid #fecaca; }} .warn .tag {{ background: {RED}; }}
.y {{ color: {GREEN_D}; font-weight: 700; }} .m {{ color: #b45309; font-weight: 700; }} .n {{ color: {RED}; font-weight: 700; }}
.two {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
ul.ck {{ list-style: none; padding: 0; margin: 4px 0; }}
ul.ck li {{ padding-left: 22px; position: relative; margin: 3px 0; }}
ul.ck li > span:first-child {{ position: absolute; left: 2px; top: 0; }}
table {{ width: 100%; border-collapse: collapse; font-size: 9.2pt; line-height: 1.45; break-inside: avoid; }}
th, td {{ padding: 5px 5px; border-bottom: 1px solid #e2e8f0; vertical-align: top; text-align: left; }}
th {{ background: #f1f5f9; font-size: 9pt; }}
td:first-child {{ font-weight: 700; white-space: nowrap; }}
th.c-or {{ border-top: 3px solid {ORANGE}; }} th.c-pu {{ border-top: 3px solid {PURPLE}; }} th.c-gr {{ border-top: 3px solid {GREEN}; }}
th.c-bl {{ border-top: 3px solid {BLUE}; }} th.c-gy {{ border-top: 3px solid {MUTED}; }}
table.big {{ table-layout: fixed; }} table.big td, table.big th {{ font-size: 8.8pt; }} table.big td:first-child {{ white-space: normal; }}
.small {{ font-size: 9pt; color: {MUTED}; }}
.cover h1 {{ font-size: 32pt; margin: 6px 0 0; letter-spacing: 2px; line-height: 1.2; }}
.cover .kicker {{ font-size: 10pt; color: {MUTED}; letter-spacing: 2px; margin-top: 4mm; }}
.cover .subtitle {{ font-size: 14pt; color: #334155; margin: 6px 0 12px; }}
.cover .oneline {{ font-size: 12pt; background: #f8fafc; border: 1px solid #e2e8f0; }}
.toc {{ margin-top: 12px; border-top: 2px solid {INK}; padding-top: 8px; }}
.toc-title {{ font-weight: 700; font-size: 12pt; margin-bottom: 2px; }}
.toc ol {{ margin: 0; padding-left: 22px; }}
.toc li {{ margin: 5px 0; font-size: 11pt; }}
.toc li span {{ font-weight: 700; }}
.toc li em {{ font-style: normal; color: {MUTED}; font-size: 9.5pt; margin-left: 10px; }}
.cards {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin: 6px 0; }}
.cardx {{ display: flex; gap: 10px; align-items: flex-start; border: 1px solid #e2e8f0; background: #f8fafc;
  border-radius: 10px; padding: 8px 10px; break-inside: avoid; }}
svg.ico {{ width: 56px; height: 40px; flex: none; }}
.cn {{ font-weight: 700; font-size: 11pt; }} .ch {{ font-size: 9.8pt; }} .cm {{ font-size: 9pt; color: {MUTED}; }}
.rules {{ background: {INK}; color: #fff; border-radius: 12px; padding: 12px 16px; break-inside: avoid; }}
.rules ol {{ margin: 4px 0; padding-left: 20px; }} .rules li {{ margin: 6px 0; font-size: 11pt; }}
.rules b {{ color: #fde68a; }}
dl.gl {{ display: grid; grid-template-columns: 100px 1fr; gap: 3px 10px; margin: 6px 0; font-size: 9.8pt; }}
dl.gl dt {{ font-weight: 700; }} dl.gl dd {{ margin: 0; color: #334155; }}
"""

BODY = f"""
<section class="cover">
  <div class="kicker">黑客松 · 图解科普</div>
  <h1>雷达是怎么“看见”人的？</h1>
  <div class="subtitle">LD2450 的原理、它怕什么，以及它和毫米波、激光雷达、UWB 的区别</div>
  {fig(fig_cover(), "雷达的原理和蝙蝠一样：发出去，等回声，再从回声里读出距离和方向")}
  <div class="box oneline"><b>一句话版本：</b>LD2450 一直往前发一种看不见的电磁波，碰到人弹回来。
  回声<b>回来得多晚</b>说明人多远，<b>先到哪根天线</b>说明人在哪边，<b>回声在不在变</b>说明人在不在动。</div>
  <div class="toc">
    <div class="toc-title">目录</div>
    <ol>
      <li><span>LD2450 是怎么工作的</span><em>名字的小误会、测距离、测方向、只盯会动的东西</em></li>
      <li><span>它在哪里会“失明”或“看花眼”</span><em>水、金属、钢筋墙，还有几种常见误判</em></li>
      <li><span>和其他技术有什么不一样</span><em>60 GHz 毫米波、激光雷达、3D 扫描、UWB、GPS、摄像头……</em></li>
      <li><span>怎么选 + 记住四句话</span><em>一张流程图、一张总表</em></li>
    </ol>
  </div>
  <p class="small" style="margin-top:10px">图都是示意图，除注明“真实比例”外不按比例。数字是常见量级或估算，具体以实测为准。</p>
</section>

<section class="chapter">
  <h1 class="ch or"><span class="no">1</span>LD2450 是怎么工作的</h1>
  <p class="lead">LD2450 是一块比火柴盒还小的雷达板。它不拍照，也不录音，只做一件事：往前发电磁波，再听回声。</p>

  <h2 class="or">1.1　名字的小误会：它其实是“厘米波”</h2>
  <p>电磁波按波长分家：几毫米的叫<b>毫米波</b>，一到十厘米的叫<b>厘米波</b>。LD2450 工作在 24 GHz，一个波长约 1.25 厘米，严格说属于<b>厘米波</b>；商家习惯把它也叫“毫米波雷达”。60 GHz 的 LD6004 波长 5 毫米，才是真正的毫米波。</p>
  {fig(fig_wavelength(), "前三行按真实比例画。激光的波长比 LD2450 短一万多倍，所以它能看清物体的形状，但也什么都穿不过去")}
  <div class="box analogy"><span class="tag">记住</span>波越长，越能“绕过、穿过”东西，但看得越粗；波越短，看得越细，但越容易被挡住。后面讲的几乎所有区别都来自这一条。</div>

  <h2 class="or">1.2　测距离：吹一声“滑音口哨”</h2>
  <p>电磁波跑得太快了，3 米来回只要 0.00000002 秒，直接掐表根本来不及。LD2450 换了个聪明办法：它发的不是一个固定的音，而是一段<b>从低到高的滑音</b>。回声是“刚才”发的音，所以总比现在正在发的音低一点。<b>人越远，回声越“旧”，两者音调差得越多。</b>比较这个差值就知道距离。</p>
  {fig(fig_chirp(), "左：人越远，回声回来得越晚；右：同一时刻，回声和正在发的音调差越大，人越远")}

  <h2 class="or">1.3　测方向：用两只“耳朵”</h2>
  {fig(fig_direction(), "LD2450 上有 2 根接收天线。人从斜方向来，两根天线收到回声的时间差一点点，由此算出角度")}

  <h2 class="or">1.4　它只盯“会动”的东西</h2>
  <p>屋里的墙、沙发、桌子都会反射回声，而且比人强得多。LD2450 的办法是：<b>回声一直不变的，就当成背景减掉；在变的，才是人。</b>好处是家具不会被当成人；坏处是人坐着或站着一动不动久了，也会被当成家具“减掉”。</p>
  {fig(fig_motion(), "这就是为什么 LD2450 擅长跟踪走动的人，却经常把静坐的人弄丢")}

  <h2 class="or">1.5　最后它告诉你什么</h2>
  {fig(fig_output(), "我们网页上的俯视扇形图，就是把这几个点画出来")}
</section>

<section class="chapter">
  <h1 class="ch rd"><span class="no">2</span>它在哪里会“失明”或“看花眼”</h1>
  <p class="lead">雷达靠回声工作，所以只要有东西<b>把波吃掉</b>、<b>把波全弹回去</b>，或者<b>自己在晃</b>，它就会出问题。</p>

  <h2 class="rd">2.1　先看总图：什么能穿，什么不能</h2>
  {fig(fig_materials(), "越往右越难穿。混凝土墙挡得多，主要因为它又厚又含水，钢筋只是帮了一点忙")}

  <h2 class="cy">2.2　水：既是“人”，也是“墙”</h2>
  <p>这个频率的电磁波碰到水，大约一半被弹回来，剩下的几乎马上被吃掉。人体大部分是水，所以<b>人在雷达眼里非常显眼</b>。但同样的原因也让<b>水后面的东西完全看不见</b>。</p>
  {fig(fig_water(), "机场安检用的“毫米波安检门”也是这个道理：能看穿衣服，但看不进皮肤里面")}
  {fig(fig_water_depth(), "WiFi 能在水里钻进一根手指那么深，LD2450 只能钻进不到半毫米，LD6004 更浅。频率越高越怕水")}
  <div class="box note"><span class="tag">会遇到的场景</span>
    浴室和厨房的水汽结在雷达表面；户外下雨；鱼缸、饮水机、大桶水挡在前面；新刷的湿墙比干墙难穿得多；大片晃动的绿植（叶子里也有水）。</div>

  <h2 class="mt">2.3　金属和钢筋：一面镜子</h2>
  <p>电磁波碰到金属几乎<b>全部弹回</b>，一点都穿不过去。这带来三个问题：金属后面是盲区；金属会像镜子一样<b>“变出”一个假人</b>；金属网能不能挡住，要看网眼比波长大还是小。</p>
  {fig(fig_metal(), "微波炉门上的小孔网就是专门用来挡电磁波的：孔比波长小得多，电磁波就像碰到一面墙")}
  <p>钢筋的间距通常有 10–20 厘米，比 LD2450 的波长（1.25 厘米）大得多，所以单看钢筋，波大部分能漏过去。真正把波挡住的是<b>厚而潮的混凝土</b>，钢筋则会把穿过去的波打散，产生乱七八糟的回声。</p>
  {fig(fig_walls(), "我们的“看穿墙”演示用的是薄隔板，就是因为它属于最左边这一类")}
  <div class="box note"><span class="tag">容易忽略的“隐形金属”</span>
    节能镀膜玻璃（玻璃上有一层很薄的金属膜）、墙里的铝箔保温层、金属漆、汽车贴膜、带金属涂层的包装。肉眼看着像普通玻璃或塑料，对雷达却像一块铁板。</div>

  <h2 class="rd">2.4　不是“看不见”，而是“看错”</h2>
  {fig(fig_failures(), "前两个是“多出假人”，中间两个是“少了真人”，最后两个是安装问题")}

  <div class="box key"><span class="tag">装雷达的小清单</span>
    <ul class="ck">
      <li>{Y} 正对要看的区域，别被金属柜、铁门、电视背板挡住，也别紧挨着它们（会出假人）</li>
      <li>{Y} 远离风扇、空调出风口、窗帘、晃动的植物</li>
      <li>{Y} 多台雷达不要面对面装</li>
      <li>{Y} 外壳用塑料，不要用金属或金属漆；表面保持干燥</li>
      <li>{N} 不要指望它穿过混凝土墙、鱼缸或金属门</li>
    </ul>
  </div>
</section>

<section class="chapter">
  <h1 class="ch bl"><span class="no">3</span>和其他技术有什么不一样</h1>
  <p class="lead">先看一张“家谱”：雷达、WiFi、激光、摄像头，其实都在用电磁波，差别主要在<b>波长</b>，以及<b>人身上要不要带东西</b>。</p>
  {fig(fig_spectrum(), "越往左越能穿，越往右越能看细。LD2450 在中间偏左，激光雷达和摄像头在最右边")}
  {fig(fig_tag(), "左边是“看回声、看画面”，不用人配合；右边是“人带着设备报到”，准，但必须带着")}

  <h2 class="pu">3.1　和 60 GHz 毫米波（LD6004）比</h2>
  <p>同样是雷达，原理一模一样，区别在<b>波长</b>和<b>天线怎么排</b>。60 GHz 波长更短，能看到胸口呼吸这种几毫米的起伏，天线横竖都有，还能分出上下；代价是更怕水、穿墙更弱。</p>
  {fig(fig_24_60(), "按规格书，LD6004 的距离精度是 0.4 m。我们实测时它的虚影多、测身高也不稳，所以最后用竖装的 LD2450 测高")}

  <h2 class="gr">3.2　和激光雷达比</h2>
  <p>激光雷达发的是<b>一束束激光</b>，同样是测“回来要多久”。光的波长比 LD2450 短一万多倍，所以它能打出成千上万个点，<b>把人和物体的形状画得清清楚楚</b>。但光连一层布都穿不过去，浓烟和大雾也会挡住它。</p>
  {fig(fig_lidar_radar(), "上排：空旷处，激光雷达完胜；下排：隔一层布帘，只有雷达还看得见人")}

  <h2 class="gr">3.3　和“扫描整个房间、生成 3D 点云”的设备比</h2>
  <p>手机上的 LiDAR、扫地机器人头顶的小圆塔、房产 VR 看房用的扫描仪，大多是<b>激光雷达或深度相机</b>。它们的目标是<b>把房间“长什么样”记下来</b>；LD2450 的目标是<b>盯住房间里“谁在动”</b>。两者正好相反。</p>
  {fig(fig_3dscan(), "左：几十万个点拼出房间模型；右：LD2450 把房间当背景减掉，只剩走动的人")}
  <table>
    <tr><th></th><th class="c-gr">3D 扫描（激光雷达 / 深度相机）</th><th class="c-or">LD2450</th></tr>
    <tr><td>目的</td><td>记录房间、物体的形状</td><td>实时跟踪人的位置</td></tr>
    <tr><td>一次得到</td><td>几万到几百万个点</td><td>最多 3 个点</td></tr>
    <tr><td>不动的东西</td><td>全部记录（这正是它要的）</td><td>全部减掉</td></tr>
    <tr><td>设备要不要动</td><td>通常要拿着绕一圈，或者自己转</td><td>装好不动</td></tr>
    <tr><td>隔布帘 / 薄墙</td><td>{N} 不行</td><td>{Y} 可以</td></tr>
    <tr><td>能不能认出是谁</td><td>{M} 能看出体形</td><td>{N} 看不到长相，隐私好</td></tr>
  </table>
  <div class="box note"><span class="tag">雷达也能出点云吗？</span>
    能。汽车上的“4D 成像雷达”和更高级的毫米波雷达芯片（天线多很多）能给出几十到几百个点，可以粗略看出人形，但比激光雷达稀疏得多。LD2450 天线太少，只给 3 个目标点。</div>

  <h2 class="bl">3.4　和 UWB 比</h2>
  <p>UWB 是很多手机、AirTag 和汽车数字钥匙里的定位技术。它<b>不是听回声</b>，而是<b>“点名”</b>：墙上的基站喊一声，你身上的手机或标签马上回话，按来回用了多久算距离。所以它很准（十几厘米），能分清谁是谁，但<b>人必须带着标签</b>。</p>
  {fig(fig_uwb(), "我们最早参考的那个视频，就是“LD2450 看人 + UWB 认人”这样搭配的")}

  <h2 class="bl">3.5　其他常见的定位、感知方法</h2>
  {others_cards()}
  {fig(fig_accuracy(), "这里比的是“定位能准到多少”。激光雷达和超声波最准，但只能看一小块地方；GPS 覆盖全世界，但只准到几米")}
</section>

<section class="chapter">
  <h1 class="ch"><span class="no">4</span>怎么选 + 记住四句话</h1>
  {fig(fig_decision(), "先问人能不能带设备，再问你到底想知道什么")}
  <h2>一张总表</h2>
  {BIG_TABLE}
  <p class="small">{Y} 能　{M} 勉强 / 有条件　{N} 不能</p>
  <div class="rules" style="margin-top:12px">
    <ol>
      <li><b>雷达 = 会听回声的蝙蝠</b>：回声多晚 → 多远，先到哪根天线 → 哪边，回声在不在变 → 动没动。</li>
      <li><b>波越长越能穿，波越短越能看细</b>：WiFi 穿得最透，激光看得最细，LD2450 在中间。</li>
      <li><b>水吃掉波，金属弹回波，晃动的东西骗过雷达</b>：装之前先看看周围有没有这三样。</li>
      <li><b>要不要人带设备，是第一道分界线</b>：不带选雷达、激光、摄像头；能带选 UWB、GPS、蓝牙。</li>
    </ol>
  </div>
  <h2>小词典</h2>
  <dl class="gl">
    <dt>波长</dt><dd>波一起一伏的长度。决定了能看多细、能穿多透。</dd>
    <dt>GHz（吉赫）</dt><dd>每秒振动多少十亿次。频率越高，波长越短：24 GHz → 1.25 cm，60 GHz → 5 mm。</dd>
    <dt>回声</dt><dd>发出去的波碰到东西弹回来的部分。雷达、激光雷达、超声波都靠它。</dd>
    <dt>点云</dt><dd>用很多个点表示物体在空间里的位置和形状。点越多，形状越清楚。</dd>
    <dt>基站 / 标签</dt><dd>UWB 里，装在墙上的叫基站，带在人身上的叫标签。</dd>
    <dt>假目标</dt><dd>雷达以为有人、其实没人的点，常来自金属反射或晃动的物体。</dd>
  </dl>
</section>
"""

HTML = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>雷达是怎么“看见”人的？</title>
<style>{CSS}</style></head>
<body>{DEFS}{BODY}</body></html>
"""

OUT.write_text(HTML, encoding="utf-8")
print(f"HTML -> {OUT}")
