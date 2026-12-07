"""
B站完整控制脚本
功能：评论回复、私信聊天、通知管理、点赞等
使用前请在 config.json 的 bilibili 段中添加 bili_jct 字段（浏览器 F12 → Application → Cookies → bili_jct）
"""

import json
import time
import uuid
import requests
from typing import Optional, List, Dict, Any
from pathlib import Path


class BilibiliControl:
    """B站完整控制类：评论、私信、通知、互动操作"""

    BASE = "https://api.bilibili.com"
    VC_BASE = "https://api.vc.bilibili.com"

    API = {
        # 评论
        "reply_add": f"{BASE}/x/v2/reply/add",
        "reply_del": f"{BASE}/x/v2/reply/del",
        "reply_action": f"{BASE}/x/v2/reply/action",
        "reply_main": f"{BASE}/x/v2/reply/main",
        "reply_reply": f"{BASE}/x/v2/reply/reply",
        # 私信
        "send_msg": f"{VC_BASE}/web_im/v1/web_im/send_msg",
        "fetch_session_msgs": f"{VC_BASE}/svr_sync/v1/svr_sync/fetch_session_msgs",
        "get_sessions": f"{VC_BASE}/session_svr/v1/session_svr/get_sessions",
        "single_unread": f"{VC_BASE}/session_svr/v1/session_svr/single_unread",
        "update_ack": f"{VC_BASE}/session_svr/v1/session_svr/update_ack",
        "recall_msg": f"{VC_BASE}/web_im/v1/web_im/recall_msg",
        # 通知
        "msgfeed_unread": f"{BASE}/x/msgfeed/unread",
        "msgfeed_reply": f"{BASE}/x/msgfeed/reply",
        "msgfeed_at": f"{BASE}/x/msgfeed/at",
        "msgfeed_like": f"{BASE}/x/msgfeed/like",
        "msgfeed_coin": f"{BASE}/x/msgfeed/coin",
        "msgfeed_fav": f"{BASE}/x/msgfeed/fav",
        "sys_msg_ack": f"{BASE}/x/msgfeed/sys_msg_ack",
        # 视频/用户
        "video_view": f"{BASE}/x/web-interface/view",
        "user_card": f"{BASE}/x/web-interface/card",
        "my_info": f"{BASE}/x/space/myinfo",
        "nav_info": f"{BASE}/x/web-interface/nav",
    }

    COMMENT_TYPES = {
        "video": 1,
        "article": 12,
        "dynamic_draw": 11,
        "dynamic_text": 17,
        "audio": 14,
        "audio_list": 19,
        "course": 33,
    }

    REQUEST_GAP = 1.0

    def __init__(self, sessdata: str, bili_jct: str = ""):
        self.sessdata = sessdata
        self.bili_jct = bili_jct
        self._dev_id = str(uuid.uuid4()).upper()
        self._my_uid: Optional[int] = None
        self._last_request_time = 0.0
        self._user_cache: Dict[int, str] = {}

        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": "https://www.bilibili.com",
            "Origin": "https://www.bilibili.com",
        })
        self._session.cookies.set("SESSDATA", sessdata, domain=".bilibili.com")
        if bili_jct:
            self._session.cookies.set("bili_jct", bili_jct, domain=".bilibili.com")

    def _throttle(self):
        elapsed = time.time() - self._last_request_time
        if elapsed < self.REQUEST_GAP:
            time.sleep(self.REQUEST_GAP - elapsed)

    def _get(self, url: str, params: dict = None) -> Optional[dict]:
        self._throttle()
        try:
            resp = self._session.get(url, params=params, timeout=15)
            self._last_request_time = time.time()
            data = resp.json()
            if data.get("code") == -509:
                print("⚠️ 触发频率限制(-509)，等待60秒...")
                time.sleep(60)
                return None
            return data
        except Exception as e:
            self._last_request_time = time.time()
            print(f"❌ GET请求失败: {e}")
            return None

    def _post(self, url: str, data: dict = None) -> Optional[dict]:
        self._throttle()
        if not self.bili_jct:
            print("❌ 缺少 bili_jct（CSRF Token），无法执行POST操作")
            print("   请在 config.json 的 bilibili 段添加: \"bili_jct\": \"你的bili_jct值\"")
            return None
        try:
            resp = self._session.post(url, data=data, timeout=15)
            self._last_request_time = time.time()
            result = resp.json()
            if result.get("code") == -509:
                print("⚠️ 触发频率限制(-509)，等待60秒...")
                time.sleep(60)
                return None
            return result
        except Exception as e:
            self._last_request_time = time.time()
            print(f"❌ POST请求失败: {e}")
            return None

    # ==================== 用户信息 ====================

    def get_my_uid(self) -> Optional[int]:
        """获取当前登录用户的UID"""
        if self._my_uid:
            return self._my_uid
        data = self._get(self.API["nav_info"])
        if data and data.get("code") == 0:
            self._my_uid = data["data"].get("mid")
            return self._my_uid
        print(f"❌ 获取用户信息失败: {data}")
        return None

    def get_my_info(self) -> Optional[dict]:
        """获取当前登录用户完整信息"""
        data = self._get(self.API["nav_info"])
        if data and data.get("code") == 0:
            info = data["data"]
            print(f"✅ 当前用户: {info.get('uname')} (UID: {info.get('mid')})")
            print(f"   等级: Lv{info.get('level_info', {}).get('current_level', '?')}")
            print(f"   硬币: {info.get('money', '?')}")
            return info
        return None

    def get_user_info(self, uid: int) -> Optional[dict]:
        """获取指定用户信息"""
        data = self._get(self.API["user_card"], params={"mid": uid})
        if data and data.get("code") == 0:
            card = data["data"].get("card", {})
            return {
                "uid": uid,
                "name": card.get("name", ""),
                "sign": card.get("sign", ""),
                "fans": card.get("fans", 0),
                "attention": card.get("attention", 0),
            }
        return None

    def get_user_name(self, uid: int) -> str:
        """获取用户昵称（带缓存）"""
        if uid in self._user_cache:
            return self._user_cache[uid]
        info = self.get_user_info(uid)
        name = info["name"] if info else f"UID:{uid}"
        self._user_cache[uid] = name
        return name

    # ==================== 视频信息 ====================

    def get_video_info(self, bvid: str = "", aid: int = 0) -> Optional[dict]:
        """获取视频信息（BV号或AV号二选一）"""
        params = {}
        if bvid:
            params["bvid"] = bvid
        elif aid:
            params["aid"] = aid
        else:
            print("❌ 需要提供 bvid 或 aid")
            return None
        data = self._get(self.API["video_view"], params=params)
        if data and data.get("code") == 0:
            v = data["data"]
            return {
                "aid": v.get("aid"),
                "bvid": v.get("bvid"),
                "title": v.get("title", ""),
                "owner": v.get("owner", {}).get("name", ""),
                "owner_mid": v.get("owner", {}).get("mid"),
                "desc": v.get("desc", ""),
                "stat": v.get("stat", {}),
                "pubdate": v.get("pubdate"),
                "duration": v.get("duration"),
            }
        print(f"❌ 获取视频信息失败: {data}")
        return None

    def bvid_to_aid(self, bvid: str) -> Optional[int]:
        """BV号转aid（oid）"""
        info = self.get_video_info(bvid=bvid)
        return info["aid"] if info else None

    # ==================== 评论管理 ====================

    def get_comments(self, oid: int, type_: int = 1, mode: int = 3,
                     page: int = 1, ps: int = 20) -> List[dict]:
        """
        获取评论列表
        :param oid: 评论区对象ID（视频的aid）
        :param type_: 评论区类型（1=视频, 12=专栏, 11=动态图文, 17=纯文字动态）
        :param mode: 排序方式（2=热度, 3=时间倒序）
        :param page: 页码（从1开始，mode=3时有效）
        :param ps: 每页条数（最大30）
        :return: 评论列表
        """
        params = {
            "oid": oid,
            "type": type_,
            "mode": mode,
            "next": page,
            "ps": min(ps, 30),
            "plat": 1,
        }
        data = self._get(self.API["reply_main"], params=params)
        if data and data.get("code") == 0:
            replies = data.get("data", {}).get("replies") or []
            comments = []
            for r in replies:
                comments.append(self._parse_comment(r))
            return comments
        print(f"❌ 获取评论失败: code={data.get('code') if data else 'None'}")
        return []

    def get_sub_comments(self, oid: int, root: int, type_: int = 1,
                         page: int = 1, ps: int = 20) -> List[dict]:
        """获取楼中楼回复（子评论）"""
        params = {
            "oid": oid,
            "type": type_,
            "root": root,
            "pn": page,
            "ps": min(ps, 49),
        }
        data = self._get(self.API["reply_reply"], params=params)
        if data and data.get("code") == 0:
            replies = data.get("data", {}).get("replies") or []
            return [self._parse_comment(r) for r in replies]
        return []

    def _parse_comment(self, r: dict) -> dict:
        """解析评论数据"""
        member = r.get("member", {})
        content = r.get("content", {})
        return {
            "rpid": r.get("rpid"),
            "oid": r.get("oid"),
            "type": r.get("type"),
            "mid": member.get("mid"),
            "uname": member.get("uname", ""),
            "avatar": member.get("avatar", ""),
            "level": member.get("level_info", {}).get("current_level", 0),
            "message": content.get("message", ""),
            "like": r.get("like", 0),
            "rcount": r.get("rcount", 0),
            "ctime": r.get("ctime", 0),
            "root": r.get("root", 0),
            "parent": r.get("parent", 0),
        }

    def post_comment(self, oid: int, message: str, type_: int = 1,
                     root: int = None, parent: int = None) -> Optional[dict]:
        """
        发表评论/回复评论
        :param oid: 评论区对象ID（视频aid）
        :param message: 评论内容（最大1000字符）
        :param type_: 评论区类型（1=视频）
        :param root: 根评论rpid（二级评论以上必填）
        :param parent: 父评论rpid（二级评论填root同值，三级以上填目标评论rpid）
        :return: 成功返回评论数据，失败返回None
        """
        if len(message) > 1000:
            print("❌ 评论内容超过1000字符限制")
            return None

        post_data = {
            "oid": oid,
            "type": type_,
            "message": message,
            "plat": 1,
            "csrf": self.bili_jct,
        }
        if root:
            post_data["root"] = root
        if parent:
            post_data["parent"] = parent

        data = self._post(self.API["reply_add"], data=post_data)
        if data and data.get("code") == 0:
            rpid = data.get("data", {}).get("rpid_str") or data.get("data", {}).get("rpid")
            print(f"✅ 评论发送成功！rpid={rpid}")
            return data.get("data")
        else:
            code = data.get("code") if data else "None"
            msg = data.get("message", "") if data else ""
            print(f"❌ 评论发送失败: code={code}, message={msg}")
            return None

    def reply_to_comment(self, oid: int, rpid: int, message: str, type_: int = 1) -> Optional[dict]:
        """
        回复某条评论（便捷方法）
        :param oid: 视频aid
        :param rpid: 要回复的评论ID
        :param message: 回复内容
        :param type_: 评论类型（默认1=视频）
        """
        return self.post_comment(oid=oid, message=message, type_=type_, root=rpid, parent=rpid)

    def like_comment(self, oid: int, rpid: int, type_: int = 1, action: int = 1) -> bool:
        """
        点赞/点踩评论
        :param action: 0=取消, 1=点赞, 2=点踩
        """
        post_data = {
            "oid": oid,
            "type": type_,
            "rpid": rpid,
            "action": action,
            "csrf": self.bili_jct,
        }
        data = self._post(self.API["reply_action"], data=post_data)
        if data and data.get("code") == 0:
            action_names = {0: "取消", 1: "点赞", 2: "点踩"}
            print(f"✅ {action_names.get(action, '?')}评论成功 (rpid={rpid})")
            return True
        print(f"❌ 操作失败: {data}")
        return False

    def delete_comment(self, oid: int, rpid: int, type_: int = 1) -> bool:
        """删除评论（仅能删除自己发的）"""
        post_data = {
            "oid": oid,
            "type": type_,
            "rpid": rpid,
            "csrf": self.bili_jct,
        }
        data = self._post(self.API["reply_del"], data=post_data)
        if data and data.get("code") == 0:
            print(f"✅ 评论已删除 (rpid={rpid})")
            return True
        print(f"❌ 删除失败: {data}")
        return False

    # ==================== 私信管理 ====================

    def get_sessions(self, size: int = 20) -> List[dict]:
        """
        获取私信会话列表
        :return: 会话列表，每项包含 talker_id, nickname, last_msg, unread_count 等
        """
        params = {
            "session_type": 1,
            "group_fold": 1,
            "unfollow_fold": 1,
            "sort_rule": 1,
            "size": size,
            "build": 0,
            "mobi_app": "web",
        }
        data = self._get(self.API["get_sessions"], params=params)
        if data and data.get("code") == 0:
            session_list = data.get("data", {}).get("session_list") or []
            sessions = []
            for s in session_list:
                talker_id = s.get("talker_id", 0)
                last_msg = s.get("last_msg", {})
                sessions.append({
                    "talker_id": talker_id,
                    "talker_name": self.get_user_name(talker_id),
                    "unread_count": s.get("unread_count", 0),
                    "session_ts": s.get("session_ts", 0),
                    "last_msg_type": last_msg.get("msg_type", 0),
                    "last_msg_content": self._parse_msg_content(last_msg.get("content", ""), last_msg.get("msg_type", 0)),
                    "last_msg_sender": last_msg.get("sender_uid", 0),
                    "last_msg_ts": last_msg.get("timestamp", 0),
                })
            return sessions
        code = data.get("code") if data else "None"
        print(f"❌ 获取会话列表失败: code={code}")
        return []

    def get_chat_history(self, talker_id: int, size: int = 20) -> List[dict]:
        """
        获取与某用户的私信聊天记录
        :param talker_id: 对方UID
        :param size: 获取条数（最大200）
        """
        params = {
            "sender_device_id": 1,
            "talker_id": talker_id,
            "session_type": 1,
            "size": min(size, 200),
            "build": 0,
            "mobi_app": "web",
        }
        data = self._get(self.API["fetch_session_msgs"], params=params)
        if data and data.get("code") == 0:
            messages = data.get("data", {}).get("messages") or []
            result = []
            my_uid = self.get_my_uid()
            for m in messages:
                sender_uid = m.get("sender_uid", 0)
                result.append({
                    "msg_key": m.get("msg_key"),
                    "sender_uid": sender_uid,
                    "sender_name": self.get_user_name(sender_uid),
                    "is_self": sender_uid == my_uid,
                    "receiver_id": m.get("receiver_id", 0),
                    "msg_type": m.get("msg_type", 0),
                    "content": self._parse_msg_content(m.get("content", ""), m.get("msg_type", 0)),
                    "timestamp": m.get("timestamp", 0),
                    "time_str": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(m.get("timestamp", 0))),
                })
            result.reverse()
            return result
        print(f"❌ 获取聊天记录失败: {data}")
        return []

    def send_private_msg(self, receiver_id: int, content: str) -> bool:
        """
        发送私信
        :param receiver_id: 接收者UID
        :param content: 消息文本内容
        """
        my_uid = self.get_my_uid()
        if not my_uid:
            print("❌ 无法获取当前用户UID")
            return False

        post_data = {
            "msg[sender_uid]": my_uid,
            "msg[receiver_id]": receiver_id,
            "msg[receiver_type]": 1,
            "msg[msg_type]": 1,
            "msg[msg_status]": 0,
            "msg[dev_id]": self._dev_id,
            "msg[timestamp]": int(time.time()),
            "msg[new_face_version]": 1,
            "msg[content]": json.dumps({"content": content}, ensure_ascii=False),
            "csrf": self.bili_jct,
            "csrf_token": self.bili_jct,
        }
        data = self._post(self.API["send_msg"], data=post_data)
        if data and data.get("code") == 0:
            msg_key = data.get("data", {}).get("msg_key")
            print(f"✅ 私信发送成功！→ {self.get_user_name(receiver_id)} (msg_key={msg_key})")
            return True
        else:
            code = data.get("code") if data else "None"
            msg = data.get("message", "") if data else ""
            error_hints = {
                -400: "请求参数错误",
                21046: "发消息频率过高，24小时后再试",
                21047: "对方未回复/关注你，最多发1条",
                21020: "发送频率过快，请稍后再发",
                25003: "对方隐私设置，无法发送",
                25005: "你已拉黑对方",
            }
            hint = error_hints.get(code, "")
            print(f"❌ 私信发送失败: code={code}, message={msg} {f'({hint})' if hint else ''}")
            return False

    def recall_msg(self, msg_key: int, talker_id: int) -> bool:
        """
        撤回私信（2分钟内有效）
        :param msg_key: 消息key（发送时返回）
        :param talker_id: 对方UID
        """
        my_uid = self.get_my_uid()
        post_data = {
            "sender_uid": my_uid,
            "receiver_id": talker_id,
            "msg_key": msg_key,
            "msg_type": 5,
            "csrf": self.bili_jct,
            "csrf_token": self.bili_jct,
        }
        data = self._post(self.API["recall_msg"], data=post_data)
        if data and data.get("code") == 0:
            print("✅ 消息已撤回")
            return True
        print(f"❌ 撤回失败: {data}")
        return False

    def mark_session_read(self, talker_id: int) -> bool:
        """标记私信会话为已读"""
        post_data = {
            "talker_id": talker_id,
            "session_type": 1,
            "ack_seqno": int(time.time() * 1000000),
            "build": 0,
            "mobi_app": "web",
            "csrf": self.bili_jct,
            "csrf_token": self.bili_jct,
        }
        data = self._post(self.API["update_ack"], data=post_data)
        if data and data.get("code") == 0:
            print(f"✅ 已标记与 {self.get_user_name(talker_id)} 的会话为已读")
            return True
        return False

    @staticmethod
    def _parse_msg_content(content_raw: str, msg_type: int) -> str:
        """解析私信消息内容"""
        if not content_raw:
            return "[空消息]"
        try:
            obj = json.loads(content_raw)
            if msg_type == 1:
                return obj.get("content", content_raw)
            elif msg_type == 2:
                return f"[图片] {obj.get('url', '')}"
            elif msg_type == 5:
                return "[已撤回]"
            elif msg_type in (12, 13):
                return "[系统通知]"
            else:
                return obj.get("content") or obj.get("text") or str(obj)
        except (json.JSONDecodeError, TypeError):
            return str(content_raw)

    # ==================== 通知管理 ====================

    def get_unread_counts(self) -> Optional[dict]:
        """获取所有类型的未读通知数量"""
        data = self._get(self.API["msgfeed_unread"])
        if data and data.get("code") == 0:
            counts = data["data"]
            total = sum(counts.get(k, 0) for k in ["at", "chat", "like", "reply", "sys_msg", "up"])
            counts["_total"] = total
            return counts
        return None

    def get_reply_notifications(self, limit: int = 10) -> List[dict]:
        """
        获取"回复我的"评论通知详情
        :param limit: 获取条数
        :return: 每条通知含 notify_id/uid/nickname/reply_content/my_comment/root_content/
                 oid/root_id/source_id/target_id/business_id/reply_time/title/uri，
                 并保留 content/source_content/timestamp 等旧字段以向后兼容
        """
        params = {"build": 0, "mobi_app": "web"}
        data = self._get(self.API["msgfeed_reply"], params=params)
        if data and data.get("code") == 0:
            items = data.get("data", {}).get("items") or []
            notifications = []
            for item in items[:limit]:
                user = item.get("user", {})
                it = item.get("item", {})
                # 对方回复的内容在 source_content 中
                reply_content = it.get("source_content", "") or it.get("content", "")
                notifications.append({
                    "notify_id": item.get("id"),                    # 通知唯一ID（去重用）
                    "uid": user.get("mid") or user.get("uid", 0),   # 回复者UID
                    "nickname": user.get("nickname", "某人"),
                    "reply_content": reply_content,                 # 对方回复内容
                    "my_comment": it.get("target_reply_content", ""),   # 我原来的评论
                    "root_content": it.get("root_reply_content", ""),   # 根评论内容
                    "oid": it.get("subject_id", 0),                 # 评论区对象ID（视频aid）
                    "root_id": it.get("root_id", 0),                # 根评论rpid
                    "source_id": it.get("source_id", 0),            # 对方新回复的rpid（回复目标）
                    "target_id": it.get("target_id", 0),            # 被回复的评论rpid
                    "business_id": it.get("business_id", 1),        # 评论区类型：1=视频,11/17=动态
                    "title": it.get("title", ""),
                    "uri": it.get("uri", ""),
                    "reply_time": item.get("reply_time", 0),
                    # ↓↓↓ 向后兼容旧字段 ↓↓↓
                    "content": reply_content,
                    "source_content": reply_content,
                    "timestamp": item.get("reply_time", 0),
                    "type": it.get("business_id", 1),
                    "subject_id": it.get("subject_id", ""),
                    "parent_id": it.get("source_id", 0),
                })
            return notifications
        return []

    def get_at_notifications(self, limit: int = 10) -> List[dict]:
        """获取@我的通知"""
        params = {"build": 0, "mobi_app": "web"}
        data = self._get(self.API["msgfeed_at"], params=params)
        if data and data.get("code") == 0:
            items = data.get("data", {}).get("items") or []
            results = []
            for item in items[:limit]:
                user = item.get("user", {})
                item_data = item.get("item", {})
                results.append({
                    "nickname": user.get("nickname", ""),
                    "uid": user.get("uid", 0),
                    "content": item_data.get("at_details", [{}])[0].get("uname", "") if item_data.get("at_details") else "",
                    "source_content": item_data.get("source_content", ""),
                    "subject_id": item_data.get("subject_id", ""),
                    "timestamp": item_data.get("timestamp", 0),
                })
            return results
        return []

    def get_like_notifications(self, limit: int = 10) -> List[dict]:
        """获取点赞通知"""
        params = {"build": 0, "mobi_app": "web"}
        data = self._get(self.API["msgfeed_like"], params=params)
        if data and data.get("code") == 0:
            items = data.get("data", {}).get("items") or []
            results = []
            for item in items[:limit]:
                users = item.get("users") or []
                item_data = item.get("item", {})
                results.append({
                    "like_count": len(users),
                    "usernames": [u.get("nickname", "") for u in users[:5]],
                    "source_content": item_data.get("item_basic_info", {}).get("title", ""),
                    "timestamp": item_data.get("timestamp", 0),
                })
            return results
        return []

    def mark_all_read(self) -> bool:
        """标记所有通知为已读"""
        post_data = {"csrf": self.bili_jct}
        data = self._post(self.API["sys_msg_ack"], data=post_data)
        if data and data.get("code") == 0:
            print("✅ 所有通知已标记为已读")
            return True
        print(f"❌ 标记已读失败: {data}")
        return False

    # ==================== 高级组合功能 ====================

    def reply_to_latest_comments(self, bvid: str, reply_func, limit: int = 5,
                                 skip_own: bool = True):
        """
        批量回复视频最新评论
        :param bvid: 视频BV号
        :param reply_func: 回复函数，接收 comment dict，返回回复字符串或None（跳过）
        :param limit: 最多回复条数
        :param skip_own: 是否跳过自己的评论
        """
        aid = self.bvid_to_aid(bvid)
        if not aid:
            print("❌ 无法获取视频aid")
            return

        my_uid = self.get_my_uid()
        comments = self.get_comments(oid=aid, mode=2)
        replied = 0

        for c in comments:
            if replied >= limit:
                break
            if skip_own and str(c["mid"]) == str(my_uid):
                continue
            reply_text = reply_func(c)
            if reply_text:
                print(f"  回复 {c['uname']}: 「{c['message'][:30]}」 → 「{reply_text[:30]}」")
                self.reply_to_comment(oid=aid, rpid=c["rpid"], message=reply_text)
                replied += 1
                time.sleep(2)

        print(f"✅ 批量回复完成，共回复 {replied} 条")

    def auto_reply_private_messages(self, reply_func):
        """
        自动回复所有未读私信
        :param reply_func: 回复函数，接收 (talker_name, last_msg_content) 返回回复文本或None
        """
        sessions = self.get_sessions()
        unread_sessions = [s for s in sessions if s["unread_count"] > 0]

        if not unread_sessions:
            print("📭 没有未读私信")
            return

        print(f"📬 发现 {len(unread_sessions)} 个未读会话")
        for s in unread_sessions:
            talker_name = s["talker_name"]
            last_msg = s["last_msg_content"]
            print(f"  [{talker_name}]: {last_msg}")

            reply_text = reply_func(talker_name, last_msg)
            if reply_text:
                self.send_private_msg(receiver_id=s["talker_id"], content=reply_text)
                self.mark_session_read(s["talker_id"])
                time.sleep(2)

    def show_chat_interactive(self, talker_id: int):
        """
        交互式聊天界面（命令行）
        :param talker_id: 对方UID
        """
        name = self.get_user_name(talker_id)
        print(f"\n💬 开始与 {name} (UID:{talker_id}) 的对话")
        print("   输入消息后按回车发送，输入 'quit' 退出，输入 'history' 查看聊天记录\n")

        history = self.get_chat_history(talker_id, size=5)
        if history:
            print("  --- 最近聊天记录 ---")
            for m in history:
                prefix = "你" if m["is_self"] else m["sender_name"]
                print(f"  [{m['time_str']}] {prefix}: {m['content']}")
            print("  ---\n")

        while True:
            try:
                user_input = input(f"你 → {name}: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n👋 退出聊天")
                break
            if not user_input:
                continue
            if user_input.lower() == "quit":
                print("👋 退出聊天")
                break
            if user_input.lower() == "history":
                history = self.get_chat_history(talker_id, size=20)
                for m in history:
                    prefix = "你" if m["is_self"] else m["sender_name"]
                    print(f"  [{m['time_str']}] {prefix}: {m['content']}")
                continue

            self.send_private_msg(talker_id, user_input)

    def print_notification_summary(self):
        """打印当前所有未读通知的摘要"""
        counts = self.get_unread_counts()
        if not counts:
            print("❌ 无法获取未读通知")
            return

        print("\n📺 B站通知摘要")
        print("=" * 40)
        type_names = {
            "reply": "💬 评论/回复",
            "at": "📢 @我",
            "like": "👍 点赞",
            "coin": "🪙 投币",
            "fav": "⭐ 收藏",
            "chat": "✉️ 聊天",
            "sys_msg": "🔔 系统",
        }
        has_unread = False
        for key, label in type_names.items():
            count = counts.get(key, 0)
            if count > 0:
                print(f"  {label}: {count} 条未读")
                has_unread = True
        if not has_unread:
            print("  ✨ 没有未读通知")
        print("=" * 40)

        if counts.get("reply", 0) > 0:
            print("\n  最新回复详情:")
            replies = self.get_reply_notifications(limit=5)
            for r in replies:
                ts = time.strftime("%m-%d %H:%M", time.localtime(r["timestamp"])) if r["timestamp"] else ""
                print(f"    [{ts}] {r['nickname']}: {r['content'][:50]}")
                if r["source_content"]:
                    print(f"         └─ 原内容: {r['source_content'][:40]}")

    # ==================== 从config初始化 ====================

    @classmethod
    def from_config(cls, config_path: str = None) -> "BilibiliControl":
        """从项目config.json初始化"""
        if config_path is None:
            config_path = Path(__file__).parent.parent / "config.json"
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        bili_cfg = cfg.get("bilibili", {})
        sessdata = bili_cfg.get("sessdata", "")
        bili_jct = bili_cfg.get("bili_jct", "")
        if not sessdata:
            print("❌ config.json 中未配置 bilibili.sessdata")
        if not bili_jct:
            print("⚠️ config.json 中未配置 bilibili.bili_jct（POST操作将不可用）")
            print("   获取方式: 浏览器F12 → Application → Cookies → .bilibili.com → bili_jct")
        return cls(sessdata=sessdata, bili_jct=bili_jct)


