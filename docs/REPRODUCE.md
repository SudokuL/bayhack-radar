# 技术细节与复现指南

本文对应仓库当前代码（比赛版 v1：树莓派 5 + 2 × LD2450 + IMX219 摄像头）。硬件清单、接线、无摄像头的 ESP32 目标版见 [HARDWARE.md](HARDWARE.md)。

文中每个数字都标了出处（代码位置或 `captures/` 里的数据）。能离线复现的，第 2 节给了命令；不能复现的，第 6 节如实写明。

---

## 1. 系统总览

```
LD2450 水平 ──USB(CH340)──┐                        ┌─▶ 网页 :8000（俯视图、高度曲线、报警、分区）
LD2450 竖装 ──USB(CH340)──┼─▶ radar_node.py ──────┼─▶ /events SSE、/api/latest、/api/alarm
IMX219（可选）──CSI───────┘   · 解析串口帧           ├─▶ HDMI 展示屏（kiosk/，Chromium 全屏打开同一网页）
                             · 竖装 → 高度           └─▶ family_care/server :8100 ──SSE──▶ 安卓 App
                             · 水平/竖装按距离配对          · 每秒轮询 /api/alarm
                             · FallDetector 跌倒判定        · 低位持续超过阈值才建提醒
                             · 读 zones.json 画分区

离线（笔记本上）：traj_log.py 录轨迹 → infer_zones.py 推断分区 → zones.json；replay_fall.py 回放评估报警
```

| 组件 | 文件 | 依赖 |
|---|---|---|
| 雷达节点（核心） | `radar_node.py`（单文件，网页也内嵌在里面） | Python ≥3.9 + pyserial |
| 摄像头 + YOLO（可选） | `vision.py` | python3-picamera2、python3-opencv、`models/yolov8n.onnx` |
| 展示屏 | `kiosk/` | cage、chromium |
| 家人看护后端 | `family_care/server/server.py` | 只用标准库 + SQLite |
| 安卓 App | `family_care/android/` | JDK 17、Android SDK（compileSdk/targetSdk 35，minSdk 26） |
| 场地分区推断 | `infer_zones.py` | numpy、scipy（contourpy、matplotlib 可选） |
| 跌倒回放评估 | `tools/replay_fall.py` | 标准库 |

---

## 2. 不接硬件就能复现的部分

```bash
git clone <本仓库>
cd bayhack-radar
pip install -r requirements.txt
```

### 2.1 网页和接口（模拟数据）

```bash
python3 radar_node.py --demo
# 浏览器打开 http://localhost:8000
```

`--demo` 只模拟水平雷达的目标，**没有竖装雷达，所以没有跌倒报警**（`/api/alarm` 返回 404）。跌倒判定用 2.2 的回放来复现。

### 2.2 跌倒判定：回放真实录制

```bash
python3 tools/replay_fall.py captures/vert1/events.jsonl captures/vert2/events.jsonl \
    captures/traj1/traj.jsonl captures/traj3/traj.jsonl captures/hall1/traj_1220_1154.jsonl
```

脚本直接 import `radar_node.py` 里的 `FallDetector`，和线上是同一份代码、同一组默认阈值。2026-12-20 跑出的结果：

| 录制 | 内容 | 回放方式 | 时长 | 报警 |
|---|---|---|---|---|
| `vert1` | 单人站、坐、蹲（竖装雷达标定） | 逐帧精确 | 0.8 分钟 | 0 |
| `vert2` | 单人站、坐、蹲 | 逐帧精确 | 1.1 分钟 | 0 |
| `traj1` | 黑客松会场走廊，40 分钟自然人流 | 近似（约 5 Hz） | 40.0 分钟 | 1（12-19 12:00，2.55 m 处，h 1.18→0.25 m） |
| `traj3` | 12-19 晚间录制 | 近似 | 12.9 分钟 | 1（12-19 22:17，2.68 m 处，h 0.98→0.10 m） |
| `hall1` | 12-20 比赛日会场 | 近似 | 10.0 分钟 | 0 |

