"""
6657 弹幕投射器 — 便携版
纯 API 拉取 + PyQt6 渲染，无需 mitmproxy，拷贝即用。

用法: python main_simple.py
"""

import sys
import random
import os
from pathlib import Path

# PyInstaller 打包兼容：优先当前目录，其次源目录
_base = Path(sys._MEIPASS) if hasattr(sys, '_MEIPASS') else Path(__file__).parent
sys.path.insert(0, str(_base))

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer

# 以下模块已通过 PyInstaller datas 打包
from engine import DanmuEngine
from overlay import DanmuOverlay
from control_panel import ControlPanel
from danmu_fetcher import DanmuFetcher


class SimpleProjector:
    """轻量弹幕投射器，纯 API 拉取"""

    def __init__(self):
        self.engine = DanmuEngine(max_tracks=8, speed=4.0, font_size=20)
        self.overlay = DanmuOverlay(self.engine, color_mode="warm")
        self.panel = ControlPanel(on_toggle=self._on_toggle)
        self.fetcher = DanmuFetcher()

        self._projecting = False
        self._total_pushed = 0
        self._fetch_mode = "random"
        self._fetch_interval = 1.5
        self._fetch_batch = 2
        self._fetch_cycle = 0

        self._timer = QTimer()
        self._timer.timeout.connect(self._do_poll)

        self._stats_timer = QTimer()
        self._stats_timer.timeout.connect(self._update_stats)
        self._stats_timer.setInterval(2000)

        # 面板滑块绑定
        self.panel._speed_slider.valueChanged.connect(self._on_speed_change)
        self.panel._size_slider.valueChanged.connect(self._on_size_change)
        self.panel._density_slider.valueChanged.connect(self._on_density_change)

    def start(self):
        app = QApplication.instance()
        screen = app.primaryScreen().availableGeometry()
        self.panel.move(screen.right() - self.panel.width() - 20, screen.top() + 60)
        self.panel.show()
        self.overlay.show_on_screen(0)

        print("6657 弹幕投射器 便携版 已启动")
        print("右上角面板 → 点开关开始")

    def _on_toggle(self, checked: bool):
        if checked:
            self._projecting = True
            self.overlay.start()
            self._timer.start(int(self._fetch_interval * 1000))
            self._stats_timer.start()
            self.panel.switch.setChecked(True)
        else:
            self._projecting = False
            self._timer.stop()
            self._stats_timer.stop()
            self.engine.clear_dedup()
            self.panel.switch.setChecked(False)
            self.panel.status_label.setText("关闭")
            self.panel.status_label.setStyleSheet("color: #999;")
            print(f"停止，共投射 {self._total_pushed} 条")

    def _do_poll(self):
        if not self._projecting:
            return
        try:
            items = self.fetcher.fetch(mode=self._fetch_mode, batch_size=self._fetch_batch)
            for item in items:
                text = item.get("barrage", "").strip()
                if len(text) >= 2:
                    color = self.overlay.next_color()
                    self.engine.add_text(
                        text,
                        color_rgb=(color.red(), color.green(), color.blue()))
                    self._total_pushed += 1
            self._fetch_cycle += 1
            if self._fetch_cycle >= 8:
                self.fetcher.clear_seen()
                self._fetch_cycle = 0
        except Exception:
            pass

    def _update_stats(self):
        if self._projecting:
            self.panel.status_label.setText(f"运行中 · {self.engine.active_count}条 · 累计{self._total_pushed}")
            self.panel.status_label.setStyleSheet("color: #52C759;")

    def _on_speed_change(self, value: int):
        for track in self.engine.tracks:
            for item in track.items:
                item.speed = float(value) + random.uniform(-0.3, 0.3)

    def _on_size_change(self, value: int):
        self.engine.font_size = value
        self.overlay.font.setPointSize(value)
        self.overlay.font_metrics = self.overlay.font_metrics.__class__(self.overlay.font)
        self.overlay.clear_pixmap_cache()

    def _on_density_change(self, value: int):
        self.engine.max_tracks = value
        self.engine._setup_tracks()
        self.overlay.clear_pixmap_cache()


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    proj = SimpleProjector()
    proj.start()
    app.exec()


if __name__ == "__main__":
    main()
