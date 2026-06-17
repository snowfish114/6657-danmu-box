"""
弹幕引擎：管理弹幕生命周期（轨道分配、速度控制、去重、回收）
参考 DanmuAI 的 DanmuEngine 设计，简化为纯数据层。
"""

import random
import time
from dataclasses import dataclass, field
from collections import deque


@dataclass
class DanmuItem:
    """单条弹幕数据"""
    content: str
    x: float = 0.0           # 水平坐标（屏幕右侧开始）
    y: float = 0.0           # 轨道 Y 坐标
    speed: float = 3.0       # 像素/帧（60fps 基准）
    width: float = 0.0       # 文本像素宽度
    color_rgb: tuple = (255, 255, 255)  # 弹幕颜色
    alpha: float = 1.0       # 当前透明度
    _right_edge: float = 0.0  # 弹幕右侧边缘 = x + width

    def update_right_edge(self) -> float:
        self._right_edge = self.x + self.width
        return self._right_edge


class Track:
    """单条水平轨道"""
    def __init__(self, y: float):
        self.y = y
        self.items: list[DanmuItem] = []

    @property
    def is_empty(self) -> bool:
        return len(self.items) == 0

    def rightmost_edge(self) -> float:
        """轨道最右侧弹幕的右边缘位置"""
        if not self.items:
            return -1.0
        return max(item._right_edge for item in self.items)

    def can_accept(self, screen_width: float, min_gap: float = 80.0) -> bool:
        """检查轨道是否有空间接受新弹幕"""
        if not self.items:
            return True
        # 最后一条弹幕的右边缘已经离开屏幕右侧一定距离
        last = self.items[-1]
        return last.x + last.width < screen_width - min_gap

    def entry_zone_count(self, screen_width: float) -> int:
        """入口区（屏幕右侧 300px）内的弹幕数量"""
        return sum(1 for item in self.items
                   if item.x > screen_width - 300)


