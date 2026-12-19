#!/bin/bash
# 录短报警：首页 → 倒地通知弹出 → 点开详情 → 我来处理
ADB=/mnt/c/Users/efim/AppData/Local/Android/Sdk/platform-tools/adb.exe
cd /mnt/c
$ADB shell am broadcast -a com.android.systemui.demo -e command clock -e hhmm $(TZ=Asia/Shanghai date +%H%M) >/dev/null
$ADB shell rm -f /sdcard/alarm.mp4
$ADB shell screenrecord --bit-rate 8000000 /sdcard/alarm.mp4 &
sleep 1.5
/mnt/c/Windows/System32/curl.exe -s -o NUL -X POST http://100.116.157.21:8101/v1/dev/fall -H "Authorization: Bearer demo-u1" -H "Content-Type: application/json" -d "{}"
sleep 1.8
$ADB shell input tap 540 200; sleep 1.8      # 点通知 → 提醒详情
$ADB shell input tap 286 2028; sleep 2.2     # 我来处理
$ADB shell am broadcast -a com.android.systemui.demo -e command clock -e hhmm $(TZ=Asia/Shanghai date -d '+1 min' +%H%M) >/dev/null; sleep 1.2
$ADB shell pkill -INT screenrecord; sleep 2; wait
$ADB pull /sdcard/alarm.mp4 'C:\Users\efim\AppData\Local\Temp\alarm.mp4' >/dev/null && cp /mnt/c/Users/efim/AppData/Local/Temp/alarm.mp4 "$1"
