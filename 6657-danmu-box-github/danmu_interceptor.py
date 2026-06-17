"""
mitmproxy 弹幕拦截 + HTML 注入插件
1. 拦截 hguofichp.cn API 响应，提取弹幕写入管道文件
2. 注入控制面板 UI 到 sb6657.cn 页面

用法: mitmdump -s danmu_interceptor.py --listen-port 8888 --set block_global=false
"""

import json
import os
import threading
import time
from pathlib import Path

from mitmproxy import http, ctx

# 通信文件
PIPE_FILE = str(Path(os.environ.get("DANMU_PIPE", Path.home() / ".6657_danmu_pipe.json")))

# 注入到 sb6657.cn 页面的 JS/CSS
INJECT_STYLE = """
<style id="6657-danmu-inject">
#6657-projector-panel {
  position: fixed; top: 12px; right: 12px; z-index: 999999;
  background: rgba(28,28,30,0.92); border-radius: 14px;
  padding: 14px 18px; min-width: 200px;
  box-shadow: 0 4px 24px rgba(0,0,0,0.5);
  font-family: "Microsoft YaHei", sans-serif; color: #fff;
  user-select: none; backdrop-filter: blur(10px);
  border: 1px solid rgba(255,255,255,0.1);
}
#6657-projector-panel h3 {
  margin: 0 0 10px; font-size: 14px; font-weight: 600;
  color: rgba(255,255,255,0.8);
}
#6657-toggle {
  position: relative; width: 48px; height: 28px;
  background: #3c3c43; border-radius: 14px; cursor: pointer;
  transition: background 0.2s; display: inline-block; vertical-align: middle;
}
#6657-toggle.on { background: #34c759; }
#6657-toggle::after {
  content: ''; position: absolute; top: 2px; left: 2px;
  width: 24px; height: 24px; background: #fff; border-radius: 50%;
  transition: left 0.2s;
}
#6657-toggle.on::after { left: 22px; }
#6657-status {
  font-size: 12px; margin-left: 8px; vertical-align: middle;
  color: #999;
}
#6657-status.on { color: #34c759; }
#6657-settings {
  margin-top: 10px; display: none;
}
#6657-settings.show { display: block; }
#6657-settings label {
  display: block; font-size: 11px; color: #aaa; margin: 6px 0 3px;
}
#6657-settings input[type=range] {
  width: 100%; accent-color: #34c759;
}
#6657-gear {
  font-size: 16px; cursor: pointer; float: right; line-height: 28px;
  color: #888; transition: color 0.2s;
}
#6657-gear:hover { color: #fff; }
#6657-count {
  font-size: 11px; color: #666; margin-top: 8px; text-align: center;
}
</style>
"""

INJECT_SCRIPT = """
<script>
(function() {
  if (document.getElementById('6657-projector-panel')) return;

  var API = 'http://localhost:16657';
  var panel, toggle, statusEl, gear, settings, countEl;
  var isOn = false;

  function api(path) {
    return fetch(API + path).then(function(r) { return r.json(); }).catch(function(){});
  }

  function updateState(on) {
    isOn = on;
    if (on) {
      toggle.classList.add('on');
      statusEl.classList.add('on');
      statusEl.textContent = '投射中';
    } else {
      toggle.classList.remove('on');
      statusEl.classList.remove('on');
      statusEl.textContent = '已关闭';
    }
  }

  function toggleDanmaku() {
    api(isOn ? '/stop' : '/start').then(function(r) {
      if (r) updateState(r.running);
    });
  }

  function buildPanel() {
    panel = document.createElement('div');
    panel.id = '6657-projector-panel';
    panel.innerHTML = `
      <div id="6657-gear" title="设置">&#9881;</div>
      <h3>弹幕投射</h3>
      <div id="6657-toggle"></div><span id="6657-status">已关闭</span>
      <div id="6657-settings">
        <label>弹幕数量/批 <span id="6657-batch-val">3</span></label>
        <input type="range" id="6657-batch" min="1" max="10" value="3">
        <label>拉取间隔 <span id="6657-interval-val">3s</span></label>
        <input type="range" id="6657-interval" min="1" max="10" value="3">
        <label>拉取模式</label>
        <select id="6657-mode" style="width:100%;margin-top:3px;background:#333;color:#fff;border:1px solid #555;border-radius:4px;padding:3px;">
          <option value="random" selected>随机</option>
          <option value="hot">24H热门</option>
          <option value="page">最新</option>
        </select>
      </div>
      <div id="6657-count">准备就绪</div>
    `;
    document.body.appendChild(panel);

    toggle = document.getElementById('6657-toggle');
    statusEl = document.getElementById('6657-status');
    gear = document.getElementById('6657-gear');
    settings = document.getElementById('6657-settings');
    countEl = document.getElementById('6657-count');

    toggle.addEventListener('click', toggleDanmaku);
    gear.addEventListener('click', function() {
      settings.classList.toggle('show');
    });

    // 设置滑块
    document.getElementById('6657-batch').addEventListener('input', function() {
      document.getElementById('6657-batch-val').textContent = this.value;
      api('/config?key=batch&val=' + this.value);
    });
    document.getElementById('6657-interval').addEventListener('input', function() {
      document.getElementById('6657-interval-val').textContent = this.value + 's';
      api('/config?key=interval&val=' + this.value);
    });
    document.getElementById('6657-mode').addEventListener('change', function() {
      api('/config?key=mode&val=' + this.value);
    });

    // 定期更新统计
    setInterval(function() {
      api('/stats').then(function(r) {
        if (r) {
          countEl.textContent = '弹幕: ' + (r.count || 0) + '条 | 累计: ' + (r.total || 0) + '条';
          if (r.running !== isOn) updateState(r.running);
        }
      });
    }, 2000);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', buildPanel);
  } else {
    buildPanel();
  }
})();
</script>
"""


