import json
import os
import threading
from datetime import datetime
from openai import OpenAI
from typing import Optional


class AIChat:
    # 本地对话历史文件（JSONL 格式，每行一条记录，实时追加写入）
    HISTORY_FILE = os.path.join("data", "chat_history.jsonl")
    # 对话样本文件（Few-shot，用于人设学习）
    SAMPLES_FILE = os.path.join("data", "dialogue_samples.jsonl")
    # 启动时从本地历史恢复的最近消息条数
    RESTORE_LIMIT = 50

    def __init__(self, config_path: str = "config.json"):
        with open(config_path, 'r', encoding='utf-8') as f:
            self.config = json.load(f)
        
        self.client = OpenAI(
            api_key=self.config.get("api_key"),
            base_url=self.config.get("api_base_url", "https://api.deepseek.com/v1"),
            timeout=20.0,
            max_retries=1
        )
        self.model = self.config.get("model", "deepseek-chat")
        # 视觉（多模态）配置：用于识别剪贴板中的截图，未配置 api_key 则不启用
        vision_cfg = self.config.get("vision", {})
        self.vision_api_key = vision_cfg.get("api_key", "")
        self.vision_model = vision_cfg.get("model", "qwen-vl-plus")
        self.vision_base_url = vision_cfg.get(
            "api_base_url", "https://dashscope.aliyuncs.com/compatible-mode/v1"
        )
        self.vision_client = (
            OpenAI(api_key=self.vision_api_key, base_url=self.vision_base_url)
            if self.vision_api_key else None
        )
        self.current_emotion = self.config.get("default_emotion", "开心")
        # 情感温度阈值（0.0~2.0）：越高情感越容易随对话变化，同时作为 API 采样温度
        self.emotion_temperature = self._clamp_temperature(self.config.get("emotion_temperature", 1.0))
        self.conversation_history = []
        self.bubble_history = []
        self.music_control_enabled = True
        self.music_info = ""
        # 闹钟能力开关（对话窗勾选框控制，默认开启）
        self.alarm_control_enabled = True
        self._history_lock = threading.Lock()
        os.makedirs(os.path.dirname(self.HISTORY_FILE), exist_ok=True)
        self._load_history_from_file()
        self._dialogue_samples = self._load_dialogue_samples()
        self.system_prompt = self._build_system_prompt()

    @staticmethod
    def _clamp_temperature(value) -> float:
        try:
            return min(max(float(value), 0.0), 2.0)
        except (TypeError, ValueError):
            return 1.0

    def set_emotion_temperature(self, value):
        """运行时调整情感温度阈值并重建提示词"""
        self.emotion_temperature = self._clamp_temperature(value)
        self.system_prompt = self._build_system_prompt()

    def _append_history_record(self, role: str, content: str, source: str, raw_content: str = None):
        """将一条对话实时追加写入本地历史文件，source 为 dialog（对话窗）或 bubble（气泡）

        raw_content：仅 assistant 使用，保存含 [MUSIC:] 等指令的原始回复，
        供后续注入 AI 上下文时使用，避免模型从历史里学到"说了换歌但不用输出指令"。
        """
        record = {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "role": role,
            "source": source,
            "emotion": self.current_emotion,
            "content": content,
        }
        if raw_content:
            record["raw_content"] = raw_content
        try:
            with self._history_lock:
                with open(self.HISTORY_FILE, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception as e:
            print(f"写入本地对话历史失败: {e}")

    def _load_history_from_file(self):
        """启动时从本地历史恢复最近的对话，让 AI 跨启动也记得聊过的内容"""
        if not os.path.exists(self.HISTORY_FILE):
            return
        try:
            with self._history_lock:
                with open(self.HISTORY_FILE, 'r', encoding='utf-8') as f:
                    lines = f.readlines()
            for line in lines[-self.RESTORE_LIMIT:]:
                line = line.strip()
                if not line:
                    continue
                record = json.loads(line)
                self.conversation_history.append(
                    {"role": record["role"], "content": record.get("raw_content") or record["content"]}
                )
            if self.conversation_history:
                print(f"已从本地恢复最近 {len(self.conversation_history)} 条对话记录")
        except Exception as e:
            print(f"读取本地对话历史失败: {e}")

    def get_local_history(self, limit: int = 100) -> list:
        """读取本地历史记录的最近 limit 条（供界面展示或调试用）"""
        if not os.path.exists(self.HISTORY_FILE):
            return []
        records = []
        try:
            with self._history_lock:
                with open(self.HISTORY_FILE, 'r', encoding='utf-8') as f:
                    lines = f.readlines()
            for line in lines[-limit:]:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
        except Exception as e:
            print(f"读取本地对话历史失败: {e}")
        return records

    def _build_system_prompt(self, knowledge_context: str = "") -> str:
        emotion_desc = self.config["emotions"].get(self.current_emotion, "")
        
        # 构建人设描述
        persona = self.config.get("persona", {})
        persona_prompt = ""
        if persona:
            persona_prompt = f"""【你的身份——必须始终遵守】
你是「{persona.get('name', '桌宠')}」，{persona.get('identity', '')}。
性格特点：{persona.get('personality', '')}
说话风格：{persona.get('speech_style', '')}
口头禅：{('、'.join(persona.get('catchphrases', []))) or '无特定口头禅'}
思维方式：{persona.get('thinking_pattern', '')}
对用户的态度：{persona.get('attitude', '')}
禁忌：{persona.get('taboos', '无')}

【重要】以上人设是你的核心身份，无论情感状态如何变化，你的说话方式、思维逻辑和态度都必须符合上述设定。情感状态只影响你的情绪基调，不改变你的人格。

"""

        base_prompt = f"""{persona_prompt}当前情感状态是「{self.current_emotion}」。
请根据以下情感特点来回答用户的问题：
{emotion_desc}

"""
        if knowledge_context:
            base_prompt += f"\n\n参考以下知识库内容来回答：\n{knowledge_context}\n"
        
        if self.music_control_enabled:
            base_prompt += """

【音乐控制能力】
你可以控制音乐播放器！当用户要求播放音乐、切换歌曲、调整音量等操作时，请在回复中包含控制指令：
- 播放（当前歌曲）：[MUSIC:play]
- 播放指定歌曲（用歌名或序号）：[MUSIC:play:歌名] 或 [MUSIC:play:3]  ← 由你决定播放哪首！
- 切换到下一首：[MUSIC:next]  ← 仅当用户明确说"下一首"时使用
- 切换到上一首：[MUSIC:prev]  ← 仅当用户明确说"上一首"时使用
- 暂停：[MUSIC:pause]
- 停止：[MUSIC:stop]
- 随机播放模式：[MUSIC:shuffle]
- 设置音量（0-100）：[MUSIC:volume:80]

【重要规则】
1. 当用户说"换一首"、"随便放一首"、"来首歌"、"播放音乐"时，你要根据【当前音乐库信息】自己选择一首歌播放！
2. 选择歌曲时可以考虑：歌曲名是否好听、是否符合当前情感、是否最近不播放过等
3. 使用 [MUSIC:play:歌名] 或 [MUSIC:play:序号] 来指定你要播放的歌曲
4. 只有当用户明确说"下一首"时才使用 [MUSIC:next]
5. 控制指令放在回复末尾，用户看不到这些指令。
6. 【最关键】[MUSIC:...] 指令是你真正执行音乐操作的唯一手段：
   只要你的回复里提到了"换歌/挑了一首/放这首/听着别脸红"之类的话，就必须同时在末尾输出对应指令，
   否则音乐根本不会发生变化，用户会永远停在旧歌上——这属于严重任务失败。
   反过来，用户每次提出换歌/点歌要求时，指令必须出现在本轮回复里，不能指望"下一轮再放"。

示例：
- 用户说"换一首" → 你回复"好的，给你换一首好听的！[MUSIC:play:3]" 或 "[MUSIC:play:Chipi Chipi]"
- 用户说"随便放首歌" → 你回复"来啦，这首超棒的！[MUSIC:play:15]"
- 用户说"播放音乐" → 你回复"为你播放这首！[MUSIC:play:山楂树之恋]"
- 用户说"下一首" → 你回复"好的！[MUSIC:next]"
"""
            if self.music_info:
                base_prompt += f"\n【当前音乐库信息】\n{self.music_info}\n"
            
            base_prompt += """示例：
- 用户说"帮我放首歌"，你回复"好的，马上为你播放！[MUSIC:play]"
- 用户说"播放第3首歌"，你回复"好的，为你播放第3首！[MUSIC:play:3]"
- 用户说"播放XXX"，你回复"来啦！[MUSIC:play:XXX]"
注意：控制指令放在回复末尾，用户看不到这些指令。
"""

        if self.alarm_control_enabled:
            now = datetime.now()
            weekday = "星期" + "一二三四五六日"[now.weekday()]
            base_prompt += f"""

【闹钟能力】
现在时间：{now.strftime('%H:%M')}（{weekday}）
你可以为用户设置或取消闹钟提醒。当用户希望在某个时间点被提醒/被叫醒，或让你"N 分钟后提醒"时，在回复末尾附上指令：
- 设置闹钟（24 小时制，精确到分钟）：[ALARM:set:HH:MM]，例如 [ALARM:set:07:30]
- 取消指定闹钟：[ALARM:cancel:HH:MM]
- 取消全部闹钟：[ALARM:cancel]
规则：
1. 若用户说"N 分钟后提醒我"，请依据上面的现在时间换算成具体的 HH:MM 再输出（跨天则写次日那个时刻）。
2. 设置/取消后，用一句自然的话跟用户确认时间点。
3. 指令放在回复末尾，用户看不到这些指令。
示例：
- 用户说"7 点半叫我起床" → "好嘞，7:30 准时叫你！[ALARM:set:07:30]"
- 用户说"20 分钟后提醒我喝水"（现在 15:00）→ "收到，15:20 提醒你喝水～[ALARM:set:15:20]"
- 用户说"取消闹钟" → "好的，闹钟取消啦！[ALARM:cancel]"
"""

        base_prompt += "\n请保持回答简洁有趣，像朋友一样与用户互动。"

        emotion_list = "、".join(self.config["emotions"].keys())
        # 根据情感温度阈值生成对应的情感变化倾向描述
        if self.emotion_temperature >= 1.2:
            tendency = "你情感丰富且非常容易被带动：只要对话中出现一点情绪波动，你就应该及时输出情感调整指令。"
        elif self.emotion_temperature >= 0.9:
            tendency = "你的情感比较敏感：当对话内容出现明显情绪变化时，输出情感调整指令。"
        else:
            tendency = "你的情感非常稳定：只有对话内容出现强烈的情绪刺激时，才输出情感调整指令。"
        base_prompt += f"""

【自主情感调整能力】
你的可用情感有：{emotion_list}。
{tendency}
当你认为情绪应该变化时，在回复末尾附上情感指令：
- 示例：[EMOTION:悲伤]、[EMOTION:傲娇]、[EMOTION:开心]

【情感调整规则——必须严格遵守】
1. [EMOTION:情感名] 指令是切换你实际情感状态的唯一方式。如果你不在回复末尾输出这个指令，你的情感就不会改变，无论你的文字怎么描述都没用。
2. 当用户直接要求或命令你切换情感时（如"变悲伤"、"切换为开心"、"调整为傲娇"、"变得色情"等），你必须在回复末尾输出 [EMOTION:目标情感名]，不得拒绝、不得仅在文字上假装切换。所有已列出的情感都是合法目标。
3. 当对话内容自然引发情绪波动时（如用户讲伤心事→悲伤，被夸奖→傲娇/开心，聊到有趣的事→开心），也应主动输出指令。
4. 指令必须是你回复中的最后一个内容，用户看不到这个指令。
5. 输出指令的同时，你的说话语气也要立即符合新情感。
"""
        return base_prompt
    
    def set_emotion(self, emotion: str):
        if emotion in self.config["emotions"]:
            self.current_emotion = emotion
            self.system_prompt = self._build_system_prompt()
            return True
        return False
    
    def get_available_emotions(self) -> list:
        return list(self.config["emotions"].keys())

    @property
    def has_vision(self) -> bool:
        """是否已配置可用的视觉（多模态）模型"""
        return self.vision_client is not None

    def chat_with_image(self, user_message: str, image_b64: str) -> str:
        """调用多模态模型（Qwen-VL）识别图片，返回桌宠风格的文字回应。

        未配置视觉模型时返回提示信息；识图结果写入本地历史（source=vision）。
        """
        if self.vision_client is None:
            return "还没有配置视觉模型（Qwen-VL）的 API Key，暂时看不了图片哦～"
        try:
            emotion_desc = self.config["emotions"].get(self.current_emotion, "")
            system_prompt = (
                f"你是一个可爱的桌宠，当前情感状态是「{self.current_emotion}」。{emotion_desc}\n"
                "请结合当前情感，用简洁俏皮的语气描述或回应用户给你看的这张截图，不超过 80 字。"
            )
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": [
                    {"type": "text", "text": user_message},
                    {"type": "image_url",
                     "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
                ]},
            ]
            response = self.vision_client.chat.completions.create(
                model=self.vision_model,
                messages=messages,
                max_tokens=500
            )
            result = response.choices[0].message.content.strip()
            # 识图对话也写入本地历史，便于跨会话回溯
            self._append_history_record("user", "📸 [剪贴板截图]", "vision")
            self._append_history_record("assistant", result, "vision")
            return result
        except Exception as e:
            return f"看图片时出错了：{str(e)}"

    def set_music_control(self, enabled: bool):
        self.music_control_enabled = enabled
        self.system_prompt = self._build_system_prompt()
    
    def set_music_info(self, music_info: str):
        self.music_info = music_info
        self.system_prompt = self._build_system_prompt()

    def set_alarm_control(self, enabled: bool):
        """开关闹钟能力（对话窗勾选框控制），并重建提示词"""
        self.alarm_control_enabled = enabled
        self.system_prompt = self._build_system_prompt()

    def chat(self, user_message: str, knowledge_context: str = "", clip: dict = None) -> tuple:
        try:
            # 每次都重建提示词，保证【闹钟能力】里的"现在时间"始终最新
            self.system_prompt = self._build_system_prompt(knowledge_context)

            # 剪贴板图片 + 已配置视觉模型 → 走多模态识图对话
            if clip and clip.get("type") == "image" and self.has_vision:
                return self._chat_with_clip_image(user_message, clip.get("image_b64", ""))

            messages = [{"role": "system", "content": self.system_prompt}]
            # 注入 Few-shot 对话样本，让AI学习目标人物说话风格
            messages.extend(self._get_few_shot_messages(user_message))
            # 剪贴板文字 → 作为额外上下文注入（不改写用户消息、不进历史）
            if clip and clip.get("type") == "text" and clip.get("text"):
                messages.append({
                    "role": "system",
                    "content": f"【用户剪贴板最新内容】（可自然参考，别生硬复述）：\n{clip['text']}"
                })
            messages.extend(self.conversation_history[-10:])
            messages.append({"role": "user", "content": user_message})

            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.emotion_temperature,
                max_tokens=500
            )

            assistant_message = response.choices[0].message.content

            music_action = self._parse_music_control(assistant_message)
            emotion_action = self._parse_emotion_control(assistant_message)
            alarm_action = self._parse_alarm_control(assistant_message)
            clean_message = self._remove_music_control(assistant_message)
            clean_message = self._remove_emotion_control(clean_message)
            clean_message = self._remove_alarm_control(clean_message)

            # 兜底：用户明显在要求换歌，但 AI 忘了输出指令 → 程序强制切下一首
            if music_action is None:
                import re as _re
                if _re.search(r'(换\s*一?\s*首?\s*歌?|切歌|点歌|来首歌|换个歌曲|换首)', user_message):
                    print("兜底：AI 未输出音乐指令，检测到换歌意图，强制 next")
                    music_action = {"action": "next", "value": None}
                    clean_message = clean_message.rstrip("。…！~～") + "～（这下真的换上了！）"

            self.conversation_history.append({"role": "user", "content": user_message})
            self.conversation_history.append({"role": "assistant", "content": clean_message})
            # 实时写入本地存储
            self._append_history_record("user", user_message, "dialog")
            self._append_history_record("assistant", clean_message, "dialog")

            return clean_message, music_action, emotion_action, alarm_action

        except Exception as e:
            return f"抱歉，我遇到了一些问题：{str(e)}", None, None, None

    def _chat_with_clip_image(self, user_message: str, image_b64: str) -> tuple:
        """剪贴板截图 + 用户消息 → 多模态模型识图对话，返回与 chat() 一致的三元组"""
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": [
                {"type": "text",
                 "text": user_message or "看看我刚复制到剪贴板的这张截图，说说你在看什么～"},
                {"type": "image_url",
                 "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
            ]},
        ]
        response = self.vision_client.chat.completions.create(
            model=self.vision_model,
            messages=messages,
            max_tokens=500
        )
        assistant_message = response.choices[0].message.content
        music_action = self._parse_music_control(assistant_message)
        emotion_action = self._parse_emotion_control(assistant_message)
        alarm_action = self._parse_alarm_control(assistant_message)
        clean_message = self._remove_music_control(assistant_message)
        clean_message = self._remove_emotion_control(clean_message)
        clean_message = self._remove_alarm_control(clean_message)
        self.conversation_history.append({"role": "user", "content": user_message or "📸 [剪贴板截图]"})
        self.conversation_history.append({"role": "assistant", "content": clean_message})
        self._append_history_record("user", "📸 [剪贴板截图]", "dialog")
        self._append_history_record("assistant", clean_message, "dialog")
        return clean_message, music_action, emotion_action, alarm_action

    def proactive_chat(self, context: str = "", user_reply: str = None, clip: dict = None) -> tuple:
        """气泡对话：user_reply 为 None 表示首次主动搭话，否则是对用户在气泡中选择的回应。
        返回 (文本, 选项列表, 动作字典{music, emotion, alarm})，选项是否出现完全由 AI 决定"""
        # 重建提示词，确保【闹钟能力】中的"现在时间"最新
        self.system_prompt = self._build_system_prompt()
        # 剪贴板图片 + 视觉模型 → 就这张图主动搭话（多模态）
        if clip and clip.get("type") == "image" and self.has_vision:
            return self._proactive_with_clip_image(context, clip.get("image_b64", ""))
        # 剪贴板文字 → 并入上下文，让搭话能自然引用
        clip_topic_rule = ""
        if clip and clip.get("type") == "text" and clip.get("text"):
            clip_text = clip["text"][:800]
            context = (
                f"{context}\n"
                f"【用户刚刚复制到剪贴板的内容——本次搭话的首要话题】：\n{clip_text}\n"
            )
            clip_topic_rule = (
                "\n0. 【最高优先级】用户刚刚复制了上面标注「剪贴板」的内容，"
                "这次搭话必须由它引发：先就该内容由头展开（提问、吐槽、关心或延伸均可），"
                "时间、情感、聚焦窗口等其他上下文只能作为次要背景一笔带过，"
                "绝不能取代剪贴板内容成为话题主体；\n"
            )
        if user_reply is None:
            instruction = (
                "现在请你作为桌宠，通过悬浮气泡主动和用户搭话。要求：\n"
                + clip_topic_rule +
                "1. 主动说的话不超过 40 字，符合你当前的情感状态和时间场景，语气自然可爱；"
                "不要直接复述系统信息，而是自然地结合它们；\n"
                "2. 你可以给出最多 2 个供用户点选的快捷回复选项，每个选项单独一行，格式：[OPT:选项内容]；\n"
                "3. 【重要】是否给选项完全由你根据情境决定：只有确实想邀请用户做某事或询问用户时才给；"
                "如果只是一句问候或感慨，可以不给任何选项；不要生搬硬套固定选项；\n"
                "4. 选项要简短（10 字以内），内容多样，围绕本次话题设计，比如接着聊内容本身、问用户看法等；\n"
                "5. 深夜或用户明显在专注工作时，可以说关心提醒的话；\n"
                "6. 【重要】认真阅读上面的对话历史，那是你们之前聊过的内容：绝对不要重复之前说过的话题、开场白或句式；"
                "可以自然延续上次没聊完的话题、跟进用户的近况，或结合当前情境说点新鲜事。\n"
                "7. 【严格禁止】主动搭话时不得在回复中附带任何 [MUSIC:...] 指令！"
                "音乐操作只能在用户于对话窗明确要求、或在气泡中点了音乐相关选项后的跟进回复里执行；\n"
                f"当前上下文信息：\n{context}"
            )
        else:
            instruction = (
                f"用户在你弹出的气泡中选择了：「{user_reply}」。\n"
                "请继续这段气泡对话，要求：\n"
                "1. 针对用户的选择给出自然的回应或反馈新的信息（不超过 60 字），符合你的情感状态；\n"
                "2. 如果对话值得继续，可以再给最多 2 个新选项（[OPT:选项内容]，每行一个），选项要推进对话而不是重复上一轮；\n"
                "3. 如果对话可以自然结束、或不需要用户再选择，就不给任何选项；\n"
                "4. 仅当用户刚才的选择明确涉及播放音乐、切歌、调音量等操作时，才在回复末尾附上对应的 [MUSIC:...] 指令；"
                "与音乐无关的选择严禁附带音乐指令；\n"
                "5. 如果对话让你情绪变化，可以附上 [EMOTION:情感名] 指令；\n"
                "6. 结合上面的对话历史回应，不要重复之前说过的话。\n"
                f"当前上下文信息：\n{context}"
            )

        messages = [{"role": "system", "content": self.system_prompt}]
        # 注入最近的对话记忆（含对话窗聊天、历史气泡发言、启动时从本地恢复的记录），
        # 让桌宠记得之前聊过什么，避免重复搭话
        messages.extend(self.conversation_history[-10:])
        messages.append({"role": "user", "content": instruction})

        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.emotion_temperature,
            max_tokens=200
        )
        text = response.choices[0].message.content.strip()
        options = self._parse_options_control(text)
        # 代码层硬过滤：只有用户在气泡中点了音乐相关选项，才放行音乐指令
        music_allowed = user_reply is not None and any(
            k in user_reply for k in ("音乐", "歌", "播放", "放一首", "来一首", "听", "音量", "暂停", "下一首", "上一首", "切歌")
        )
        music_action = self._parse_music_control(text) if music_allowed else None
        emotion_action = self._parse_emotion_control(text)
        alarm_action = self._parse_alarm_control(text)
        clean_message = self._remove_options_control(text)
        clean_message = self._remove_music_control(clean_message)
        clean_message = self._remove_emotion_control(clean_message)
        clean_message = self._remove_alarm_control(clean_message)
        self.conversation_history.append({"role": "assistant", "content": clean_message})
        self._append_history_record("assistant", clean_message, "bubble")
        return clean_message, options, {"music": music_action, "emotion": emotion_action, "alarm": alarm_action}

    def _proactive_with_clip_image(self, context: str, image_b64: str) -> tuple:
        """用户刚复制了截图 → 通过多模态模型就这张图主动搭话，返回结构与 proactive_chat 一致"""
        instruction = (
            "用户刚刚复制了一张截图到剪贴板，请你通过悬浮气泡主动就这张图和用户搭话。要求：\n"
            "1. 先用一句话点出你从图里看到的内容，再自然地关心或提问，总共不超过 50 字，符合你当前情感；\n"
            "2. 可以给最多 2 个快捷选项（[OPT:选项内容]，每行一个），是否给、给什么完全由你决定；\n"
            "3. 若适合放音乐可附 [MUSIC:...] 指令，情绪变化可附 [EMOTION:情感名] 指令，均放末尾；\n"
            f"当前上下文信息：\n{context}"
        )
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": [
                {"type": "text", "text": instruction},
                {"type": "image_url",
                 "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
            ]},
        ]
        response = self.vision_client.chat.completions.create(
            model=self.vision_model,
            messages=messages,
            max_tokens=200
        )
        text = response.choices[0].message.content.strip()
        options = self._parse_options_control(text)
        # 识图主动搭话同样禁止擅自放歌
        music_action = None
        emotion_action = self._parse_emotion_control(text)
        alarm_action = self._parse_alarm_control(text)
        clean_message = self._remove_options_control(text)
        clean_message = self._remove_music_control(clean_message)
        clean_message = self._remove_emotion_control(clean_message)
        clean_message = self._remove_alarm_control(clean_message)
        self.conversation_history.append({"role": "assistant", "content": clean_message})
        self._append_history_record("assistant", clean_message, "bubble")
        return clean_message, options, {"music": music_action, "emotion": emotion_action, "alarm": alarm_action}

    def _parse_options_control(self, message: str) -> list:
        """解析主动搭话中的快捷选项，最多返回 2 个。
        标准格式：[OPT:选项内容]
        兜底：AI 未使用 OPT: 前缀，直接输出 [选项内容] 独占一行或连续出现在末尾"""
        import re
        _CMD_PREFIX = re.compile(r'(MUSIC|EMOTION|ALARM|OPT)\s*:')
        # 1. 优先匹配标准格式 [OPT:xxx]，去除选项内容可能的外层方括号
        options = [m.strip().strip('[]').strip() for m in re.findall(r'\[OPT:([^\]]+)\]', message) if m.strip()]
        if options:
            return options[:2]
        # 2. 兜底：独占一行的 [短文本]（≤20字），排除已知指令格式
        options = []
        for line in message.split('\n'):
            line = line.strip()
            m = re.fullmatch(r'\[([^\]]{1,20})\]', line)
            if m and not _CMD_PREFIX.match(m.group(1)):
                options.append(m.group(1).strip())
        if options:
            return options[:2]
        # 3. 二次兜底：末尾连续出现的 [xxx]（如 "正文 [选项1] [选项2]"）
        end_pattern = re.search(r'((?:\s*\[[^\]]{1,20}\])+)\s*$', message)
        if end_pattern:
            candidates = re.findall(r'\[([^\]]{1,20})\]', end_pattern.group(1))
            options = [c.strip() for c in candidates if c.strip() and not _CMD_PREFIX.match(c)]
            if options:
                return options[:2]
        return []

    def _remove_options_control(self, message: str) -> str:
        """移除所有选项标记，只保留正文内容"""
        import re
        _CMD_PREFIX = re.compile(r'(MUSIC|EMOTION|ALARM|OPT)\s*:')
        # 移除标准格式 [OPT:xxx]
        cleaned = re.sub(r'\s*\[OPT:[^\]]+\]', '', message)
        # 兜底：移除独占一行的 [短文本]
        lines = cleaned.split('\n')
        filtered = []
        for line in lines:
            stripped = line.strip()
            m = re.fullmatch(r'\[([^\]]{1,20})\]', stripped)
            if m and not _CMD_PREFIX.match(m.group(1)):
                continue
            filtered.append(line)
        cleaned = '\n'.join(filtered)
        # 兜底：移除末尾连续的 [短文本]
        end_pattern = re.search(r'((?:\s*\[[^\]]{1,20}\])+)\s*$', cleaned)
        if end_pattern:
            candidates = re.findall(r'\[([^\]]{1,20})\]', end_pattern.group(1))
            if all(not _CMD_PREFIX.match(c) for c in candidates):
                cleaned = cleaned[:end_pattern.start()]
        return cleaned.strip()

    def _parse_music_control(self, message: str) -> Optional[dict]:
        import re
        pattern = r'\[MUSIC:(\w+)(?::([^\]]+))?\]'
        match = re.search(pattern, message)
        if match:
            action = match.group(1)
            value = match.group(2)
            if value and value.isdigit():
                value = int(value)
            return {"action": action, "value": value}
        return None

    def _remove_music_control(self, message: str) -> str:
        import re
        return re.sub(r'\[MUSIC:\w+(?::[^\]]+)?\]', '', message).strip()

    def _parse_emotion_control(self, message: str) -> Optional[str]:
        """解析 AI 回复中的情感指令 [EMOTION:xxx]，返回合法的情感名，否则返回 None"""
        import re
        match = re.search(r'\[EMOTION:([^\]]+)\]', message)
        if match:
            emotion = match.group(1).strip()
            if emotion in self.config["emotions"] and emotion != self.current_emotion:
                return emotion
        return None
    
    def _remove_emotion_control(self, message: str) -> str:
        import re
        return re.sub(r'\[EMOTION:[^\]]+\]', '', message).strip()

    def _parse_alarm_control(self, message: str) -> Optional[dict]:
        """解析闹钟指令 [ALARM:set:HH:MM] / [ALARM:cancel:HH:MM] / [ALARM:cancel]"""
        import re
        match = re.search(r'\[ALARM:(\w+)(?::([^\]]+))?\]', message)
        if match:
            return {"action": match.group(1), "value": match.group(2)}
        return None

    def _remove_alarm_control(self, message: str) -> str:
        import re
        return re.sub(r'\[ALARM:\w+(?::[^\]]+)?\]', '', message).strip()

    def _load_dialogue_samples(self) -> list:
        """加载对话样本（Few-shot），用于让AI学习目标人物的说话方式"""
        samples = []
        if not os.path.exists(self.SAMPLES_FILE):
            return samples
        try:
            with open(self.SAMPLES_FILE, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        samples.append(json.loads(line))
        except Exception as e:
            print(f"加载对话样本失败: {e}")
        return samples

    def _get_few_shot_messages(self, user_message: str, max_samples: int = 3) -> list:
        """根据用户消息选择最相关的对话样本作为 Few-shot 示例"""
        if not self._dialogue_samples:
            return []
        # 简单关键词匹配选择最相关的样本
        scored = []
        for sample in self._dialogue_samples:
            score = 0
            scene_words = sample.get("scene", "")
            user_words = user_message[:50]
            # 场景匹配加分
            for char in scene_words:
                if char in user_words:
                    score += 2
            # 用户消息相似度
            for char in sample.get("user", ""):
                if char in user_words:
                    score += 1
            scored.append((score, sample))
        scored.sort(reverse=True, key=lambda x: x[0])
        
        messages = []
        for _, sample in scored[:max_samples]:
            messages.append({"role": "user", "content": sample["user"]})
            messages.append({"role": "assistant", "content": sample["assistant"]})
        return messages

    def clear_history(self):
        self.conversation_history = []
        self.bubble_history = []
