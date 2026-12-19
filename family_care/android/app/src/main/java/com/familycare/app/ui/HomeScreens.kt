package com.familycare.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.familycare.app.AppVm
import com.familycare.app.Device
import com.familycare.app.Home
import com.familycare.app.R
import com.familycare.app.Screen
import com.familycare.app.Sheet

@Composable
fun Loading(vm: AppVm, err: String?) = Column(Modifier.fillMaxSize().statusBarsPadding(), Arrangement.Center, Alignment.CenterHorizontally) {
    if (err == null) T("正在读取家庭信息…", 16.sp, C.sub)
    else {
        T("读取失败", 18.sp, weight = FontWeight.Bold); Spacer(Modifier.height(8.dp))
        T(err, 14.sp, C.sub, align = TextAlign.Center, modifier = Modifier.padding(horizontal = 32.dp))
        Spacer(Modifier.height(20.dp))
        PrimaryBtn("重试", { vm.refreshHome() }, Modifier.padding(horizontal = 60.dp))
        Spacer(Modifier.height(12.dp))
        T("退出登录", 15.sp, C.sub, modifier = Modifier.clickable { vm.logout() }.padding(10.dp))
    }
}

/** 离线缓存 / 推送未连上时的提示条。 */
@Composable
fun StaleBanners(vm: AppVm, connected: Boolean) {
    if (vm.homeError != null && vm.home != null)
        Banner("网络异常，显示的是 ${java.text.SimpleDateFormat("HH:mm", java.util.Locale.CHINA).format(vm.homeLoadedAt)} 的数据，状态可能已变化",
            onClick = { vm.refreshHome() })
    else if (!connected)
        Banner("提醒推送连接中断，正在重连。期间请留意 App 内记录", C.sub, C.chip, R.drawable.ic_refresh_cw)
}

// ---------------- P01 家庭首页

