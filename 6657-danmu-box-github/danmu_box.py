"""
6657 弹幕盒子 — 浏览器 + 投射器 合体版 v3
标签选择 → 拉取 → 浏览 + 投射，一体搞定。
全主线程运行，无QThread崩溃问题。
"""

import sys
import random
import json
import time
from pathlib import Path
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QCheckBox, QSlider, QListWidget, QListWidgetItem,
    QGroupBox, QGridLayout, QLineEdit, QMessageBox,
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QColor

import requests
import urllib3
urllib3.disable_warnings()

sys.path.insert(0, str(Path(__file__).parent))
from engine import DanmuEngine
from overlay import DanmuOverlay

# ─── 标签 ──────────────────────────────────────────

TAGS = {
    "00": "喷玩机器","01": "喷选手","02": "加一","03": "QUQU",
    "05": "木柜子","06": "群魔乱舞","07": "NiKo","08": "ropz",
    "09": "直播间互喷","10": "Donk","11": "伟伟","12": "Zywoo",
    "13": "m0NESY","14": "丰川祥子","15": "device","16": "Twistzz",
    "17": "DOTA","18": "千早爱音","19": "三角初华","20": "Falcons",
    "21": "S1mple","22": "赛事梗","23": "京介","24": "HLTV",
    "25": "Team Spirit","26": "chopper","27": "🗿🗿🗿",
}

API_BASE = "https://hguofichp.cn:10086"
API_TIMEOUT = 10