# ==================== 命令行入口 ====================

def main():
    """命令行交互入口"""
    print("🎮 B站控制台")
    print("=" * 50)

    ctrl = BilibiliControl.from_config()

    my_info = ctrl.get_my_info()
    if not my_info:
        print("❌ 登录验证失败，请检查 SESSDATA")
        return

    commands = {
        "1": ("查看未读通知", lambda: ctrl.print_notification_summary()),
        "2": ("查看私信列表", lambda: show_sessions(ctrl)),
        "3": ("查看聊天记录", lambda: input_talker_and_chat(ctrl)),
        "4": ("发送私信", lambda: input_send_msg(ctrl)),
        "5": ("查看视频评论", lambda: input_view_comments(ctrl)),
        "6": ("回复评论", lambda: input_reply_comment(ctrl)),
        "7": ("查看视频信息", lambda: input_video_info(ctrl)),
        "8": ("标记所有通知已读", lambda: ctrl.mark_all_read()),
        "9": ("查看用户信息", lambda: input_user_info(ctrl)),
        "0": ("退出", None),
    }

    while True:
        print("\n┌─────────────────────────────────┐")
        print("│  请选择操作：                     │")
        for k, (desc, _) in commands.items():
            if k != "0":
                print(f"│  [{k}] {desc:<24s} │")
        print("│  [0] 退出                        │")
        print("└─────────────────────────────────┘")

        choice = input("→ ").strip()
        if choice == "0":
            print("👋 再见！")
            break
        if choice in commands and commands[choice][1]:
            try:
                commands[choice][1]()
            except Exception as e:
                print(f"❌ 操作出错: {e}")
        else:
            print("⚠️ 无效选择")