@Composable
fun HomeScreen(vm: AppVm, h: Home, connected: Boolean) {
    val dev = h.devices.firstOrNull()
    val bound = h.areas.firstOrNull { it.deviceIds.isNotEmpty() }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).statusBarsPadding().navigationBarsPadding()) {
        Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 18.dp, top = 22.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f).clickable { vm.sheet = Sheet.FamilyMenu }) {
                T(Fmt.greeting(), 15.sp, C.sub)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    T(h.householdName, 30.sp, weight = FontWeight.Bold); Spacer(Modifier.width(6.dp))
                    Ic(R.drawable.ic_chevron_down, C.ink, 22.dp)
                }
            }
            Row(Modifier.clip(RoundedCornerShape(30.dp)).background(C.card).clickable { vm.push(Screen.Members) }
                .padding(start = 6.dp, end = 16.dp, top = 6.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(42.dp).clip(CircleShape).background(C.soft), Alignment.Center) { Ic(R.drawable.ic_users, size = 21.dp) }
                Spacer(Modifier.width(10.dp))
                Column { T("${h.members.size} 人", 15.sp, weight = FontWeight.Bold); T("共同看护", 12.sp, C.sub) }
            }
        }
        StaleBanners(vm, connected)
        // 累计看护
        CardBox(Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 14.dp), onClick = { vm.push(Screen.Log) }) {
            Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(70.dp).clip(CircleShape).background(C.soft), Alignment.Center) {
                    Ic(R.drawable.ic_shield_check, C.orange, 30.dp)
                }
                Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f)) {
                    Row(verticalAlignment = Alignment.Bottom) {
                        T("${h.stats.careDays}", 40.sp, weight = FontWeight.Bold); Spacer(Modifier.width(4.dp))
                        T("天", 16.sp, modifier = Modifier.padding(bottom = 6.dp))
                    }
                    T("设备累计看护天数", 13.sp, C.sub)
                }
                Bars(h.stats.daily.map { it.careSec }, Modifier.width(110.dp).height(48.dp), 12.dp, 4.dp)
            }
        }
        // 房间标签
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 18.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(52.dp).clip(CircleShape).background(C.ink).clickable { vm.sheet = Sheet.AreaInfo(null) }, Alignment.Center) {
                Ic(R.drawable.ic_plus, Color.White, 24.dp)
            }
            h.areas.forEach { a ->
                val on = a.deviceIds.isNotEmpty()
                Spacer(Modifier.width(9.dp))
                Box(Modifier.height(52.dp).clip(RoundedCornerShape(26.dp)).background(if (on) C.card else C.chip)
                    .clickable { if (on) vm.push(Screen.Room(a.areaId)) else vm.sheet = Sheet.AreaInfo(a.name) }
                    .padding(horizontal = 22.dp), Alignment.Center) {
                    T(a.name, 16.sp, if (on) C.ink else C.sub, if (on) FontWeight.Bold else FontWeight.Normal)
                }
            }
        }
        // 房间大图
        if (bound != null) {
            val pending = h.latestEvent?.takeIf { it.status != "RESOLVED" }
            Box(Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 14.dp).aspectRatio(1.68f)
                .clip(RoundedCornerShape(30.dp)).clickable { vm.push(Screen.Room(bound.areaId)) }) {
                Photo(R.drawable.room_home, Modifier.fillMaxSize())
                Box(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(Color(0x33000000), Color.Transparent, Color(0x55000000)))))
                Row(Modifier.padding(18.dp), verticalAlignment = Alignment.CenterVertically) {
                    val st = dev?.stateText() ?: "未绑定"
                    Ic(if (st == "看护中") R.drawable.ic_shield_check else R.drawable.ic_circle_alert, Color.White, 20.dp)
                    Spacer(Modifier.width(6.dp)); T(st, 16.sp, Color.White, FontWeight.Bold)
                }
                Box(Modifier.align(Alignment.TopEnd).padding(12.dp).size(46.dp).clip(CircleShape).background(Color(0x99403A33)), Alignment.Center) {
                    Ic(R.drawable.ic_arrow_up_right, Color.White, 22.dp)
                }
                Row(Modifier.align(Alignment.BottomCenter).fillMaxWidth().padding(10.dp).clip(RoundedCornerShape(26.dp))
                    .background(Color(0x8C5C544B)).padding(horizontal = 18.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    T(bound.name, 21.sp, Color.White, FontWeight.Bold, Modifier.weight(1f))
                    Ic(R.drawable.ic_wifi, Color.White, 18.dp); Spacer(Modifier.width(6.dp))
                    val n = h.devices.count { it.areaId == bound.areaId && it.online }
                    T(if (n > 0) "$n 台设备在线" else "设备离线", 14.sp, Color.White)
                }
            }
            if (pending != null) Banner("${pending.areaName}疑似有人倒地 · ${pending.statusText(h)}，点击处理",
                onClick = { vm.openEvent(pending.eventId) })
        } else {
            Banner("还没有绑定看护终端", C.sub, C.chip, R.drawable.ic_info)
        }
        // 最近提醒 + 两个入口
        CardBox(Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 8.dp), radius = 30.dp) {
            Column(Modifier.padding(10.dp)) {
                CardBox(Modifier.fillMaxWidth(), radius = 24.dp, bg = C.soft) {
                    Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 12.dp, top = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                        T("最近提醒", 19.sp, weight = FontWeight.Bold, modifier = Modifier.weight(1f))
                        Row(Modifier.clickable { vm.push(Screen.Log) }.padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
                            T("全部记录", 14.sp, C.sub); Ic(R.drawable.ic_chevron_right, C.sub, 16.dp)
                        }
                    }
                    val e = h.latestEvent
                    if (e == null) T("暂无提醒", 15.sp, C.sub, modifier = Modifier.padding(16.dp))
                    else Row(Modifier.fillMaxWidth().clickable { vm.openEvent(e.eventId) }.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                        val open = e.status != "RESOLVED"
                        Box(Modifier.size(48.dp).clip(CircleShape).background(if (open) C.orange else C.card), Alignment.Center) {
                            Ic(R.drawable.ic_bell, if (open) Color.White else C.orange, 22.dp)
                        }
                        Spacer(Modifier.width(12.dp))
                        Column(Modifier.weight(1f)) {
                            T("${e.areaName}倒地提醒", 17.sp, weight = FontWeight.Medium)
                            T(Fmt.dayHm(e.triggeredAt), 13.sp, C.sub)
                        }
                        T(e.statusText(h), 15.sp, if (open) C.orangeText else C.sub, if (open) FontWeight.Bold else FontWeight.Normal)
                    }
                }
                Spacer(Modifier.height(10.dp))
                Row {
                    Tile("我的设备", "看护终端", R.drawable.art_device, dev?.let { if (it.online) "在线" else "离线" } ?: "未绑定",
                        R.drawable.ic_arrow_up_right, false, Modifier.weight(1f)) { dev?.let { vm.push(Screen.DeviceDetail(it.deviceId)) } }
                    Spacer(Modifier.width(10.dp))
                    Tile("倒地提醒", "提醒设置", R.drawable.art_bell, dev?.appliedLimitText() ?: "—",
                        R.drawable.ic_sliders_horizontal, true, Modifier.weight(1f)) { dev?.let { vm.push(Screen.RuleSetting(it.deviceId)) } }
                }
            }
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
fun Tile(cap: String, title: String, art: Int, foot: String, footIcon: Int, orange: Boolean, modifier: Modifier,
         bg: Color = C.soft, onClick: () -> Unit) =
    CardBox(modifier.height(190.dp), radius = 24.dp, bg = bg, onClick = onClick) {
        Box(Modifier.fillMaxSize()) {
            Column(Modifier.padding(start = 16.dp, top = 16.dp)) {
                T(cap, 13.sp, C.sub); Spacer(Modifier.height(2.dp)); T(title, 20.sp, weight = FontWeight.Bold)
            }
            Art(art, 92.dp, Modifier.align(Alignment.BottomEnd).padding(end = 8.dp, bottom = 54.dp), bg = bg)
            Pill(foot, footIcon, Modifier.align(Alignment.BottomCenter).fillMaxWidth().padding(8.dp),
                bg = if (bg == C.card) C.soft else C.chip.copy(alpha = 0.7f),
                iconBg = if (orange) C.orange else C.card, iconTint = if (orange) Color.White else C.ink)
        }
    }

