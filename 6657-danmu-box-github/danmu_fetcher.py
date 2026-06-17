"""
6657弹幕拉取器
从 hguofichp.cn:10086 的 sb6657 API 拉取弹幕数据。
支持多种模式：热门、随机、分页、搜索、标签过滤。
"""

import json
import random
import time
import requests
from typing import Optional


class DanmuFetcher:
    """6657 弹幕 API 拉取器"""

    def __init__(self, base_url: str = "https://hguofichp.cn:10086", timeout: float = 15):
        self.base_url = base_url
        self.timeout = timeout
        self._seen_ids: set[int] = set()  # 已拉取的弹幕 ID，用于去重
        self._last_fetch_time: float = 0
        self._last_page: int = 1
        # 绕过系统代理直连（因为我们的 proxy 是给 WebView2 用的）
        self._session = requests.Session()
        self._session.proxies = {"http": None, "https": None}
        self._session.verify = False  # hguofichp.cn 自签证书
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    # ─── 公开拉取方法 ───────────────────────────────

    def fetch(self, mode: str, batch_size: int = 3,
              tags: str = "", keyword: str = "") -> list[dict]:
        """
        统一入口：按模式拉取弹幕。
        返回: [{"id": ..., "barrage": ..., "tags": ..., "cnt": ...}, ...]
        """
        self._last_fetch_time = time.time()
        if mode == "hot":
            items = self._fetch_hot_24h()
        elif mode == "random":
            items = [self._fetch_random()] if batch_size > 0 else []
        elif mode == "page":
            items = self._fetch_page(page=self._last_page, page_size=batch_size, tags=tags)
        elif mode == "search":
            items = self._fetch_search(keyword=keyword, tags=tags)
        else:
            raise ValueError(f"未知拉取模式: {mode}")

        # 去重：过滤已见过的 ID
        new_items = []
        for item in items:
            if not item:
                continue
            item_id = self._extract_id(item)
            if item_id is None:
                # 无 ID 的数据（如 hot 返回的 barrageId）放行
                new_items.append(item)
            elif item_id not in self._seen_ids:
                self._seen_ids.add(item_id)
                new_items.append(item)

        return new_items

    def get_tags(self) -> dict[str, str]:
        """获取标签字典 {code: label}"""
        try:
            r = self._session.get(f"{self.base_url}/machine/dictList", timeout=self.timeout)
            if r.status_code == 200:
                data = r.json().get("data", [])
                return {d["dictValue"]: d["dictLabel"] for d in data}
        except Exception:
            pass
        return {}

    # ─── 内部拉取方法 ────────────────────────────────

    def _fetch_hot_24h(self) -> list[dict]:
        """拉取 24 小时热门弹幕"""
        try:
            r = self._session.get(
                f"{self.base_url}/machine/hotBarrageOf24H",
                timeout=self.timeout
            )
            if r.status_code == 200:
                data = r.json()
                if data.get("code") == 200:
                    return data.get("data", [])
        except Exception as e:
            print(f"[Fetcher] 热门拉取失败: {e}")
        return []

    def _fetch_random(self) -> Optional[dict]:
        """拉取一条随机弹幕"""
        try:
            r = self._session.get(
                f"{self.base_url}/machine/getRandOne",
                timeout=self.timeout
            )
            if r.status_code == 200:
                data = r.json()
                if data.get("code") == 200:
                    return data.get("data")
        except Exception as e:
            print(f"[Fetcher] 随机拉取失败: {e}")
        return None

    def _fetch_page(self, page: int = 1, page_size: int = 5, tags: str = "") -> list[dict]:
        """拉取分页弹幕（最新提交）"""
        try:
            params = {"pageNum": page, "pageSize": page_size}
            if tags:
                params["tags"] = tags
            r = self._session.get(
                f"{self.base_url}/machine/Page",
                params=params,
                timeout=self.timeout
            )
            if r.status_code == 200:
                data = r.json()
                if data.get("code") == 200:
                    list_data = data["data"].get("list", [])
                    # 翻页
                    if not data["data"].get("lastPage", True):
                        self._last_page += 1
                    else:
                        self._last_page = 1  # 回到首页循环
                    return list_data
        except Exception as e:
            print(f"[Fetcher] 分页拉取失败: {e}")
        return []

    def _fetch_search(self, keyword: str = "", tags: str = "") -> list[dict]:
        """关键词搜索弹幕"""
        if not keyword.strip():
            return []
        try:
            payload = {
                "barrage": keyword,
                "tags": tags or "",
                "pageNum": 1,
                "pageSize": 10,
            }
            r = self._session.post(
                f"{self.base_url}/machine/pageSearch",
                json=payload,
                timeout=self.timeout
            )
            if r.status_code == 200:
                data = r.json()
                if data.get("code") == 200:
                    list_data = data["data"].get("list", [])
                    # 随机打乱每次返回不同
                    random.shuffle(list_data)
                    return list_data
        except Exception as e:
            print(f"[Fetcher] 搜索失败: {e}")
        return []

    # ─── 工具方法 ────────────────────────────────────

    @staticmethod
    def _extract_id(item: dict) -> Optional[int]:
        """提取弹幕 ID（兼容不同端点返回格式）"""
        if "id" in item and item["id"] is not None:
            return item["id"]
        if "barrageId" in item:
            return int(item["barrageId"])
        return None

    def clear_seen(self):
        """清空去重记录（切换模式时调用）"""
        self._seen_ids.clear()
        self._last_page = 1

    def reset_page(self):
        """重置分页到第一页"""
        self._last_page = 1