- 人流录制**没有人工标注**，不能确定这 2 次是误报还是真的有人蹲下或坐到地上。traj3 那次的时间和当晚录倒地演示视频的时段接近，但没有对齐证据，**这里保守地按误报算**：约 63 分钟人流里 ≤2 次。
- “近似回放”：轨迹文件只存了融合后的目标（水平坐标 + 配上的高度），帧率约为线上的一半，所以只能作参考。

### 2.3 场地分区：从 40 分钟轨迹重新推断

```bash
pip install -r requirements-analysis.txt   # 至少 numpy、scipy
python3 infer_zones.py captures/traj1/traj.jsonl --scene repro --out /tmp/zones_repro.json --png /tmp/zones_repro.png
```

用当前代码重跑，得到 3 个通道、2 个停留区、1 个“障碍（柜台?）”，共 6 个区。需要说明的是：

- `zones.json` 里的 `auto` 场景是更早版本规则的原始输出（7 个区），和现在重跑的结果略有差别；
- 网页和宣传动画用的是 `hackathon` 场景：在算法结果上**人工改名**（“通道 1”→“主走廊”、“停留区”→“茶歇区”等）并微调了轮廓，装盒后又按朝向变化（约 −11°、平移 (−0.35, −0.10) m）做了换算；
- “柜台”“茶歇区”是根据人流推断后命名的，没有拿现场平面图逐一核对。

所以准确的说法是：**区域的位置和类型（通道 / 停留 / 无人进入的空洞）是算法从轨迹里算出来的，名字是人起的。**

### 2.4 家人看护后端

```bash
python3 -I family_care/server/test_server.py      # 27 个测试，2026-12-20 全部通过
python3 family_care/server/server.py --demo        # 本机起后端 :8100，不接雷达
```

---

## 3. 从零搭一台比赛版

### 3.1 树莓派系统

1. 刷 Raspberry Pi OS Lite（我们用的是 Debian 13 版），开 SSH。
2. 摄像头（可选）：`/boot/firmware/config.txt` 加 `dtoverlay=imx219`，重启后 `rpicam-hello --list-cameras` 能看到。
3. 依赖：`sudo apt install python3-serial`；要摄像头再装 `python3-picamera2 python3-opencv`，并把 YOLOv8n 导出成 ONNX 放到 `~/radar/models/yolov8n.onnx`（用 ultralytics：`yolo export model=yolov8n.pt format=onnx imgsz=640`；模型文件没放进仓库）。
4. 把仓库拷到 `~/radar`。`bash setup_pi.sh <节点名>` 会装依赖、写 systemd 服务 `radar-node`、装 Tailscale；它内嵌的 `radar_node.py` 与仓库里的版本一致。

### 3.2 找到两块雷达的串口

```bash
ls -l /dev/serial/by-path/
```

两块 CH340 没有序列号，只能按 USB 口区分。逐个拔插确认哪个是竖装的。**两块雷达都要显式指定路径**，否则自动查找可能把竖装那块当成水平的打开。

### 3.3 启动命令（比赛现场用的参数）

```bash
python3 radar_node.py --name lrd-pi --http 8000 \
  --port       /dev/serial/by-path/<水平雷达的口> \
  --ld2450-vert /dev/serial/by-path/<竖装雷达的口> \
  --vert-height 1.37 \
  --camera --cam-fps 3          # 不要摄像头就去掉这一行
```

`setup_pi.sh` 写入的服务只带 `--name --http`，要报警功能需把上面的参数加进 `/etc/systemd/system/radar-node.service` 的 `ExecStart`，然后 `sudo systemctl daemon-reload && sudo systemctl restart radar-node`。

主要参数（默认值见 `radar_node.py` 的 `main()`）：

