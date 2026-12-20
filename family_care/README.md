# 家人看护 App（倒地提醒）

队友交接包《家人看护_UI与开发交接包》的实现：安卓 App + 树莓派上的后端 + 和 radar-node 的适配。

```
竖装 LD2450 ──> radar-node (:8000, /api/alarm)            现场：网页/展示屏报警
                    │ 每秒轮询
                    ▼
               family-care (:8100, /v1)  ── SQLite care.db
                 · 雷达适配器：倒地后一直在低位，且严格超过阈值（默认 60 秒）→ reportFall
                 · 交接包 openapi.json 的 11 个接口
                 · GET /v1/me/stream（SSE）给 App 推送
                    │
                    ▼
               安卓 App（前台服务保持长连接 → 系统通知 → 提醒详情 → 接手 / 通知家人 / 确认平安）
                    │ 确认平安后
                    └──> radar-node POST /api/alarm/ack（停掉现场报警）
```

## 目录

| 路径 | 内容 |
|---|---|
| `server/server.py` | 后端（只用 Python 标准库），含雷达适配器 |
| `server/seed.json` | 预置家庭：妈妈的家 / 客厅终端 d1 / 小林（管理员）、姐姐、哥哥；演示用测试令牌 |
| `server/test_server.py` | 27 个测试，对照交接包验收用例 A02–A22 + 适配器 + HTTP/推送 |
| `server/family-care.service`、`deploy_pi.sh` | systemd 服务和部署脚本（经 Mac 跳板） |
| `android/` | Kotlin + Jetpack Compose 工程，9 个页面 + 弹层 |

## 运行

```bash
# 后端测试
python3 -I family_care/server/test_server.py
# 部署到树莓派（RESET=1 会清空数据库）
family_care/server/deploy_pi.sh
# 编译 App（JDK 17、Android SDK 在 ~/.local/opt 下）
cd family_care/android && JAVA_HOME=~/.local/opt/jdk-17 ./gradlew assembleDebug
```

App 登录页填家庭服务地址（默认 `http://100.116.157.21:8100`，即 lrd-pi 的 Tailscale 地址；在随身 WiFi 下可用 `http://192.168.100.102:8100`），选择演示身份进入。

被看护人电话：在树莓派 `~/family-care/env` 写 `CARE_CONTACT_PHONE=...` 后重启服务；不写时 App 提示“暂无联系电话”。

演示接口：服务带 `--demo` 启动时，`POST /v1/dev/fall`（管理员令牌）会直接生成一条“已超过阈值”的提醒，只走后端，不会让现场网页报警。正式使用应去掉 `--demo`。

## 和交接包的差异 / 仍需确认

- **硬件判定口径不同**：交接包要求终端给出“疑似倒地 + 仍在地面 + 连续未动秒数”。radar-node 只能给出“重心快速掉到低位”（t_start）和“之后是否重新站起”（recovered）。适配器把“一直在低位的时长”当作 continuousStillSec，分不出“在地上但手在动”。
- **现场报警时机不同**：radar-node 在低位约 2 秒就在网页/展示屏报警，交接包要求超过阈值才响铃。
- **未达阈值就起身时，适配器会自动确认 radar-node 的报警**（否则 radar-node 挂着旧报警、不会再报新的倒地）。可用 `--no-radar-ack-on-recover` 关闭。
- 推送没有接 FCM：靠 App 前台服务的 SSE 长连接，手机杀后台或断网期间收不到，重连后补发 24 小时内的消息。
- 登录、邀请家人、设备绑定/配网、无人响应的升级流程都没做（交接包本期也未定义）。
- 用 http 明文，只适合 Tailscale/内网；阈值原型约定是 30–90 秒，为现场演示放开到最短 3 秒（3、5、10…90）。3 秒误报会明显增多，正式使用建议 ≥30 秒。