class DanmuInterceptor:
    """拦截 6657 API + 注入 UI 到页面"""

    def __init__(self):
        self._seen_ids: set = set()
        self._lock = threading.Lock()
        self._write_count = 0

    def response(self, flow: http.HTTPFlow):
        host = flow.request.pretty_host
        path = flow.request.path

        # ── HTML 注入：为 sb6657.cn 页面注入控制面板 ──
        if "sb6657.cn" in host:
            ct = flow.response.headers.get("content-type", "")
            if "text/html" in ct:
                self._inject_html(flow)

        # ── API 拦截：捕获弹幕数据 ──
        if not ("hguofichp.cn" in host or "hguofichp.cn:10086" in host):
            return

        ct = flow.response.headers.get("content-type", "")
        if "json" not in ct:
            return

        if not any(path.startswith(p) for p in [
            "/machine/Page", "/machine/getRandOne",
            "/machine/hotBarrageOf24H", "/machine/hotBarrageOf7Day",
            "/machine/pageSearch",
        ]):
            return

        try:
            data = flow.response.json()
        except Exception:
            return

        if not data or data.get("code") != 200:
            return

        items = self._extract_items(data)
        if not items:
            return

        danmaku_list = []
        for item in items:
            text = item.get("barrage", "").strip()
            if not text or len(text) < 2:
                continue
            item_id = item.get("id") or item.get("barrageId")
            if item_id:
                try:
                    iid = int(item_id)
                except (ValueError, TypeError):
                    iid = hash(text)
                if iid in self._seen_ids:
                    continue
                self._seen_ids.add(iid)
            danmaku_list.append({
                "text": text, "tags": item.get("tags", ""),
                "cnt": item.get("cnt", "0"), "time": time.time(),
            })

        if danmaku_list:
            self._write_to_pipe(danmaku_list)
            ctx.log.info(f"[6657] +{len(danmaku_list)}条弹幕")

    def _inject_html(self, flow: http.HTTPFlow):
        """注入控制面板 JS/CSS 到 HTML 页面"""
        try:
            body = flow.response.get_text()
        except Exception:
            return
        if "</body>" not in body:
            return
        injected = INJECT_STYLE + INJECT_SCRIPT
        body = body.replace("</body>", injected + "\n</body>")
        flow.response.set_text(body)
        ctx.log.info("[6657] 已注入控制面板到页面")

    def _extract_items(self, data: dict) -> list:
        if "data" not in data:
            return []
        d = data["data"]
        if isinstance(d, list):
            return d
        if isinstance(d, dict):
            items = d.get("list") or d.get("records")
            if items:
                return items
            inner = d.get("data")
            if isinstance(inner, dict):
                items = inner.get("list") or inner.get("records")
                if items:
                    return items
            if "barrage" in d:
                return [d]
        return []

    def _write_to_pipe(self, danmaku_list: list):
        tmp = PIPE_FILE + ".tmp"
        try:
            with self._lock:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump({"danmaku": danmaku_list, "timestamp": time.time()}, f, ensure_ascii=False)
                os.replace(tmp, PIPE_FILE)
                self._write_count += 1
        except Exception as e:
            ctx.log.error(f"[6657] 写入失败: {e}")


addons = [DanmuInterceptor()]
