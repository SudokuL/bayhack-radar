#!/bin/bash
# 录 App 导览（重在展示各页面和弹层的 UI，每页点一两下）
ADB=/mnt/c/Users/efim/AppData/Local/Android/Sdk/platform-tools/adb.exe
cd /mnt/c
t(){ $ADB shell input tap $1 $2; sleep $3; }
k(){ $ADB shell input keyevent KEYCODE_BACK; sleep $1; }
sw(){ $ADB shell input swipe 540 $1 540 $2 600; sleep $3; }
$ADB shell am broadcast -a com.android.systemui.demo -e command clock -e hhmm $(TZ=Asia/Shanghai date +%H%M) >/dev/null
$ADB shell rm -f /sdcard/tour.mp4
$ADB shell screenrecord --bit-rate 8000000 /sdcard/tour.mp4 &
sleep 2.4
sw 1800 1100 1.0; sw 1100 1800 0.6          # 首页上下滑
t 776 672 1.8;  t 975 1812 0.9              # 卫生间（未绑定）弹层
t 540 1070 1.9                              # 客厅
t 790 1340 1.8                              # 倒地提醒
t 790 333 1.3;  t 290 333 0.9               # 夜间 / 日间
t 966 148 2.1;  t 975 1188 0.9              # 提醒规则说明
sw 1900 1000 0.9; t 500 2100 1.9; t 975 1614 0.9   # 生效时段
k 1.3
t 280 1340 1.8                              # 看护终端
t 540 1380 2.0; t 972 1328 0.9              # 设备连接
k 1.2
t 280 1800 2.0; sw 1700 1300 0.8; k 1.2     # 共同看护
t 790 1800 1.8                              # 看护记录
t 968 148 2.0;  t 975 1743 0.9              # 关于看护记录
t 540 1545 2.2; k 1.0                       # 昨天那条提醒的处理结果
k 1.2
sw 1900 1100 0.9; t 540 2058 2.0; t 540 2157 0.9   # 隐私设置
k 2.2                                       # 回首页
$ADB shell am broadcast -a com.android.systemui.demo -e command clock -e hhmm $(TZ=Asia/Shanghai date -d '+1 min' +%H%M) >/dev/null; sleep 1.2
$ADB shell pkill -INT screenrecord; sleep 2; wait
$ADB pull /sdcard/tour.mp4 'C:\Users\efim\AppData\Local\Temp\tour.mp4' >/dev/null && cp /mnt/c/Users/efim/AppData/Local/Temp/tour.mp4 "$1"