| 参数 | 默认 | 含义 |
|---|---|---|
| `--max-range` | 5.5 | 超过这个距离的目标丢掉（墙面、窗户的静态反射） |
| `--vert-height` | 1.37 | 竖装雷达离地高度（米），**换安装高度必须改** |
| `--vert-sign` | −1 | 竖装方向；人站着时 h 不在 1.0–1.3 m 就改成 +1 |
| `--fall-low` | 0.45 | 低于此高度算“倒地” |
| `--fall-hold` | 3.0 | 倒地持续多少秒报警 |
| `--fall-max-range` | 3.0 | 只对 3 m 内的人判断跌倒 |
| `--alarm-webhook URL` | — | 报警时 POST JSON 到这个地址，可写多个 |
| `--zones` | `zones.json` | 场地分区文件 |

### 3.4 展示屏、看护后端、App

- 展示屏：`bash kiosk/setup_kiosk.sh`（cage + Chromium 全屏，HDMI 插拔自动重启），屏幕方向在 `~/radar/kiosk.env` 设置。
- 看护后端：把 `family_care/server/` 拷到 `~/family-care/`，安装 `family-care.service`。比赛时的启动参数：`server.py --port 8100 --db ~/family-care/care.db --radar http://127.0.0.1:8000 --demo`。`--demo` 开放演示接口 `POST /v1/dev/fall`，正式使用要去掉。仓库里的 `deploy_pi.sh` 是我们经 Mac 跳板部署的脚本，换环境需要改主机名。
- App：`cd family_care/android && ./gradlew assembleDebug`（JDK 17）。默认后端地址写在 `app/build.gradle.kts` 的 `DEFAULT_SERVER`，连不上时 App 会扫描手机所在 /24 网段的 8100 端口。

报警接口细节见 [报警接口.md](报警接口.md)。

---

## 4. 算法细节

### 4.1 LD2450 协议（`parse_frame`）

- 串口 256000 8N1，雷达上电后约 10 帧/秒主动上报（实测 11.2 fps，`captures/vert2`）。
- 定长 30 字节：帧头 `AA FF 03 00` + 3 个目标 × 8 字节 + 帧尾 `55 CC`。
- 每个目标：x、y、速度各 2 字节（小端，**最高位 1 表示正数**，低 15 位是绝对值；x、y 单位 mm，速度 cm/s），再加 2 字节距离分辨率。全 0 表示该槽位没有目标。
- 所以**最多同时 3 个目标**，这是雷达固件的上限。

### 4.2 竖装测高（`Vert`）

把雷达绕前向轴转 90° 后，它的方位角方向变成了俯仰方向：

```
h = vert_height + vert_sign × x_raw      （离地高度，米）
r = hypot(x_raw, y_raw)                  （到雷达的直线距离）
```

测到的是人体**反射最强处的高度**，大致在躯干/重心附近，不是头顶身高。`captures/vert2` 实测：站立中位 1.12 m，坐/蹲 0.84 m；单帧区分站/坐的 AUC 0.82，0.94 m 作分界时准确率 83%。

### 4.3 两块雷达配对（`fuse_height`）

水平雷达给出 (x, y)，竖装雷达给出 (h, r)。按“直线距离差”贪心配对，差 < 0.8 m 才配上（两块雷达装在一起，测距只差约 1.5 cm）。配上的目标在网页上显示高度和站/坐状态（平滑 + 迟滞：>1.0 m 站立，<0.9 m 坐/蹲，<0.4 m 很低）。

### 4.4 跌倒判定（`FallDetector`，只用竖装雷达）

对同一个雷达目标编号：

1. 先看到它“立着”：1 秒中位高度 > 0.85 m；
2. 2.5 秒内中位高度掉到 0.45 m 以下，且“立着”和“变低”时的距离差 < 0.6 m；
3. 之后持续 3 秒都在低位（回到 0.60 m 以上就取消；丢目标超过 1 秒也取消）→ 报警。

防误报的三条规则都来自实测误报：

- 只看 3 m 以内（4.3 m 处坐着的人，测角误差把高度读成 0.25 m）；
- 原始坐标与上一帧完全相同的帧不算（LD2450 丢目标后会冻住旧值）；
- 第 2 条的距离约束（编号被别的目标占用时不会接上）。

报警保持到有人确认（网页按钮或 `POST /api/alarm/ack`）；人重新站起只标记 `recovered`。

### 4.5 看护 App 的提醒逻辑（`family_care/server`）