// ---------------- P03 客厅设备

@Composable
fun RoomScreen(vm: AppVm, h: Home, areaId: String) {
    val area = h.areas.firstOrNull { it.areaId == areaId && it.deviceIds.isNotEmpty() }
    if (area == null) { vm.goHome(); return }
    val dev: Device? = h.devices.firstOrNull { it.areaId == areaId }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        Box(Modifier.fillMaxWidth().height(440.dp)) {
            Photo(R.drawable.room_living, Modifier.fillMaxSize())
            Column(Modifier.statusBarsPadding()) {
                TopBar(area.name, { vm.back() }, R.drawable.ic_ellipsis_vertical, { vm.sheet = Sheet.FamilyMenu }, dark = true)
            }
            Row(Modifier.align(Alignment.BottomCenter).padding(horizontal = 16.dp, vertical = 40.dp)) {
                val n = h.devices.count { it.areaId == areaId && it.online }
                Pill(if (n > 0) "$n 台在线" else "设备离线", R.drawable.ic_wifi, Modifier.weight(1f), Color(0xB3D9D4CE), Color(0xCCFFFFFF),
                    onClick = { dev?.let { vm.push(Screen.DeviceDetail(it.deviceId)) } }, iconRight = false)
                Spacer(Modifier.width(10.dp))
                Pill(dev?.appliedLimitText() ?: "—", R.drawable.ic_clock, Modifier.weight(1f), Color(0xB3D9D4CE), Color(0xCCFFFFFF),
                    onClick = { dev?.let { vm.push(Screen.RuleSetting(it.deviceId)) } }, iconRight = false)
            }
        }
        Column(Modifier.offset(y = (-24).dp).clip(RoundedCornerShape(topStart = 30.dp, topEnd = 30.dp)).background(C.bg)
            .padding(16.dp).navigationBarsPadding()) {
            Row {
                Tile("设备", "看护终端", R.drawable.art_device, dev?.stateText()?.let { if (it == "看护中") "在线" else it } ?: "未绑定",
                    R.drawable.ic_wifi, false, Modifier.weight(1f), C.card) { dev?.let { vm.push(Screen.DeviceDetail(it.deviceId)) } }
                Spacer(Modifier.width(12.dp))
                val r = dev?.appliedRule
                val night = r?.isNightNow() == true
                val on = r?.let { (if (night) it.night else it.day).enabled }
                Tile(if (night) "夜间" else "日间", "倒地提醒", R.drawable.art_bell,
                    when (on) { null -> "等待同步"; true -> "已开启"; false -> "已暂停" }, R.drawable.ic_bell, true, Modifier.weight(1f), C.card) {
                    dev?.let { vm.push(Screen.RuleSetting(it.deviceId)) }
                }
            }
            Spacer(Modifier.height(12.dp))
            Row {
                Tile("家庭", "共同看护", R.drawable.art_people, "${h.members.size} 人", R.drawable.ic_users, true, Modifier.weight(1f), C.card) {
                    vm.push(Screen.Members)
                }
                Spacer(Modifier.width(12.dp))
                Tile("今天", "看护记录", R.drawable.art_report, if (h.stats.todayEventCount > 0) "${h.stats.todayEventCount} 次提醒" else "暂无提醒",
                    R.drawable.ic_arrow_up_right, false, Modifier.weight(1f), C.card) { vm.push(Screen.Log) }
            }
            Spacer(Modifier.height(12.dp))
            CardBox(Modifier.fillMaxWidth(), onClick = { vm.sheet = Sheet.Privacy }) {
                Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                    Art(R.drawable.art_safe, 56.dp); Spacer(Modifier.width(14.dp))
                    T("隐私设置", 18.sp, weight = FontWeight.Medium, modifier = Modifier.weight(1f))
                    T("App 不接收画面", 14.sp, C.sub); Ic(R.drawable.ic_chevron_right, C.sub, 18.dp)
                }
            }
        }
    }
}

