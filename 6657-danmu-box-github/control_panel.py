"""
6657 弹幕遥控器 — 浮动控制面板
放在 6657 烂梗复制器旁边，一按开关弹幕就在屏幕滚动。
可拖拽、可折叠、始终置顶。
"""

import sys
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QSlider, QApplication, QSizePolicy,
    QGraphicsOpacityEffect,
)
from PyQt6.QtCore import Qt, QPoint, QTimer, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QFont, QColor, QPainter, QPen, QBrush, QMouseEvent


class ToggleSwitch(QWidget):
    """iOS 风格开关"""

    toggled = None  # signal placeholder (connect manually)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(52, 32)
        self._checked = False
        self._offset = 2  # 滑块偏移

    def setChecked(self, checked: bool):
        self._checked = checked
        self.update()

    def isChecked(self) -> bool:
        return self._checked

    def mousePressEvent(self, event: QMouseEvent):
        self._checked = not self._checked
        self.update()
        if hasattr(self, '_callback'):
            self._callback(self._checked)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 背景
        if self._checked:
            bg = QColor(52, 199, 89)  # 绿色
        else:
            bg = QColor(60, 60, 67)
        painter.setBrush(bg)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(0, 0, 52, 32, 16, 16)

        # 滑块
        painter.setBrush(QColor(255, 255, 255))
        if self._checked:
            painter.drawEllipse(28, 3, 26, 26)
        else:
            painter.drawEllipse(3, 3, 26, 26)

        painter.end()


