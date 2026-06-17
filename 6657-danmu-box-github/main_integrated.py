"""
6657 弹幕投射器 — 完整版 v2
- mitmproxy HTML 注入：控制面板直接显示在 6657 烂梗复制器界面上
- 后台主动轮询 API：弹幕持续流动，不会停
- PyQt6 透明浮层渲染

用法: python main_integrated.py
"""

import sys
import json
import time
import random
import subprocess
import threading
import os
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer, QFileSystemWatcher

sys.path.insert(0, str(Path(__file__).parent))

from engine import DanmuEngine
from overlay import DanmuOverlay
from danmu_fetcher import DanmuFetcher
from control_panel import ControlPanel

PIPE_FILE = str(Path.home() / ".6657_danmu_pipe.json")
LOCAL_API_PORT = 16657
PROXY_PORT = 8888


# ─── 本地 HTTP API（给注入的 JS 调用）────────────────

class LocalAPIHandler(BaseHTTPRequestHandler):
    """处理来自注入 JS 的 API 请求"""

    # 由主进程注入引用
    controller = None

    def log_message(self, format, *args):
        pass  # 静默

    def _send_json(self, data: dict):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode())

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.end_headers()

    def do_GET(self):
        ctrl = self.controller
        path = self.path.split("?")[0]

        if path == "/start":
            ctrl.start_projection()
            self._send_json({"running": True})

        elif path == "/stop":
            ctrl.stop_projection()
            self._send_json({"running": False})

        elif path == "/stats":
            self._send_json({
                "running": ctrl._projecting,
                "count": ctrl.engine.active_count if ctrl.engine else 0,
                "total": ctrl._total_pushed,
            })

        elif path == "/config":
            # /config?key=mode&val=hot
            try:
                qs = self.path.split("?")[1] if "?" in self.path else ""
                params = dict(p.split("=") for p in qs.split("&") if "=" in p)
                key = params.get("key", "")
                val = params.get("val", "")
                if ctrl:
                    ctrl._apply_config(key, val)
            except Exception:
                pass
            self._send_json({"ok": True})

        else:
            self._send_json({"error": "unknown"})


# ─── 主控制器 ──────────────────────────────────────

