"""
6657 弹幕投射器 — 监听剪贴板自动投射
你在 6657 烂梗复制器里复制弹幕 → 自动飞到屏幕上滚动显示。

用法: python demo.py
退出: 点击面板右上角 ×
"""

import sys
import random
import time
from pathlib import Path

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer

sys.path.insert(0, str(Path(__file__).parent))

from engine import DanmuEngine
from overlay import DanmuOverlay
from control_panel import ControlPanel


class DanmuProjector:
    """剪贴板监听 + 弹幕投射"""

    def __init__(self):
        # 引擎 & 浮层
        self.engine = DanmuEngine(max_tracks=8, speed=4.0, font_size=20)
        self.overlay = DanmuOverlay(self.engine, color_mode="warm")

        # 控制面板
        self.panel = ControlPanel(on_toggle=self._on_toggle)

        # 剪贴板监听
        self._clipboard = QApplication.clipboard()
        self._last_text: str = ""
        self._last_text_time: float = 0
        self._clipboard_timer = QTimer()
        self._clipboard_timer.timeout.connect(self._check_clipboard)
        self._clipboard_timer.setInterval(400)  # 400ms 检查一次

        # 状态
        self._running = False
        self._total_pushed = 0

        # 统计定时器
        self._stats_timer = QTimer()
        self._stats_timer.timeout.connect(self._update_stats)
        self._stats_timer.setInterval(1000)

    def start(self):
        """启动"""
        app = QApplication.instance()
        screen = app.primaryScreen().availableGeometry()
        self.panel.move(
            screen.right() - self.panel.width() - 20,
            screen.top() + 60,
        )
        self.panel.show()
        self.overlay.show_on_screen(0)

        # 绑定面板滑块到引擎/浮层
        self.panel._speed_slider.valueChanged.connect(self._on_speed_change)
        self.panel._size_slider.valueChanged.connect(self._on_size_change)
        self.panel._density_slider.valueChanged.connect(self._on_density_change)

        print("=" * 50)
        print("  6657 弹幕投射器 已启动")
        print("  打开 6657 烂梗复制器，复制弹幕 → 自动飞屏")
        print("  点击开关 [ON] 开始监听")
        print("=" * 50)

    def _on_speed_change(self, value: int):
        """速度滑块变化"""
        for track in self.engine.tracks:
            for item in track.items:
                item.speed = float(value) + random.uniform(-0.3, 0.3)

    def _on_size_change(self, value: int):
        """字体大小变化"""
        self.engine.font_size = value
        self.overlay.font.setPointSize(value)
        self.overlay.font_metrics = self.overlay.font_metrics.__class__(self.overlay.font)
        self.overlay.clear_pixmap_cache()

    def _on_density_change(self, value: int):
        """密度（最大轨道数）变化"""
        self.engine.max_tracks = value
        self.engine._setup_tracks()
        self.overlay.clear_pixmap_cache()

    def _on_toggle(self, checked: bool):
        """面板开关"""
        if checked:
            self._running = True
            self._clipboard_timer.start()
            self._stats_timer.start()
            self.overlay.start()
            print("\n[ON]  开始监听剪贴板...")
            print("      在 6657 烂梗复制器里复制弹幕试试")
        else:
            self._running = False
            self._clipboard_timer.stop()
            self._stats_timer.stop()
            self.engine.clear_dedup()
            print(f"\n[OFF] 停止监听，共投射 {self._total_pushed} 条弹幕")

    def _check_clipboard(self):
        """检查剪贴板是否有新弹幕"""
        try:
            text = self._clipboard.text()
        except Exception:
            return

        if not text:
            return

        text = text.strip()

        # 过滤条件
        if not self._is_valid_danmaku(text):
            return

        # 与上次相同 → 跳过
        if text == self._last_text:
            return

        # 去重时间窗口（同一文本 3 秒内不重复）
        now = time.time()
        if text == self._last_text and now - self._last_text_time < 3.0:
            return

        self._last_text = text
        self._last_text_time = now

        # 投射！选择颜色轮转
        color = self.overlay.next_color()
        self.engine.add_text(
            text,
            color_rgb=(color.red(), color.green(), color.blue()),
        )
        self._total_pushed += 1

    def _is_valid_danmaku(self, text: str) -> bool:
        """过滤无效文本"""
        if len(text) < 2:
            return False
        if len(text) > 200:
            return False
        # 过滤纯 URL
        if text.startswith("http://") or text.startswith("https://"):
            return False
        # 过滤纯数字/纯符号
        if text.isascii() and all(c.isdigit() or c in ".,;:!?+-*/=@#$%^&()[]{}|\\<>" for c in text):
            return False
        return True

    def _update_stats(self):
        """更新面板状态"""
        if self._running:
            count = self.engine.active_count
            self.panel.status_label.setText(f"运行中 · {count}条")


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    projector = DanmuProjector()
    projector.start()

    app.exec()


if __name__ == "__main__":
    main()