class ColorMixBar(QWidget):
    """颜色比例条"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(20)
        self.colors = [
            ("红", QColor(255, 80, 80), 20),
            ("黄", QColor(255, 210, 60), 20),
            ("蓝", QColor(60, 160, 255), 20),
            ("绿", QColor(80, 220, 80), 20),
            ("白", QColor(255, 255, 255), 20),
        ]

    def get_ratios(self) -> list[tuple]:
        """返回 [(name, color, percentage), ...]"""
        return [(c[0], c[1], c[2]) for c in self.colors]

    def set_ratio(self, index: int, value: int):
        if 0 <= index < len(self.colors):
            name, color, _ = self.colors[index]
            self.colors[index] = (name, color, value)
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        total = sum(c[2] for c in self.colors) or 1
        x = 0
        w = self.width()
        for name, color, val in self.colors:
            seg_w = int(w * val / total)
            if seg_w > 0:
                painter.setBrush(color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(x, 0, seg_w, 20, 4, 4)
                x += seg_w

        painter.end()


class ControlPanel(QWidget):
    """浮动控制面板"""

    def __init__(self, on_toggle=None, on_settings_change=None):
        super().__init__()
        self._on_toggle = on_toggle
        self._on_settings_change = on_settings_change

        self._drag_pos: QPoint | None = None
        self._expanded = True
        self._running = False

        self._init_ui()

    def _init_ui(self):
        """构建界面"""
        self.setWindowTitle("6657 弹幕遥控器")
        self.setFixedSize(280, 320)

        # 窗口属性
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # ── 主布局 ──
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(8)

        # 标题栏（可拖拽 + 展开/折叠）
        self._header = QWidget()
        header_layout = QHBoxLayout(self._header)
        header_layout.setContentsMargins(0, 0, 0, 0)

        title = QLabel("6657 弹幕遥控器")
        title.setFont(QFont("Microsoft YaHei", 11, QFont.Weight.Bold))
        title.setStyleSheet("color: #FFFFFF;")

        self._collapse_btn = QPushButton("−")
        self._collapse_btn.setFixedSize(24, 24)
        self._collapse_btn.setStyleSheet("""
            QPushButton {
                background: rgba(255,255,255,0.15); color: #CCC;
                border: none; border-radius: 12px; font-size: 14px;
            }
            QPushButton:hover { background: rgba(255,255,255,0.25); }
        """)
        self._collapse_btn.clicked.connect(self._toggle_expand)

        close_btn = QPushButton("×")
        close_btn.setFixedSize(24, 24)
        close_btn.setStyleSheet("""
            QPushButton {
                background: rgba(255,80,80,0.2); color: #F55;
                border: none; border-radius: 12px; font-size: 14px;
            }
            QPushButton:hover { background: rgba(255,80,80,0.5); }
        """)
        close_btn.clicked.connect(lambda: QApplication.quit())

        header_layout.addWidget(title)
        header_layout.addStretch()
        header_layout.addWidget(self._collapse_btn)
        header_layout.addWidget(close_btn)

        main_layout.addWidget(self._header)

        # ── 内容区（可折叠） ──
        self._content = QWidget()
        content_layout = QVBoxLayout(self._content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(10)

        # 开关行
        toggle_row = QHBoxLayout()
        toggle_label = QLabel("弹幕投射")
        toggle_label.setFont(QFont("Microsoft YaHei", 12))
        toggle_label.setStyleSheet("color: #FFFFFF;")

        self.status_label = QLabel("关闭")
        self.status_label.setFont(QFont("Microsoft YaHei", 10))
        self.status_label.setStyleSheet("color: #999;")

        self.switch = ToggleSwitch()
        self.switch._callback = self._on_switch_toggled

        toggle_row.addWidget(toggle_label)
        toggle_row.addStretch()
        toggle_row.addWidget(self.status_label)
        toggle_row.addSpacing(6)
        toggle_row.addWidget(self.switch)
        content_layout.addLayout(toggle_row)

        # 分隔线
        sep = QWidget()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background: rgba(255,255,255,0.1);")
        content_layout.addWidget(sep)

        # 弹幕速度
        self._speed_slider = QSlider(Qt.Orientation.Horizontal)
        content_layout.addLayout(self._make_slider_row("弹幕速度", self._speed_slider, 1, 10, 4, "档"))

        # 弹幕大小
        self._size_slider = QSlider(Qt.Orientation.Horizontal)
        content_layout.addLayout(self._make_slider_row("字体大小", self._size_slider, 12, 36, 20, "px"))

        # 弹幕密度
        self._density_slider = QSlider(Qt.Orientation.Horizontal)
        content_layout.addLayout(self._make_slider_row("弹幕密度", self._density_slider, 1, 15, 8, "条"))

        # 分隔线
        sep2 = QWidget()
        sep2.setFixedHeight(1)
        sep2.setStyleSheet("background: rgba(255,255,255,0.1);")
        content_layout.addWidget(sep2)

        # 颜色比例
        color_label = QLabel("颜色比例")
        color_label.setFont(QFont("Microsoft YaHei", 9))
        color_label.setStyleSheet("color: #AAA;")
        content_layout.addWidget(color_label)

        self.color_bar = ColorMixBar()
        content_layout.addWidget(self.color_bar)

        # 颜色比例滑块
        self._color_sliders: list[tuple[str, QSlider]] = []
        for name in ["红", "黄", "蓝", "绿", "白"]:
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setMinimum(0)
            slider.setMaximum(50)
            slider.setValue(20)
            slider.valueChanged.connect(self._on_color_change)
            color_slider_row = QHBoxLayout()
            dot = QWidget()
            dot.setFixedSize(10, 10)
            color_map = {"红": "#FF5050", "黄": "#FFD23C", "蓝": "#3CA0FF", "绿": "#50DC50", "白": "#FFFFFF"}
            dot.setStyleSheet(f"background: {color_map[name]}; border-radius: 5px;")
            color_slider_row.addWidget(dot)
            color_slider_row.addWidget(slider)
            content_layout.addLayout(color_slider_row)
            self._color_sliders.append((name, slider))

        main_layout.addWidget(self._content)

        # 底部版本号
        ver = QLabel("v1.0 · 连接 6657 烂梗复制器")
        ver.setFont(QFont("Microsoft YaHei", 7))
        ver.setStyleSheet("color: #555;")
        ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(ver)

    # ─── 构建滑块行 ────────────────────────────

    def _make_slider_row(self, label_text: str, slider: QSlider,
                         vmin: int, vmax: int, default: int,
                         suffix: str) -> QHBoxLayout:
        row = QHBoxLayout()
        lb = QLabel(label_text)
        lb.setFont(QFont("Microsoft YaHei", 10))
        lb.setStyleSheet("color: #CCC;")
        lb.setFixedWidth(60)

        slider.setMinimum(vmin)
        slider.setMaximum(vmax)
        slider.setValue(default)
        slider.setStyleSheet("""
            QSlider::groove:horizontal {
                background: rgba(255,255,255,0.1); height: 4px; border-radius: 2px;
            }
            QSlider::handle:horizontal {
                background: #52C759; width: 14px; height: 14px;
                margin: -5px 0; border-radius: 7px;
            }
            QSlider::sub-page:horizontal {
                background: rgba(82,199,89,0.3); border-radius: 2px;
            }
        """)

        val_lb = QLabel(f"{default}{suffix}")
        val_lb.setFont(QFont("Microsoft YaHei", 10))
        val_lb.setStyleSheet("color: #52C759;")
        val_lb.setFixedWidth(40)
        val_lb.setAlignment(Qt.AlignmentFlag.AlignRight)

        slider.valueChanged.connect(
            lambda v, lbl=val_lb, suf=suffix: lbl.setText(f"{v}{suf}")
        )

        row.addWidget(lb)
        row.addWidget(slider)
        row.addWidget(val_lb)
        return row

    # ─── 事件 ───────────────────────────────────

    def _on_switch_toggled(self, checked: bool):
        self._running = checked
        self.status_label.setText("运行中" if checked else "关闭")
        self.status_label.setStyleSheet(
            "color: #52C759;" if checked else "color: #999;"
        )
        if self._on_toggle:
            self._on_toggle(checked)

    def _on_color_change(self):
        """颜色比例变化"""
        for i, (name, slider) in enumerate(self._color_sliders):
            self.color_bar.set_ratio(i, slider.value())

    def _toggle_expand(self):
        self._expanded = not self._expanded
        self._content.setVisible(self._expanded)
        self._collapse_btn.setText("−" if self._expanded else "+")
        if self._expanded:
            self.setFixedHeight(320)
        else:
            self.setFixedHeight(55)

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event: QMouseEvent):
        self._drag_pos = None

    # ─── 绘制背景 ────────────────────────────────

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(28, 28, 30, 230))
        painter.setPen(QPen(QColor(255, 255, 255, 25), 0.5))
        painter.drawRoundedRect(1, 1, self.width() - 2, self.height() - 2, 16, 16)
        painter.end()


# ─── 独立运行预览 ──────────────────────────────────

if __name__ == "__main__":
    app = QApplication(sys.argv)

    panel = ControlPanel(
        on_toggle=lambda checked: print(f"弹幕投射: {'开' if checked else '关'}"),
    )

    # 放到屏幕右上角
    screen = app.primaryScreen().availableGeometry()
    panel.move(screen.right() - panel.width() - 20, screen.top() + 60)
    panel.show()

    sys.exit(app.exec())