class IntegratedProjector:
    """完整弹幕投射器"""

    def __init__(self):
        self.engine = DanmuEngine(max_tracks=8, speed=4.0, font_size=20)
        self.overlay = DanmuOverlay(self.engine, color_mode="warm")
        self.panel = ControlPanel(on_toggle=self._on_panel_toggle)
        self.fetcher = DanmuFetcher()

        # 状态
        self._projecting = False
        self._total_pushed = 0
        self._total_intercepted = 0

        # 配置（可被注入 UI 修改）
        self._fetch_mode = "random"  # 随机模式，持续有新弹幕
        self._fetch_interval = 1.5   # 每1.5秒拉一次
        self._fetch_batch = 2        # 每次2条

        # 管道监听
        self._watcher = QFileSystemWatcher()
        self._watcher.fileChanged.connect(self._on_pipe_data)
        self._last_pipe_data = ""

        # mitmproxy 进程
        self._mitm_process = None

        # 主动拉取线程（改为 QTimer 主线程轮询，避免线程问题）
        self._fetch_stop = False
        self._fetch_timer = QTimer()
        self._fetch_timer.timeout.connect(self._do_poll)
        self._fetch_timer.setInterval(int(self._fetch_interval * 1000))  # ms

        # HTTP API 服务器
        self._api_server: HTTPServer | None = None

        # 统计
        self._stats_timer = QTimer()
        self._stats_timer.timeout.connect(self._monitor)
        self._stats_timer.setInterval(2000)

        # 初始化管道
        Path(PIPE_FILE).parent.mkdir(parents=True, exist_ok=True)
        Path(PIPE_FILE).touch()

    def start(self):
        """启动所有服务"""
        app = QApplication.instance()
        screen = app.primaryScreen().availableGeometry()

        # 控制面板放在右上角
        self.panel.move(screen.right() - self.panel.width() - 20, screen.top() + 60)
        self.panel.show()

        self.overlay.show_on_screen(0)

        # 绑定面板滑块
        self.panel._speed_slider.valueChanged.connect(self._on_speed_change)
        self.panel._size_slider.valueChanged.connect(self._on_size_change)
        self.panel._density_slider.valueChanged.connect(self._on_density_change)

        # 启动本地 API
        LocalAPIHandler.controller = self
        self._api_server = HTTPServer(("127.0.0.1", LOCAL_API_PORT), LocalAPIHandler)
        threading.Thread(target=self._api_server.serve_forever, daemon=True, name="api-server").start()

        # 启动 mitmdump
        self._start_mitmproxy()

        print("=" * 60)
        print("  6657 弹幕投射器 v2 已启动")
        print("  右上角控制面板 → 点开关开始投射")
        print(f"  本地API: http://localhost:{LOCAL_API_PORT}")
        print("=" * 60)

    def start_projection(self):
        """开始弹幕投射"""
        if self._projecting:
            return
        self._projecting = True
        self.overlay.start()
        self.panel.switch.setChecked(True)
        self.panel.status_label.setText("运行中")
        self.panel.status_label.setStyleSheet("color: #52C759;")

        # 启动管道监听
        if Path(PIPE_FILE).exists():
            self._watcher.addPath(PIPE_FILE)

        # 启动主动拉取
        self._fetch_stop = False
        self._fetch_timer.start()
        self._fetch_cycle = 0

        self._stats_timer.start()
        print("[ON] 弹幕投射已启动 (主动拉取 + 被动拦截)")

    def stop_projection(self):
        """停止弹幕投射"""
        if not self._projecting:
            return
        self._projecting = False

        self._fetch_stop = True
        self._fetch_timer.stop()
        self.panel.switch.setChecked(False)
        self.panel.status_label.setText("关闭")
        self.panel.status_label.setStyleSheet("color: #999;")
        if self._watcher.files():
            self._watcher.removePath(PIPE_FILE)

        self._stats_timer.stop()
        self.engine.clear_dedup()

        print(f"[OFF] 弹幕投射已停止 (共 {self._total_pushed} 条)")

    def _apply_config(self, key: str, val: str):
        """应用来自注入 UI 的配置"""
        if key == "mode" and val in ("hot", "random", "page"):
            self._fetch_mode = val
            self.fetcher.clear_seen()
            print(f"[Config] 模式 → {val}")
        elif key == "interval":
            self._fetch_interval = max(1, min(10, int(val)))
            print(f"[Config] 间隔 → {self._fetch_interval}s")
        elif key == "batch":
            self._fetch_batch = max(1, min(10, int(val)))

    def _on_panel_toggle(self, checked: bool):
        if checked:
            self.start_projection()
        else:
            self.stop_projection()

    def _on_speed_change(self, value: int):
        import random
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

    # ─── 主动拉取（QTimer 主线程）──────────────────

    def _do_poll(self):
        """主线程定时拉取"""
        if self._fetch_stop:
            return
        try:
            items = self.fetcher.fetch(
                mode=self._fetch_mode, batch_size=self._fetch_batch)
            pushed = 0
            for item in items:
                text = item.get("barrage", "").strip()
                if len(text) >= 2:
                    color = self.overlay.next_color()
                    self.engine.add_text(
                        text,
                        color_rgb=(color.red(), color.green(), color.blue()))
                    self._total_pushed += 1
                    pushed += 1
            self._fetch_cycle += 1
            if self._fetch_cycle >= 8:
                self.fetcher.clear_seen()
                self._fetch_cycle = 0
        except Exception:
            pass

    # ─── 管道监听（被动拦截）────────────────────

    def _on_pipe_data(self, path: str):
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = f.read()
        except Exception:
            return

        if raw == self._last_pipe_data:
            return
        self._last_pipe_data = raw

        try:
            data = json.loads(raw)
            items = data.get("danmaku", [])
        except json.JSONDecodeError:
            return

        pushed = 0
        for item in items:
            text = item.get("text", "").strip()
            if len(text) < 2:
                continue
            color = self.overlay.next_color()
            self.engine.add_text(
                text,
                color_rgb=(color.red(), color.green(), color.blue()),
            )
            self._total_pushed += 1
            pushed += 1
        if pushed:
            print(f"[Pipe] 拦截到 {pushed} 条弹幕 (累计 {self._total_pushed})")

        if path in self._watcher.files():
            self._watcher.removePath(path)
        if Path(path).exists():
            self._watcher.addPath(path)

    # ─── mitmproxy ─────────────────────────────

    def _start_mitmproxy(self):
        interceptor = str(Path(__file__).parent / "danmu_interceptor.py")
        env = os.environ.copy()
        env["DANMU_PIPE"] = PIPE_FILE

        try:
            self._mitm_process = subprocess.Popen(
                [
                    sys.executable.replace("python.exe", "Scripts/mitmdump.exe"),
                    "-s", interceptor,
                    "--listen-port", str(PROXY_PORT),
                    "--set", "block_global=false",
                    "--set", "ssl_insecure=true",
                    "-q",
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            time.sleep(2)
        except Exception as e:
            print(f"[Mitm] 启动失败: {e}")

        self._set_system_proxy(True)

    def _set_system_proxy(self, enable: bool):
        if sys.platform != "win32":
            return
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
            if enable:
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, f"127.0.0.1:{PROXY_PORT}")
                winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ, "<local>")
            else:
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 0)
            winreg.CloseKey(key)
        except Exception:
            pass

    def _monitor(self):
        """定期检查状态并更新面板"""
        if self._projecting:
            count = self.engine.active_count
            self.panel.status_label.setText(f"运行中 · {count}条 · 累计{self._total_pushed}")

    def cleanup(self):
        """清理"""
        self._set_system_proxy(False)
        if self._mitm_process:
            self._mitm_process.terminate()
        if self._api_server:
            self._api_server.shutdown()


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    projector = IntegratedProjector()
    projector.start()

    app.exec()

    projector.cleanup()


if __name__ == "__main__":
    main()
