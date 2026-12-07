import time
import json
import threading
import requests
from typing import Optional, Callable


class BilibiliMonitor:
    """B站互动监控：定时轮询通知接口，检测新的点赞/收藏/投币/私信/充电等互动。

    工作流程：
    - 后台线程按配置间隔轮询B站消息API；
    - 对比上次已知的未读计数，发现增量则生成通知摘要；
    - 通过回调函数通知上层（桌宠）弹出气泡提醒。
    """

    # B站消息通知API
    API_UNREAD = "https://api.bilibili.com/x/msgfeed/unread"
    API_LIKE = "https://api.bilibili.com/x/msgfeed/like"
    API_COIN = "https://api.bilibili.com/x/msgfeed/coin"
    API_FAV = "https://api.bilibili.com/x/msgfeed/fav"
    API_AT = "https://api.bilibili.com/x/msgfeed/at"
    API_REPLY = "https://api.bilibili.com/x/msgfeed/reply"
    API_PRIVATE_UNREAD = "https://api.vc.bilibili.com/session_svr/v1/session_svr/single_unread"
    API_SESSIONS = "https://api.vc.bilibili.com/session_svr/v1/session_svr/get_sessions"
    API_SESSION_MSGS = "https://api.vc.bilibili.com/svr_sync/v1/svr_sync/fetch_session_msgs"
    API_USER_CARD = "https://api.bilibili.com/x/web-interface/card"

    # 请求间最小间隔（秒），避免触发 -509 频率限制
    REQUEST_GAP = 1.5

    def __init__(self, sessdata: str, interval_seconds: int = 60,
                 on_notification: Optional[Callable[[str], None]] = None):
        self.sessdata = sessdata
        self.interval = max(interval_seconds, 10)
        self.on_notification = on_notification
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._last_unread = {}
        self._last_session_ts = {}
        self._last_reply_id = 0          # 评论/回复按 id 增量
        self._last_seen = {}             # 点赞/投币/收藏/@ 按 id 去重
        self._user_name_cache = {}
        self._last_request_time = 0.0
        self._rate_limited_until = 0.0
        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": "https://www.bilibili.com",
        })
        self._session.cookies.set("SESSDATA", sessdata)
        self._initialized = False

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self):
        if self._running:
            return
        if not self.sessdata:
            print("[B站监控] 未配置 SESSDATA，无法启动")
            return
        self._running = True
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()
        print(f"[B站监控] 已启动，轮询间隔 {self.interval} 秒")

    def stop(self):
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)
        print("[B站监控] 已停止")

    def set_interval(self, seconds: int):
        self.interval = max(seconds, 10)

    def _throttled_get(self, url: str, params: dict = None, timeout: int = 10) -> Optional[dict]:
        """带节流保护的 GET 请求：自动在请求间插入间隔，遇到 -509 自动退避"""
        if time.time() < self._rate_limited_until:
            return None
        elapsed = time.time() - self._last_request_time
        if elapsed < self.REQUEST_GAP:
            time.sleep(self.REQUEST_GAP - elapsed)
        try:
            resp = self._session.get(url, params=params, timeout=timeout)
            self._last_request_time = time.time()
            data = resp.json()
            if data.get("code") == -509:
                # 触发频率限制，退避 60 秒
                self._rate_limited_until = time.time() + 60
                print("[B站监控] 触发频率限制(-509)，暂停请求 60 秒")
                return None
            return data
        except Exception as e:
            self._last_request_time = time.time()
            print(f"[B站监控] 请求失败 {url}: {e}")
            return None

    def _poll_loop(self):
        while self._running:
            try:
                self._check_notifications()
            except Exception as e:
                print(f"[B站监控] 轮询出错: {e}")
            for _ in range(self.interval):
                if not self._running:
                    break
                time.sleep(1)

    def _check_notifications(self):
        current_unread = self._fetch_unread_counts()
        if current_unread is None:
            # 注意：拉取失败时不要覆盖基线，避免误报/漏报
            return

        notifications = []

        if not self._initialized:
            # 初始化时把当前未读的"具体内容"也拉一遍，不能只报计数
            self._fetch_reply_details(fetch_all=True)   # 顺便初始化 _last_reply_id
            self._fetch_private_messages(force=True)    # 顺便初始化 _last_session_ts
            self._last_unread = current_unread.copy()
            self._initialized = True
            init_msg = self._build_init_summary(current_unread)
            print(f"[B站监控] 初始化完成: {init_msg}")
            if self.on_notification and init_msg:
                self.on_notification(init_msg)
            return

        type_names = {
            "like": "👍 点赞",
            "coin": "🪙 投币",
            "fav": "⭐ 收藏",
            "at": "📢 @你",
        }
        for key, label in type_names.items():
            old_count = self._last_unread.get(key, 0)
            new_count = current_unread.get(key, 0)
            if new_count > old_count:
                notifications.append(f"{label} +{new_count - old_count}")

        # 评论/回复：不再看计数，看 id 游标；即便 unread 减少也能捕获新回复
        reply_details = self._fetch_reply_details()
        if reply_details:
            notifications.append(f"💬 {reply_details}")

        # 私信：以 session_ts 为准，不依赖未读计数；已读的新消息一样会通知
        private_details = self._fetch_private_messages()
        if private_details:
            notifications.append(f"✉️ {private_details}")

        # 只在成功获取时更新未读基线，且保留 private 键
        self._last_unread = current_unread
        if "private" not in self._last_unread:
            self._last_unread["private"] = self._last_unread.get("private", 0)

        if notifications:
            summary = "；".join(notifications)
            message = f"B站有新互动！{summary}"
            print(f"[B站监控] {message}")
            if self.on_notification:
                self.on_notification(message)

    def _build_init_summary(self, unread_data: dict) -> str:
        """构建初始化时的未读状态摘要，通知用户当前有哪些未读"""
        parts = []
        type_names = {
            "like": "👍点赞", "coin": "🪙投币", "fav": "⭐收藏",
            "at": "📢@我", "reply": "💬回复",
        }
        for key, label in type_names.items():
            count = unread_data.get(key, 0)
            if count > 0:
                parts.append(f"{label} {count}条")

        private_unread = self._fetch_private_unread()
        if private_unread and private_unread > 0:
            parts.append(f"✉️私信 {private_unread}条")
            self._last_unread["private"] = private_unread

        if parts:
            return f"📺 B站监控已启动！当前未读：{'、'.join(parts)}"
        return "📺 B站监控已启动！当前没有新的未读消息~"

    def _fetch_unread_counts(self) -> Optional[dict]:
        data = self._throttled_get(self.API_UNREAD)
        if data is None:
            return None
        if data.get("code") != 0:
            if data.get("code") == -101:
                print("[B站监控] SESSDATA 已失效，请重新获取")
                self._running = False
            return None
        return data.get("data", {})

    def _fetch_reply_details(self, fetch_all: bool = False) -> str:
        """按 id 游标增量拉取评论/回复，避免漏；单次最多 20 条。"""
        data = self._throttled_get(self.API_REPLY, params={"build": 0, "mobi_app": "web", "size": 20})
        if data is None or data.get("code") != 0:
            return ""
        try:
            items = data.get("data", {}).get("items") or []
            max_id = 0
            details = []
            for item in items:
                rid = int(item.get("id") or 0)
                if rid > max_id:
                    max_id = rid
                if not fetch_all and rid <= self._last_reply_id:
                    continue
                user_info = item.get("user", {})
                nickname = user_info.get("nickname") or user_info.get("uname") or "某人"
                item_content = item.get("item", {})
                content = item_content.get("content", "") or item_content.get("source_content", "") or item.get("content", "")
                details.append(f"{nickname}:「{content[:60]}」")
            if fetch_all:
                # 首次运行：只把游标推到最新，不通知
                self._last_reply_id = max_id
                return ""
            if details:
                self._last_reply_id = max_id
                return "评论 → " + "；".join(details[:5])
            return ""
        except Exception as e:
            print(f"[B站监控] 解析回复详情失败: {e}")
            return ""

    def _fetch_private_unread(self) -> Optional[int]:
        data = self._throttled_get(
            self.API_PRIVATE_UNREAD,
            params={"build": 0, "mobi_app": "web"}
        )
        if data is None:
            return None
        if data.get("code") != 0:
            return None
        d = data.get("data", {})
        return d.get("follow_unread", 0) + d.get("unfollow_unread", 0)

    def _fetch_private_messages(self, force: bool = False) -> str:
        """以 (talker_id → session_ts) 为游标增量拉取。
        即便 unread_count==0（用户已在其它端读过），只要时间戳前进，也能拿到。
        """
        data = self._throttled_get(
            self.API_SESSIONS,
            params={
                "session_type": 1,
                "group_fold": 1,
                "unfollow_fold": 1,
                "sort_rule": 1,
                "size": 30,          # 从 10 放大到 30，减少截断
                "build": 0,
                "mobi_app": "web",
            }
        )
        if data is None or data.get("code") != 0:
            return ""
        try:
            session_list = data.get("data", {}).get("session_list") or []
            new_messages = []
            for session in session_list:
                talker_id = session.get("talker_id")
                last_msg = session.get("last_msg") or {}
                msg_ts = last_msg.get("timestamp", 0)
                base_ts = self._last_session_ts.get(talker_id, 0)
                if not talker_id:
                    continue
                if force:
                    # 首次：把基线推到当前，不通知
                    self._last_session_ts[talker_id] = msg_ts
                    continue
                if msg_ts <= base_ts:
                    continue
                # 时间戳前进了：拉这段时间内的所有新消息（而不是只 last_msg）
                batch = self._fetch_session_msgs(talker_id, base_ts, msg_ts)
                if batch:
                    new_messages.extend(batch)
                self._last_session_ts[talker_id] = msg_ts
            if new_messages:
                return "私信 → " + "；".join(new_messages[:5])
            return ""
        except Exception as e:
            print(f"[B站监控] 获取私信内容失败: {e}")
            return ""

    def _fetch_session_msgs(self, talker_id: int, start_ts: int, end_ts: int) -> list:
        """调用 svr_sync/fetch_session_msgs 获取指定会话增量消息"""
        data = self._throttled_get(
            self.API_SESSION_MSGS,
            params={
                "sender_id": talker_id,
                "session_type": 1,
                "size": 30,
                "start": start_ts,
                "end": end_ts + 1,
                "emoticon_icon_type": 1,
            }
        )
        if data is None or data.get("code") != 0:
            return []
        msgs = (data.get("data") or {}).get("messages") or []
        result = []
        for m in msgs:
            # 过滤自己发的（sender_uid == 自己 mid），如需保留可去掉
            content_raw = m.get("content", "")
            msg_type = m.get("msg_type", 1)
            preview = self._parse_msg_content(content_raw, msg_type)
            sender_uid = m.get("sender_uid", talker_id)
            if sender_uid == talker_id:
                name = self._fetch_user_name(sender_uid)
            else:
                name = f"UID:{sender_uid}"
            result.append(f"{name}:「{preview}」")
        return result

    @staticmethod
    def _parse_msg_content(content_raw: str, msg_type: int) -> str:
        """解析私信内容，支持文字和图片类型"""
        if not content_raw:
            return "[空消息]"
        try:
            content_obj = json.loads(content_raw)
            if msg_type == 1:
                return content_obj.get("content", content_raw)[:80]
            elif msg_type == 2:
                return "[图片]"
            elif msg_type == 5:
                return "[已撤回]"
            elif msg_type in (12, 13):
                return "[系统通知]"
            else:
                text = content_obj.get("content") or content_obj.get("text") or str(content_obj)
                return str(text)[:80]
        except (json.JSONDecodeError, TypeError):
            return str(content_raw)[:80]

    def _fetch_user_name(self, uid: int) -> str:
        """根据UID获取用户昵称，带本地缓存"""
        if uid in self._user_name_cache:
            return self._user_name_cache[uid]
        data = self._throttled_get(self.API_USER_CARD, params={"mid": uid}, timeout=5)
        if data and data.get("code") == 0:
            name = data.get("data", {}).get("card", {}).get("name", "")
            if name:
                self._user_name_cache[uid] = name
                return name
        fallback = f"UID:{uid}"
        self._user_name_cache[uid] = fallback
        return fallback

    def check_now(self) -> str:
        """手动触发一次检查，返回通知摘要"""
        current_unread = self._fetch_unread_counts()
        if current_unread is None:
            return "获取B站消息失败，请检查 SESSDATA 是否有效或是否被频率限制"

        parts = []
        type_names = {
            "like": "点赞", "coin": "投币", "fav": "收藏",
            "at": "@我", "reply": "回复",
        }
        for key, label in type_names.items():
            count = current_unread.get(key, 0)
            if count > 0:
                parts.append(f"{label} {count}条")

        if current_unread.get("reply", 0) > 0:
            reply_details = self._fetch_reply_details()
            if reply_details:
                parts.append(f"({reply_details})")

        private_unread = self._fetch_private_unread()
        if private_unread and private_unread > 0:
            parts.append(f"私信 {private_unread}条")
            private_details = self._fetch_private_messages()
            if private_details:
                parts.append(f"({private_details})")

        if parts:
            return f"当前B站未读：{'、'.join(parts)}"
        return "当前没有新的未读消息~"