class DanmuBox(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("6657 弹幕盒子")
        self.setMinimumSize(520, 700)

        self.engine = DanmuEngine(max_tracks=8, speed=4.0, font_size=20)
        self.overlay = DanmuOverlay(self.engine, color_mode="warm")

        # 拉取状态
        self._projecting = False
        self._total = 0
        self._fetch_mode = "random"
        self._search_kw = ""
        self._fetch_interval = 2.0
        self._seen_ids = set()
        self._cycle = 0
        self._shield_words = []
        self._bypass_shield = False
        self._bypass_idx = 0
        self._search_page = 1

        # 拉取定时器（主线程，无 QThread 崩溃）
        self._fetch_timer = QTimer()
        self._fetch_timer.timeout.connect(self._do_fetch)

        self._build_ui()

        app = QApplication.instance()
        screen = app.primaryScreen().availableGeometry()
        self.move(screen.right() - 540, screen.top() + 40)
        self.show()
        self.overlay.show_on_screen(0)

        # 加载屏蔽词
        self._load_shield_words()

        # 状态刷新
        self._stats_timer = QTimer()
        self._stats_timer.timeout.connect(self._update_stats)
        self._stats_timer.setInterval(1000)
        self._stats_timer.start()

        print("6657 弹幕盒子 v3 已启动 (全主线程)")

    def _build_ui(self):
        cw = QWidget()
        self.setCentralWidget(cw)
        lo = QVBoxLayout(cw)
        lo.setContentsMargins(10,10,10,10); lo.setSpacing(8)

        # ── 模式 ──
        tg = QGroupBox("拉取控制")
        tl = QVBoxLayout(tg)
        mr = QHBoxLayout()
        mr.addWidget(QLabel("模式:"))
        self._mode_btns = {}
        for m, n in [("random","随机"),("hot","热门"),("page","按标签"),("search","🔍搜索")]:
            b = QPushButton(n); b.setCheckable(True); b.setFixedHeight(28)
            b.clicked.connect(lambda _,m=m: self._on_mode(m))
            self._mode_btns[m] = b; mr.addWidget(b)
        self._mode_btns["random"].setChecked(True)
        self._mode_btns["random"].setStyleSheet(_bs(True))
        tl.addLayout(mr)

        # 搜索框
        sr = QHBoxLayout()
        sr.addWidget(QLabel("关键词:"))
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("输入搜索词后回车...")
        self._search_edit.setFixedHeight(28)
        self._search_edit.returnPressed.connect(self._on_search)
        self._search_edit.setVisible(False)
        sb = QPushButton("搜索"); sb.setFixedHeight(28)
        sb.clicked.connect(self._on_search); sb.setVisible(False)
        sr.addWidget(self._search_edit); sr.addWidget(sb); sr.addStretch()
        self._search_btn = sb
        tl.addLayout(sr)

        # 标签
        self._tag_cbs = {}
        tg2 = QGridLayout(); tg2.setSpacing(3)
        items = list(TAGS.items())
        for i,(code,name) in enumerate(items):
            cb = QCheckBox(name); cb.setToolTip(f"标签{code}")
            cb.toggled.connect(self._on_tags_changed)
            self._tag_cbs[code] = cb
            tg2.addWidget(cb, i//7, i%7)
        tl.addLayout(tg2)

        # 屏蔽词
        sr2 = QHBoxLayout()
        self._bypass_cb = QCheckBox("尝试绕过屏蔽词")
        self._bypass_cb.toggled.connect(lambda v: setattr(self, '_bypass_shield', v))
        self._shield_lbl = QLabel("")
        self._shield_lbl.setStyleSheet("color:#888;font-size:10px")
        sr2.addWidget(self._bypass_cb); sr2.addWidget(self._shield_lbl); sr2.addStretch()
        tl.addLayout(sr2)

        lo.addWidget(tg)

        # ── 列表 ──
        lg = QGroupBox("弹幕列表")
        ll = QVBoxLayout(lg)
        self._list = QListWidget()
        self._list.setFont(QFont("Microsoft YaHei",10))
        self._list.setAlternatingRowColors(True)
        ll.addWidget(self._list)
        br = QHBoxLayout(); br.addStretch()
        clr = QPushButton("清空"); clr.clicked.connect(self._list.clear)
        br.addWidget(clr); ll.addLayout(br)
        lo.addWidget(lg, 1)

        # ── 投射 ──
        pg = QGroupBox("弹幕投射")
        pl = QVBoxLayout(pg)
        tr = QHBoxLayout()
        tr.addWidget(QLabel("投射开关"))
        self._status_lbl = QLabel("关闭")
        self._status_lbl.setStyleSheet("color:#999;font-weight:bold")
        self._toggle_btn = QPushButton("▶ 开始投射")
        self._toggle_btn.setFixedHeight(36)
        self._toggle_btn.clicked.connect(self._on_toggle)
        self._ts(False)
        tr.addWidget(self._status_lbl); tr.addStretch(); tr.addWidget(self._toggle_btn)
        pl.addLayout(tr)
        for t,k,mn,mx,d in [("弹幕速度","sp",1,10,4),("字体大小","fs",12,36,20),("密度","ds",2,15,8)]:
            r=QHBoxLayout(); r.addWidget(QLabel(t))
            s=QSlider(Qt.Orientation.Horizontal); s.setMinimum(mn); s.setMaximum(mx); s.setValue(d)
            v=QLabel(str(d)); v.setFixedWidth(30)
            s.valueChanged.connect(lambda x,l=v: l.setText(str(x)))
            r.addWidget(s); r.addWidget(v); pl.addLayout(r)
            setattr(self,f"_{k}_slider",s)
        self._sp_slider.valueChanged.connect(self._on_speed)
        self._fs_slider.valueChanged.connect(self._on_size)
        self._ds_slider.valueChanged.connect(self._on_density)
        lo.addWidget(pg)

        self._total_lbl = QLabel("就绪")
        self._total_lbl.setStyleSheet("color:#888;font-size:11px")
        self._total_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lo.addWidget(self._total_lbl)

    # ── 拉取引擎（主线程 QTimer） ──

    def _do_fetch(self):
        if not self._projecting: return
        try:
            items = self._fetch_items()
            if self._bypass_shield and self._shield_words and self._cycle%3==0:
                items += self._try_bypass()
            for text,tags,cnt in items:
                self._add_danmaku(text,tags,cnt)
            self._cycle += 1
            if self._cycle >= 10:
                self._seen_ids.clear(); self._cycle = 0
        except Exception as e:
            pass

    def _fetch_items(self):
        mode = self._fetch_mode
        if mode == "random":
            r = _get(f"/machine/getRandOne")
            if r and r.get("code")==200 and r.get("data") and r["data"].get("barrage"):
                d = r["data"]
                return [(d["barrage"], d.get("tags",""), d.get("cnt","0"))]
        elif mode == "hot":
            r = _get(f"/machine/hotBarrageOf24H")
            if r and r.get("code")==200:
                return [(d.get("barrage","").strip(), d.get("tags",""), d.get("cnt","0"))
                        for d in r.get("data",[]) if d.get("barrage","").strip()]
        elif mode == "page":
            p = {"pageNum":1,"pageSize":10}
            tags = ",".join(k for k,cb in self._tag_cbs.items() if cb.isChecked())
            if tags: p["tags"] = tags
            r = _get("/machine/Page", params=p)
            if r and r.get("code")==200:
                result = []
                for d in r["data"].get("list",[]):
                    t = d.get("barrage","").strip()
                    if t and len(t)>=2:
                        tid = d.get("id")
                        if tid and tid in self._seen_ids: continue
                        if tid: self._seen_ids.add(tid)
                        result.append((t,d.get("tags",""),d.get("cnt","0")))
                return result
        elif mode == "search" and self._search_kw:
            r = _post("/machine/pageSearch", {"barrage":self._search_kw,
                "tags":"","pageNum":self._search_page,"pageSize":10})
            if r and r.get("code")==200:
                data = r["data"].get("list",[])
                result = []
                for d in data:
                    t = d.get("barrage","").strip()
                    if t and len(t)>=2:
                        tid = d.get("id")
                        if tid and tid in self._seen_ids: continue
                        if tid: self._seen_ids.add(tid)
                        result.append((t,d.get("tags",""),d.get("cnt","0")))
                self._search_page += 1
                if not data: self._search_page = 1
                return result
        return []

    def _load_shield_words(self):
        try:
            r = _get("/machine/getShieldWordDict")
            if r and r.get("code")==200:
                self._shield_words = r["data"]
                self._shield_lbl.setText(f"当前{len(self._shield_words)}词: {', '.join(self._shield_words[:6])}...")
                self._shield_lbl.setToolTip("屏蔽词: "+", ".join(self._shield_words))
        except: pass

    def _try_bypass(self):
        if not self._shield_words: return []
        long = [w for w in self._shield_words if len(w)>=2]
        if not long: return []
        w = long[self._bypass_idx % len(long)]
        self._bypass_idx += 1
        result = []
        for i in range(1,len(w)):
            sub = w[i-1:i+1]
            if len(sub)>=2:
                r = _post("/machine/pageSearch", {"barrage":sub,"tags":"","pageNum":1,"pageSize":3})
                if r and r.get("code")==200:
                    for d in r["data"].get("list",[]):
                        t = d.get("barrage","").strip()
                        if t and len(t)>=2 and t not in (x[0] for x in result):
                            tid = d.get("id")
                            if tid and tid in self._seen_ids: continue
                            if tid: self._seen_ids.add(tid)
                            result.append((t,d.get("tags",""),d.get("cnt","0")))
        return result

    def _add_danmaku(self, text, tags, cnt):
        tn = ", ".join(TAGS.get(t,t) for t in tags.split(",") if t)
        display = f"[{tn}] {text}  (复制{cnt}次)" if tn else f"{text}  (复制{cnt}次)"
        self._list.insertItem(0, QListWidgetItem(display))
        if self._list.count() > 200:
            self._list.takeItem(self._list.count()-1)
        color = self.overlay.next_color()
        self.engine.add_text(text, color_rgb=(color.red(),color.green(),color.blue()))
        self._total += 1

    # ── 事件 ──

    def _on_toggle(self):
        if self._projecting:
            self._projecting = False
            self._fetch_timer.stop()
            self.overlay.stop()
            self.engine.clear_dedup()
            self._ts(False)
        else:
            self._projecting = True
            self.overlay.start()
            self._seen_ids.clear()
            self._cycle = 0
            self._search_page = 1
            self._fetch_timer.start(int(self._fetch_interval*1000))
            self._ts(True)

    def _ts(self, on):
        if on:
            self._toggle_btn.setText("■ 停止投射")
            self._toggle_btn.setStyleSheet("background:#E24B4A;color:white;border:none;border-radius:6px;font-size:14px;padding:6px 16px")
            self._status_lbl.setText("投射中"); self._status_lbl.setStyleSheet("color:#52C759;font-weight:bold")
        else:
            self._toggle_btn.setText("▶ 开始投射")
            self._toggle_btn.setStyleSheet("background:#52C759;color:white;border:none;border-radius:6px;font-size:14px;padding:6px 16px")
            self._status_lbl.setText("关闭"); self._status_lbl.setStyleSheet("color:#999;font-weight:bold")

    def _on_mode(self, m):
        for k,b in self._mode_btns.items():
            b.setChecked(k==m); b.setStyleSheet(_bs(k==m))
        self._fetch_mode = m
        self._search_page = 1
        show = (m=="search")
        self._search_edit.setVisible(show); self._search_btn.setVisible(show)
        self._list.clear(); self._seen_ids.clear()

    def _on_search(self):
        kw = self._search_edit.text().strip()
        if kw:
            self._search_kw = kw; self._search_page = 1
            self._seen_ids.clear(); self._list.clear()
            self._on_mode("search")

    def _on_tags_changed(self): pass  # 在 _fetch_items 中实时读取

    def _on_speed(self,v):
        for t in self.engine.tracks:
            for i in t.items: i.speed = float(v) + random.uniform(-0.3,0.3)

    def _on_size(self,v):
        self.engine.font_size = v
        self.overlay.font.setPointSize(v)
        self.overlay.font_metrics = self.overlay.font_metrics.__class__(self.overlay.font)
        self.overlay.clear_pixmap_cache()

    def _on_density(self,v):
        self.engine.max_tracks = v
        self.engine._setup_tracks()
        self.overlay.clear_pixmap_cache()

    def _update_stats(self):
        c = self.engine.active_count
        mn = {"random":"随机","hot":"热门","page":"分页","search":f"搜索:{self._search_kw}"}.get(self._fetch_mode,"?")
        self._total_lbl.setText(f"模式:{mn} | 屏幕:{c}条 | 累计:{self._total}条")


def _bs(on): return (
    "background:#378ADD;color:white;border:none;border-radius:4px;padding:2px 10px;font-weight:bold" if on
    else "background:#E0E0E0;color:#333;border:none;border-radius:4px;padding:2px 10px")

def _get(path, **kw):
    r = requests.get(f"{API_BASE}{path}", timeout=API_TIMEOUT, verify=False, **kw)
    return r.json() if r.status_code==200 else None

def _post(path, data):
    r = requests.post(f"{API_BASE}{path}", json=data, timeout=API_TIMEOUT, verify=False)
    return r.json() if r.status_code==200 else None


def main():
    app = QApplication(sys.argv)
    DanmuBox()
    app.exec()

if __name__ == "__main__":
    main()