def show_sessions(ctrl: BilibiliControl):
    sessions = ctrl.get_sessions()
    if not sessions:
        print("📭 没有会话")
        return
    print(f"\n📬 私信会话列表 ({len(sessions)} 个)")
    print("-" * 50)
    for i, s in enumerate(sessions, 1):
        unread = f" [未读:{s['unread_count']}]" if s["unread_count"] > 0 else ""
        print(f"  {i}. {s['talker_name']} (UID:{s['talker_id']}){unread}")
        print(f"     最后消息: {s['last_msg_content'][:40]}")


def input_talker_and_chat(ctrl: BilibiliControl):
    uid_input = input("请输入对方UID: ").strip()
    if uid_input.isdigit():
        ctrl.show_chat_interactive(int(uid_input))


def input_send_msg(ctrl: BilibiliControl):
    uid_input = input("接收者UID: ").strip()
    if not uid_input.isdigit():
        print("❌ 无效UID")
        return
    content = input("消息内容: ").strip()
    if content:
        ctrl.send_private_msg(int(uid_input), content)


def input_view_comments(ctrl: BilibiliControl):
    bvid = input("输入BV号 (如 BV1xx411c7mD): ").strip()
    if not bvid:
        return
    aid = ctrl.bvid_to_aid(bvid)
    if not aid:
        return
    info = ctrl.get_video_info(bvid=bvid)
    if info:
        print(f"\n📹 {info['title']} (aid={aid})")
        print(f"   UP主: {info['owner']} | 播放: {info['stat'].get('view', 0)} | 评论: {info['stat'].get('reply', 0)}")
    comments = ctrl.get_comments(oid=aid, mode=2, ps=20)
    print(f"\n💬 热门评论 ({len(comments)} 条)")
    print("-" * 50)
    for c in comments:
        ts = time.strftime("%m-%d %H:%M", time.localtime(c["ctime"])) if c["ctime"] else ""
        print(f"  [{c['rpid']}] {c['uname']} (Lv{c['level']}) {ts}")
        print(f"    {c['message'][:80]}")
        print(f"    👍{c['like']} 💬{c['rcount']}")
        print()


