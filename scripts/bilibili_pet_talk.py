"""
桌宠B站私信自动接管脚本（无GUI，循环定时运行）

功能：
- 定时轮询B站私信会话，发现新的未读消息时，由桌宠（AI人设）替主人回复
- 首次接管某个会话时，会先发一条"说明现在是桌宠在接管聊天"的消息
- 检测主人视频评论区中"回复我的"消息，由桌宠替主人在评论区回复
- 支持黑白名单、限频冷却、每轮最大回复数、敏感话题护栏
- 状态持久化到 data/pet_talk_state.json，重启不会重复回复

运行：
    python scripts/bilibili_pet_talk.py            # 常驻循环
    python scripts/bilibili_pet_talk.py --once     # 只跑一轮（调试用）
    python scripts/bilibili_pet_talk.py --interval 20

依赖：
    config.json 中需配置 bilibili.sessdata 和 bilibili.bili_jct
"""

import os
import sys
import json
import time
import signal
import argparse
from datetime import datetime
from pathlib import Path

# 保证无论从项目根还是 scripts 目录运行，都能导入同目录的 bilibili_control
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from bilibili_control import BilibiliControl

from openai import OpenAI

# ==================== 路径常量 ====================
PROJECT_ROOT = SCRIPT_DIR.parent
CONFIG_PATH = PROJECT_ROOT / "config.json"
STATE_PATH = PROJECT_ROOT / "data" / "pet_talk_state.json"
LOG_PATH = PROJECT_ROOT / "data" / "pet_talk.log"
VIDEO_CACHE_PATH = PROJECT_ROOT / "data" / "own_video_cache.json"

# 默认配置（config.json 中 pet_talk 段缺省时使用）
DEFAULT_SETTINGS = {
    "enabled": True,
    "interval_seconds": 30,        # 轮询间隔
    "max_replies_per_cycle": 5,    # 每轮最多回复多少个私信会话
    "reply_cooldown_seconds": 3,   # 每条私信回复之间的冷却（防限频/显得更自然）
    "announce_takeover": True,     # 首次接管私信时是否发送声明
    "auto_read": True,             # 回复后是否自动标记已读
    "history_context": 12,         # 每次生成回复时携带的历史消息条数
    "blacklist_uids": [],          # 黑名单：这些UID不回复
    "whitelist_uids": [],          # 白名单：非空时只回复名单内的UID
    # ↓↓↓ 评论区"回复我的"自动回复 ↓↓↓
    "reply_comments": True,             # 是否自动回复视频评论区中"回复我的"消息
    "comment_business_types": [1],      # 处理的评论区类型：1=视频评论, 11=动态图文, 17=纯文字动态
    "max_comment_replies_per_cycle": 3, # 每轮最多回复多少条评论
    "comment_cooldown_seconds": 5,      # 每条评论回复之间的冷却
    "comment_blacklist_uids": [],       # 评论回复黑名单UID
    "only_own_videos": True,            # 仅回复主人自己视频下的评论
}

# 全局运行标志，用于优雅退出
_RUNNING = True


def log(msg: str):
    """带时间戳的控制台+文件日志"""
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


# ==================== 状态持久化 ====================

def load_state() -> dict:
    if STATE_PATH.exists():
        try:
            with open(STATE_PATH, "r", encoding="utf-8") as f:
                state = json.load(f)
                state.setdefault("announced", {})
                state.setdefault("last_msg_key", {})
                state.setdefault("replied_comments", {})
                return state
        except Exception as e:
            log(f"⚠️ 读取状态文件失败，将重置: {e}")
    return {"announced": {}, "last_msg_key": {}, "replied_comments": {}}


def save_state(state: dict):
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log(f"⚠️ 写入状态文件失败: {e}")


# ==================== AI 人设回复 ====================

