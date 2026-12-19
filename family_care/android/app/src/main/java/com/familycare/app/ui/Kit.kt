package com.familycare.app.ui

import androidx.annotation.DrawableRes
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.painter.Painter
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.imageResource
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.familycare.app.R
import kotlin.math.roundToInt

// 设计稿配色：浅灰底、白卡片、近黑主按钮、橙色强调
object C {
    val bg = Color(0xFFF5F5F5)
    val card = Color.White
    val ink = Color(0xFF161616)
    val sub = Color(0xFF7D7D7D)
    val faint = Color(0xFFB4B4B4)
    val chip = Color(0xFFEAEAEA)
    val soft = Color(0xFFF3F3F3)
    val line = Color(0xFFEDEDED)
    val orange = Color(0xFFFA7A2E)
    val orangeText = Color(0xFFE0621A)
    val orangeSoft = Color(0xFFFFF1E8)
    val red = Color(0xFFE5484D)
}

@Composable
fun T(text: String, size: TextUnit = 16.sp, color: Color = C.ink, weight: FontWeight = FontWeight.Normal,
      modifier: Modifier = Modifier, align: TextAlign? = null, lineHeight: TextUnit = TextUnit.Unspecified, maxLines: Int = Int.MAX_VALUE) =
    Text(text, modifier, color = color, fontSize = size, fontWeight = weight, textAlign = align,
        lineHeight = lineHeight, maxLines = maxLines, style = TextStyle(letterSpacing = 0.sp))

@Composable
fun Ic(@DrawableRes id: Int, tint: Color = C.ink, size: Dp = 22.dp) =
    Icon(painterResource(id), null, Modifier.size(size), tint = tint)

/** 白色圆形按钮（返回、更多、历史等）。 */
@Composable
fun RoundBtn(@DrawableRes icon: Int, onClick: () -> Unit, bg: Color = C.card, tint: Color = C.ink, size: Dp = 50.dp) =
    Box(Modifier.size(size).clip(CircleShape).background(bg).clickable(onClick = onClick), Alignment.Center) {
        Ic(icon, tint, 24.dp)
    }

@Composable
fun TopBar(title: String, onBack: () -> Unit, @DrawableRes action: Int? = null, onAction: () -> Unit = {},
           dark: Boolean = false) {
    val bg = if (dark) Color(0x66FFFFFF) else C.card
    Row(Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        RoundBtn(R.drawable.ic_chevron_left, onBack, bg)
        T(title, 21.sp, weight = FontWeight.Bold, modifier = Modifier.weight(1f), align = TextAlign.Center)
        if (action != null) RoundBtn(action, onAction, bg) else Spacer(Modifier.size(50.dp))
    }
}

@Composable
fun CardBox(modifier: Modifier = Modifier, radius: Dp = 28.dp, bg: Color = C.card, pad: Dp = 0.dp,
            onClick: (() -> Unit)? = null, content: @Composable ColumnScope.() -> Unit) =
    Column(modifier.clip(RoundedCornerShape(radius)).background(bg)
        .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier).padding(pad), content = content)

@Composable
fun PrimaryBtn(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true,
               bg: Color = C.ink, fg: Color = Color.White, @DrawableRes icon: Int? = null) =
    Row(modifier.fillMaxWidth().height(56.dp).clip(RoundedCornerShape(28.dp))
        .background(if (enabled) bg else bg.copy(alpha = 0.35f)).clickable(enabled = enabled, onClick = onClick),
        horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
        if (icon != null) { Ic(icon, fg, 22.dp); Spacer(Modifier.width(10.dp)) }
        T(text, 18.sp, fg, FontWeight.Bold)
    }

@Composable
fun SecondaryBtn(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true) =
    Box(modifier.height(54.dp).clip(RoundedCornerShape(27.dp)).background(C.card)
        .clickable(enabled = enabled, onClick = onClick), Alignment.Center) {
        T(text, 17.sp, if (enabled) C.ink else C.faint, FontWeight.Medium)
    }

/** 图标圆底 + 标题 + 副标题 + 右侧文字 + ›，用于列表行。 */
@Composable
fun ListRow(@DrawableRes icon: Int?, title: String, sub: String? = null, value: String? = null,
            onClick: (() -> Unit)? = null, iconTint: Color = C.ink, iconBg: Color = C.soft, chevron: Boolean = onClick != null,
            valueColor: Color = C.sub) {
    Row(Modifier.fillMaxWidth().then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
        .padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        if (icon != null) {
            Box(Modifier.size(44.dp).clip(CircleShape).background(iconBg), Alignment.Center) { Ic(icon, iconTint, 21.dp) }
            Spacer(Modifier.width(14.dp))
        }
        Column(Modifier.weight(1f)) {
            T(title, 17.sp, weight = FontWeight.Medium)
            if (sub != null) { Spacer(Modifier.height(3.dp)); T(sub, 14.sp, C.sub) }
        }
        if (value != null) T(value, 15.sp, valueColor, maxLines = 1)
        if (chevron) { Spacer(Modifier.width(6.dp)); Ic(R.drawable.ic_chevron_right, C.sub, 18.dp) }
    }
}

