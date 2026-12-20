package com.familycare.app

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.familycare.app.ui.Art
import com.familycare.app.ui.C
import com.familycare.app.ui.DeviceScreen
import com.familycare.app.ui.EventScreen
import com.familycare.app.ui.Fmt
import com.familycare.app.ui.HomeScreen
import com.familycare.app.ui.Ic
import com.familycare.app.ui.Loading
import com.familycare.app.ui.LogScreen
import com.familycare.app.ui.MembersScreen
import com.familycare.app.ui.PrimaryBtn
import com.familycare.app.ui.RoomScreen
import com.familycare.app.ui.RuleScreen
import com.familycare.app.ui.SheetHost
import com.familycare.app.ui.T
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.ZoneId

class MainActivity : ComponentActivity() {
    private val vm: AppVm by viewModels()
    private val askNotify = registerForActivityResult(ActivityResultContracts.RequestPermission()) { vm.syncNotify(true) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            MaterialTheme(colorScheme = lightColorScheme(primary = C.ink, background = C.bg, surface = C.bg)) {
                Root(vm)
            }
        }
        handle(intent)
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.RESUMED) {   // 回到前台刷新（包括拨号返回）
                if (vm.loggedIn) {
                    AlertService.start(this@MainActivity)
                    vm.refreshHome()
                    (vm.stack.lastOrNull() as? Screen.EventDetail)?.let { vm.reloadEvent(it.eventId) }
                    if (Build.VERSION.SDK_INT >= 33 && !Notifier.enabled(this@MainActivity) && !asked) {
                        asked = true; askNotify.launch(Manifest.permission.POST_NOTIFICATIONS)
                    }
                }
            }
        }
    }

    private var asked = false

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handle(intent)
    }

    private fun handle(i: Intent?) {
        val id = i?.getStringExtra(Notifier.EXTRA_EVENT) ?: return
        i.removeExtra(Notifier.EXTRA_EVENT)
        if (vm.loggedIn) vm.openEvent(id)     // 未登录先登录，不展示事件
    }
}

@Composable
fun Root(vm: AppVm) {
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val connected by Bus.streamConnected.collectAsState()
    Box(Modifier.fillMaxSize().background(C.bg)) {
        if (!vm.loggedIn) { LoginScreen(vm); return@Box }
        val h = vm.home
        if (h == null) { Loading(vm, vm.homeError); LaunchedEffect(Unit) { vm.refreshHome() }; return@Box }
        Fmt.zone = ZoneId.of(h.timezone)
        BackHandler(vm.stack.size > 1 || vm.sheet != null) { vm.back() }
        AnimatedContent(vm.stack.last(), transitionSpec = { fadeIn() togetherWith fadeOut() }, label = "nav") { s ->
            when (s) {
                Screen.Home -> HomeScreen(vm, h, connected)
                is Screen.RuleSetting -> RuleScreen(vm, h, s.deviceId)
                is Screen.Room -> RoomScreen(vm, h, s.areaId)
                is Screen.EventDetail -> EventScreen(vm, h, s.eventId)
                Screen.Log -> LogScreen(vm, h)
                is Screen.DeviceDetail -> DeviceScreen(vm, h, s.deviceId)
                Screen.Members -> MembersScreen(vm, h)
            }
        }
        SheetHost(vm, h)
        // 拨号：交给系统拨号页，由用户自己确认拨出
        vm.dialNumber?.let { n ->
            LaunchedEffect(n) {
                vm.dialNumber = null
                runCatching { ctx.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$n"))) }
                    .onFailure { vm.say("这台设备不支持拨号，请改用其他方式联系") }
            }
        }
        Toast(vm)
    }
}

@Composable
fun Toast(vm: AppVm) {
    val t = vm.toast ?: return
    LaunchedEffect(t.first) { delay(2600); if (vm.toast?.first == t.first) vm.toast = null }
    Box(Modifier.fillMaxSize().navigationBarsPadding().padding(bottom = 90.dp, start = 24.dp, end = 24.dp), Alignment.BottomCenter) {
        Box(Modifier.clip(RoundedCornerShape(20.dp)).background(Color(0xE6161616)).clickable { vm.toast = null }
            .padding(horizontal = 18.dp, vertical = 12.dp)) {
            T(t.second, 15.sp, Color.White)
        }
    }
}

@Composable
fun LoginScreen(vm: AppVm) {
    var server by remember { mutableStateOf(Settings.server) }
    var pick by remember { mutableStateOf(DEMO_USERS[0]) }
    var err by remember { mutableStateOf<String?>(null) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).statusBarsPadding().navigationBarsPadding().imePadding()
        .padding(horizontal = 22.dp)) {
        Spacer(Modifier.height(30.dp))
        Box(Modifier.fillMaxWidth(), Alignment.Center) { Art(R.drawable.art_bell, 150.dp, bg = C.bg) }
        T("家人看护", 32.sp, weight = FontWeight.Bold)
        Spacer(Modifier.height(6.dp))
        T("家里检测到疑似倒地时，第一时间提醒你和家人。", 15.sp, C.sub)
        Spacer(Modifier.height(26.dp))
        T("家庭服务地址", 14.sp, C.sub)
        Spacer(Modifier.height(6.dp))
        OutlinedTextField(server, { server = it }, Modifier.fillMaxWidth(), singleLine = true,
            shape = RoundedCornerShape(18.dp))
        T("连上现场 WiFi 后直接点「进入」即可；这个地址连不上时，会在同一 WiFi 里自动查找树莓派。", 12.sp, C.sub,
            modifier = Modifier.padding(top = 6.dp))
        Spacer(Modifier.height(20.dp))
        T("以谁的身份登录（演示账号）", 14.sp, C.sub)
        Spacer(Modifier.height(8.dp))
        DEMO_USERS.forEach { u ->
            Row(Modifier.fillMaxWidth().padding(vertical = 4.dp).clip(RoundedCornerShape(20.dp))
                .background(if (pick == u) C.card else C.chip).clickable { pick = u }.padding(14.dp),
                verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(40.dp).clip(CircleShape).background(if (pick == u) C.orange else C.card), Alignment.Center) {
                    Ic(R.drawable.ic_user_round, if (pick == u) Color.White else C.sub, 20.dp)
                }
                Spacer(Modifier.width(12.dp))
                T(u.name, 17.sp, weight = if (pick == u) FontWeight.Bold else FontWeight.Normal)
            }
        }
        if (err != null) T(err!!, 14.sp, C.red, modifier = Modifier.padding(top = 12.dp))
        Spacer(Modifier.height(22.dp))
        PrimaryBtn(if (vm.discovering) "正在同一 WiFi 里查找…" else if (vm.busy) "正在连接…" else "进入", { err = null; vm.login(server, pick) { err = it } }, enabled = !vm.busy)
        Spacer(Modifier.height(14.dp))
        T("演示账号是家庭服务里预置的测试身份，只用于内网联调。", 12.sp, C.sub, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(30.dp))
    }
}