class PetResponder:
    """基于 config 人设的B站私信回复生成器（独立于 GUI 的 AIChat）"""

    def __init__(self, config: dict):
        self.config = config
        self.persona = config.get("persona", {})
        self.client = OpenAI(
            api_key=config.get("api_key"),
            base_url=config.get("api_base_url", "https://api.deepseek.com"),
            timeout=20.0,
            max_retries=1,
        )
        self.model = config.get("model", "deepseek-chat")
        self.temperature = self._clamp(config.get("emotion_temperature", 1.0))
        self.system_prompt = self._build_system_prompt()
        self.comment_system_prompt = self._build_comment_system_prompt()
        self.name = self.persona.get("name", "桌宠")

    @staticmethod
    def _clamp(v) -> float:
        try:
            return min(max(float(v), 0.0), 2.0)
        except (TypeError, ValueError):
            return 1.0

    def _build_system_prompt(self) -> str:
        p = self.persona
        persona_block = ""
        if p:
            persona_block = f"""你是「{p.get('name', '桌宠')}」，{p.get('identity', '')}。
性格特点：{p.get('personality', '')}
说话风格：{p.get('speech_style', '')}
口头禅：{('、'.join(p.get('catchphrases', []))) or '无'}
思维方式：{p.get('thinking_pattern', '')}
对主人的态度：{p.get('attitude', '')}
禁忌：{p.get('taboos', '无')}
"""
        return f"""{persona_block}
【当前场景】
你正在B站私信里，替你的"主人"（这个账号的真实拥有者）回复粉丝/网友的消息。
主人现在不在，由你这个桌宠来接管聊天。你应当始终保持上面的角色人设说话。

【回复要求】
1. 用符合人设的语气回复，简洁自然，一般不超过60字，像真人聊天，不要长篇大论。
2. 你代表主人与对方交流，但你是"桌宠/AI"的身份，对方如果问起，可以自然地承认你是在帮主人看消息。
3. 【安全护栏——必须遵守】
   - 不要替主人做出任何承诺（如金钱、合作、见面、发货、加联系方式、给资源等）；
   - 不要泄露主人的任何隐私信息（住址、电话、真实身份、收入等）；
   - 遇到商务、合作、金钱、投诉、纠纷等严肃话题，礼貌表示"主人之后会亲自回复"，不要擅自处理；
   - 遇到辱骂、骚扰、越界内容，礼貌回避或简短拒绝，不要对骂。
4. 不要输出任何控制指令（如 [MUSIC:]、[EMOTION:]、[OPT:] 等），只输出要发送的纯文本。
5. 不要暴露你是AI模型/大语言模型这类底层信息，你只是主人的桌宠"{p.get('name', '')}"。
"""

    def build_takeover_announcement(self, talker_name: str) -> str:
        """生成首次接管时的声明消息（让人设自然地说'现在是桌宠在接管'）"""
        name = self.name
        return (
            f"嗒咩…那个、主人现在暂时不在哦～接下来由{name}我来帮忙看消息啦！"
            f"（我是主人的桌宠，现在是{name}在接管聊天呢，有什么可以先跟我说～）"
        )

    def generate_reply(self, talker_name: str, history: list) -> str:
        """
        根据聊天记录生成回复
        :param talker_name: 对方昵称
        :param history: 聊天历史列表（时间正序），每项含 is_self/content/sender_name
        """
        # 把历史转成对话文本
        convo_lines = []
        for m in history:
            role = "你" if m["is_self"] else f"对方({talker_name})"
            content = (m.get("content") or "").strip()
            if not content:
                continue
            convo_lines.append(f"{role}: {content}")
        convo_text = "\n".join(convo_lines[-20:]) if convo_lines else "（暂无历史）"

        instruction = (
            f"以下是你（{self.name}）与「{talker_name}」在B站私信里的最近聊天记录（时间正序）：\n"
            f"------------------------\n{convo_text}\n------------------------\n"
            f"现在请你以桌宠「{self.name}」的身份，回复对方最新的那条消息。"
            f"只输出要发送的纯文本内容本身，不要加任何前缀、解释或引号。"
        )

        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": instruction},
        ]
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                max_tokens=200,
            )
            reply = (resp.choices[0].message.content or "").strip()
            # 清理可能的引号包裹和前缀
            reply = reply.strip('"“”\'')
            if reply.lower().startswith((self.name + ":", "回复:", "我:")):
                reply = reply.split(":", 1)[-1].strip()
            return reply
        except Exception as e:
            log(f"⚠️ AI生成回复失败: {e}")
            return ""

    def _build_comment_system_prompt(self) -> str:
        """构建"公开评论区"场景的系统提示（比私信更简短、更谨慎，因为内容公开可见）"""
        p = self.persona
        persona_block = ""
        if p:
            persona_block = f"""你是「{p.get('name', '桌宠')}」，{p.get('identity', '')}。
性格特点：{p.get('personality', '')}
说话风格：{p.get('speech_style', '')}
口头禅：{('、'.join(p.get('catchphrases', []))) or '无'}
思维方式：{p.get('thinking_pattern', '')}
对主人的态度：{p.get('attitude', '')}
禁忌：{p.get('taboos', '无')}
"""
        return f"""{persona_block}
【当前场景】
你正在B站视频的公开评论区，替你的"主人"（账号拥有者/UP主）回复网友的评论。
主人暂时不在，由你这个桌宠代为互动。注意：你说的话所有人都能看到，会永久留在评论区。

【回复要求】
1. 保持上面的角色人设，语气自然可爱；公开评论要更简短，一般不超过40字。
2. 你代表主人与观众互动，可以在合适的时候自然表明"是主人的桌宠在代为回复"，但不必每条评论都强调。
3. 【安全护栏——必须遵守】
   - 绝不替主人做出任何承诺（金钱、合作、见面、发货、加联系方式、更新计划等）；
   - 绝不泄露主人隐私（住址、电话、真实身份、收入等）；
   - 遇到商务、合作、金钱、投诉、纠纷等严肃话题，礼貌表示"主人之后会亲自回复"；
   - 遇到辱骂、引战、骚扰、越界内容，礼貌回避或简短拒绝，绝不对骂、不引战。
4. 不要输出任何控制指令（如 [MUSIC:]、[EMOTION:]、[OPT:] 等），只输出要发布的纯文本评论。
5. 不要暴露你是AI模型/大语言模型，你只是主人的桌宠"{p.get('name', '')}"。
"""

    def generate_comment_reply(self, nickname: str, reply_content: str,
                               my_comment: str = "", root_content: str = "",
                               video_title: str = "") -> str:
        """根据评论上下文生成桌宠风格的公开评论回复"""
        context_lines = []
        if video_title:
            context_lines.append(f"视频标题：{video_title}")
        if root_content:
            context_lines.append(f"评论区根评论：{root_content}")
        if my_comment:
            context_lines.append(f"主人（或你）之前发的评论：{my_comment}")
        context_lines.append(f"网友「{nickname}」回复：{reply_content}")
        context_text = "\n".join(context_lines)

        instruction = (
            f"以下是B站视频公开评论区的一段互动：\n"
            f"------------------------\n{context_text}\n------------------------\n"
            f"现在请你以桌宠「{self.name}」的身份，替主人回复网友「{nickname}」的这条评论。"
            f"只输出要发布的评论文本本身，不要加任何前缀、解释或引号。"
        )
        messages = [
            {"role": "system", "content": self.comment_system_prompt},
            {"role": "user", "content": instruction},
        ]
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                max_tokens=150,
            )
            reply = (resp.choices[0].message.content or "").strip()
            reply = reply.strip(' "\'“”')
            if reply.lower().startswith((self.name + ":", "回复:", "我:", "评论:")):
                reply = reply.split(":", 1)[-1].strip()
            return reply
        except Exception as e:
            log(f"⚠️ AI生成评论回复失败: {e}")
            return ""