def input_reply_comment(ctrl: BilibiliControl):
    bvid = input("视频BV号: ").strip()
    if not bvid:
        return
    aid = ctrl.bvid_to_aid(bvid)
    if not aid:
        return
    rpid_input = input("评论rpid（直接回车则回复视频）: ").strip()
    message = input("回复内容: ").strip()
    if not message:
        return
    if rpid_input.isdigit():
        ctrl.reply_to_comment(oid=aid, rpid=int(rpid_input), message=message)
    else:
        ctrl.post_comment(oid=aid, message=message)


def input_video_info(ctrl: BilibiliControl):
    bvid = input("输入BV号: ").strip()
    if not bvid:
        return
    info = ctrl.get_video_info(bvid=bvid)
    if info:
        print(f"\n📹 视频信息")
        print(f"  标题: {info['title']}")
        print(f"  BV号: {info['bvid']}")
        print(f"  aid:  {info['aid']}")
        print(f"  UP主: {info['owner']} (UID:{info['owner_mid']})")
        print(f"  时长: {info['duration'] // 60}分{info['duration'] % 60}秒")
        print(f"  播放: {info['stat'].get('view', 0)}")
        print(f"  弹幕: {info['stat'].get('danmaku', 0)}")
        print(f"  评论: {info['stat'].get('reply', 0)}")
        print(f"  收藏: {info['stat'].get('favorite', 0)}")
        print(f"  硬币: {info['stat'].get('coin', 0)}")
        print(f"  分享: {info['stat'].get('share', 0)}")
        print(f"  点赞: {info['stat'].get('like', 0)}")
        print(f"  简介: {info['desc'][:100]}")


def input_user_info(ctrl: BilibiliControl):
    uid_input = input("输入用户UID: ").strip()
    if not uid_input.isdigit():
        print("❌ 无效UID")
        return
    info = ctrl.get_user_info(int(uid_input))
    if info:
        print(f"\n👤 用户信息")
        print(f"  昵称: {info['name']}")
        print(f"  UID:  {info['uid']}")
        print(f"  签名: {info['sign']}")
        print(f"  粉丝: {info['fans']}")
        print(f"  关注: {info['attention']}")


if __name__ == "__main__":
    main()
