"""封面 1920x1080：左侧标题 + 右侧雷达报警大屏 + 手机提醒。用法: make_cover.py 素材目录 输出.png"""
import math, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SRC, OUT = sys.argv[1], sys.argv[2]
W, H = 1920, 1080
BOLD = "/var/lib/claude-us-1000/environment/fonts/NotoSansCJK-Bold.ttc"
def F(size, idx=2):  # ttc index 2 = SC
    return ImageFont.truetype(BOLD, size, index=idx)

CYAN = (0, 229, 190)
RED = (255, 64, 80)

# ---- 背景：深蓝径向渐变
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
d = np.sqrt(((xx - 1250) / W) ** 2 + ((yy - 560) / H) ** 2)
base = np.clip(1 - d * 1.4, 0, 1)[..., None]
bg = (np.array([5, 8, 20]) * (1 - base) + np.array([16, 32, 64]) * base).astype(np.uint8)
img = Image.fromarray(bg, "RGB").convert("RGBA")

# ---- 雷达扇形：从左下角发出的同心弧 + 扫描光束
glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
g = ImageDraw.Draw(glow)
cx, cy = 330, 1180
for i, r in enumerate(range(260, 2200, 190)):
    a = max(18, 70 - i * 6)
    g.arc([cx - r, cy - r, cx + r, cy + r], 200, 340, fill=CYAN + (a,), width=2)
for ang in (215, 245, 275, 305, 335):
    t = math.radians(ang)
    g.line([cx, cy, cx + 2400 * math.cos(t), cy + 2400 * math.sin(t)], fill=CYAN + (18,), width=1)
beam = Image.new("RGBA", (W, H), (0, 0, 0, 0))
b = ImageDraw.Draw(beam)
for k in range(24):
    b.pieslice([cx - 2300, cy - 2300, cx + 2300, cy + 2300], 292 + k * 0.5, 293 + k * 0.5, fill=CYAN + (int(4 + k * 1.6),))
beam = beam.filter(ImageFilter.GaussianBlur(6))
img = Image.alpha_composite(img, glow)
img = Image.alpha_composite(img, beam)

def rounded(im, r):
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, im.size[0] - 1, im.size[1] - 1], r, fill=255)
    out = im.convert("RGBA"); out.putalpha(m); return out

def shadow_glow(size, r, color, blur, pad):
    s = Image.new("RGBA", (size[0] + pad * 2, size[1] + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(s).rounded_rectangle([pad, pad, pad + size[0], pad + size[1]], r, fill=color)
    return s.filter(ImageFilter.GaussianBlur(blur))

# ---- 右侧：雷达报警大屏
dash = Image.open(f"{SRC}/dash_600.png").convert("RGB")
dash = dash.crop((0, 0, int(dash.width * 0.765), dash.height))
dw = 880; dh = int(dash.height * dw / dash.width)
dash = rounded(dash.resize((dw, dh), Image.LANCZOS), 22)
dx, dy = 880, 180
gl = shadow_glow((dw, dh), 22, RED + (150,), 40, 80)
img.alpha_composite(gl, (dx - 80, dy - 80))
img.alpha_composite(dash, (dx, dy))
ImageDraw.Draw(img).rounded_rectangle([dx, dy, dx + dw, dy + dh], 22, outline=(255, 120, 130, 200), width=3)

# ---- 手机：App 倒地提醒（盖在大屏右下）
app = Image.open(f"{SRC}/app_3.png").convert("RGB")
pw = 255; ph = int(app.height * pw / app.width)
app = app.resize((pw, ph), Image.LANCZOS)
bez = 14
phone = Image.new("RGBA", (pw + bez * 2, ph + bez * 2), (0, 0, 0, 0))
ImageDraw.Draw(phone).rounded_rectangle([0, 0, phone.width - 1, phone.height - 1], 46, fill=(18, 20, 28, 255), outline=(90, 96, 112, 255), width=3)
phone.alpha_composite(rounded(app, 34), (bez, bez))
px, py = 1600, 370
img.alpha_composite(shadow_glow(phone.size, 46, (0, 0, 0, 200), 30, 60), (px - 60 + 16, py - 60 + 24))
img.alpha_composite(phone, (px, py))

# ---- 左侧文字
txt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
t = ImageDraw.Draw(txt)
x0 = 110
# 顶部小标签
tag = "2026 大湾区黑客松 · BayHack"
f_tag = F(34)
tw = t.textlength(tag, font=f_tag)
t.rounded_rectangle([x0, 150, x0 + tw + 48, 150 + 62], 31, fill=(0, 229, 190, 30), outline=CYAN + (180,), width=2)
t.text((x0 + 24, 158), tag, font=f_tag, fill=CYAN + (255,))

# 大标题（带青色光晕）
title_font = F(168)
halo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
ImageDraw.Draw(halo).text((x0, 250), "隔空", font=title_font, fill=CYAN + (200,))
ImageDraw.Draw(halo).text((x0, 440), "看见人", font=title_font, fill=CYAN + (200,))
img = Image.alpha_composite(img, halo.filter(ImageFilter.GaussianBlur(22)))
t.text((x0, 250), "隔空", font=title_font, fill=(255, 255, 255, 255))
t.text((x0, 440), "看见人", font=title_font, fill=(255, 255, 255, 255))

# 副标题
t.text((x0 + 4, 660), "一块毫米波雷达，不拍一帧画面", font=F(42), fill=(220, 230, 245, 255))
t.text((x0 + 4, 724), "老人倒地，家人手机立刻响铃", font=F(42), fill=(220, 230, 245, 255))

# 三个亮点胶囊
chips = [("◉ 隔空定位", CYAN), ("▲ 跌倒报警", RED), ("● 家人看护 App", (255, 159, 28))]
cx0, cy0 = x0, 838
f_chip = F(32)
for label, col in chips:
    w = t.textlength(label, font=f_chip) + 48
    t.rounded_rectangle([cx0, cy0, cx0 + w, cy0 + 62], 31, fill=col + (40,), outline=col + (220,), width=2)
    t.text((cx0 + 24, cy0 + 8), label, font=f_chip, fill=(255, 255, 255, 255))
    cx0 += w + 20

# 底部一行
t.text((x0 + 4, 960), "24 GHz 毫米波  ·  树莓派 5  ·  隐私零画面", font=F(28), fill=(140, 160, 190, 255))

img = Image.alpha_composite(img, txt)

# 大屏上方的"实时报警"标记
lab = ImageDraw.Draw(img)
f_live = F(30)
lx, ly = dx + 24, dy - 58
lab.ellipse([lx, ly + 14, lx + 18, ly + 32], fill=RED + (255,))
lab.text((lx + 30, ly + 2), "实时画面：雷达检测到跌倒", font=f_live, fill=(255, 200, 205, 255))

img.convert("RGB").save(OUT, quality=92)
print(OUT)