@Composable
fun RowsCard(rows: List<@Composable () -> Unit>) = CardBox(Modifier.fillMaxWidth().padding(horizontal = 18.dp)) {
    rows.forEachIndexed { i, r ->
        if (i > 0) HorizontalDivider(Modifier.padding(horizontal = 18.dp), color = C.line)
        r()
    }
}

@Composable
fun SectionLabel(text: String) = T(text, 14.sp, C.sub, modifier = Modifier.padding(start = 22.dp, top = 18.dp, bottom = 10.dp))

/** 3D 插图：原图白底已在打包前转成透明通道（color-to-alpha），放在任何底色上都不露白方块。bg 参数保留兼容。 */
@Composable
fun Art(@DrawableRes id: Int, size: Dp, modifier: Modifier = Modifier, @Suppress("UNUSED_PARAMETER") bg: Color = C.card) =
    Image(painterResource(id), null, modifier.size(size), contentScale = ContentScale.Fit)

@Composable
fun Photo(@DrawableRes id: Int, modifier: Modifier) =
    Image(painterResource(id), null, modifier, contentScale = ContentScale.Crop)

/** 近 7 日柱状：一天一根，今天实心橙，其余渐变。没有数据的天画成小圆点。 */
@Composable
fun Bars(values: List<Int>, modifier: Modifier = Modifier, barW: Dp = 20.dp, gap: Dp = 9.dp) {
    val max = (values.maxOrNull() ?: 0).coerceAtLeast(1)
    Canvas(modifier) {
        val bw = barW.toPx(); val g = gap.toPx()
        val total = values.size * bw + (values.size - 1) * g
        var x = size.width - total
        values.forEachIndexed { i, v ->
            val last = i == values.lastIndex
            val h = if (v <= 0) bw else (size.height * (0.25f + 0.75f * v / max)).coerceAtLeast(bw)
            val top = size.height - h
            val brush = if (last) Brush.verticalGradient(listOf(C.orange, C.orange))
            else Brush.verticalGradient(listOf(Color(0xFFFB9A5C), Color(0xFFFFE7D6)), top, size.height)
            drawRoundRect(brush, Offset(x, top), Size(bw, h), CornerRadius(bw / 2), alpha = if (v <= 0) 0.35f else 1f)
            x += bw + g
        }
    }
}

@Composable
fun Pill(text: String, @DrawableRes icon: Int?, modifier: Modifier = Modifier, bg: Color = C.soft,
         iconBg: Color = C.card, iconTint: Color = C.ink, onClick: (() -> Unit)? = null, iconRight: Boolean = true) =
    Row(modifier.height(52.dp).clip(RoundedCornerShape(26.dp)).background(bg)
        .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier).padding(horizontal = 6.dp),
        verticalAlignment = Alignment.CenterVertically) {
        if (icon != null && !iconRight) {
            Box(Modifier.size(40.dp).clip(CircleShape).background(iconBg), Alignment.Center) { Ic(icon, iconTint, 20.dp) }
            Spacer(Modifier.width(10.dp))
        } else Spacer(Modifier.width(12.dp))
        T(text, 16.sp, modifier = Modifier.weight(1f), maxLines = 1)
        if (icon != null && iconRight) Box(Modifier.size(40.dp).clip(CircleShape).background(iconBg), Alignment.Center) { Ic(icon, iconTint, 20.dp) }
    }

@Composable
fun Dot(color: Color, size: Dp = 7.dp) = Box(Modifier.size(size).clip(CircleShape).background(color))

@Composable
fun Banner(text: String, color: Color = C.orangeText, bg: Color = C.orangeSoft, @DrawableRes icon: Int = R.drawable.ic_circle_alert,
           onClick: (() -> Unit)? = null) =
    Row(Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 6.dp).clip(RoundedCornerShape(18.dp)).background(bg)
        .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier).padding(14.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Ic(icon, color, 20.dp); Spacer(Modifier.width(10.dp)); T(text, 14.sp, color, modifier = Modifier.weight(1f))
        if (onClick != null) Ic(R.drawable.ic_chevron_right, color, 18.dp)
    }

fun Modifier.dim(on: Boolean) = if (on) this.alpha(0.45f) else this

@Composable
fun RowScope.Grow() = Spacer(Modifier.weight(1f))

@Composable
fun ColumnScope.Grow() = Spacer(Modifier.weight(1f))
