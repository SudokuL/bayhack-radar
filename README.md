<div align="center">

# 📡 隔空看见人

### 不用摄像头，不碰身体，一块雷达就知道 —— 谁在、在哪、有没有摔倒。

![24GHz](https://img.shields.io/badge/毫米波-24_GHz-00d1b2?style=for-the-badge)
![Raspberry Pi](https://img.shields.io/badge/树莓派_5-边缘运行-c51a4a?style=for-the-badge&logo=raspberrypi&logoColor=white)
![Privacy](https://img.shields.io/badge/隐私-零画面-6c5ce7?style=for-the-badge)
![Hackathon](https://img.shields.io/badge/BayHack-2026-ff9f1c?style=for-the-badge)

<img src="docs/img/hero.jpg" width="880" alt="左：雷达俯视图 · 右：同步摄像头对照">

<sub>👈 左边只用雷达数据画出来的人　·　右边摄像头只是拿来对照，证明它没在“作弊” 👉</sub>

</div>

---

## ✨ 一句话

> 摄像头会拍到脸，手环会被忘在桌上。
> **我们让空气里看不见的电波替你守着家人。**

一块巴掌大的毫米波雷达 + 一台树莓派，就能实时画出房间里每一个人的位置和轨迹，
在有人**摔倒**时立刻拉响警报，还能自己“读懂”一个陌生场地哪里是通道、哪里是人们爱停留的角落。

全程**不录一帧画面**。黑灯、烟雾、隔着薄墙，照样工作。

---

## 🎬 看它跑起来

| | |
|:-:|:-:|
| <img src="docs/img/venue.jpg" width="420"> | <img src="captures/calib1/overlay_preview.jpg" width="420"> |
| 🏟️ 黑客松会场实拍：雷达同时盯住两个人 | 🎯 雷达目标（彩框）与真人严丝合缝 |

<table>
<tr>
<td width="62%" align="center"><img src="promo/场地推断_小.gif" width="100%"><br><sub>🗺️ 40 分钟人流 → 自动“画”出走廊、柜台、茶歇区</sub></td>
<td width="38%" align="center"><img src="media/app_tour.jpg" width="230"><br><sub>📱 家人看护 App：妈妈的家，3 人共同看护</sub></td>
</tr>
</table>

🎞️ 宣传片：[30 秒速览](promo/雷达宣传_30秒.mp4) · [2 分钟完整版](promo/雷达宣传_完整2分钟.mp4) · [会场门口 90 秒实录](promo/门口_90秒.mp4) · [场地推断动画](promo/场地推断.mp4) · [App 演示](media/app_tour.mp4) · [App 倒地提醒](media/app_alarm.mp4)

---

## 🚀 它能做什么

<table>
<tr>
<td width="25%" valign="top">

### 👀 隔空定位
多人同时追踪，10 Hz 刷新，
深色雷达屏 + 扫描光束 + 拖尾轨迹，
手机、电脑、大屏打开网页就能看。

</td>
<td width="25%" valign="top">

### 🚨 跌倒报警
一块雷达“竖起来”装，
就能测出人的高度变化。
站着 → 突然倒地 → 2 秒没起来：
**全屏红光 + 警报声**，并可推送给 App。

</td>
<td width="25%" valign="top">

### 🗺️ 读懂场地
让雷达在会场“看” 40 分钟，
它自己画出：主走廊、柜台、茶歇区。
没人告诉它，它从人流里**猜出来的**。

</td>
<td width="25%" valign="top">

### 📱 家人看护 App
老人在家倒地，
远方子女的手机**立刻响铃**。
谁接手、谁通知、谁确认平安，
一家人一目了然。

</td>
</tr>
</table>

---

## 🔒 为什么是雷达，不是摄像头？

| | 📷 摄像头 | 📡 我们的雷达 |
|---|:-:|:-:|
| 拍到脸 / 身体 | 会 | **永远不会** |
| 卫生间、卧室能装吗 | ❌ | ✅ |
| 关灯、烟雾 | 抓瞎 | **照常工作** |
| 隔一层薄板 | 看不见 | **看得见** |
| 要不要戴设备 | — | **什么都不用戴** |

想了解原理？三本图解手册已经备好：
[📘 雷达原理与对比图解](雷达原理与对比图解.pdf) · [📗 WiFi 与毫米波感知原理](WiFi与毫米波感知原理图解.pdf) · [📙 硬件说明](硬件说明.pdf)

---

## 🧩 整套装备

```
   ┌──────────────┐     USB      ┌──────────────────┐   WiFi / Tailscale   ┌──────────────┐
   │ LD2450 ×2    │ ───────────▶ │  树莓派 5         │ ───────────────────▶ │ 手机 / 电脑   │
   │ (水平 + 竖装) │              │  radar_node.py   │                      │ 浏览器实时屏  │
   └──────────────┘              │  跌倒判定 · 分区  │ ──▶ HDMI 展示大屏     └──────────────┘
                                 └──────────────────┘ ──▶ 家人看护后端 ──▶ 📱 子女手机
```

几块 24 GHz 毫米波雷达 + 一台树莓派 + 一个随身 WiFi，就是全部家当。

---

## ⚡ 30 秒跑起来

```bash
pip install pyserial
python3 radar_node.py --demo        # 没有雷达？先用模拟数据看看效果
# 浏览器打开 http://localhost:8000
```

接上真雷达、带跌倒报警：

```bash
python3 radar_node.py --ld2450-vert /dev/serial/by-path/<竖装雷达的口>
```

一键部署到树莓派（含开机自启、展示大屏）：`setup_pi.sh` + `kiosk/`。
报警接口说明见 [docs/报警接口.md](docs/报警接口.md)。

---

## 📂 仓库里有什么

| 路径 | 内容 |
|---|---|
| `radar_node.py` | 🧠 核心：读雷达、跌倒判定、场地分区、实时网页，一个文件全搞定 |
| `family_care/` | 📱 家人看护：安卓 App + 树莓派后端，倒地提醒推到家人手机 |
| `infer_zones.py` · `make_zone_anim.py` | 🗺️ 从人流轨迹自动推断场地分区，并生成回放动画 |
| `kiosk/` · `setup_pi.sh` | 📺 树莓派一键部署 + 开机全屏展示 |
| `make_promo.py` | 🎬 宣传片生成器（雷达画面 × 摄像头对照） |
| `captures/` | 🧪 实测数据：走动、蹲起、跳跃、会场 40 分钟轨迹 |
| `docs/` · `*.pdf` | 📚 接口文档、原理图解、硬件手册 |

> 原始视频帧和 YOLO 模型体积太大，没有放进仓库；
> 摄像头只用来离线对照、标定，**跌倒和定位算法本身完全不看画面**。

---

<div align="center">

**📡 看不见的波，看得见的安心。**

<sub>Made with ☕ & 🔥 at 2026 大湾区黑客松 BayHack</sub>

</div>