现场网页在低位 3 秒就报警；App 的提醒要等低位**持续超过阈值**（默认 60 秒，可设 30–90 秒；为现场演示放开到最短 3 秒）才建事件、推到家人手机。没到阈值就起身，后端自动确认雷达的报警。推送靠 App 前台服务的 SSE 长连接，**没有接 FCM**。

### 4.6 场地分区推断（`infer_zones.py`）

0.25 m 格子统计：速度 >0.25 m/s 算走动，<0.12 m/s 算停留；走动轨迹段数多的格子 → 通道；停留时间长且有多段不同停留 → 停留区（某段连续停留占比 ≥0.6、≤15 分钟且多半落在通道上的，算临时停留，仍归通道）；几乎一直不动、抖动 < 5 cm、占时长 > 40% → 固定反射；四周有人走、中间无人进入的空洞 → 障碍（柜台?）。规则全文见文件头注释。

---

## 5. 数据目录（`captures/`）

| 目录 | 内容 |
|---|---|
| `calib1`、`run1`、`door1` | 雷达 + 摄像头同步录制，用来求雷达→画面的叠加参数（原始帧没进仓库，只留了样张和检测结果） |
| `calib2` | 装盒后重新标定（叠加参数 CX 344 / K −295 / A 648） |
| `vert1`、`vert2` | 竖装 LD2450 测高，站/坐/蹲 |
| `side1`、`side2`、`jump1`、`squat2..5` | LD6004 的标定和蹲起测试（最终放弃 LD6004 的依据） |
| `traj1` | 黑客松会场 40 分钟人流轨迹（12-19 11:50–12:30），分区推断的输入 |
| `traj2`、`traj3` | 其他时段轨迹 |
| `hall1` | 比赛日（12-20）10 分钟轨迹 |

`*.jsonl` 每行一个 JSON：`events.jsonl` 是 `/events` 的完整快照（含竖装雷达原始目标），`traj*.jsonl` 是约 5 Hz 的精简轨迹（`tools/traj_log.py` 的输出格式）。时间戳是 Unix 秒。

---

## 6. 实测结果与局限（请先看这一节再评价）

**已经验证的：**

- 两块 LD2450 + 树莓派 5 从 12-17 起部署在会场，录了一段 40 分钟的会场人流（`traj1`）和多段较短的录制；
- 隔着磨砂玻璃会议室的墙定位、报警（`media/fall_real.mp4`、`media/fall_sync.mp4`）；
- 竖装测高能区分站立和坐/蹲（AUC 0.82，`captures/vert2`）；
- 坐、蹲动作回放 0 次报警；约 63 分钟无标注人流回放 ≤2 次报警（2.2 节）；
- 看护后端 27 个测试通过，App 在安卓模拟器上走通“倒地 → 家人手机响铃 → 确认平安 → 现场报警解除”。

**没有验证、不能宣称的：**

- **跌倒检出率（漏报率）**：没有带标注的真实跌倒雷达录制。演示视频里录到了倒地报警，但次数少、由队员表演，不能当统计结论。阈值是按坐/蹲数据定的临时值。
- **长期误报率**：只有约 1 小时人流数据，且无标注。
- **人数**：LD2450 硬件上限 3 个目标；人多时会丢目标或合并。
- **覆盖范围**：水平方向约 ±60°、最远约 6 m（代码里 5.5 m 截断）；跌倒只判 3 m 内；竖装雷达的水平覆盖只有约 ±35°，人偏到侧面测不到高度。
- **穿墙**：只在磨砂玻璃、薄隔板上验证过；砖墙、混凝土、金属无法穿透。烟雾、黑暗不影响毫米波是物理原理，我们没有专门测试。
- **姿态**：只有“重心高度”一个量，分不清“躺在地上手在动”和“躺着不动”，也分不清“主动坐到地上”和“摔倒”。
- **安全**：接口是明文 HTTP、无鉴权（看护后端只有演示令牌），只适合内网/Tailscale。
- **ESP32 版本**：尚未实现，见 [HARDWARE.md](HARDWARE.md) 第 2 节。