// ---------------- P08 设备详情

@Composable
fun DeviceScreen(vm: AppVm, h: Home, deviceId: String) {
    val d = h.devices.firstOrNull { it.deviceId == deviceId }
    if (d == null) { vm.goHome(); return }
    val area = h.areas.firstOrNull { it.areaId == d.areaId }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).statusBarsPadding().navigationBarsPadding()) {
        TopBar("看护终端", { vm.back() }, R.drawable.ic_ellipsis, { vm.sheet = Sheet.FamilyMenu })
        CardBox(Modifier.fillMaxWidth().padding(18.dp)) {
            Column(Modifier.fillMaxWidth().padding(vertical = 22.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                androidx.compose.foundation.Image(androidx.compose.ui.res.painterResource(R.drawable.art_device), null, Modifier.width(220.dp).height(150.dp))
                Spacer(Modifier.height(10.dp))
                T(d.name, 24.sp, weight = FontWeight.Bold)
                Spacer(Modifier.height(4.dp))
                val st = d.stateText()
                T(if (st == "看护中") "在线" else if (!d.online) "设备离线 · 最近更新 ${Fmt.ago(d.lastSeenAt)}" else st, 14.sp,
                    if (st == "看护中") C.sub else C.orangeText)
            }
        }
        SectionLabel("设备信息")
        RowsCard(listOf(
            { ListRow(R.drawable.ic_sofa, "所在区域", value = area?.name ?: "—", onClick = { vm.push(Screen.Room(d.areaId)) }) },
            { ListRow(R.drawable.ic_wifi, "连接状态", value = if (d.online) "已连接" else "离线", onClick = { vm.sheet = Sheet.Connection(d.deviceId) }) },
        ))
        SectionLabel("看护设置")
        RowsCard(listOf(
            { ListRow(R.drawable.ic_clock, "倒地提醒", value = d.appliedLimitText() + if (d.syncPending()) " · 待同步" else "",
                onClick = { vm.push(Screen.RuleSetting(d.deviceId)) }) },
            { ListRow(R.drawable.ic_shield, "隐私设置", value = "App 不接收画面", onClick = { vm.sheet = Sheet.Privacy }) },
            { ListRow(R.drawable.ic_users, "共同看护", value = "${h.members.size} 人", onClick = { vm.push(Screen.Members) }) },
        ))
        Spacer(Modifier.height(24.dp))
        PrimaryBtn("测试提醒", { vm.sendTest() }, Modifier.padding(horizontal = 18.dp))
        T("只给本机发一条测试通知，不产生真实提醒记录", 13.sp, C.sub, modifier = Modifier.fillMaxWidth().padding(12.dp), align = TextAlign.Center)
        Spacer(Modifier.height(16.dp))
    }
}

// ---------------- P09 共同看护

@Composable
fun MembersScreen(vm: AppVm, h: Home) {
    val order = listOf("第一", "第二", "第三", "第四", "第五", "第六")
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).statusBarsPadding().navigationBarsPadding()) {
        TopBar("共同看护", { vm.back() }, R.drawable.ic_user_round_plus, { vm.sheet = Sheet.Invite })
        CardBox(Modifier.fillMaxWidth().padding(18.dp)) {
            Column(Modifier.fillMaxWidth().padding(vertical = 18.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Art(R.drawable.art_people, 150.dp)
                T(h.householdName, 24.sp, weight = FontWeight.Bold)
                T("${h.members.size} 位看护人", 14.sp, C.sub)
            }
        }
        SectionLabel("看护联系人")
        RowsCard(h.members.sortedBy { it.priority }.map { m ->
            {
                ListRow(R.drawable.ic_user_round, if (m.userId == h.currentUserId) "我" else m.name,
                    "${order.getOrElse(m.priority - 1) { "第${m.priority}" }}联系人",
                    if (m.role == "ADMIN") "管理员" else "家人", onClick = { vm.sheet = Sheet.Permission(m.userId) })
            }
        })
        SectionLabel("被看护人")
        RowsCard(listOf({
            ListRow(R.drawable.ic_phone, h.contact.name, "手机联系", "联系${h.contact.name}", onClick = { vm.call(h.householdId, h.contact.name) })
        }))
        Spacer(Modifier.height(24.dp))
        PrimaryBtn("邀请家人", { vm.sheet = Sheet.Invite }, Modifier.padding(horizontal = 18.dp), icon = R.drawable.ic_user_round_plus)
        Spacer(Modifier.height(24.dp))
    }
}