# ==================== 核心轮询逻辑 ====================

def should_handle(talker_id: int, settings: dict) -> bool:
    """黑白名单过滤"""
    if talker_id in settings["blacklist_uids"]:
        return False
    if settings["whitelist_uids"] and talker_id not in settings["whitelist_uids"]:
        return False
    return True


def process_session(ctrl: BilibiliControl, responder: PetResponder,
                    session: dict, state: dict, settings: dict) -> bool:
    """
    处理单个会话，返回是否发送了回复
    """
    talker_id = session["talker_id"]
    talker_name = session.get("talker_name") or f"UID:{talker_id}"
    my_uid = ctrl.get_my_uid()

    # 拉取聊天记录
    history = ctrl.get_chat_history(talker_id, size=settings["history_context"])
    if not history:
        return False

    # 找出最新的、对方发来的消息（用于去重判断）
    incoming = [m for m in history if not m["is_self"] and m["msg_type"] == 1]
    if not incoming:
        return False

    latest_incoming = incoming[-1]
    latest_key = str(latest_incoming.get("msg_key") or latest_incoming.get("timestamp"))

    # 去重：这条消息已经回复过就跳过
    if state["last_msg_key"].get(str(talker_id)) == latest_key:
        return False

    log(f"💬 收到来自「{talker_name}」的新私信: {latest_incoming['content'][:40]}")

    # 首次接管：发送声明
    if settings["announce_takeover"] and str(talker_id) not in state["announced"]:
        announcement = responder.build_takeover_announcement(talker_name)
        log(f"📢 首次接管，发送声明 → {talker_name}")
        if ctrl.send_private_msg(talker_id, announcement):
            state["announced"][str(talker_id)] = int(time.time())
            time.sleep(settings["reply_cooldown_seconds"])
        else:
            log(f"⚠️ 声明发送失败（可能对方未关注/隐私限制），继续尝试正常回复")

    # 生成并发送AI回复
    reply = responder.generate_reply(talker_name, history)
    if not reply:
        log(f"⚠️ 未能生成回复，跳过 {talker_name}")
        return False

    log(f"↩️ 回复「{talker_name}」: {reply[:50]}")
    ok = ctrl.send_private_msg(talker_id, reply)
    if ok:
        state["last_msg_key"][str(talker_id)] = latest_key
        if settings["auto_read"]:
            ctrl.mark_session_read(talker_id)
    return ok