class DanmuEngine:
    """弹幕引擎：多轨道管理、每帧更新"""

    def __init__(self, screen_width: float = 1920, screen_height: float = 1080,
                 max_tracks: int = 8, speed: float = 3.0, font_size: int = 18):
        self.screen_width = screen_width
        self.screen_height = screen_height
        self.max_tracks = max_tracks
        self.speed = speed
        self.font_size = font_size

        # 轨道高度：字体大小 + 间距
        self.track_height = font_size + 10

        # 创建轨道
        self.tracks: list[Track] = []
        self._setup_tracks()

        # 去重窗口：记录最近弹幕内容，防止短时间内重复
        self._recent_content: deque[str] = deque(maxlen=30)
        # 去重时间窗口（秒）：同一内容在此时间内不会重复
        self._dedup_window_sec: float = 30.0
        self._content_timestamps: dict[str, float] = {}

        # 统计
        self.total_displayed: int = 0

    def _setup_tracks(self):
        """初始化轨道，自上而下均匀分布"""
        # 弹幕区域占屏幕高度的 40%（从顶部 30% 开始）
        top_margin = self.screen_height * 0.30
        usable_height = self.screen_height * 0.40

        if self.max_tracks <= 1:
            center_y = top_margin + usable_height / 2
            self.tracks = [Track(center_y)]
            return

        spacing = usable_height / (self.max_tracks - 1) if self.max_tracks > 1 else 0
        self.tracks = []
        for i in range(self.max_tracks):
            y = top_margin + i * spacing
            self.tracks.append(Track(y))

    def update_screen_geometry(self, width: float, height: float):
        """更新屏幕尺寸并重建轨道"""
        self.screen_width = width
        self.screen_height = height
        self._setup_tracks()

    def add_text(self, content: str, color_rgb: tuple = None) -> DanmuItem | None:
        """
        添加一条弹幕文本。
        返回：成功创建的 DanmuItem，失败返回 None（去重/容量满）
        """
        content = content.strip()
        if not content:
            return None

        # 去重检查
        if self._is_duplicate(content):
            return None

        # 选择轨道
        track = self._pick_track()
        if track is None:
            return None

        # 估算宽度（粗略：中文字符 ≈ 字体大小，英文 ≈ 字体大小 * 0.6）
        char_count = len(content)
        estimated_width = char_count * self.font_size * 0.6

        # 创建弹幕项
        item = DanmuItem(
            content=content,
            x=self.screen_width + random.uniform(20, 120),
            y=track.y,
            speed=self.speed + random.uniform(-0.3, 0.3),
            width=estimated_width,
            color_rgb=color_rgb or (255, 255, 255),
        )
        item.update_right_edge()

        track.items.append(item)
        self._remember_content(content)
        self.total_displayed += 1
        return item

    def update(self, dt_sec: float):
        """
        每帧更新所有弹幕位置。
        dt_sec: 距上一帧的秒数（用于帧率无关的速度计算）
        """
        scale = dt_sec / (1.0 / 60.0)  # 60fps 基准缩放

        for track in self.tracks:
            i = 0
            while i < len(track.items):
                item = track.items[i]
                # 移动弹幕
                item.x -= item.speed * scale
                item.update_right_edge()

                # 离屏回收（完全滚出左侧）
                if item.x + item.width < -50:
                    track.items.pop(i)
                    # 不递增 i，因为下一项会填补当前位置
                else:
                    # 计算透明度（右侧淡入，左侧淡出）
                    item.alpha = self._calc_alpha(item)
                    i += 1

    def _calc_alpha(self, item: DanmuItem) -> float:
        """根据弹幕位置计算透明度（边缘淡入淡出）"""
        fade_in_px = 120.0  # 右侧淡入区
        fade_out_px = 80.0  # 左侧淡出区

        # 右侧淡入：x 在 screen_width - fade_in_px 到 screen_width 之间
        enter_alpha = 1.0
        if item.x > self.screen_width - fade_in_px:
            enter_alpha = max(0.0, (self.screen_width - item.x) / fade_in_px)

        # 左侧淡出：右边缘在 0 到 fade_out_px 之间
        exit_alpha = 1.0
        right_edge = item.x + item.width
        if right_edge < fade_out_px:
            exit_alpha = max(0.0, right_edge / fade_out_px)

        return min(enter_alpha, exit_alpha)

    def _pick_track(self) -> Track | None:
        """选择最优轨道放置新弹幕"""
        # 1. 优先空闲轨道（随机选）
        idle = [t for t in self.tracks if t.is_empty]
        if idle:
            return random.choice(idle)

        # 2. 选入口区最空的轨道
        candidates = [t for t in self.tracks
                      if t.can_accept(self.screen_width, min_gap=60.0)]
        if candidates:
            return random.choice(candidates)

        # 3. 全满：返回 None
        return None

    def _is_duplicate(self, content: str) -> bool:
        """检查内容是否在去重窗口内重复"""
        now = time.time()
        # 清理过期时间戳
        stale = [k for k, v in self._content_timestamps.items()
                 if now - v > self._dedup_window_sec]
        for k in stale:
            del self._content_timestamps[k]

        # 完全匹配去重
        if content in self._content_timestamps:
            return True

        # 简短内容（<10字）的子串匹配去重
        if len(content) < 10:
            for recent in self._recent_content:
                if content in recent or recent in content:
                    return True

        return False

    def _remember_content(self, content: str):
        """记录弹幕内容到去重窗口"""
        now = time.time()
        self._content_timestamps[content] = now
        self._recent_content.append(content)

    def clear_dedup(self):
        """清空去重记录"""
        self._recent_content.clear()
        self._content_timestamps.clear()

    def has_active_items(self) -> bool:
        """是否有弹幕在屏幕上"""
        return any(not t.is_empty for t in self.tracks)

    @property
    def active_count(self) -> int:
        """屏幕上的弹幕总数"""
        return sum(len(t.items) for t in self.tracks)
