<div align="center">

<img src="docs/img/cover.jpg" width="100%" alt="隔空看见人 封面">

# 📡 隔空看见人

### 不靠画面，不碰身体，两块巴掌大的雷达就知道 —— 谁在、在哪、有没有摔倒。

![24GHz](https://img.shields.io/badge/毫米波-24_GHz-00d1b2?style=for-the-badge)
![Raspberry Pi](https://img.shields.io/badge/树莓派_5-边缘运行-c51a4a?style=for-the-badge&logo=raspberrypi&logoColor=white)
![Privacy](https://img.shields.io/badge/隐私-零画面-6c5ce7?style=for-the-badge)
![Hackathon](https://img.shields.io/badge/BayHack_2026-总冠军-ff9f1c?style=for-the-badge)

<a href="media/fall_sync.mp4"><img src="docs/gif/fall_sync.gif" width="900" alt="左：实拍有人倒地 · 右：玻璃房里的雷达同步报警"></a>

<sub>👈 有人突然倒地　·　雷达藏在磨砂玻璃会议室里，隔着玻璃“看见”，几秒后全屏红色警报 👉</sub>

</div>

---

## ✨ 一句话

> 摄像头会拍到脸，手环会被忘在桌上。
> **我们让空气里看不见的电波替你守着家人。**

两块 24 GHz 毫米波雷达 + 一台树莓派，就能实时画出房间里每个人的位置和轨迹（最多 3 人），
在有人**摔倒**时几秒内拉响警报，还能从人流里算出一个陌生场地哪里是通道、哪里是人们爱停留的角落。

**定位和跌倒判定只用雷达数据。** 比赛版机器里装了一个摄像头，只用来标定、离线核对和现场对照演示，
启动时不加 `--camera` 就完全不开；产品形态会去掉摄像头、换成 ESP32（见下面的“硬件版本”）。
不怕黑灯，能隔着磨砂玻璃、薄隔板工作。

---

## 🎬 演示视频

<sub>下面都是动图预览，**点进去可下载完整视频** 🍿</sub>

<table>
<tr>
<td width="50%" align="center"><a href="media/fall_dashboard.mp4"><img src="docs/gif/fall_dashboard.gif" width="100%"></a><br><b>🚨 雷达大屏：倒地报警全过程</b><br><sub>分区地图 · 点云 · 高度曲线 · 红色警报</sub></td>
<td width="50%" align="center"><a href="promo/雷达宣传_30秒.mp4"><img src="docs/gif/promo30.gif" width="100%"></a><br><b>📡 30 秒看懂：只用雷达追踪人</b><br><sub>还有 <a href="promo/雷达宣传_完整2分钟.mp4">2 分钟完整版</a></sub></td>
</tr>
<tr>
<td width="50%" align="center"><a href="promo/场地推断.mp4"><img src="promo/场地推断_小.gif" width="100%"></a><br><b>🗺️ 40 分钟人流 → 算出场地分区</b><br><sub>通道、停留区、无人进入的柜台位置由算法算出，名字由人标注</sub></td>
<td width="50%" align="center"><a href="promo/门口_90秒.mp4"><img src="docs/gif/door.gif" width="100%"></a><br><b>🏟️ 黑客松会场门口实录</b><br><sub>人来人往，多人同时追踪</sub></td>
</tr>
</table>

<table>
<tr>
<td align="center"><a href="media/app_alarm.mp4"><img src="docs/gif/app_alarm.gif" width="220"></a><br><b>📱 倒地提醒</b></td>
<td align="center"><a href="media/app_tour.mp4"><img src="docs/gif/app_tour.gif" width="220"></a><br><b>🏠 家人看护 App</b></td>
<td align="center"><a href="media/fall_real.mp4"><img src="docs/img/fall_real.jpg" width="360"></a><br><b>🎥 倒地实拍</b><br><sub>雷达在身后的磨砂玻璃房里，隔着玻璃报警</sub></td>
</tr>
</table>

---

## 🚀 它能做什么

<table>
<tr>
<td width="25%" valign="top">

### 👀 隔空定位
最多 3 人同时追踪，约 10 Hz 刷新，
深色雷达屏 + 扫描光束 + 拖尾轨迹，
手机、电脑、大屏打开网页就能看。

</td>
<td width="25%" valign="top">

### 🚨 跌倒报警
一块雷达“竖起来”装，
就能测出人的高度变化。
站着 → 2.5 秒内掉到低位 → 3 秒没起来：
**全屏红光 + 警报声**，并可推送给 App。

</td>
<td width="25%" valign="top">

### 🗺️ 读懂场地
让雷达在会场“看” 40 分钟，
算法从人流里分出通道、停留区和
没人进去的空洞（柜台），我们再给它们起名。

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
| 关灯 | 抓瞎 | **照常工作** |
| 隔磨砂玻璃、薄隔板 | 看不见 | **看得见**（砖墙、混凝土、金属不行） |
| 要不要戴设备 | — | **什么都不用戴** |

想了解原理？三本图解手册已经备好：
[📘 雷达原理与对比图解](雷达原理与对比图解.pdf) · [📗 WiFi 与毫米波感知原理](WiFi与毫米波感知原理图解.pdf) · [📙 早期硬件方案（12-14，已被 docs/HARDWARE.md 取代）](硬件说明.pdf)

---

## 🧩 硬件版本

| | **v1 比赛版（本仓库）** | **v2 目标版（规划中）** |
|---|---|---|
| 主控 | 树莓派 5 | ESP32-C3 / S3 |
| 雷达 | 2 × HLK-LD2450（一块水平测位置，一块竖装测高度） | 同左 |
| 摄像头 | 有（IMX219，只做标定和对照演示） | **无** |
| 硬件成本 | 约 ¥700–1,000 | **传感节点约 ¥100 以内** |
| 状态 | 已做出，比赛现场运行 | 未实现：只做了选型和成本估算 |

```
   ┌──────────────────┐  USB(CH340)  ┌──────────────────┐   WiFi / Tailscale   ┌──────────────┐
   │ LD2450 ×2        │ ───────────▶ │  树莓派 5         │ ───────────────────▶ │ 手机 / 电脑   │
   │ (水平 + 竖装)     │              │  radar_node.py   │                      │ 浏览器实时屏  │
   ├──────────────────┤   CSI        │  跌倒判定 · 分区  │ ──▶ HDMI 展示大屏     └──────────────┘
   │ IMX219 摄像头(可选)│ ───────────▶ │                  │ ──▶ 家人看护后端 ──▶ 📱 子女手机
   └──────────────────┘              └──────────────────┘
```

👉 **[硬件说明](docs/HARDWARE.md)**：物料、价格、接线、安装高度、摄像头的用途、放弃 LD6004 的原因、ESP32 版成本与风险。
👉 **[技术细节与复现](docs/REPRODUCE.md)**：协议、算法、全部参数、离线复现命令、**实测结果与局限**。

---

## ⚡ 30 秒跑起来

```bash
pip install pyserial
python3 radar_node.py --demo        # 没有雷达？先用模拟数据看看效果
# 浏览器打开 http://localhost:8000
```

不接硬件，用我们录的真实数据复现跌倒判定和场地分区：

```bash
python3 tools/replay_fall.py captures/vert2/events.jsonl captures/traj1/traj.jsonl
pip install numpy scipy && python3 infer_zones.py captures/traj1/traj.jsonl --scene repro --out /tmp/zones.json
```

接上两块真雷达、带跌倒报警：

```bash
python3 radar_node.py --port /dev/serial/by-path/<水平雷达的口> \
                      --ld2450-vert /dev/serial/by-path/<竖装雷达的口> --vert-height 1.37
```

一键部署到树莓派（含开机自启、展示大屏）：`setup_pi.sh` + `kiosk/`，完整步骤见 [docs/REPRODUCE.md](docs/REPRODUCE.md)。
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
| `tools/` | 🔁 `replay_fall.py` 离线回放跌倒判定，`traj_log.py` 录轨迹 |
| `captures/` | 🧪 实测数据：走动、蹲起、跳跃、会场 40 分钟轨迹 |
| `docs/HARDWARE.md` · `docs/REPRODUCE.md` | 🔧 硬件说明 · 技术细节与复现 |
| `docs/` · `*.pdf` | 📚 接口文档、原理图解、早期调研与采购清单 |

> 原始视频帧和 YOLO 模型体积太大，没有放进仓库；
> 摄像头只用来标定、离线对照和现场演示，**跌倒和定位算法本身完全不看画面**。

---

<div align="center">

**📡 看不见的波，看得见的安心。**

<sub>Made with ☕ & 🔥 at 2026 大湾区黑客松 BayHack</sub>

</div>
