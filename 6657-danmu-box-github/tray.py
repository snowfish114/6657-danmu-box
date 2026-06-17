"""
系统托盘管理
显示在任务栏通知区，支持启动/停止/切换模式/退出。
"""

import sys
from PyQt6.QtWidgets import (
    QSystemTrayIcon, QMenu, QApplication,
    QMessageBox, QInputDialog,
)
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont, QAction
from PyQt6.QtCore import Qt, QSize


class TrayManager:
    """系统托盘控制器"""

    def __init__(self, app_ref):
        """
        app_ref: 主应用实例（需提供以下方法）:
          - toggle()      → 启动/停止
          - switch_mode(mode: str)  → 切换拉取模式
          - quit_app()    → 退出程序
        """
        self.app = app_ref
        self.tray = QSystemTrayIcon(self)
        self.tray.setToolTip("6657 弹幕模拟器")

        # 菜单
        self.menu = QMenu()

        # 启动/停止
        self.toggle_action = QAction("停止弹幕", self.menu)
        self.toggle_action.triggered.connect(self._on_toggle)
        self.menu.addAction(self.toggle_action)

        self.menu.addSeparator()

        # 模式切换子菜单
        self.mode_menu = QMenu("切换拉取模式", self.menu)
        for mode_id, mode_name in [
            ("hot", "🔥 24H热门"),
            ("random", "🎲 随机弹幕"),
            ("page", "📋 最新弹幕"),
        ]:
            action = QAction(mode_name, self.mode_menu)
            action.setData(mode_id)
            action.triggered.connect(
                lambda checked, m=mode_id: self._on_mode_change(m)
            )
            self.mode_menu.addAction(action)
        self.menu.addMenu(self.mode_menu)

        self.menu.addSeparator()

        # 关于
        about_action = QAction("关于", self.menu)
        about_action.triggered.connect(self._on_about)
        self.menu.addAction(about_action)

        # 退出
        quit_action = QAction("退出", self.menu)
        quit_action.triggered.connect(self._on_quit)
        self.menu.addAction(quit_action)

        self.tray.setContextMenu(self.menu)

        # 双击 = 切换启动/停止
        self.tray.activated.connect(self._on_activated)

        # 创建图标
        self._update_icon(running=False, count=0)
        self.tray.show()

    # ─── 公开方法 ──────────────────────────────────

    def update_state(self, running: bool, danmu_count: int = 0):
        """更新托盘状态"""
        self._update_icon(running, danmu_count)
        if running:
            self.toggle_action.setText("停止弹幕")
            self.tray.setToolTip(f"6657 弹幕模拟器 — 运行中 ({danmu_count}条)")
        else:
            self.toggle_action.setText("启动弹幕")
            self.tray.setToolTip("6657 弹幕模拟器 — 已停止")

    # ─── 内部方法 ──────────────────────────────────

    def _on_toggle(self):
        self.app.toggle()

    def _on_mode_change(self, mode: str):
        self.app.switch_mode(mode)

    def _on_quit(self):
        self.app.quit_app()

    def _on_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.app.toggle()

    def _on_about(self):
        QMessageBox.information(
            None, "关于 6657 弹幕模拟器",
            "6657 弹幕模拟器 v1.0\n\n"
            "从 sb6657.cn 拉取真实弹幕数据\n"
            "在桌面以透明浮层滚动展示\n\n"
            "数据源: hguofichp.cn:10086\n"
            "弹幕站: sb6657.cn\n\n"
            "技术栈: PyQt6 + requests\n"
            "参考: DanmuAI (PEPETII/danmuai)"
        )

    def _update_icon(self, running: bool, count: int = 0):
        """绘制托盘图标：圆形 + '6657' 文字"""
        size = 32
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 背景圆
        if running:
            painter.setBrush(QColor(80, 200, 80))  # 绿色
        else:
            painter.setBrush(QColor(100, 100, 100))  # 灰色
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(2, 2, size - 4, size - 4)

        # 文字
        font = QFont("Arial", 8, QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "6657")

        painter.end()

        self.tray.setIcon(QIcon(pixmap))
