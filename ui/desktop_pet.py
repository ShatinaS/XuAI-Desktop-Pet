import os
import json
import base64
import subprocess
import threading
import warnings
import psutil
import platform
import cv2
import numpy as np
from PIL import Image
from PySide6.QtCore import Qt, QTimer, QPoint, Signal, QBuffer, QIODevice
from PySide6.QtGui import QPixmap, QMovie, QAction, QImage
from PySide6.QtWidgets import QWidget, QLabel, QMenu, QDialog, QVBoxLayout, QApplication

try:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)
        import pynvml
    pynvml.nvmlInit()
    handle = pynvml.nvmlDeviceGetHandleByIndex(0)
except ImportError:
    handle = None

from core.ai_chat import AIChat
from core.knowledge_base import KnowledgeBase
from core.music_player import MusicPlayer
from core.bilibili_monitor import BilibiliMonitor
from ui.chat_dialog import ChatDialog
from ui.music_control import MusicControl
from ui.speech_bubble import SpeechBubble


def get_foreground_window_title() -> str:
    """获取用户当前聚焦窗口的标题（仅 Windows），失败时返回空字符串"""
    if platform.system() != "Windows":
        return ""
    try:
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip()
    except Exception:
        return ""


class InfoDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("系统信息")
        layout = QVBoxLayout()
        self.info_label = QLabel(self)
        layout.addWidget(self.info_label)
        self.setLayout(layout)