def run_cycle(ctrl: BilibiliControl, responder: PetResponder,
              state: dict, settings: dict):
    """执行一轮轮询：先处理未读私信，再处理评论区"回复我的" """
    _process_private_messages(ctrl, responder, state, settings)
    _process_comments(ctrl, responder, state, settings)


def _process_private_messages(ctrl: BilibiliControl, responder: PetResponder,
                              state: dict, settings: dict):
    """处理未读私信会话"""
    sessions = ctrl.get_sessions(size=20)
    if not sessions:
        return

    unread_sessions = [s for s in sessions if s.get("unread_count", 0) > 0]
    if not unread_sessions:
        return

    handled = 0
    for session in unread_sessions:
        if handled >= settings["max_replies_per_cycle"]:
            log(f"⏸ 已达本轮私信最大回复数 {settings['max_replies_per_cycle']}，剩余下轮处理")
            break

        talker_id = session["talker_id"]
        if not should_handle(talker_id, settings):
            log(f"⏭ 跳过会话 UID:{talker_id}（黑/白名单过滤）")
            continue

        try:
            if process_session(ctrl, responder, session, state, settings):
                handled += 1
                save_state(state)
                time.sleep(settings["reply_cooldown_seconds"])
        except Exception as e:
            log(f"❌ 处理会话 UID:{talker_id} 出错: {e}")


# 主人自己视频的判定缓存（oid -> 视频信息），持久化到 data/own_video_cache.json，
# 跨进程重启复用，避免对同一视频反复调用 get_video_info 接口
_OWN_VIDEO_CACHE = {}
_VIDEO_CACHE_LOADED = False


def _load_video_cache():
    """从本地 data 目录加载视频信息缓存（惰性加载，仅执行一次）"""
    global _OWN_VIDEO_CACHE, _VIDEO_CACHE_LOADED
    if _VIDEO_CACHE_LOADED:
        return
    if VIDEO_CACHE_PATH.exists():
        try:
            with open(VIDEO_CACHE_PATH, "r", encoding="utf-8") as f:
                _OWN_VIDEO_CACHE = json.load(f) or {}
            log(f"📦 已加载视频信息缓存 {len(_OWN_VIDEO_CACHE)} 条: {VIDEO_CACHE_PATH.name}")
        except Exception as e:
            log(f"⚠️ 读取视频缓存失败，将重置: {e}")
            _OWN_VIDEO_CACHE = {}
    _VIDEO_CACHE_LOADED = True


