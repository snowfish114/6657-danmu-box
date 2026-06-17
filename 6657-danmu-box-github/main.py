"""
6657 弹幕模拟器 — 主入口
从 sb6657.cn 数据库拉取真实弹幕，以透明浮层在桌面滚动展示。

使用方法：
  python main.py              # 默认配置启动
  python main.py --mode hot   # 指定拉取模式
  python main.py --config config.json  # 指定配置文件
"""

import sys
import json
import time
import signal
from pathlib import Path
from threading import Event, Thread

from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtCore import QTimer, Qt

from danmu_fetcher import DanmuFetcher
from engine import DanmuEngine
from overlay import DanmuOverlay
from tray import TrayManager


# ─── 默认配置 ──────────────────────────────────────

DEFAULT_CONFIG = {
    "api": {"base_url": "https://hguofichp.cn:10086", "timeout": 15},
    "fetch": {"mode": "hot", "interval_sec": 3.0, "batch_size": 3,
              "tags": "", "search_keyword": ""},
    "display": {"danmu_speed": 3.0, "font_size": 18, "max_tracks": 8,
                "color_mode": "warm"},
}


class DanmuSimulator:
    """6657 弹幕模拟器主控制器"""

    def __init__(self, config_path: str = None):
        # 加载配置
        self.config = self._load_config(config_path)
        self.cfg_api = self.config["api"]
        self.cfg_fetch = self.config["fetch"]
        self.cfg_display = self.config["display"]

        # 核心组件
        self.fetcher = DanmuFetcher(
            base_url=self.cfg_api["base_url"],
            timeout=self.cfg_api["timeout"],
        )
        self.engine = DanmuEngine(
            max_tracks=self.cfg_display["max_tracks"],
            speed=self.cfg_display["danmu_speed"],
            font_size=self.cfg_display["font_size"],
        )
        self.overlay = DanmuOverlay(
            engine=self.engine,
            color_mode=self.cfg_display["color_mode"],
        )
        self.tray = TrayManager(self)

        # 状态
        self._running: bool = False
        self._stop_event = Event()
        self._fetch_thread: Thread | None = None

        # 在屏幕上显示
        self.overlay.show_on_screen(0)

    # ─── 公开接口（托盘调用） ────────────────────────

    def toggle(self):
        """启动/停止切换"""
        if self._running:
            self.stop()
        else:
            self.start()

    def start(self):
        """启动弹幕拉取和显示"""
        if self._running:
            return
        self._running = True
        self._stop_event.clear()

        # 启动渲染
        self.overlay.start()

        # 启动拉取线程
        self._fetch_thread = Thread(
            target=self._fetch_loop,
            daemon=True,
            name="danmu-fetcher",
        )
        self._fetch_thread.start()

        self.tray.update_state(running=True)
        print(f"[Main] 启动 — 模式: {self.cfg_fetch['mode']}, "
              f"间隔: {self.cfg_fetch['interval_sec']}秒")

    def stop(self):
        """停止弹幕拉取和显示"""
        if not self._running:
            return
        self._running = False
        self._stop_event.set()

        self.overlay.stop()
        self.engine.clear_dedup()

        self.tray.update_state(running=False, danmu_count=0)
        print(f"[Main] 停止 — 共显示 {self.engine.total_displayed} 条弹幕")

    def switch_mode(self, mode: str):
        """切换拉取模式"""
        valid_modes = ["hot", "random", "page", "search"]
        if mode not in valid_modes:
            return

        was_running = self._running
        if was_running:
            self.stop()
            # 等待线程结束
            time.sleep(0.5)

        self.cfg_fetch["mode"] = mode
        self.fetcher.clear_seen()
        self.engine.clear_dedup()
        self.overlay.clear_pixmap_cache()

        print(f"[Main] 切换模式 → {mode}")

        if was_running:
            self.start()

    def quit_app(self):
        """退出程序"""
        self.stop()
        QApplication.quit()

    # ─── 内部方法 ──────────────────────────────────

    def _fetch_loop(self):
        """后台拉取循环（独立线程）"""
        interval = self.cfg_fetch["interval_sec"]
        batch_size = self.cfg_fetch["batch_size"]
        tags = self.cfg_fetch["tags"]
        keyword = self.cfg_fetch.get("search_keyword", "")

        while not self._stop_event.is_set():
            try:
                items = self.fetcher.fetch(
                    mode=self.cfg_fetch["mode"],
                    batch_size=batch_size,
                    tags=tags,
                    keyword=keyword,
                )

                for item in items:
                    if self._stop_event.is_set():
                        break
                    text = item.get("barrage", "")
                    if not text:
                        continue
                    # 通过信号在主线程添加弹幕
                    self.engine.add_text(text)
                    # 短暂间隔防止瞬间塞满
                    time.sleep(0.1)

                count = self.engine.active_count
                if count > 0:
                    # 更新托盘（通过 QTimer 在主线程）
                    QTimer.singleShot(0, lambda c=count: self.tray.update_state(True, c))

            except Exception as e:
                print(f"[Main] 拉取异常: {e}")

            # 等待下一次拉取
            self._stop_event.wait(interval)

    def _load_config(self, config_path: str = None) -> dict:
        """加载配置文件"""
        if config_path:
            path = Path(config_path)
        else:
            # 默认：与 main.py 同目录的 config.json
            path = Path(__file__).parent / "config.json"

        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    config = json.load(f)
                print(f"[Main] 加载配置: {path}")
                return config
            except Exception as e:
                print(f"[Main] 配置加载失败: {e}，使用默认配置")

        print("[Main] 使用默认配置")
        return DEFAULT_CONFIG.copy()


def main():
    """程序入口"""
    import argparse

    parser = argparse.ArgumentParser(description="6657 弹幕模拟器")
    parser.add_argument("--config", "-c", default=None, help="配置文件路径")
    parser.add_argument("--mode", "-m", default=None,
                        help="拉取模式: hot/random/page/search")

    args = parser.parse_args()

    # Qt 应用
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    # 创建模拟器
    simulator = DanmuSimulator(config_path=args.config)

    # 命令行指定模式
    if args.mode:
        old_mode = simulator.cfg_fetch["mode"]
        simulator.cfg_fetch["mode"] = args.mode
        print(f"[Main] 命令行模式: {args.mode}")

    # 自动启动
    simulator.start()

    # 进入事件循环
    exit_code = app.exec()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
