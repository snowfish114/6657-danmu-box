"""
PyQt6 透明弹幕浮层
参考 DanmuAI 的 overlay.py 设计，实现：
- 全屏透明窗口 + 鼠标穿透 + 始终置顶
- 弹幕文本描边渲染（QPainterPath 高质量路径）
- 60fps 脏区渲染循环
- Win32 原生点击穿透增强
"""

import sys
import time
from PyQt6.QtWidgets import QWidget, QApplication
from PyQt6.QtCore import (
    Qt, QTimer, QRect, QPointF, QRectF,
    QBasicTimer, QTimerEvent,
)
from PyQt6.QtGui import (
    QPainter, QPixmap, QColor, QFont,
    QPen, QPainterPath, QFontMetrics, QPaintEvent,
)
from engine import DanmuEngine, DanmuItem


# ─── Win32 原生窗口增强 ───────────────────────────

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _SWP_NOMOVE = 0x0002
    _SWP_NOSIZE = 0x0001
    _SWP_NOACTIVATE = 0x0010
    _SWP_SHOWWINDOW = 0x0040
    _HWND_TOPMOST = -1
    _GWL_EXSTYLE = -20
    _WS_EX_LAYERED = 0x00080000
    _WS_EX_TRANSPARENT = 0x00000020

    user32 = ctypes.windll.user32
    user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND,
        wintypes.INT, wintypes.INT,
        wintypes.INT, wintypes.INT, wintypes.UINT,
    ]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, wintypes.INT]
    user32.GetWindowLongW.restype = wintypes.LONG
    user32.SetWindowLongW.argtypes = [wintypes.HWND, wintypes.INT, wintypes.LONG]

    def apply_click_through(hwnd: int) -> None:
        """设置 Win32 原生鼠标穿透"""
        ex_style = user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
        new_style = ex_style | _WS_EX_LAYERED | _WS_EX_TRANSPARENT
        user32.SetWindowLongW(hwnd, _GWL_EXSTYLE, new_style)

    def reassert_topmost(hwnd: int) -> None:
        """重申 TOPMOST 置顶"""
        user32.SetWindowPos(
            hwnd, _HWND_TOPMOST, 0, 0, 0, 0,
            _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE | _SWP_SHOWWINDOW,
        )
else:
    def apply_click_through(hwnd: int) -> None:
        pass

    def reassert_topmost(hwnd: int) -> None:
        pass


# ─── 颜色方案 ──────────────────────────────────────

WARM_COLORS = [
    QColor(255, 255, 255),   # 白
    QColor(255, 200, 100),   # 暖橙
    QColor(255, 160, 160),   # 浅粉
    QColor(255, 230, 120),   # 金黄
    QColor(180, 255, 180),   # 浅绿
    QColor(255, 180, 255),   # 浅紫
    QColor(160, 220, 255),   # 浅蓝
]

COOL_COLORS = [
    QColor(200, 240, 255),   # 冰蓝
    QColor(180, 220, 255),   # 天蓝
    QColor(200, 255, 200),   # 薄荷绿
    QColor(180, 180, 255),   # 淡紫
    QColor(200, 255, 230),   # 青绿
    QColor(220, 200, 255),   # 薰衣草
    QColor(255, 220, 200),   # 奶油
]

ALL_WHITE = [QColor(255, 255, 255)]

COLOR_MAPS = {
    "warm": WARM_COLORS,
    "cool": COOL_COLORS,
    "white": ALL_WHITE,
}


