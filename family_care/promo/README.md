# 网页上的"家属手机 App 演示"视频怎么录

雷达网页（radar_node.py）右侧的手机外框播放两段录屏：平时循环播 `media/app_tour.mp4`，雷达报警时切到 `media/app_alarm.mp4`；网页上点一下手机也能预览报警流程。

1. 在树莓派上临时起一个演示后端（8101 端口，独立数据库，不推送到真实手机）：
   `cd ~/family-care && systemd-run --user --unit fc-showcase python3 -u server.py --port 8101 --db /tmp/showcase.db --demo`，
   再运行 `systemd-run --user --unit fc-showcase-dev python3 -u /tmp/showcase_dev.py http://127.0.0.1:8101 /tmp/showcase.db setup`。
   它会灌入 12 天看护记录和两条历史提醒，并每 8 秒模拟一次设备心跳。
2. 模拟器（Windows AVD，1080x2400）清空 App 数据后，登录 `http://100.116.157.21:8101`。打开状态栏演示模式和触摸点显示：
   `settings put global sysui_demo_allowed 1`，`settings put system show_touches 1`。
3. 在首页运行 `rec_tour.sh 输出.mp4` 和 `rec_alarm.sh 输出.mp4`。点击坐标按 1080x2400 写死，UI 改了要重新核对。
4. 转码：导览视频 1.3 倍速，报警视频从通知弹出前约 0.7 秒开始裁；输出 720 宽 H.264、CRF 27、faststart。
   screenrecord 只在画面变化时出帧，所以脚本结束前会改一下状态栏时钟，逼它把最后一屏写进去。
5. 把视频放进树莓派的 `~/radar/media/`。网页里字幕的时间点在 radar_node.py 的 `PCUE` 里，视频换了要跟着改。
6. 录完停掉 `fc-showcase-dev` 和 `fc-showcase`，并删除 `/tmp/showcase.db*`。

## 扫码下载（2026-12-20）

- 下载页：`http://123.207.72.67/app/`（我们自己的服务器，文件在 `/var/www/app/`）。
- `download_qr.png` 是纯二维码，`download_qr_poster.png` 是带标题说明的海报。
- 更新安装包：编好 `app-debug.apk` 后 `scp` 成 `/var/www/app/family-care-<版本>.apk`，再改 `index.html` 里的链接和版本号（二维码指向目录，不用重做）。
- App 0.2.0 默认连 `http://192.168.100.102:8100`（随身 WiFi MIFI-6322 里的树莓派）；连不上时扫手机所在 /24 网段的 8100 端口自动找（`Discover.kt`）。