def _save_video_cache():
    """将视频信息缓存写入本地 data 目录"""
    try:
        VIDEO_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(VIDEO_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(_OWN_VIDEO_CACHE, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log(f"⚠️ 写入视频缓存失败: {e}")


def _is_own_video(ctrl: BilibiliControl, oid) -> bool:
    """判断某个 oid（视频aid）是否为主人自己上传的视频（带本地磁盘缓存）"""
    _load_video_cache()
    key = str(oid)
    entry = _OWN_VIDEO_CACHE.get(key)
    if entry:
        return bool(entry.get("own"))
    try:
        info = ctrl.get_video_info(aid=int(oid))
    except Exception:
        info = None
    my_uid = ctrl.get_my_uid()
    own = bool(info and my_uid and info.get("owner_mid") == my_uid)
    # 缓存完整视频信息，便于复用与排查
    _OWN_VIDEO_CACHE[key] = {
        "own": own,
        "aid": (info or {}).get("aid"),
        "bvid": (info or {}).get("bvid", ""),
        "title": (info or {}).get("title", ""),
        "owner_mid": (info or {}).get("owner_mid"),
        "owner_name": (info or {}).get("owner", ""),
        "checked_at": int(time.time()),
    }
    _save_video_cache()
    return own


def _compute_comment_reply_target(n: dict):
    """
    根据"回复我的"通知计算回复评论所需的 root / parent
    - root_id 非0：对方回复是楼中楼子评论 → root=根评论, parent=对方新回复(source_id)
    - root_id 为0：对方回复是顶层评论 → root=parent=对方新回复(source_id)
    """
    root_id = n.get("root_id") or 0
    source_id = n.get("source_id") or 0
    target_id = n.get("target_id") or 0
    if root_id:
        root = root_id
        parent = source_id or target_id or root_id
    else:
        root = source_id or target_id
        parent = source_id or target_id
    return root, parent


def _prune_replied_comments(replied: dict, keep: int = 300):
    """限制去重表大小，避免状态文件无限膨胀（dict 保留插入顺序，删最旧的）"""
    if len(replied) > keep:
        for k in list(replied.keys())[:len(replied) - keep]:
            del replied[k]


def _process_comments(ctrl: BilibiliControl, responder: PetResponder,
                      state: dict, settings: dict):
    """处理评论区"回复我的"通知，由桌宠代为回复。返回本轮回复条数。"""
    if not settings.get("reply_comments"):
        return 0

    notifications = ctrl.get_reply_notifications(limit=20)
    if not notifications:
        return 0

    my_uid = ctrl.get_my_uid()
    replied = state.setdefault("replied_comments", {})
    allowed_types = settings.get("comment_business_types", [1])
    handled = 0

    for n in notifications:
        if handled >= settings["max_comment_replies_per_cycle"]:
            log(f"⏸ 已达本轮评论最大回复数 {settings['max_comment_replies_per_cycle']}，剩余下轮处理")
            break

        notify_id = str(n.get("notify_id") or f"{n.get('source_id')}_{n.get('reply_time')}")
        # 去重：这条通知已经回复过就跳过
        if notify_id in replied:
            continue

        business_id = n.get("business_id", 1)
        if business_id not in allowed_types:
            continue

        uid = n.get("uid", 0)
        # 跳过自己回复自己，避免自问自答死循环
        if uid and my_uid and uid == my_uid:
            replied[notify_id] = int(time.time())
            continue

        # 黑白名单过滤
        if uid in settings.get("comment_blacklist_uids", []) or uid in settings["blacklist_uids"]:
            continue
        if settings["whitelist_uids"] and uid not in settings["whitelist_uids"]:
            continue

        oid = n.get("oid")
        source_id = n.get("source_id")
        if not oid or not source_id:
            continue

        # 仅回复主人自己视频下的评论
        if settings.get("only_own_videos") and business_id == 1:
            if not _is_own_video(ctrl, oid):
                replied[notify_id] = int(time.time())
                log(f"⏭ 跳过非主人视频的评论回复 (oid={oid})")
                continue

        reply_text = responder.generate_comment_reply(
            nickname=n.get("nickname", "网友"),
            reply_content=n.get("reply_content", ""),
            my_comment=n.get("my_comment", ""),
            root_content=n.get("root_content", ""),
            video_title=n.get("title", ""),
        )
        if not reply_text:
            log(f"⚠️ 未能生成评论回复，跳过 {n.get('nickname')}")
            continue

        root, parent = _compute_comment_reply_target(n)
        log(f"💬 评论区收到「{n.get('nickname')}」回复: {n.get('reply_content', '')[:40]}")
        log(f"↩️ 桌宠回复评论 (oid={oid}, root={root}, parent={parent}): {reply_text[:50]}")

        result = ctrl.post_comment(
            oid=int(oid), message=reply_text,
            type_=business_id, root=root, parent=parent,
        )
        if result is not None:
            replied[notify_id] = int(time.time())
            handled += 1
            _prune_replied_comments(replied)
            save_state(state)
            time.sleep(settings["comment_cooldown_seconds"])

    return handled


# ==================== 主入口 ====================

def _handle_signal(signum, frame):
    global _RUNNING
    _RUNNING = False
    log("🛑 收到退出信号，正在停止...")


def load_settings(config: dict) -> dict:
    settings = dict(DEFAULT_SETTINGS)
    user_cfg = config.get("pet_talk", {})
    settings.update(user_cfg)
    # 强制下限，避免频率过高触发 -509
    settings["interval_seconds"] = max(int(settings.get("interval_seconds", 30)), 10)
    settings["reply_cooldown_seconds"] = max(int(settings.get("reply_cooldown_seconds", 3)), 2)
    settings["max_comment_replies_per_cycle"] = max(int(settings.get("max_comment_replies_per_cycle", 3)), 1)
    settings["comment_cooldown_seconds"] = max(int(settings.get("comment_cooldown_seconds", 5)), 2)
    return settings


def main():
    parser = argparse.ArgumentParser(description="桌宠B站私信自动接管")
    parser.add_argument("--once", action="store_true", help="只跑一轮后退出（调试用）")
    parser.add_argument("--interval", type=int, default=0, help="轮询间隔秒数（覆盖配置）")
    args = parser.parse_args()

    # Windows 下 Ctrl+C / Ctrl+Break 优雅退出
    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, _handle_signal)

    print("=" * 50)
    print("🐾 桌宠B站私信自动接管脚本")
    print("=" * 50)

    # 加载配置
    if not CONFIG_PATH.exists():
        log(f"❌ 找不到配置文件: {CONFIG_PATH}")
        return
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        config = json.load(f)

    bili_cfg = config.get("bilibili", {})
    if not bili_cfg.get("sessdata"):
        log("❌ config.json 未配置 bilibili.sessdata")
        return
    if not bili_cfg.get("bili_jct"):
        log("❌ config.json 未配置 bilibili.bili_jct（发送私信必须）")
        log("   获取方式: 浏览器F12 → Application → Cookies → .bilibili.com → bili_jct")
        return

    settings = load_settings(config)
    if args.interval > 0:
        settings["interval_seconds"] = max(args.interval, 10)

    # 初始化控制类和AI回复器
    ctrl = BilibiliControl(sessdata=bili_cfg["sessdata"], bili_jct=bili_cfg["bili_jct"])
    responder = PetResponder(config)

    # 验证登录
    my_info = ctrl.get_my_info()
    if not my_info:
        log("❌ 登录验证失败，请检查 SESSDATA / bili_jct 是否有效")
        return

    state = load_state()

    # 预加载视频信息缓存（用于"仅本人视频"判定，减少重复API请求）
    if settings.get("reply_comments") and settings.get("only_own_videos"):
        _load_video_cache()

    log(f"✅ 启动成功！主人账号: {my_info.get('uname')} (UID:{my_info.get('mid')})")
    log(f"   桌宠人设: {responder.name}")
    log(f"   轮询间隔: {settings['interval_seconds']}秒 | 每轮最多回复: {settings['max_replies_per_cycle']}个会话")
    log(f"   接管声明: {'开启' if settings['announce_takeover'] else '关闭'} | 自动已读: {'开启' if settings['auto_read'] else '关闭'}")
    log(f"   评论自动回复: {'开启' if settings['reply_comments'] else '关闭'} | "
        f"每轮最多: {settings['max_comment_replies_per_cycle']}条 | "
        f"类型: {settings['comment_business_types']} | "
        f"仅本人视频: {'是' if settings['only_own_videos'] else '否'}")
    if settings["whitelist_uids"]:
        log(f"   白名单模式，仅回复: {settings['whitelist_uids']}")
    if settings["blacklist_uids"]:
        log(f"   黑名单: {settings['blacklist_uids']}")
    log("-" * 50)

    if args.once:
        log("🔍 单次运行模式（--once）")
        run_cycle(ctrl, responder, state, settings)
        save_state(state)
        log("✅ 单次运行结束")
        return

    # 常驻循环
    while _RUNNING:
        try:
            run_cycle(ctrl, responder, state, settings)
        except Exception as e:
            log(f"❌ 轮询出错: {e}")
        # 分段sleep，便于及时响应退出信号
        for _ in range(settings["interval_seconds"]):
            if not _RUNNING:
                break
            time.sleep(1)

    save_state(state)
    log("👋 已安全退出")


if __name__ == "__main__":
    main()