class DesktopPet(QWidget):
    MAX_PET_SIZE = 300
    # 闹钟气泡的关闭选项文案（最高优先级气泡，点击即本地关闭，不走 AI）
    ALARM_CLOSE_OPTION = "关闭闹钟"
    bubble_ready = Signal(str, list, object)
    # 后台请求失败时从工作线程通知主线程恢复计时
    proactive_resume = Signal()
    # B站互动通知（从后台线程发出，主线程接收后弹气泡）
    bilibili_notify = Signal(str)

    def __init__(self, sequence_data, config_path: str = "config.json"):
        super().__init__()
        self.config_path = config_path
        self.sequence_data = sequence_data
        self.current_frame = 0
        self.video_index = 0
        self.max_video_index = len(sequence_data.files) - 1
        self.pet_images = []
        self.movie = None
        self.ffmpeg_proc = None
        self.video_timer = None
        self.current_video_path = ""
        self.video_w = 0
        self.video_h = 0
        self.display_w = 0
        self.display_h = 0
        self.frame_size = 0
        self.png_files = []
        self.png_index = 0
        self.png_fps = 30
        self.label = QLabel(self)

        # 动画集合：{动画名: 帧文件列表}
        self.animations = getattr(sequence_data, "animations", {"default": sequence_data.files})
        self.default_animation = getattr(sequence_data, "default_name", "default")
        self.current_animation = self.default_animation
        # 非常态动画播放完后是否自动回到常态（True=播放一次，False=循环播放）
        self.return_to_default = True

        # 情感 -> 动画 映射（从配置文件加载，空字符串表示使用默认常态动画）
        self.emotion_animations = {}
        self.animation_to_emotion = {}
        # 主动搭话间隔（毫秒），0 表示关闭，默认 30 秒
        self.proactive_interval = 30 * 1000
        self._proactive_busy = False
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
            for emotion, anim in cfg.get("emotion_animations", {}).items():
                if anim and anim in self.animations:
                    self.emotion_animations[emotion] = anim
                    self.animation_to_emotion[anim] = emotion
                elif anim:
                    print(f"警告：情感「{emotion}」配置的动画「{anim}」不存在，将使用默认动画")
            pro_cfg = cfg.get("proactive_chat", {})
            self.proactive_interval = max(int(pro_cfg.get("interval_seconds", 30)), 0) * 1000
        except Exception as e:
            print(f"读取情感动画映射失败: {e}")

        self.ai_chat = AIChat(config_path)
        self.knowledge_base = KnowledgeBase()
        self.music_player = MusicPlayer()

        # 音乐播放模式检测：即使音乐控制面板未打开，也能自动续播/停止
        self._music_end_timer = QTimer(self)
        self._music_end_timer.timeout.connect(self._poll_music_end)
        self._music_end_timer.start(200)

        # 启动即创建对话窗（保持隐藏），保证气泡对话随时能被记录进去
        self.chat_dialog = ChatDialog(self.ai_chat, self.knowledge_base, self.music_player, None, pet=self)
        self.music_control = None

        # 悬浮气泡：主动沟通用，平时隐藏
        self.bubble = SpeechBubble()
        self.bubble.option_chosen.connect(self.on_bubble_option)
        self.bubble.bubble_closed.connect(self._resume_proactive_timer)
        self.bubble_ready.connect(self._show_bubble)
        self.proactive_resume.connect(self._resume_proactive_timer)
        self.bilibili_notify.connect(self._show_bilibili_bubble)

        # 剪贴板感知（对话窗中的可选 skill，默认关闭）：
        # 监听系统剪贴板变化信号，第一时间捕获新内容，无需轮询比对旧内容
        self.clipboard_enabled = False
        self._pending_clip = None
        self._clip_retry_scheduled = False
        QApplication.clipboard().dataChanged.connect(self._on_clipboard_changed)

        # 闹钟（对话窗中的可选 skill，默认开启）：
        # active_alarms 存放 "HH:MM"；到点弹出最高优先级气泡，并在该分钟内抑制其他一切气泡
        self.active_alarms = []
        self._alarm_ringing_until = None
        self.alarm_timer = QTimer(self)
        self.alarm_timer.timeout.connect(self._alarm_tick)
        self.alarm_timer.start(1000)

        # B站互动监控（对话窗中的可选 skill，默认关闭）
        # _bilibili_bubble_active 为 True 时，B站通知占据气泡，主动搭话不得覆盖
        self._bilibili_bubble_active = False
        self.bilibili_notification_ready = Signal(str)
        bili_cfg = cfg.get("bilibili", {})
        self.bilibili_monitor = BilibiliMonitor(
            sessdata=bili_cfg.get("sessdata", ""),
            interval_seconds=bili_cfg.get("interval_seconds", 60),
            on_notification=self._on_bilibili_notification
        )
        if bili_cfg.get("enabled", False) and bili_cfg.get("sessdata"):
            self.bilibili_monitor.start()

        self.proactive_timer = QTimer(self)
        self.proactive_timer.timeout.connect(self.proactive_chat_tick)
        if self.proactive_interval > 0:
            self.proactive_timer.start(self.proactive_interval)

        self.init()

    def _poll_music_end(self):
        try:
            self.music_player.poll_end()
        except Exception:
            pass

    def init(self):
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        if self.sequence_data.type == "gif":
            self.movie = QMovie(self.sequence_data.files[0])
            self.label.setMovie(self.movie)
            self.movie.start()
            self.movie.frameChanged.connect(self.resize_to_movie)
        elif self.sequence_data.type in ("mp4", "webm"):
            self._open_video(self.sequence_data.files[0])
        elif self.sequence_data.type == "png":
            self._open_png_sequence(self.animations[self.current_animation])

        self.drag_position = QPoint()

        # 右键菜单缓存与勾选项引用
        self._context_menu = None
        self._anim_actions = {}
        self._freq_actions = {}
        # 预热 Qt 菜单样式资源，避免首次右键时懒加载阻塞主线程导致动画卡顿
        QTimer.singleShot(1000, self._warmup_menu_style)

    def _warmup_menu_style(self):
        warm = QMenu(self)
        warm.addAction(QAction("warmup", warm))
        warm.ensurePolished()
        warm.deleteLater()

    def _build_context_menu(self) -> QMenu:
        """构建右键菜单（仅执行一次，之后复用缓存）"""
        menu = QMenu(self)

        chat_action = QAction('💬 对话', self)
        chat_action.triggered.connect(self.open_chat)

        music_action = QAction('🎵 音乐播放器', self)
        music_action.triggered.connect(self.open_music_player)

        # 动画切换子菜单（缓存 action 引用，弹出前刷新勾选状态）
        anim_menu = menu.addMenu('🎬 切换动画')
        for name in self.animations:
            # 若该动画对应某种情感，在菜单项后面加上情感备注，方便用户识别
            emotion = self.animation_to_emotion.get(name)
            label = f"{name}（{emotion}）" if emotion else name
            action = QAction(label, self)
            action.setCheckable(True)
            action.triggered.connect(lambda checked=False, n=name: self.on_animation_switched_manually(n))
            anim_menu.addAction(action)
            # 键仍用动画名，保证 contextMenuEvent 中勾选状态刷新逻辑不受影响
            self._anim_actions[name] = action

        # 主动搭话频率子菜单
        freq_menu = menu.addMenu('🗣 主动搭话频率')
        for label, seconds in [('关闭', 0), ('每 30 秒', 30), ('每 1 分钟', 60),
                               ('每 5 分钟', 300), ('每 10 分钟', 600)]:
            freq_action = QAction(label, self)
            freq_action.setCheckable(True)
            freq_action.triggered.connect(lambda checked=False, s=seconds: self.set_proactive_interval(s))
            freq_menu.addAction(freq_action)
            self._freq_actions[seconds] = freq_action

        info_action = QAction('ℹ️ 系统信息', self)
        info_action.triggered.connect(self.show_system_info)

        quit_action = QAction('❌ 退出', self)
        quit_action.triggered.connect(self.close)

        menu.addAction(chat_action)
        menu.addAction(music_action)
        menu.addAction(info_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        return menu

    def contextMenuEvent(self, event):
        # 复用缓存菜单，弹出前仅刷新勾选状态，避免每次重建导致动画卡顿
        if self._context_menu is None:
            self._context_menu = self._build_context_menu()
        for name, action in self._anim_actions.items():
            action.setChecked(name == self.current_animation)
        for seconds, action in self._freq_actions.items():
            action.setChecked(seconds * 1000 == self.proactive_interval)
        self._context_menu.exec(event.globalPos())

    def switch_animation(self, name: str, loop: bool = None):
        """切换到指定动画。loop 为 None 时自动判断：情感映射动画循环播放，其他非常态动画播一次后回到常态。"""
        if name not in self.animations:
            print(f"动画不存在: {name}")
            return
        self.current_animation = name
        if loop is None:
            # 情感对应的动画应持续循环（与当前情感状态保持一致），其余非常态动画播一次即返回
            self.return_to_default = name not in self.animation_to_emotion
        else:
            self.return_to_default = not loop
        self._open_png_sequence(self.animations[name])
        print(f"已切换动画: {name}")

    def back_to_default_animation(self):
        if self.current_animation != self.default_animation:
            self.switch_animation(self.default_animation)

    def apply_emotion_animation(self, emotion: str):
        """根据情感切换动画：有映射则循环播放对应动画，映射为空则回到常态动画"""
        anim = self.emotion_animations.get(emotion)
        if anim:
            self.switch_animation(anim, loop=True)
        else:
            self.back_to_default_animation()

    def on_animation_switched_manually(self, name: str):
        """用户通过右键菜单手动切换动画时，反向同步情感状态"""
        self.switch_animation(name)
        emotion = self.animation_to_emotion.get(name)
        if emotion:
            self.ai_chat.set_emotion(emotion)
            if self.chat_dialog is not None:
                self.chat_dialog.sync_emotion(emotion)
            print(f"动画「{name}」对应情感，已同步切换情感为: {emotion}")

    def emotion_switched(self, emotion: str):
        """由对话窗口切换情感时回调：设置 AI 情感并同步桌宠动画"""
        self.ai_chat.set_emotion(emotion)
        self.apply_emotion_animation(emotion)

    # ---------- 主动沟通（悬浮气泡） ----------
    def proactive_chat_tick(self):
        """定时触发：在后台线程请求 AI 主动搭话内容，完成后通过信号回主线程显示气泡"""
        if self._proactive_busy:
            return
        # 闹钟响铃期间（到下一分钟前）优先级最高，不弹其他气泡
        if self._is_alarm_blocking():
            return
        # B站通知气泡展示期间，不触发主动搭话
        if self._bilibili_bubble_active:
            return
        self._proactive_busy = True
        context = self._gather_proactive_context()
        # 产出对话前取出待用的剪贴板内容（若有）
        clip = self._take_pending_clip()
        threading.Thread(target=self._request_proactive_message, args=(context, clip), daemon=True).start()

    def _request_proactive_message(self, context: str, clip: dict = None):
        try:
            text, options, actions = self.ai_chat.proactive_chat(context, clip=clip)
            if text:
                self.bubble_ready.emit(text, options, actions)
            else:
                # AI 返回清洗后为空（如整条都是 [OPT:] 指令）：不能静默吞掉，否则气泡不弹且计时已停
                print("主动沟通返回空内容，本次不弹气泡，恢复计时")
                self.proactive_resume.emit()
        except Exception as e:
            print(f"主动沟通失败: {e}")
            self.proactive_resume.emit()
        finally:
            self._proactive_busy = False

    def _gather_proactive_context(self) -> str:
        """收集主动搭话所需的上下文：时间、情绪、用户聚焦的窗口、音乐播放状态"""
        from datetime import datetime
        now = datetime.now()
        hour = now.hour
        if 5 <= hour < 9:
            period = "清晨"
        elif 9 <= hour < 12:
            period = "上午"
        elif 12 <= hour < 14:
            period = "中午"
        elif 14 <= hour < 18:
            period = "下午"
        elif 18 <= hour < 23:
            period = "晚上"
        else:
            period = "深夜"
        parts = [
            f"当前时间：{now.strftime('%H:%M')}（{period}）",
            f"你当前的情感状态：{self.ai_chat.current_emotion}",
        ]
        window_title = get_foreground_window_title()
        if window_title:
            parts.append(f"用户当前聚焦的窗口：{window_title}")
        try:
            if self.music_player.is_playing_music():
                parts.append(f"正在播放的歌曲：{self.music_player.get_current_music_name()}")
        except Exception:
            pass
        return "\n".join(parts)

    def _show_bubble(self, text: str, options: list, actions=None):
        # 闹钟优先级最高：响铃期间到达的普通气泡（含在途请求）一律丢弃，不盖掉闹钟气泡
        if self._is_alarm_blocking():
            return
        # B站通知优先级高于主动搭话：B站气泡展示期间，丢弃在途的主动搭话结果
        if self._bilibili_bubble_active:
            return
        self._apply_bubble_actions(actions)
        # 记录桌宠在气泡中的发言到对话窗
        self._log_bubble(text, is_user=False)
        # 气泡对话期间暂停主动搭话计时，避免下一轮问候打断当前对话
        self.proactive_timer.stop()
        self.bubble.show_message(text, options)
        self._place_bubble()

    def show_dialog_reply_in_bubble(self, text: str):
        """把对话框中桌宠的回复同步展示到气泡，并刷新主动沟通计时。

        与 _show_bubble 的区别：
        - 不重复记录到对话窗（send_message 已 append）；
        - 不重复执行音乐/情感动作（send_message 已处理）；
        - 气泡展示期间暂停主动搭话计时，气泡关闭时由 bubble_closed 以完整间隔重新开始，
          相当于把下一次主动搭话推迟，避免刚在对话框聊完就被定时问候打断。
        """
        if not text:
            return
        # 闹钟响铃期间不同步到气泡（对话框仍正常显示回复），避免盖掉闹钟气泡
        if self._is_alarm_blocking():
            return
        self.bubble.show_message(text)
        self._place_bubble()
        self.proactive_timer.stop()

    def _log_bubble(self, text: str, is_user: bool = False):
        """把气泡对话内容记录到对话窗口"""
        if self.chat_dialog is not None and text:
            self.chat_dialog.log_bubble_message(text, is_user=is_user)

    def _place_bubble(self):
        """把气泡放在桌宠正上方，超出屏幕时放到下方，并做左右边界约束"""
        screen = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
        avail = screen.availableGeometry()
        x = self.x() + (self.width() - self.bubble.width()) // 2
        y = self.y() - self.bubble.height() - 6
        if y < avail.top():
            y = self.y() + self.height() + 6
        x = max(avail.left(), min(x, avail.right() - self.bubble.width()))
        self.bubble.move(x, y)

    def _apply_bubble_actions(self, actions):
        """执行 AI 在气泡对话中附带的音乐/情感/闹钟指令"""
        if not actions:
            return
        emotion_action = actions.get("emotion")
        if emotion_action:
            self.emotion_switched(emotion_action)
            if self.chat_dialog is not None:
                self.chat_dialog.sync_emotion(emotion_action, source="🎭 桌宠自主调整了情感")
        music_action = actions.get("music")
        if music_action:
            self._execute_music_action(music_action)
        alarm_action = actions.get("alarm")
        if alarm_action:
            self.execute_alarm_action(alarm_action)

    def _execute_music_action(self, action: dict):
        # 气泡触发的音乐动作：优先复用对话窗的执行逻辑，
        # 这样既会播放音乐，又会把「🎵 正在播放：xxx」等状态显示到对话框，
        # 与对话窗内触发的音乐提示保持一致。
        if self.chat_dialog is not None and self.chat_dialog.music_player is not None:
            self.chat_dialog._execute_music_action(action)
            return
        act = action.get("action")
        value = action.get("value")
        if act == "play":
            if value is None:
                self.music_player.play()
            elif isinstance(value, int):
                self.music_player.play(index=value - 1)
            else:
                self.music_player.play(song_name=str(value))
        elif act == "pause":
            self.music_player.pause()
        elif act == "stop":
            self.music_player.stop()
        elif act == "prev":
            self.music_player.previous()
        elif act == "next":
            self.music_player.next()
        elif act == "shuffle":
            self.music_player.shuffle()
        elif act == "volume" and value is not None:
            vol = int(value) if isinstance(value, str) and value.isdigit() else value
            self.music_player.set_volume(vol / 100.0)

    def on_bubble_option(self, option: str):
        """点击气泡选项：不打开对话窗，在后台继续气泡对话，返回新的信息和选项"""
        # 闹钟气泡的「关闭闹钟」：本地直接关闭，不走 AI，也不记为普通对话
        if option == self.ALARM_CLOSE_OPTION and self._alarm_ringing_until is not None:
            self._dismiss_alarm()
            return
        # B站通知的「查看详情」：后台线程查询，避免阻塞主线程动画
        if option == "查看详情" and self.bilibili_monitor.is_running:
            threading.Thread(target=self._request_bilibili_detail, daemon=True).start()
            return
        if option == "知道了":
            self._bilibili_bubble_active = False
            self._resume_proactive_timer()
            return
        # 记录用户在气泡中的选择到对话窗
        self._log_bubble(option, is_user=True)
        if self._proactive_busy:
            # 上一次请求还未完成，本次点击作废，恢复计时避免对话流程卡死
            self._resume_proactive_timer()
            return
        self._proactive_busy = True
        context = self._gather_proactive_context()
        clip = self._take_pending_clip()
        threading.Thread(target=self._request_bubble_reply, args=(option, context, clip), daemon=True).start()

    def _request_bilibili_detail(self):
        detail = self.bilibili_monitor.check_now()
        if detail:
            self._log_bubble(detail, is_user=False)
            self.bubble.show_message(detail, ["知道了"])
            self._place_bubble()

    def _request_bubble_reply(self, option: str, context: str, clip: dict = None):
        try:
            text, options, actions = self.ai_chat.proactive_chat(context, user_reply=option, clip=clip)
            if text:
                self.bubble_ready.emit(text, options, actions)
            else:
                self.proactive_resume.emit()
        except Exception as e:
            print(f"气泡对话失败: {e}")
            # 请求失败时气泡已隐藏且计时已停，通知主线程恢复计时
            self.proactive_resume.emit()
        finally:
            self._proactive_busy = False

    def _resume_proactive_timer(self):
        """气泡对话结束（超时关闭/手动关闭/请求失败）后，重新开始主动搭话计时"""
        self._bilibili_bubble_active = False
        if self.proactive_interval > 0 and not self.bubble.isVisible():
            self.proactive_timer.start(self.proactive_interval)

    def set_proactive_interval(self, seconds: int):
        """调整主动搭话频率并写入配置文件持久化，seconds=0 表示关闭"""
        self.proactive_interval = max(seconds, 0) * 1000
        if self.proactive_interval > 0:
            self.proactive_timer.start(self.proactive_interval)
            print(f"主动搭话频率已设置为每 {seconds} 秒")
        else:
            self.proactive_timer.stop()
            print("主动搭话已关闭")
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
            cfg.setdefault("proactive_chat", {})["interval_seconds"] = seconds
            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"保存主动沟通设置失败: {e}")

    # ---------- 闹钟（对话窗中的可选 skill） ----------
    def set_alarm_control(self, enabled: bool):
        """由对话窗勾选框控制：开关闹钟能力；关闭时清空未触发的闹钟与响铃状态"""
        self.ai_chat.set_alarm_control(enabled)
        if not enabled:
            self.active_alarms.clear()
            self._alarm_ringing_until = None
        print(f"闹钟能力已{'启用' if enabled else '禁用'}")

    def execute_alarm_action(self, action: dict):
        """执行 AI 输出的闹钟指令：set / cancel"""
        if not action:
            return
        act = action.get("action")
        value = action.get("value")
        if act == "set":
            hhmm = self._normalize_alarm_time(value)
            if not hhmm:
                self._notify_alarm(f"⚠️ 闹钟时间无效：{value}")
                return
            if hhmm not in self.active_alarms:
                self.active_alarms.append(hhmm)
            self._notify_alarm(f"⏰ 已设置闹钟：{hhmm}")
        elif act == "cancel":
            if value:
                hhmm = self._normalize_alarm_time(value)
                if hhmm in self.active_alarms:
                    self.active_alarms.remove(hhmm)
                    self._notify_alarm(f"⏰ 已取消闹钟：{hhmm}")
            else:
                self.active_alarms.clear()
                self._notify_alarm("⏰ 已取消全部闹钟")

    @staticmethod
    def _normalize_alarm_time(value) -> str:
        """把 AI 给的时间规范成 HH:MM，非法返回空字符串"""
        if not value:
            return ""
        import re
        m = re.match(r'^\s*(\d{1,2}):(\d{2})\s*$', str(value))
        if not m:
            return ""
        h, mi = int(m.group(1)), int(m.group(2))
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return f"{h:02d}:{mi:02d}"
        return ""

    def _notify_alarm(self, text: str):
        """把闹钟设置/取消提示打印并同步到对话窗"""
        print(text)
        if self.chat_dialog is not None:
            self.chat_dialog.chat_display.append(f"<i>{text}</i>\n")

    def _alarm_tick(self):
        """每秒检查：到点则弹出最高优先级的闹钟气泡；响铃窗口过期后自动解除抑制"""
        from datetime import datetime
        if not self.ai_chat.alarm_control_enabled:
            return
        now = datetime.now()
        # 响铃抑制窗口到期（进入下一分钟）→ 解除，收起气泡并恢复主动搭话计时
        if self._alarm_ringing_until is not None and now >= self._alarm_ringing_until:
            self._alarm_ringing_until = None
            self.bubble.hide()
            self._resume_proactive_timer()
        # 到点检测（按 HH:MM 匹配，且当前未在响铃）
        hhmm = now.strftime("%H:%M")
        if hhmm in self.active_alarms and self._alarm_ringing_until is None:
            self._fire_alarm(hhmm, now)

    def _fire_alarm(self, hhmm: str, now):
        """闹钟到点：移除该一次性闹钟，设置抑制窗口，弹出闹钟气泡（最高优先级）"""
        from datetime import timedelta
        if hhmm in self.active_alarms:
            self.active_alarms.remove(hhmm)
        # 抑制窗口持续到下一分钟整：期间不执行任何其他气泡弹窗
        self._alarm_ringing_until = now.replace(second=0, microsecond=0) + timedelta(minutes=1)
        # 闹钟优先级最高：暂停主动搭话计时，直接盖掉当前气泡
        self.proactive_timer.stop()
        text = f"⏰ 闹钟响啦！现在是 {hhmm}～"
        self._log_bubble(text, is_user=False)
        self.bubble.show_message(text, [self.ALARM_CLOSE_OPTION])
        self._place_bubble()

    def _dismiss_alarm(self):
        """用户点击「关闭闹钟」：解除响铃与抑制，恢复主动搭话计时"""
        self._alarm_ringing_until = None
        self.bubble.hide()
        self._log_bubble(self.ALARM_CLOSE_OPTION, is_user=True)
        self._resume_proactive_timer()

    def _is_alarm_blocking(self) -> bool:
        """闹钟是否处于响铃抑制期（到下一分钟前）——期间其他气泡一律不弹"""
        if self._alarm_ringing_until is None:
            return False
        from datetime import datetime
        return datetime.now() < self._alarm_ringing_until

    # ---------- B站互动监控 ----------
    def set_bilibili_enabled(self, enabled: bool):
        """由对话窗勾选框控制：开关B站互动监控"""
        if enabled:
            self.bilibili_monitor.start()
        else:
            self.bilibili_monitor.stop()
        self._save_bilibili_config(enabled)
        print(f"B站互动监控已{'启用' if enabled else '禁用'}")

    def _on_bilibili_notification(self, message: str):
        """后台监控线程检测到新互动时回调（非主线程），通过信号安全地通知主线程"""
        self.bilibili_notify.emit(message)

    def _request_bilibili_detail(self):
        """后台线程：查询B站详细信息，完成后通过信号回主线程显示"""
        try:
            detail = self.bilibili_monitor.check_now()
            if detail:
                self.bilibili_notify.emit(detail)
        except Exception as e:
            print(f"[B站监控] 查看详情失败: {e}")

    def _show_bilibili_bubble(self, message: str):
        """主线程：显示B站互动通知气泡（优先级高于主动搭话，可直接覆盖）"""
        if self._is_alarm_blocking():
            return
        # B站通知无条件覆盖当前气泡（包括正在显示的主动搭话），并暂停主动搭话计时
        self._bilibili_bubble_active = True
        self.proactive_timer.stop()
        self._log_bubble(message, is_user=False)
        self.bubble.show_message(message, ["查看详情", "知道了"])
        self._place_bubble()

    def _save_bilibili_config(self, enabled: bool):
        """持久化B站监控开关到配置文件"""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
            cfg.setdefault("bilibili", {})["enabled"] = enabled
            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"保存B站监控设置失败: {e}")

    def _open_video(self, path: str):
        self._close_video()

        cap = cv2.VideoCapture(path)
        self.video_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.video_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        cap.release()

        if self.video_w == 0 or self.video_h == 0:
            print(f"无法读取视频尺寸: {path}")
            return

        scale = min(self.MAX_PET_SIZE / self.video_w, self.MAX_PET_SIZE / self.video_h, 1.0)
        self.display_w = max(int(self.video_w * scale), 1)
        self.display_h = max(int(self.video_h * scale), 1)

        self.current_video_path = path
        self.frame_size = self.video_w * self.video_h * 4

        self.ffmpeg_proc = subprocess.Popen(
            ['ffmpeg', '-loglevel', 'error', '-i', path,
             '-f', 'rawvideo', '-pix_fmt', 'rgba', '-'],
            stdout=subprocess.PIPE,
            bufsize=self.frame_size * 2
        )

        self.video_timer = QTimer(self)
        self.video_timer.timeout.connect(self._update_frame)
        self.video_timer.start(max(int(1000 / fps), 1))

    def _update_frame(self):
        if self.ffmpeg_proc is None or self.ffmpeg_proc.stdout is None:
            return

        data = self.ffmpeg_proc.stdout.read(self.frame_size)
        if not data or len(data) < self.frame_size:
            self._open_video(self.current_video_path)
            return

        frame = np.frombuffer(data, dtype=np.uint8).reshape((self.video_h, self.video_w, 4))
        qimg = QImage(frame, self.video_w, self.video_h, self.video_w * 4, QImage.Format_RGBA8888)
        pixmap = QPixmap.fromImage(qimg.copy())
        pixmap = pixmap.scaled(self.display_w, self.display_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)

        self.label.setPixmap(pixmap)
        self.label.resize(self.display_w, self.display_h)
        self.resize(self.display_w, self.display_h)

    def _close_video(self):
        if self.video_timer is not None:
            self.video_timer.stop()
            self.video_timer = None
        if self.ffmpeg_proc is not None:
            if self.ffmpeg_proc.stdout:
                self.ffmpeg_proc.stdout.close()
            self.ffmpeg_proc.terminate()
            try:
                self.ffmpeg_proc.wait(timeout=3)
            except Exception:
                self.ffmpeg_proc.kill()
            self.ffmpeg_proc = None

    def _open_png_sequence(self, files):
        self._close_video()

        self.png_files = sorted(files)
        if not self.png_files:
            print("未找到 PNG 帧")
            return

        with Image.open(self.png_files[0]) as im:
            w, h = im.size

        scale = min(self.MAX_PET_SIZE / w, self.MAX_PET_SIZE / h, 1.0)
        self.display_w = max(int(w * scale), 1)
        self.display_h = max(int(h * scale), 1)

        # 帧缓存：索引 -> 已缩放到显示尺寸的 QPixmap，避免每帧重复读盘/解码/缩放
        self._png_frame_cache = {}
        # 每次切换动画都新建一份预取缓存，后台线程只写这份新字典，避免跨动画串数据
        self._png_qimg_cache = {}
        threading.Thread(
            target=self._prefetch_png_frames,
            args=(list(self.png_files), self._png_qimg_cache),
            daemon=True
        ).start()

        self.png_index = 0
        self.video_timer = QTimer(self)
        self.video_timer.timeout.connect(self._update_png_frame)
        self.video_timer.start(max(int(1000 / self.png_fps), 1))

    def _prefetch_png_frames(self, files, cache):
        """后台线程预解码帧为 QImage（QPixmap 必须主线程创建，这里先缓存解码结果）"""
        for i, path in enumerate(files):
            if i in cache:
                continue
            try:
                im = Image.open(path).convert("RGBA")
                im = im.resize((self.display_w, self.display_h), Image.LANCZOS)
                arr = np.ascontiguousarray(im)
                h, w = arr.shape[:2]
                cache[i] = QImage(arr, w, h, w * 4, QImage.Format_RGBA8888).copy()
            except Exception as e:
                print(f"预取帧失败 [{i}]: {e}")

    def _update_png_frame(self):
        if not self.png_files:
            return

        if self.png_index >= len(self.png_files):
            # 非常态动画且设置为播放一次时，播完回到常态动画
            if self.return_to_default and self.current_animation != self.default_animation:
                self.back_to_default_animation()
                return
            self.png_index = 0

        idx = self.png_index
        path = self.png_files[idx]
        self.png_index += 1

        pixmap = self._png_frame_cache.get(idx)
        if pixmap is None:
            # 优先取后台线程预解码好的 QImage，转成 QPixmap 后永久缓存
            qimg = getattr(self, "_png_qimg_cache", {}).pop(idx, None)
            if qimg is not None:
                pixmap = QPixmap.fromImage(qimg)
            else:
                # 预取还没轮到该帧时，主线程同步解码兜底（仅发生一次）
                im = Image.open(path).convert("RGBA")
                im = im.resize((self.display_w, self.display_h), Image.LANCZOS)
                arr = np.ascontiguousarray(im)
                h, w = arr.shape[:2]
                qimg = QImage(arr, w, h, w * 4, QImage.Format_RGBA8888)
                pixmap = QPixmap.fromImage(qimg.copy())
            self._png_frame_cache[idx] = pixmap

        self.label.setPixmap(pixmap)
        # 尺寸只在真正变化时设置一次，避免每帧触发 resizeEvent/气泡重定位
        if self.size() != pixmap.size():
            self.label.resize(pixmap.size())
            self.resize(pixmap.size())

    def resize_to_movie(self):
        self.label.resize(self.movie.currentPixmap().size())
        self.resize(self.movie.currentPixmap().size())

    def open_chat(self):
        if self.chat_dialog is None:
            self.chat_dialog = ChatDialog(self.ai_chat, self.knowledge_base, self.music_player, None, pet=self)
        self.chat_dialog.show()
        self.chat_dialog.raise_()

    def open_music_player(self):
        if self.music_control is None:
            self.music_control = MusicControl(self.music_player, None)
        self.music_control.show()
        self.music_control.raise_()

    # ---------- 剪贴板感知（对话窗中的可选 skill） ----------
    def set_clipboard_enabled(self, enabled: bool):
        """由对话窗勾选框控制：是否允许桌宠读取剪贴板"""
        self.clipboard_enabled = enabled
        if not enabled:
            # 关闭时丢弃尚未使用的剪贴板内容
            self._pending_clip = None
        print(f"剪贴板感知已{'启用' if enabled else '禁用'}")

    def _on_clipboard_changed(self):
        """系统剪贴板变化时触发：启用感知则缓存最新内容，并立即主动冒泡搭话。

        去重完全交给操作系统的变化信号——只有真正粘贴了新内容才会进来，无需比对旧内容。
        """
        if not self.clipboard_enabled:
            return
        clipboard = QApplication.clipboard()
        mime = clipboard.mimeData()
        if mime is None:
            return
        if mime.hasImage():
            # 未配置视觉模型则忽略图片（只处理文字）
            if not self.ai_chat.has_vision:
                return
            image = clipboard.image()
            image_b64 = self._qimage_to_base64(image)
            if not image_b64:
                return
            # 截图存档（仅留档，不参与去重比对）
            self._save_clipboard_image(image)
            self._pending_clip = {"type": "image", "image_b64": image_b64}
        elif mime.hasText():
            text = clipboard.text().strip()
            if not text:
                return
            self._pending_clip = {"type": "text", "text": text}
        else:
            # 其他类型（文件、富文本等）不处理
            return
        print(f"[剪贴板] 检测到新内容 type={'图' if self._pending_clip['type']=='image' else '文'}，立即尝试搭话")
        # 检测到「新」剪贴板内容 → 立即主动搭话与用户沟通，不必等待定时器
        self._trigger_clipboard_proactive()

    def _trigger_clipboard_proactive(self):
        """就最新的剪贴板内容立即发起一次主动搭话。

        - 若已有请求在途（_proactive_busy）、气泡正在展示、或闹钟响铃抑制期，则不立即打断，
          而是安排一次短延迟重试：待阻塞解除后尽快消费 _pending_clip，避免干等下一次定时 tick。
        """
        if self._proactive_busy or self.bubble.isVisible() or self._is_alarm_blocking():
            reasons = []
            if self._proactive_busy:
                reasons.append("有请求在途")
            if self.bubble.isVisible():
                reasons.append("气泡展示中")
            if self._is_alarm_blocking():
                reasons.append("闹钟抑制期")
            print(f"[剪贴板] 暂不搭话（{'、'.join(reasons)}），1.5 秒后重试")
            # 当前不能弹：安排一次稍后重试，保证阻塞一解除就"尽快即时"消费
            if self._pending_clip is not None and not self._clip_retry_scheduled:
                self._clip_retry_scheduled = True
                QTimer.singleShot(1500, self._retry_clipboard_proactive)
            return
        print("[剪贴板] 已发起主动搭话，等待 AI 返回…")
        self._proactive_busy = True
        self.proactive_timer.stop()
        context = self._gather_proactive_context()
        context = "触发原因：用户刚刚复制了新内容，请优先围绕剪贴板内容搭话。\n" + context
        clip = self._take_pending_clip()
        threading.Thread(target=self._request_proactive_message, args=(context, clip), daemon=True).start()

    def _retry_clipboard_proactive(self):
        """重试消费待用的剪贴板内容：仍有 pending 且条件允许就发起搭话，否则重新排队"""
        self._clip_retry_scheduled = False
        if not self.clipboard_enabled or self._pending_clip is None:
            return
        if self._proactive_busy or self.bubble.isVisible() or self._is_alarm_blocking():
            # 依然被挡，继续排队，直到阻塞解除
            if not self._clip_retry_scheduled:
                self._clip_retry_scheduled = True
                QTimer.singleShot(1500, self._retry_clipboard_proactive)
            return
        self._trigger_clipboard_proactive()

    def _take_pending_clip(self) -> dict:
        """取出并清空待用的剪贴板内容：消费一次即清，避免同一段内容被每轮对话反复引用"""
        clip = self._pending_clip
        self._pending_clip = None
        return clip

    def _save_clipboard_image(self, image):
        """把剪贴板截图存档到 data/clipboard_cache/（按时间戳命名，仅作留档）"""
        try:
            from datetime import datetime
            cache_dir = os.path.join("data", "clipboard_cache")
            os.makedirs(cache_dir, exist_ok=True)
            name = datetime.now().strftime("clip_%Y%m%d_%H%M%S_%f.png")
            image.save(os.path.join(cache_dir, name), "PNG")
        except Exception as e:
            print(f"保存剪贴板截图失败: {e}")

    @staticmethod
    def _qimage_to_base64(image) -> str:
        """把 QImage 编码为 PNG 格式的 base64 字符串"""
        if image is None or image.isNull():
            return ""
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        image.save(buffer, "PNG")
        data = bytes(buffer.data())
        buffer.close()
        return base64.b64encode(data).decode("utf-8")

    def show_system_info(self):
        thread = threading.Thread(target=self.create_system_info_window)
        thread.start()

    def create_system_info_window(self):
        cpu_percent = psutil.cpu_percent(interval=1)

        try:
            cpu_name, cpu_percent, memory_total, memory_percent, gpu_name, gpu_utilization, gpu_temp = self.get_system_info()
        except Exception:
            cpu_name = "N/A"
            gpu_utilization = "N/A"
            gpu_temp = "N/A"
            memory_total = "N/A"
            memory_percent = "N/A"

        info_text = f"CPU 名称: {cpu_name}\nCPU 使用率: {cpu_percent}%\n\n内存使用情况：{memory_total}GB | {memory_percent}%\n\nGPU 名称: {gpu_name}\nGPU 使用率: {gpu_utilization}%\nGPU 温度: {gpu_temp}°C"

        dialog = InfoDialog(self)
        dialog.info_label.setText(info_text)
        dialog.exec()

    def get_system_info(self):
        cpu_name = platform.processor()
        memory_total = round(psutil.virtual_memory().total / (1024 ** 3), 2)

        cpu_percent = psutil.cpu_percent(interval=0.5)
        memory_percent = psutil.virtual_memory().percent

        try:
            if handle:
                gpu_utilization = pynvml.nvmlDeviceGetUtilizationRates(handle).gpu
                gpu_name = pynvml.nvmlDeviceGetName(handle)
                gpu_temp = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
            else:
                gpu_utilization = "N/A"
                gpu_temp = "N/A"
                gpu_name = "N/A"
        except Exception:
            gpu_utilization = "N/A"
            gpu_temp = "N/A"
            gpu_name = "N/A"

        return cpu_name, cpu_percent, memory_total, memory_percent, gpu_name, gpu_utilization, gpu_temp

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_position)

    def moveEvent(self, event):
        super().moveEvent(event)
        if self.bubble.isVisible():
            self._place_bubble()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.bubble.isVisible():
            self._place_bubble()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.open_chat()

    def closeEvent(self, event):
        self.proactive_timer.stop()
        self.alarm_timer.stop()
        self.bilibili_monitor.stop()
        self.bubble.hide()
        self._close_video()
        # 先停音乐再收窗口，避免进程退出前声音残留
        try:
            self.music_player.stop()
        except Exception:
            pass
        # 「退出」必须终止整个应用：对话窗/音乐控制窗是独立顶层窗口，
        # 只关桌宠窗口会让 Qt 事件循环继续存活、音乐后台不停
        if self.chat_dialog is not None:
            self.chat_dialog.close()
        if self.music_control is not None:
            self.music_control.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()
        event.accept()
