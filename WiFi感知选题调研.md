# ESP32 WiFi 人体感知 · 黑客松选题与可行性调研

> 调研日期：2026-12-06｜现有硬件：4 × ESP32-S3｜距比赛约 2 周
> 说明：文中数字均标了来源；“论文数字”大多来自小样本、固定房间的实验，实际部署通常更差。

---

## 0. 先纠正两个前提

### 0.1 参考视频用的不是 WiFi 感知
视频《I Built Wall Hacks in Real Life》（Basically Homeless，2026-03）的开源仓库是 [Mr-Homeless/HumanRadar](https://github.com/Mr-Homeless/HumanRadar)：
- 测人靠的是 **24GHz 毫米波雷达 HLK-LD2450**（每个模块最多同时跟踪 3 人、6m 内、10Hz 输出 X/Y 坐标和速度），自己的位置靠 **UWB（DW3000）三边定位**。
- ESP32-C3 只负责把雷达数据通过 WiFi 发给树莓派，**WiFi 本身没有用来感知人**。
- 结论：想复刻“视频效果”，最快的路线是毫米波雷达，而不是 WiFi CSI。

### 0.2 “能采集四肢数据的新算法”（大概率指 RuView / wifi-densepose）目前不能直接拿来用
- [ruvnet/RuView（原 wifi-densepose）](https://github.com/ruvnet/wifi-densepose) 2026 年初爆火，号称能用 ESP32 穿墙识别 17 个人体关键点，还能测呼吸和心率。
- 它自己 README 的数字：**ESP32 上跑的 17 关键点模型 PCK@20 = 3.0%**（基本不可用），推理路径还是 stub；宣传的 82.69% 是在公开数据集 MM-Fi 上的结果，不是 ESP32 实测。README 还写了“WiFi-only 无法分离两个人”，心率等生命体征“未验证”。
- 早期版本被审计出用随机数填 CSI，被指为“AI 生成的空壳”（[CNX Software](https://www.cnx-software.com/2026/03/26/ruview-project-leverages-esp32-nodes-for-presence-detection-pose-estimation-and-breathing-heart-rate-monitoring/)、[Cybernews](https://cybernews.com/security/viral-github-project-wifi-see-through-walls/)）。后来版本有了真实固件，但没有独立复现过姿态效果。
- 可以借用的部分：它的 ESP32 CSI 采集固件、存在检测功能。

---

## 1. 技术水平分级：ESP32-S3 单天线 CSI 实际能做到什么

ESP32-S3：只支持 2.4GHz 和 802.11n，**单天线**，因此相位不可靠（各板晶振不同步）。常用做法是只用幅度、一发多收。乐鑫官方给的各芯片 CSI 能力排序是 **C5 > C6 > C3 ≈ S3 > ESP32**（[ESP-Techpedia](https://docs.espressif.com/projects/esp-techpedia/en/latest/esp-friends/solution-introduction/esp-csi/esp-csi-solution.html)）。

| 能力 | 当前水平（证据） | 两周内可行性 |
|---|---|---|
| 有人/无人、运动检测 | 成熟，官方 [esp-csi](https://github.com/espressif/esp-csi) 的 `wifi_sensing_demo` 和开源 [ESPectre](https://github.com/francescopace/espectre) 可直接用（支持 Home Assistant）。但**静止不动的人**很难检测，周围有人走动会干扰 | ✅ 高，1–2 天能跑通 |
| 活动分类（走/坐/躺/弯腰） | 固定房间、固定摆放、自己采数据训练时可达 80–95%；换房间后大幅下降（[CSI-Bench, NeurIPS 2025](https://arxiv.org/html/2505.21866v2) 跨环境/跨设备的准确率都明显下降） | ✅ 中高（demo 级） |
| 跌倒检测 | 论文：两块 ESP32 准确率 93.1%（[arXiv 2611.15532](https://arxiv.org/abs/2611.15532)），4 个环境里 >96%（[Leeds 等](https://eprints.whiterose.ac.uk/id/eprint/202278/8/Deep_Learning_Based_Fall_Detection_Using_WiFi_Channel_State_Information.pdf)）。**严格用没见过的录音测试**：ESP32-S3 项目准确率只有 81%，跌倒召回 95%，但**精确率只有 59%**（误报多）（[Ken35943/SG_106B07](https://github.com/Ken35943/SG_106B07)） | ⚠️ 中，能演示，误报要靠融合压下去 |
| 呼吸率 | 人静止、距离 1–3m：LSTM + 20s 窗口误差 0.09 次/分钟（[PulseFi](https://arxiv.org/html/2510.24744)）；纯信号处理约 2.6 次/分钟（[VitalCSI 综述](https://pmc.ncbi.nlm.nih.gov/articles/PMC12788229/)） | ⚠️ 中，只能在静止状态下演示 |
| 心率 | ESP32 上没有可靠的公开验证 | ❌ 不建议承诺 |
| 人数统计 | 1–3 人粗略；RuView 自己承认 WiFi-only 分不开两个人 | ⚠️ 低 |
| 2D/3D 骨架（四肢） | **专业多天线设备**的 SOTA：同房间 MPJPE ≈ 156–168mm，跨人 ≈ 190–221mm，**跨房间 ≈ 300mm**（MM-Fi 基准，[GraphPose-Fi](https://arxiv.org/pdf/2511.19105)、[C-MambaPose](https://arxiv.org/pdf/2606.13700)）。CMU 的 DensePose-from-WiFi 换一个没见过的布局，AP 从 43.5 掉到 27.3（[arXiv 2301.00250](https://arxiv.org/pdf/2301.00250)）。**ESP32 实测**：4 块 ESP32 + 相机当老师，3.8 分钟数据、单房间，PCK@0.1≈0.63，但作者承认训练集和测试集有数据泄漏，数字偏高，后续已暂停（[gavmc/CSI](https://github.com/gavmc/CSI)） | ⚠️ 低：只能做到“同一人、同一房间、看起来像”的粗骨架 |
| 手指/手部关键点 | 没检索到 WiFi 估计 21 点手部骨架的成果，只有手势分类 | ❌ |
| 步态身份识别 | 2→6 人时 92%→80%（WiWho），50 人 top-1 只有 79%（[WifiU](https://cs.nju.edu.cn/ww/papers/ubicomp16_gait.pdf)），11 人 76%（[GaitSense](https://tns.thss.tsinghua.edu.cn/widar3.0/data/TOSN_GaitSense_paper.pdf)）。都要求单人、按固定路线走、每人注册 10–50 个样本、换环境要重训 | ⚠️ 低 |

**一个反复出现的共性问题**：WiFi 信号由房间的多径结构决定，**换房间、换摆放、换设备，模型就要重新采数据**。比赛现场就是一个“新房间”，而且 2.4GHz 拥挤、围观的人一直在走动，这是最大的风险。

---

## 2. 三个选题逐个评估

### A. 养老院/居家老人监护 —— ⭐⭐⭐⭐⭐ 推荐
- **痛点真实，可以直接引用**：跌倒是我国 65 岁及以上老年人因伤害死亡的首位原因（国家卫健委疾控局 & 中国疾控中心慢病中心《[预防老年人跌倒健康教育核心信息](https://ncncd.chinacdc.cn/xzzq/202409/t20240923_311832.htm)》）。
- **WiFi 的真实卖点是隐私**：卫生间、卧室不能装摄像头，而跌倒恰恰常发生在这些地方。
- **行业背景**：IEEE 802.11bf（WLAN 感知标准）已于 2025-09-26 正式发布（[IEEE 802.11 WG](https://www.ieee802.org/11/)），以后路由器可以原生支持感知，可以讲“零新增硬件”的故事。Origin Wireless 等公司已经在做商用 WiFi 养老监护。
- **评委大概率会问**：“为什么不用毫米波雷达？”有行业对比认为毫米波跌倒检测更准、更成熟。建议的回答是：**WiFi 负责整屋覆盖和穿墙（复用现有 WiFi），毫米波负责高风险点位（卫生间）的精确判定，两者融合降低误报**。
- **差异化建议**：不只做“跌倒报警”，可以加上
  1. 多房间活动轨迹和长时间无活动报警（比跌倒识别更稳）；
  2. 卧床时显示呼吸波形；
  3. 夜间起夜次数等行为趋势；
  4. 用 LLM 自动生成“护理日报”，作为黑客松加分项。

### B. 具身智能数据低成本采集 —— ⭐ 不建议做主线
- **精度量级不匹配**：机器人模仿学习需要手腕 6DoF 和手指关节，精度要到 cm 甚至 mm；WiFi 最好的结果在同环境约 15cm、跨环境约 30cm，而且没有手指。
- **逻辑自相矛盾**：训练 WiFi 姿态模型本身就要相机提供标签（DensePose-WiFi、gavmc/CSI 都是这样），“用 WiFi 替代相机采数据”说不通。
- **现成的低成本方案已经很强**：手持夹爪 + 相机（UMI 类方案）、手机 AR、MediaPipe、IMU 动捕。
- **可以保留的一个角度**：把 WiFi 感知当作机器人的“第六感”。比如墙后有人跌倒，家庭机器人收到信号后过去查看。这样能和选题 A 合并成“养老 + 具身”的故事，但会增加工作量。

### C. 海关可疑步态识别（走私） —— ⭐ 不建议
- **科学依据不足**：在模拟边境走私实验里，观察者根据“紧张行为”判断谁在走私，准确率只有 **48% / 39.2%，低于随机**（Mann 等 2020，见 [Frontiers 综述](https://pmc.ncbi.nlm.nih.gov/articles/PMC7767987/)）。隐藏负重达到体重的 20% 时，对步态关节动力学**没有显著影响**（[PMC8846570](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC8846570/)）。TSA 的行为识别项目 SPOT 也被评估为无效。“Liar's Walk” 报告的 88% 来自小规模摆拍数据集（[arXiv 1912.06874](https://arxiv.org/pdf/1912.06874)）。
- **技术条件不满足**：WiFi 步态识别要求单人、固定路线、事先注册；海关大厅多人同时走动，CSI 会混在一起。
- **合规和舆论风险**：步态属于生物识别信息，在《个人信息保护法》里算敏感个人信息；“AI 判定谁可疑”容易被评委追问误判和歧视问题。
- **如果一定要做海关场景，可以换题**：用 WiFi CSI **检测包里的金属和液体**。Rutgers 2018 年的研究用商用多天线 WiFi，危险物检测率超过 95%，材质识别约 90%；局限是金属箱会挡住信号，而且结果是在多天线设备上做的（[IEEE 8433142](https://ieeexplore.ieee.org/document/8433142/)、[论文 PDF](https://www.winlab.rutgers.edu/~yychen/daisylab/papers/Towards%20In%20baggage%20Suspicious%20Object%20Detection%20Using%20Commodity%20WiFi.pdf)）。换到 ESP32 单天线上难度更高，属于高风险高回报。

---

## 3. 推荐方案：WiFi + 毫米波 双模态隐私养老监护

```
[ESP32-S3 #1 发射: ESP-NOW 广播, 固定信道]
        │ 2.4GHz
        ├──> [ESP32-S3 #2 接收] ─┐
        ├──> [ESP32-S3 #3 接收] ─┼─ 串口/UDP ─> 上位机: 预处理 → 轻量模型(1D-CNN/LSTM) → 状态机
        └──> [ESP32-S3 #4 接收] ─┘                          │
[毫米波: LD2450 跟踪位置 / 60GHz 跌倒或呼吸模块] ─────────────┤ 融合判定 → 报警推送 + 大屏 + LLM 护理日报
[USB 摄像头 + MediaPipe/YOLO-pose: 仅训练期自动打标签, 部署时拔掉]
```

技术亮点（答辩时讲）：
1. **跨模态自动标注**：训练期用摄像头给 CSI 自动打标签，部署时拔掉摄像头，做到隐私友好。
2. **一发三收空间分集**：把 4 块 S3 用满，弥补单天线的不足。
3. **WiFi + 雷达证据融合**：压低跌倒误报。
4. **现场 5 分钟快速标定流程**：直接回应“换环境要重训”的通病。

---

## 4. 两周排期（倒排）

| 天 | 任务 | 产出 |
|---|---|---|
| D1–2 | 用现有 4 块 S3 跑通 esp-csi 的 `csi_send` / `csi_recv`，上位机实时画幅度热力图 | 能看到人走过时 CSI 波动 |
| D3–4 | 运动/存在检测；搭好相机与 CSI 的时间戳同步采集管线 | 采集脚本 |
| D5–8 | 采数据：多人轮流做，跌倒倒在垫子上，每类 ≥50–100 段；训练轻量模型，**按录音/时段划分测试集**，防止数据泄漏 | 分类模型 + 真实测试指标 |
| D9–10 | 接入毫米波模块，做融合判定和报警 | 报警链路 |
| D11–12 | 前端大屏、呼吸波形、LLM 护理日报 | 演示界面 |
| D13–14 | **现场标定流程彩排**、录好备用演示视频、准备答辩 | 可上台的 demo |

现场风险和应对：
- **围观的人走动会干扰 CSI**：esp-csi 官方也提醒“测试时环境里不要有其他人走动”。应对办法是用帘子或隔板围出一个演示区，收发天线靠近演示区，阈值到现场重新标定。
- **2.4GHz 拥堵**：用 ESP-NOW 固定信道，或者自带路由器 / 用 ESP32 做发射端。
- **模型失效**：准备现场快速重采 + 微调流程，同时准备录屏兜底。

---

## 5. 采购清单（价格以下单时实际为准）

| 物品 | 数量 | 用途 | 参考价/来源 |
|---|---|---|---|
| 先确认现有 4 块 S3 是不是 **-1U（IPEX 外接天线座）** 版本 | — | PCB 天线有方向性，乐鑫建议用外接天线 | — |
| ESP32-S3-DevKitC-1U + 2.4G 胶棒天线 | 2–4 | 如果现有的是 PCB 天线版，就换外接天线版；多出来的可以加更多接收节点 | 淘宝几十元/块 |
| HLK-LD2450（24GHz 多目标跟踪） | 1–2 | 视频同款，位置跟踪和演示保底 | eBay 约 $7.5（[来源](https://www.ebay.de/itm/134581480268)） |
| 60GHz 跌倒雷达：Seeed MR60FDA2 套件（含 XIAO ESP32C6，ESPHome 即插即用）或海凌科 LD6002C | 1 | 跌倒融合判定 | Seeed $24.9（[来源](https://www.electronics-lab.com/seeed-studio-mr60bha2-and-mr60fda2-60ghz-mmwave-sensor-kits-with-xiao-esp32c6-for-fall-breathing-and-heartbeat-detection/)） |
| HLK-LD6002（60GHz 呼吸心跳，1.5m 内单人） | 1 | 呼吸对照或兜底 | 海凌科商城 ¥79.8 / 立创 ¥77.18（[来源](https://item.szlcsc.com/39621844.html)） |
| USB 摄像头 | 1 | 仅训练期自动打标签 | ~¥100 |
| 体操垫 / 瑜伽垫 | 1 | 安全地采集跌倒数据 | — |
| （可选）ESP32-C5-DevKitC-1 | 2 | 双频 + Wi-Fi 6，乐鑫 CSI 排名第一；需要 ESP-IDF ≥5.5，社区例程少，适合有余力时尝试 | 约 $15/块（[CNX](https://www.cnx-software.com/2025/04/30/esp32-c5-mass-production-esp32-c5-devkitc-1-board/)） |
| （可选）独立路由器、USB Hub、5V 电源、支架 | — | 稳定环境和布置 | — |

---

## 6. 可直接复用的开源资源
- 乐鑫官方 [espressif/esp-csi](https://github.com/espressif/esp-csi)：`get-started`（收发和路由器模式）、`esp-radar/wifi_sensing_demo`（运动和存在检测，支持现场训练）、`esp-crab`（C5 共晶振双接收，相位可用）。
- [ESPectre](https://github.com/francescopace/espectre)：开箱即用的运动检测，带 Home Assistant 集成和已训练权重。
- [gavmc/CSI](https://github.com/gavmc/CSI)：4 节点 ESP32 + YOLO-pose 当老师的 CSI 姿态管线，结构上和本方案最接近，可以直接参考。
- ESP32 CSI 数据集：[Marcolini/esp32s3-csi-har-2025](https://huggingface.co/datasets/Marcolini/esp32s3-csi-har-2025)（S3 单板，约 20Hz）、[WiFi-Wild](https://zenodo.org/records/18431784)、[BhuvanB1405 跌倒/活动 9 类](https://github.com/BhuvanB1405/wifi-csi-activity-fall-detection)。下载时先查魔搭社区有没有镜像。
- 由于跨环境泛化差，**公开数据集只适合预训练或调通代码，最终还是要用自己在现场采的数据**。

---

## 7. 主要来源
- HumanRadar 仓库：https://github.com/Mr-Homeless/HumanRadar ；Hackster 报道：https://www.hackster.io/news/this-diy-rig-lets-you-see-through-walls-0282a607acd0
- RuView：https://github.com/ruvnet/wifi-densepose ；争议：https://github.com/ruvnet/RuView/issues/37 、https://cybernews.com/security/viral-github-project-wifi-see-through-walls/
- 乐鑫 CSI 方案介绍：https://docs.espressif.com/projects/esp-techpedia/en/latest/esp-friends/solution-introduction/esp-csi/esp-csi-solution.html
- WiFi 感知泛化综述：https://arxiv.org/pdf/2503.08008 ；CSI-Bench：https://arxiv.org/html/2505.21866v2
- MM-Fi 数据集：https://arxiv.org/pdf/2305.10345
- IEEE 802.11bf-2025：https://standards.ieee.org/ieee/802.11bf/11574/
- 欺骗/走私行为识别综述：https://pmc.ncbi.nlm.nih.gov/articles/PMC7767987/

---

# 第二轮：加 5 块 ESP32-C5 能做到什么 + 高亮点方向

## 8. ESP32-C5 相比 S3 的真实增益

| 项目 | ESP32-S3 | ESP32-C5 | 对我们意味着什么 |
|---|---|---|---|
| 频段 | 仅 2.4GHz | 2.4 + 5GHz | **比赛现场 2.4GHz 必然拥堵，5GHz 干净很多，这是最实际的收益**；但 5GHz 穿墙能力更弱 |
| 每帧子载波 | HT20 52–56，HT40 114 | HE20 **242**（[ESP-IDF C5 文档](https://docs.espressif.com/projects/esp-idf/en/stable/esp32c5/api-guides/wifi-driver/wifi-vendor-features.html)） | 频域采样更密，但**带宽仍然只有 20MHz**（HE 只支持 20MHz，40MHz 只在 11n HT40 下有），距离分辨率约 c/2B ≈ 7.5m，**做不了 ToF 测距或成像** |
| 波长 | 12.5cm | 约 5.5cm（5GHz） | 对微小位移（呼吸）的相位灵敏度约为 2 倍 |
| 天线 | 单天线 | 单天线 | **板间相位不相干**：ESPARGOS 论文指出，即使共用参考时钟，ESP32 的 PLL 初相在每次复位或换信道后都会变（[整理](https://gist.github.com/YoraiLevi/efa0ce2b02a26f735ccbf6f7df323de8)）。所以用开发板**做不了 AoA 测向，也做不了“WiFi 相机”** |
| 软件成熟度 | 成熟 | ESP-IDF ≥5.5.2 才正式支持；已知的坑有 lltf12 打包格式、5GHz 下 12-bit LLTF 的 CSI 冻结问题（[Scwan/esp32c5-csi-examples](https://github.com/Scwan/esp32c5-csi-examples)） | 要预留 1–2 天专门调通 C5 |

能做到“看见 WiFi 方向”的相干阵列，要么是乐鑫的 esp-crab（两颗 C5 共用晶振，硬件文件没公开），要么是斯图加特大学的 [ESPARGOS](https://espargos.net/)（8 颗 ESP32 相干阵列），两周内都拿不到。

**结论**：5 块 C5（约 $15/块）值得买，主要理由是**5GHz 抗现场干扰**、**节点数量**和**呼吸灵敏度**。但它不会让我们“看见骨架”。

## 9. 9 节点能做到的定位水平
- 3–4 个 ESP32 接收、单房间、事先采指纹：网格分类准确率约 82%（43 个网格点，[MDPI Future Internet 2025](https://www.mdpi.com/1999-5903/17/9/395)），或者中位误差在 1m 以内（35 个网格点，三条链路）。房间中央的效果更好。
- 一个爱好者用 4 节点 XIAO ESP32 做存在检测，和 24GHz 毫米波对比的一致率约 80%，作者原话是“节点越多越准，但标定越麻烦”（[Hackster](https://www.hackster.io/limengdu0117/esp-csi-diy-wifi-human-presence-detection-f80508)）。
- 单人做到区域级定位可行；两个人以上很难。

## 10. 高亮点方案：「WiFi 透视数字孪生 + 空间 Agent」

保留养老和隐私监护的社会价值，但 demo 不再只是“跌倒报警”。分层实现，前面的层是后面的保底：

| 层 | 内容 | 可行性 |
|---|---|---|
| L1 必做 | 双频双网：4×S3 组 2.4GHz 网，5×C5 组 5GHz 网。**隔着墙或帘子**做单人的区域定位，加上活动分类（无人/走/坐/躺/跌倒） | 高 |
| L2 技术亮点 | **毫米波当老师、WiFi 当学生**：标定时 LD2450 在房间内给出人的 x/y 坐标，**自动标注** CSI 定位数据，不用摄像头、也不用人工打标签，**现场 5 分钟完成重标定**，正面解决“换环境就失效” | 中高 |
| L3 视觉冲击 | 3D 数字孪生（Three.js）：用定位结果驱动数字人的位置，用活动类别驱动预置动画；人静止躺着时叠加 C5 测出的呼吸波形。**要讲清楚这是活动驱动的动画，不是逐关节的骨架** | 高 |
| L4 AI 趋势 | 空间记忆 Agent：感知事件写进时序库，LLM 用工具调用回答“刚才有人进书房吗”“爷爷昨晚起夜几次”，并用自然语言主动告警。学术上这是 2025–2026 的前沿（[Wi-Chat](https://www.alphaxiv.org/abs/2502.12421)、[WirelessSenseLLM](https://arxiv.org/pdf/2605.14070)、[CSI-TextBench](https://arxiv.org/pdf/2610.34616)） | 高（LLM 只读结构化事件，不直接读 CSI） |

## 11. 其他备选点子
- **WiFi 隔空体感游戏/乐器**：评委可以亲自上手，互动性最强。但精细手势跨用户识别只有 45–85%（[GesFi](https://arxiv.org/pdf/2601.03825)），所以要用“站到哪个区域、动作幅度大小”这类粗粒度交互，ESPectre 已经有浏览器小游戏的先例。
- **具身机器人的“穿墙第六感”**：WiFi 发现墙后有人跌倒，机器人自主过去查看。需要现成的机器人底盘，工作量大，但能把具身智能的故事接上。
- **WiFi 隐私攻防**：先演示“路由器能知道你在干嘛”，再做一个物理层干扰装置，比如舵机带动的随机反射面（思路类似 IRShield）。要注意不能做主动干扰发射，这在《无线电管理条例》下是违法的。

## 12. 工程注意
- HE20 的 CSI 一行约 2kB，100Hz 时单节点约 200kB/s，超过 921600 波特率的上限。要么走 USB-Serial-JTAG，要么只传幅度、子载波降采样，要么用二进制格式。
- 9 个节点建议全部用 USB 接一个带供电的 Hub，由上位机统一打时间戳。
- C5 建议买 **-1U（IPEX）版本配双频胶棒天线**：小型 FPC 天线在 5GHz 下 VSWR 约 4.6、效率约 28%。

---

# 第三轮：不限 ESP32，毫米波路线头脑风暴

## 13. LD2450 的真实能力和坑
- 规格：24GHz FMCW，1 发 2 收；约 6m 距离，水平 ±60°；10Hz 刷新；**最多同时跟踪 3 个目标**，输出每个目标的 x/y 坐标和速度；eBay 上约 $7.5 一个。
- **静止的人会消失**：海凌科官方回复 SCREEK 时说得很明确，“ld2450 does not support stationary detection”（[SCREEK FAQ](https://screek.io/2a/usage-faq)）。
- **两个人靠得近会合并成一个**：在同一距离上要相隔约 1m 才能分开（1T2R 结构，每个距离单元只能估一个方位）。实测还发现目标会“漂移”0.6–2m，连续两目标帧里有 19% 坐标被冻结不更新（[ld2450-field-notes](https://github.com/stvnhvlk-sketch/ld2450-field-notes)）。
- **墙面和金属会反射出幽灵目标**；**多个雷达不能正对着装**，否则会互相干扰（[官方手册](https://www.manualslib.com/manual/3439736/Hi-Link-Hlk-Ld2450.html)）。
- 穿墙效果：24GHz 穿石膏板、木板还行，穿混凝土和砖墙会大幅衰减，**第一天就要实测**。
- 互补件：**HLK-LD6004**（60GHz，2 发 2 收，输出 x/y/z 三维坐标，**能区分运动和静止**，3 人，约 $7–14，[海凌科](https://www.hlktech.com/Goods-347.html)），可以用来补“静止的人”和“身高、姿态”这两个短板。

## 14. 想要“四肢”的话：点云毫米波
- TI IWR6843AOPEVM（60GHz，3 发 4 收，输出点云，自带 3D People Tracking demo）：TI 官网约 $172，DigiKey $206（[TI](https://www.ti.com/product/IWR6843AOPEVM/part-details/IWR6843AOPEVM)）。
- 毫米波点云估骨架的研究水平：同一批受试者约 2.7–6cm（MARS 数据集）；**换成没见过的人约 6.5–12cm**（MM-Fi、mRI、SUPER）；手腕这类肢体末端误差最大（[FAU 论文](https://www.mad.tf.fau.de/files/2022/03/thesis_Eduardo_final.pdf)、[mmChainPose](https://www.sciencedirect.com/science/article/abs/pii/S0925231225026918)）。
- 对比一下：**这比 WiFi（跨环境约 30cm）好一个数量级**。MM-Fi 数据集用的也是 IWR6843 系列，可以拿来预训练。

## 15. 点子菜单

| 点子 | 酷度 | 可行性 | 硬件 |
|---|---|---|---|
| ① **透视眼 AR**：多个雷达融合，用手机看到墙后的人 | ★★★★★ | ★★★★ | 5×LD2450 + 2×LD6004 + 安卓手机 |
| ② **真人“雷达扫描”对抗游戏**：类似 CoD 里的 UAV，队员手机上能呼叫一次 3 秒的雷达扫描 | ★★★★★ | ★★★★ | 同 ① |
| ③ 无穿戴多人体感空间：投影随人移动，适合沉浸式艺术和交互地板 | ★★★★ | ★★★★★ | LD2450 + 投影仪 |
| ④ 雷达自动追光灯/云台：舞台跟随，透视跟踪 | ★★★★ | ★★★★ | LD2450 + 舵机云台 |
| ⑤ **毫米波骨架驱动数字人/人形机器人仿真**（具身方向） | ★★★★★ | ★★★ | IWR6843AOPEVM |
| ⑥ 全屋无感生命体征网 + LLM 管家（养老） | ★★★ | ★★★★★ | LD2450 + LD6004 + LD6002 |

## 16. 推荐组合：①+② 做主体，⑥ 讲社会价值

**和原视频拉开差距的四点：**
1. **用手机 ARCore/WebXR 的 SLAM 定位手机自己，不用 UWB 锚点**：拿一张二维码贴在雷达坐标原点，扫一下就完成对齐，省掉 5 个锚点的部署。
2. **多雷达共识融合**：真人会被多个雷达同时看到，幽灵目标通常只出现在单个雷达里，再用卡尔曼滤波加数据关联，既能去掉幽灵，又能突破单雷达 3 人的上限。
3. **静止记忆**：LD6004 负责盯静止的人，LD2450 负责运动的人，人停下来不会“消失”；再用 z 坐标判断站、坐、躺、倒地。
4. **游戏模式**加 **LLM 空间管家模式**：同一套底座，两种叙事。

**技术栈**：每个雷达配一个 ESP32（现有的 S3 够用，或者买 C3 SuperMini）→ UART 转 WiFi UDP/WebSocket → 上位机融合 → Web 大屏 + 安卓 WebXR AR。原视频的开源代码 [HumanRadar](https://github.com/Mr-Homeless/HumanRadar) 可以参考它的架构，答辩时要说明哪些是自己做的。

---

# 第四轮：官方支持 —— 松果CAM 开发板 + MiniCPM-o 5 内测 API

## 17. 是什么
- **松果CAM** 就是 Sipeed MaixCAM2：AX630C 芯片，带摄像头、2.4 寸触摸屏、双麦克风、扬声器、Wi-Fi 6、六轴 IMU，PMOD 引出 20 个 IO（UART/I2C/SPI 都有），系统是 Ubuntu 22.04 + MaixPy（[MaixCAM2 维基](https://wiki.sipeed.com/hardware/zh/maixcam/maixcam2.html)、[pineacam-docs](https://github.com/TheNight-Watch/pineacam-docs)）。
- **模型跑在云端**：通过 `api.modelbest.cn` 调用，**必须联网**。`minicpm-o5-realtime` 走 WSS 全双工协议，支持 Function Call，比赛选手可以使用。另外还有 MiniCPM-V 4.7（看图）和 VoxCPM2（语音合成）。
- **CPM Harness**（板上的智能体，闭源）：前台由 MiniCPM-o 5 实时看、听、说；后台模型（可选）负责执行多步任务。**可以用 HTTP/MCP 自定义工具，最多 64 个**，模型会主动调用你的服务；还带 SQLite 记忆，能跨会话检索。

## 18. 和我们方案的结合点
- **空间管家的语音入口**：注册一个 HTTP 工具 `get_room_status`，指向我们的雷达融合服务，就能对 o5 说话提问，比如“爷爷现在在哪”“昨晚起夜几次”。集成成本很低。
- **透视窗**：用板载屏幕加摄像头，把墙后的雷达目标叠加到画面上。固定机位就行，IMU 只有六轴、没有磁力计，偏航角会漂，所以不适合拿在手上做。
- **雷达直连**：PMOD 口的 UART 可以直接接 LD2450 / LD6004。

## 19. 坑和待确认
- **主动开口没有文档**：Harness 的工具只能由模型发起调用，没写外部程序怎么推送事件让 o5 主动说话。跌倒后“主动询问”需要绕路：自己的程序直连 realtime API，用 session.init 带上事件；或者用 VoxCPM2 先合成一句播报。**要在支持群里问清楚。**
- **隐私叙事有冲突**：Harness 前台必须用 video 模式，也就是摄像头一直开着。可以做成**隐私分级**：卫生间和卧室只用雷达，客厅才放松果CAM。
- **依赖云和网络**：现场 WiFi 拥堵会拖慢响应，要自带手机热点。
- **开发板数量有限、要审核**：核心 demo 不能依赖它拿到手。API 在笔记本上也能直接调用，可以作为 Plan B。

---

# 第五轮：要不要自己画 PCB（2026-12-07）

## 20. 结论
- **能做，但它提升的是“工程完成度”，不是“感知能力”。** 雷达能看到什么，取决于雷达芯片（LD2450 是 1T2R、LD6004 是 2T2R）和融合算法。自己画载板，雷达不会看得更清楚。
- **雷达本体不能自己画。** 24/60 GHz 天线需要射频板材和仿真，两周内做不出来。我们能画的只有**载板**：在一块板上放模组、电源、接口、指示灯。
- **时间只够打一版**：如果 12-09 前下单，嘉立创经济型贴片的官方工期是 PCB 2–3 天 + 贴片 1–3 天，再加顺丰运输，最早 12-14 左右到手，离比赛约 5 天，没有改版的余地。所以 PCB 不能放在关键路径上，同时要用杜邦线搭一套原型做兜底。

## 21. 值得画的板：雷达节点板（每个节点一块，共 5 块）
- ESP32-S3 或 C3 模组：天线伸出板边，下方净空。
- LD2450 插座（1.5 mm 4P）和 LD6004 插座（1.27 mm 排针）。
- **独立的 3.3 V 电源给 LD6004**：手册要求 3.1–3.5 V；如果用 DC-DC，开关频率要 ≥ 2 MHz；有资料说电源要能提供 1 A 以上。开发板自带的 LDO 还要同时给 ESP32 的 WiFi 供电，容易掉电重启。这是载板**真正能解决的问题**。
- 加速度计：自动测量安装俯仰角和横滚角，减少多雷达融合时的坐标误差。这是载板能带来的**少数功能性增益**。
- WS2812 灯环：灯光“朝向”被探测到的人，是现场最直观的视觉效果。
- USB-C 供电，加螺丝孔，方便装进 3D 打印外壳或上三脚架。

## 22. 做法和风险
- 工具链：KiCad 9（本机还没装）+ kicad-cli 做 ERC/DRC 和 Gerber 导出 + Freerouting 自动布线；嘉立创下单需要 Gerber、BOM 和坐标文件。由 AI 生成原理图和布局，**人必须在 KiCad 里过一遍，再看嘉立创的 DFM 检查结果**。
- 控制规模：双层板、≤ 10×10 cm（可以用免费打样券）；只用嘉立创基础库元件，让工厂贴片；直插件自己焊。
- 风险：第一版板出错的概率不低，常见的是封装选错、TX/RX 接反、天线下面铺了铜；时间和物流都很紧。
- 投入产出：观众看到的是**外壳**，不是 PCB。如果只为“产品感”，3D 打印外壳加成品模组，花的时间更少，效果更明显。

来源：[JLCPCB 原型贴片服务](https://jlcpcb.com/solutions/pcb-prototype-assembly)、[嘉立创免费打样规则](https://www.jlc.com/portal/server_guide_65083.html)、[嘉立创 SMT](https://www.jlc.com/portal/newV2/smt.jsp)、[LD2450 手册](https://cdn.shopify.com/s/files/1/0792/0959/5187/files/HLK-LD2450-Instruction-Manual.pdf?v=1712943888)、[ESPHome LD6004](https://esphome.io/components/sensor/ld6004/)、[LD6004 产品手册](https://seengreat.com/upload/file/138%20LD6004/LD6004%20Module%20Product%20Manual_en.pdf)。

---

# 第六轮：雷达能不能挪、WiFi 上限、房间建模（2026-12-08）

## 23. 雷达的连接和摆放
- **连接**：LD2450 只要接 4 根线（5V、GND、TX、RX，TX 和 RX 要交叉接）。它的插座是 1.5 mm 间距，排针是 2.0 mm，**普通 2.54 mm 杜邦线插不上**，需要转接线。开发阶段可以不用 ESP32，直接用 CH340 接电脑。
- **能挪，但工作时不能动**：雷达默认“不动的东西是背景”，把它扣掉。雷达自己一动，墙和家具都会被当成移动目标，满屏都是幽灵。每次挪完都要重新**标定**，也就是告诉系统这台雷达在哪、朝哪个方向。
- **自动标定**值得做：让一个人走 30 秒，把各雷达看到的轨迹对齐，就能反解出每台雷达的位置和朝向。演示时可以讲“随手一摆，走一圈就好”。

## 24. WiFi 的上限
- 分辨率取决于**带宽和天线数**，和是不是 WiFi 无关。
- **理论上限 vs 我们手上的 ESP32**：

  | 设备 | 带宽 | 距离分辨率 c/2B | 天线 / 相位 |
  |---|---|---|---|
  | ESP32-S3 | 20 / 40 MHz | 7.5 / 3.75 m | 单天线，相位不可靠 |
  | WiFi 6（如 Intel AX210） | 160 MHz | ≈ 0.94 m | 2 天线 |
  | WiFi 7 | 320 MHz | ≈ 0.47 m | — |
  | LD2450 | 250 MHz | ≈ 0.6 m | 2 根接收天线 |

  顶配 WiFi 在纸面上和 LD2450 差不多，而且穿透真墙更强、不用额外设备。但要用到顶配，得换硬件、花几个月做研究。
- **论文里的实际水平**（单人追踪，Intel 5300 三天线网卡）：
  - 原论文自报：IndoTrack 中位误差 35 cm，Widar2.0 0.75 m。
  - 别的团队复现：中位误差 1.1–1.3 m，90% 分位最差达到 4 m。
  - 多人追踪更难。
- **穿透**：频率越低穿得越好。WiFi（2.4/5 GHz）穿砖墙、混凝土墙明显强于 24/60 GHz 雷达。这一点 WiFi 确实赢。

## 25. 提前扫描房间布局，能不能改善 WiFi？
- **布局不是 WiFi 的瓶颈，测量里的信息量才是。** 墙和家具这些静态路径，背景相减就能去掉，用不着地图。真正缺的是带宽和天线，地图补不上这些。
- **仿真也救不了**：WiFi-JEPA（2026）用 Sionna 射线追踪生成仿真数据做预训练：
  - 只用真实数据预训练：误差 97.1 mm。
  - 用仿真数据预训练：100.1 mm，没有更好。
  - 换成逼真的人体模型反而更差：110.3 mm。
  - Great-X 也指出，粗糙的几何模型会**高估**感知性能。
- **布局真正有用的地方（对雷达也成立）**：
  1. 选择雷达摆放位置；
  2. 约束轨迹：人不可能在墙里、柜子里；
  3. 过滤反射幽灵：墙面反射造成的假人会出现在墙另一侧的镜像位置，有了布局就能剔除；
  4. 作为透视画面的数字孪生底图。
- **可选的混合方案**：WiFi 穿真墙做粗感知（“隔壁有没有人、在不在动”），雷达在重点区域做精确定位。只在核心演示完成后再加。

来源：[Widar2.0](https://dl.acm.org/doi/pdf/10.1145/3210240.3210314)、[IndoTrack](https://dl.acm.org/doi/10.1145/3130940)、[WiDFS 复现](https://arxiv.org/pdf/2109.06006)、[WiVelo 复现](https://arxiv.org/pdf/2207.14072)、[WiFi-JEPA](https://arxiv.org/abs/2607.11064)、[Great-X](https://arxiv.org/html/2507.08716)、[WiFi 感知泛化综述](https://arxiv.org/abs/2503.08008)。