class DanmuOverlay(QWidget):
    """全屏透明弹幕浮层"""

    def __init__(self, engine: DanmuEngine, color_mode: str = "warm"):
        super().__init__()
        self.engine = engine
        self.color_mode = color_mode
        self.colors = COLOR_MAPS.get(color_mode, WARM_COLORS)
        self._color_index = 0

        # ── 窗口属性：透明 + 置顶 + 鼠标穿透 ──
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.BypassWindowManagerHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setStyleSheet("background: transparent;")

        # ── 字体 ──
        self.font = QFont("Microsoft YaHei", engine.font_size)
        self.font.setWeight(QFont.Weight.Bold)
        self.font_metrics = QFontMetrics(self.font)

        # ── 预渲染缓存 ──
        self._pixmap_cache: dict[int, QPixmap] = {}

        # ── 渲染循环 ──
        self._render_timer = QTimer(self)
        self._render_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._render_timer.timeout.connect(self._tick)
        self._render_timer.setInterval(16)  # ~60fps
        self._last_tick_time = time.perf_counter()

        # ── 脏区跟踪 ──
        self._dirty_rect = QRect()

    # ─── 公开方法 ──────────────────────────────────

    def show_on_screen(self, screen_index: int = 0):
        """在指定屏幕上全屏显示"""
        screens = QApplication.screens()
        if 0 <= screen_index < len(screens):
            geo = screens[screen_index].geometry()
        elif screens:
            geo = screens[0].geometry()
        else:
            return

        self.setGeometry(geo)
        self.engine.update_screen_geometry(geo.width(), geo.height())
        self.show()
        self._render_timer.start()
        self._last_tick_time = time.perf_counter()

        # Win32 原生穿透
        try:
            apply_click_through(int(self.winId()))
            reassert_topmost(int(self.winId()))
        except Exception:
            pass

    def start(self):
        """启动渲染"""
        if not self._render_timer.isActive():
            self._render_timer.start()
            self._last_tick_time = time.perf_counter()

    def stop(self):
        """停止渲染并隐藏"""
        self._render_timer.stop()
        self.hide()

    def next_color(self) -> QColor:
        """轮转获取下一个弹幕颜色"""
        color = self.colors[self._color_index % len(self.colors)]
        self._color_index += 1
        return color

    def clear_pixmap_cache(self):
        """清空预渲染缓存"""
        self._pixmap_cache.clear()

    # ─── 渲染循环 ──────────────────────────────────

    def _tick(self):
        """每帧更新"""
        if not self.isVisible():
            return

        now = time.perf_counter()
        dt = now - self._last_tick_time
        self._last_tick_time = now

        # 限制最大 dt 防止卡顿后跳帧
        dt = min(dt, 0.1)

        # 更新引擎
        self.engine.update(dt)

        # 触发重绘
        if self.engine.has_active_items():
            self.update()
        else:
            # 无弹幕时降低刷新率
            self._render_timer.setInterval(100)

        if self.engine.active_count > 0:
            self._render_timer.setInterval(16)

    # ─── 弹幕渲染 ──────────────────────────────────

    def _render_pixmap(self, item: DanmuItem) -> QPixmap:
        """预渲染单条弹幕为 QPixmap（带描边）"""
        text = item.content
        # 测量文本尺寸
        text_rect = self.font_metrics.boundingRect(text)
        w = text_rect.width() + 16
        h = text_rect.height() + 12

        dpr = self.devicePixelRatio()
        pm = QPixmap(int(w * dpr), int(h * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pm)
        painter.setFont(self.font)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        # 计算文本基线位置
        baseline_y = text_rect.height() + 4

        # ── 描边 + 填充（高质量路径） ──
        path = QPainterPath()
        path.addText(8, baseline_y, self.font, text)

        # 黑色描边
        outline_pen = QPen(QColor(0, 0, 0, 200))
        outline_pen.setWidth(4)
        outline_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        outline_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(outline_pen)
        painter.drawPath(path)

        # 彩色填充（兼容 tuple 和 QColor）
        color = item.color_rgb
        if isinstance(color, tuple):
            color = QColor(*color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPath(path)

        painter.end()

        # 更新实际宽度
        item.width = w

        return pm

    def paintEvent(self, event: QPaintEvent):
        """Qt 绘制事件"""
        if not self.engine.has_active_items():
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        for track in self.engine.tracks:
            for item in track.items:
                # 跳过完全透明的
                if item.alpha < 0.02:
                    continue

                # 获取或创建预渲染像素图
                pixmap = self._pixmap_cache.get(id(item))
                if pixmap is None:
                    pixmap = self._render_pixmap(item)
                    if item.width != pixmap.width():
                        item.width = pixmap.width()
                        item.update_right_edge()
                    self._pixmap_cache[id(item)] = pixmap

                # 绘制
                painter.setOpacity(item.alpha)
                painter.drawPixmap(
                    QPointF(item.x, item.y - pixmap.height() / 2),
                    pixmap
                )

        painter.setOpacity(1.0)
        painter.end()

        # 清理已离屏弹幕的缓存
        active_ids = set()
        for track in self.engine.tracks:
            for item in track.items:
                active_ids.add(id(item))
        stale = [key for key in self._pixmap_cache if key not in active_ids]
        for key in stale:
            del self._pixmap_cache[key]
