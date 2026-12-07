import threading
import os
import hashlib
import tempfile
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QHBoxLayout,
                                QTextEdit, QLineEdit, QPushButton,
                                QComboBox, QLabel, QGroupBox, QCheckBox,
                                QListWidget, QListWidgetItem, QMessageBox,
                                QWidget, QFrame, QToolButton, QSizePolicy)
from PySide6.QtCore import Qt, Signal, QPoint
from PySide6.QtGui import QFont, QImage
from core.ai_chat import AIChat
from core.knowledge_base import KnowledgeBase
from core.music_player import MusicPlayer


class ChatDialog(QDialog):
    chat_reply_ready = Signal(str, object, object, object)

    def __init__(self, ai_chat: AIChat, knowledge_base: KnowledgeBase, music_player: MusicPlayer = None, parent=None, pet=None):
        super().__init__(parent)
        self.ai_chat = ai_chat
        self.knowledge_base = knowledge_base
        self.music_player = music_player
        self.pet = pet
        self._chat_busy = False
        self._drag_pos = None
        self.chat_reply_ready.connect(self._on_chat_reply)

        if self.music_player:
            self.ai_chat.set_music_info(self.music_player.get_music_info())

        chat_cfg = self.ai_chat.config.get("chat_display", {})
        pet_cfg = chat_cfg.get("pet", {})
        user_cfg = chat_cfg.get("user", {})
        self._pet_nickname = pet_cfg.get("nickname", "真寻")
        self._user_nickname = user_cfg.get("nickname", "我")
        self._pet_avatar = self._resolve_avatar(pet_cfg.get("avatar", ""))
        self._user_avatar = self._resolve_avatar(user_cfg.get("avatar", ""))

        self.setWindowTitle(self._pet_nickname)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setFixedSize(680, 620)
        self.setStyleSheet(self._global_style())
        self.init_ui()

    def _resolve_avatar(self, path: str, size: int = 72) -> str:
        if not path:
            return None
        abs_path = os.path.abspath(path)
        if not os.path.exists(abs_path):
            return None
        img = QImage(abs_path)
        if img.isNull():
            return None
        w, h = img.width(), img.height()
        side = min(w, h)
        x = (w - side) // 2
        y = (h - side) // 2
        cropped = img.copy(x, y, side, side)
        scaled = cropped.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        final = scaled.copy((scaled.width() - size) // 2, (scaled.height() - size) // 2, size, size)
        cache_dir = os.path.join(tempfile.gettempdir(), "pet_avatar_cache")
        os.makedirs(cache_dir, exist_ok=True)
        cache_name = hashlib.md5(abs_path.encode()).hexdigest() + f"_{size}.png"
        cache_path = os.path.join(cache_dir, cache_name)
        if not os.path.exists(cache_path):
            final.save(cache_path, "PNG")
        return cache_path.replace("\\", "/")

    def _global_style(self):
        return """
            QDialog {
                background-color: #EDEDED;
                border: 1px solid #CCCCCC;
                border-radius: 10px;
            }
            QFrame#header {
                background-color: #2C2C2C;
                border-top-left-radius: 10px;
                border-top-right-radius: 10px;
            }
            QLabel#title {
                color: #FFFFFF;
                font-size: 15px;
                font-weight: bold;
            }
            QFrame#toolbar {
                background-color: #F7F7F7;
                border-bottom: 1px solid #E0E0E0;
            }
            QComboBox {
                background-color: #FFFFFF;
                border: 1px solid #D0D0D0;
                border-radius: 4px;
                padding: 3px 8px;
                font-size: 12px;
            }
            QCheckBox {
                font-size: 12px;
                color: #555555;
            }
            QTextEdit#chatArea {
                background-color: #EDEDED;
                border: none;
                padding: 10px;
            }
            QFrame#inputBar {
                background-color: #F7F7F7;
                border-top: 1px solid #E0E0E0;
                border-bottom-left-radius: 10px;
                border-bottom-right-radius: 10px;
            }
            QLineEdit#inputField {
                background-color: #FFFFFF;
                border: 1px solid #D0D0D0;
                border-radius: 6px;
                padding: 10px 14px;
                font-size: 14px;
            }
            QLineEdit#inputField:focus {
                border: 1px solid #07C160;
            }
            QPushButton#sendBtn {
                background-color: #07C160;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 10px 22px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton#sendBtn:hover {
                background-color: #06AD56;
            }
            QPushButton#sendBtn:pressed {
                background-color: #059A4C;
            }
            QToolButton {
                background: transparent;
                border: none;
                color: #666666;
                font-size: 11px;
                padding: 4px 8px;
                border-radius: 4px;
            }
            QToolButton:hover {
                background-color: #E8E8E8;
                color: #333333;
            }
            QToolButton:checked {
                background-color: #D4EDDA;
                color: #155724;
            }
        """

    def init_ui(self):
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # === 顶部标题栏（微信风格） ===
        header = QFrame()
        header.setObjectName("header")
        header.setFixedHeight(50)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 0, 16, 0)
        title_label = QLabel(self._pet_nickname)
        title_label.setObjectName("title")
        title_font = QFont("Microsoft YaHei", 11, QFont.Bold)
        title_label.setFont(title_font)
        header_layout.addWidget(title_label)
        header_layout.addStretch()
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(28, 28)
        close_btn.setAutoDefault(False)
        close_btn.setDefault(False)
        close_btn.setStyleSheet("""
            QPushButton {
                background: transparent; color: #AAAAAA; border: none;
                font-size: 16px; border-radius: 14px;
            }
            QPushButton:hover { background-color: #E04040; color: white; }
        """)
        close_btn.clicked.connect(self.close)
        header_layout.addWidget(close_btn)
        main_layout.addWidget(header)

        header.mousePressEvent = self._header_mouse_press
        header.mouseMoveEvent = self._header_mouse_move
        header.mouseReleaseEvent = self._header_mouse_release

        # === 工具栏（功能开关） ===
        toolbar = QFrame()
        toolbar.setObjectName("toolbar")
        toolbar.setFixedHeight(38)
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(12, 4, 12, 4)
        toolbar_layout.setSpacing(6)

        # 情感选择
        self.emotion_combo = QComboBox()
        self.emotion_combo.addItems(self.ai_chat.get_available_emotions())
        self.emotion_combo.setCurrentText(self.ai_chat.current_emotion)
        self.emotion_combo.currentTextChanged.connect(self.change_emotion)
        self.emotion_combo.setFixedWidth(100)
        toolbar_layout.addWidget(self.emotion_combo)

        toolbar_layout.addSpacing(8)

        self.music_control_check = QToolButton()
        self.music_control_check.setText("🎵 音乐")
        self.music_control_check.setCheckable(True)
        self.music_control_check.setChecked(True)
        self.music_control_check.clicked.connect(self.toggle_music_control)
        self.music_control_check.setToolTip("启用后，桌宠可以通过对话控制音乐播放")
        toolbar_layout.addWidget(self.music_control_check)

        self.clipboard_check = QToolButton()
        self.clipboard_check.setText("📋 剪贴板")
        self.clipboard_check.setCheckable(True)
        self.clipboard_check.setChecked(False)
        self.clipboard_check.clicked.connect(self.toggle_clipboard)
        self.clipboard_check.setToolTip("启用后，桌宠会留意你复制的文字/截图")
        toolbar_layout.addWidget(self.clipboard_check)

        self.alarm_check = QToolButton()
        self.alarm_check.setText("⏰ 闹钟")
        self.alarm_check.setCheckable(True)
        self.alarm_check.setChecked(True)
        self.alarm_check.clicked.connect(self.toggle_alarm)
        self.alarm_check.setToolTip("启用后，桌宠可设置/取消闹钟")
        toolbar_layout.addWidget(self.alarm_check)

        self.bilibili_check = QToolButton()
        self.bilibili_check.setText("📺 B站")
        self.bilibili_check.setCheckable(True)
        self.bilibili_check.setChecked(False)
        self.bilibili_check.clicked.connect(self.toggle_bilibili)
        self.bilibili_check.setToolTip("启用后，桌宠会定时检查B站互动并提醒你")
        toolbar_layout.addWidget(self.bilibili_check)

        toolbar_layout.addStretch()

        # 知识库 & 操作按钮
        kb_btn = QToolButton()
        kb_btn.setText("🗂 知识库")
        kb_btn.clicked.connect(self.manage_knowledge)
        toolbar_layout.addWidget(kb_btn)

        refresh_btn = QToolButton()
        refresh_btn.setText("🔄 刷音乐")
        refresh_btn.clicked.connect(self.refresh_music_info)
        toolbar_layout.addWidget(refresh_btn)

        clear_btn = QToolButton()
        clear_btn.setText("🗑 清空")
        clear_btn.clicked.connect(self.clear_history)
        toolbar_layout.addWidget(clear_btn)

        main_layout.addWidget(toolbar)

        # === 聊天显示区域 ===
        self.chat_display = QTextEdit()
        self.chat_display.setObjectName("chatArea")
        self.chat_display.setReadOnly(True)
        self.chat_display.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        main_layout.addWidget(self.chat_display, stretch=1)

        # === 底部输入栏 ===
        input_bar = QFrame()
        input_bar.setObjectName("inputBar")
        input_bar.setFixedHeight(64)
        input_layout = QHBoxLayout(input_bar)
        input_layout.setContentsMargins(12, 8, 12, 8)
        input_layout.setSpacing(10)

        self.input_field = QLineEdit()
        self.input_field.setObjectName("inputField")
        self.input_field.setPlaceholderText("输入消息...")
        self.input_field.returnPressed.connect(self.send_message)
        input_layout.addWidget(self.input_field, stretch=1)

        send_btn = QPushButton("发送")
        send_btn.setObjectName("sendBtn")
        send_btn.setDefault(True)
        send_btn.setAutoDefault(True)
        send_btn.clicked.connect(self.send_message)
        input_layout.addWidget(send_btn)

        main_layout.addWidget(input_bar)

        self.setLayout(main_layout)

        self.load_local_history()
        self._append_system("开始与桌宠对话吧！试试说「播放第3首」、「下一首歌」、「音量调到80」等指令~")
        if self.music_player:
            song_count = len(self.music_player.get_playlist())
            self._append_system(f"🎵 已加载 {song_count} 首歌曲到音乐库")

        scrollbar = self.chat_display.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    # ========== 微信风格消息渲染 ==========

    def _avatar_html(self, avatar_path: str, fallback_emoji: str, size: int = 36) -> str:
        if avatar_path:
            return (f'<img src="file:///{avatar_path}" '
                    f'width="{size}" height="{size}" '
                    f'style="border-radius: 4px; border: none;"/>')
        return f'<span style="font-size:{size}px; line-height:{size}px;">{fallback_emoji}</span>'

    def _append_user_msg(self, text: str, is_bubble: bool = False):
        time_str = self._now_str()
        tag = "（气泡）" if is_bubble else ""
        avatar = self._avatar_html(self._user_avatar, "👤")
        html = (
            '<table width="100%" cellspacing="0" cellpadding="0"><tr>'
            '<td width="40%"></td>'
            f'<td valign="top" align="right">'
            f'<span style="color:#999; font-size:11px;">{self._user_nickname}{tag} &nbsp;{time_str}</span><br/>'
            f'<table align="right" cellspacing="0" cellpadding="0"><tr>'
            f'<td bgcolor="#95EC69" style="padding:10px 14px; font-size:14px; color:#1A1A1A;">{text}</td>'
            f'</tr></table>'
            f'</td>'
            f'<td width="46" valign="top" align="center">{avatar}</td>'
            '</tr>'
            '<tr><td colspan="3" style="height:14px;"></td></tr>'
            '</table>'
        )
        self.chat_display.append(html)
        self._scroll_bottom()

    def _append_pet_msg(self, text: str, is_bubble: bool = False):
        time_str = self._now_str()
        tag = "（气泡）" if is_bubble else ""
        avatar = self._avatar_html(self._pet_avatar, "🌸")
        html = (
            '<table width="100%" cellspacing="0" cellpadding="0"><tr>'
            f'<td width="46" valign="top" align="center">{avatar}</td>'
            f'<td valign="top" align="left">'
            f'<span style="color:#999; font-size:11px;">{self._pet_nickname}{tag} &nbsp;{time_str}</span><br/>'
            f'<table align="left" cellspacing="0" cellpadding="0"><tr>'
            f'<td bgcolor="#FFFFFF" style="padding:10px 14px; font-size:14px; color:#1A1A1A; border:1px solid #E0E0E0;">{text}</td>'
            f'</tr></table>'
            f'</td>'
            '<td width="40%"></td>'
            '</tr>'
            '<tr><td colspan="3" style="height:14px;"></td></tr>'
            '</table>'
        )
        self.chat_display.append(html)
        self._scroll_bottom()

    def _append_system(self, text: str):
        html = (
            '<table width="100%" cellspacing="0" cellpadding="4"><tr>'
            f'<td align="center"><span style="background-color:#D2D2D2; color:#666666; '
            f'font-size:11px; padding:4px 12px;">{text}</span></td>'
            '</tr>'
            '<tr><td style="height:10px;"></td></tr>'
            '</table>'
        )
        self.chat_display.append(html)
        self._scroll_bottom()

    def _now_str(self):
        from datetime import datetime
        return datetime.now().strftime("%H:%M")

    def _scroll_bottom(self):
        scrollbar = self.chat_display.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    # ========== 历史记录加载 ==========

    def load_local_history(self, limit: int = 50):
        records = self.ai_chat.get_local_history(limit)
        if not records:
            return
        self._append_system("已恢复本地对话记录")
        for r in records:
            content = r.get("content", "")
            is_bubble = r.get("source") == "bubble"
            if r.get("role") == "user":
                self._append_user_msg(content, is_bubble=is_bubble)
            else:
                self._append_pet_msg(content, is_bubble=is_bubble)
        self._append_system("———— 以上为历史 ————")

    # ========== 功能方法（保持API兼容） ==========

    def refresh_music_info(self):
        if self.music_player:
            self.music_player.scan_music_files()
            music_info = self.music_player.get_music_info()
            self.ai_chat.set_music_info(music_info)
            song_count = len(self.music_player.get_playlist())
            self._append_system(f"🔄 音乐列表已刷新，共 {song_count} 首歌曲")

    def toggle_music_control(self):
        enabled = self.music_control_check.isChecked()
        self.ai_chat.set_music_control(enabled)
        if enabled:
            self._append_system("🎵 音乐控制已启用")
        else:
            self._append_system("🎵 音乐控制已禁用")

    def toggle_clipboard(self):
        enabled = self.clipboard_check.isChecked()
        if self.pet is not None:
            self.pet.set_clipboard_enabled(enabled)
        if enabled:
            self._append_system("📋 剪贴板感知已启用：桌宠会注意到你复制的内容")
        else:
            self._append_system("📋 剪贴板感知已禁用")

    def toggle_alarm(self):
        enabled = self.alarm_check.isChecked()
        if self.pet is not None:
            self.pet.set_alarm_control(enabled)
        else:
            self.ai_chat.set_alarm_control(enabled)
        if enabled:
            self._append_system("⏰ 闹钟已启用：可以让桌宠在指定时间提醒你")
        else:
            self._append_system("⏰ 闹钟已禁用")

    def toggle_bilibili(self):
        enabled = self.bilibili_check.isChecked()
        if enabled:
            bili_cfg = self.ai_chat.config.get("bilibili", {})
            if not bili_cfg.get("sessdata"):
                self.bilibili_check.blockSignals(True)
                self.bilibili_check.setChecked(False)
                self.bilibili_check.blockSignals(False)
                self._append_system("⚠️ 未配置SESSDATA，请先在启动器「B站互动」页面填写")
                return
            if self.pet is not None:
                self.pet.set_bilibili_enabled(True)
            self._append_system("📺 B站互动监控已启用")
        else:
            if self.pet is not None:
                self.pet.set_bilibili_enabled(False)
            self._append_system("📺 B站互动监控已禁用")

    def change_emotion(self, emotion):
        if self.pet is not None:
            self.pet.emotion_switched(emotion)
        else:
            self.ai_chat.set_emotion(emotion)
        self._append_system(f"桌宠情感已切换为：{emotion}")

    def sync_emotion(self, emotion: str, source: str = "🎬 动画已切换"):
        if self.emotion_combo.currentText() != emotion:
            self.emotion_combo.blockSignals(True)
            self.emotion_combo.setCurrentText(emotion)
            self.emotion_combo.blockSignals(False)
            self._append_system(f"{source}，情感同步为：{emotion}")

    def log_bubble_message(self, text: str, is_user: bool = False):
        if is_user:
            self._append_user_msg(text, is_bubble=True)
        else:
            self._append_pet_msg(text, is_bubble=True)

    def handle_bubble_option(self, option: str):
        self.input_field.setText(option)
        self.send_message()

    def send_external_message(self, text: str):
        self.input_field.setText(text)
        self.send_message()

    def show_image_analysis(self, result: str):
        self._append_user_msg("📸 [剪贴板截图]")
        self._append_pet_msg(result)

    # ========== 发送与接收 ==========

    def send_message(self):
        message = self.input_field.text().strip()
        if not message:
            return
        if self._chat_busy:
            return

        self._append_user_msg(message)
        self.input_field.clear()

        knowledge_context = self.knowledge_base.get_context(message)
        clip = self.pet._take_pending_clip() if self.pet is not None else None

        self._chat_busy = True
        threading.Thread(
            target=self._request_chat_reply,
            args=(message, knowledge_context, clip),
            daemon=True
        ).start()

    def _request_chat_reply(self, message: str, knowledge_context: str, clip: dict):
        try:
            response, music_action, emotion_action, alarm_action = self.ai_chat.chat(message, knowledge_context, clip=clip)
        except Exception as e:
            print(f"对话请求失败: {e}")
            response, music_action, emotion_action, alarm_action = "", None, None, None
        finally:
            self._chat_busy = False
        self.chat_reply_ready.emit(response, music_action, emotion_action, alarm_action)

    def _on_chat_reply(self, response: str, music_action, emotion_action, alarm_action):
        if response:
            self._append_pet_msg(response)
            if self.pet is not None:
                self.pet.show_dialog_reply_in_bubble(response)

        if emotion_action:
            if self.pet is not None:
                self.pet.emotion_switched(emotion_action)
            else:
                self.ai_chat.set_emotion(emotion_action)
            self.sync_emotion(emotion_action, source="🎭 桌宠自主调整了情感")

        if music_action and self.music_player:
            self._execute_music_action(music_action)

        if alarm_action and self.pet is not None:
            self.pet.execute_alarm_action(alarm_action)

    def _execute_music_action(self, action: dict):
        if not self.music_player:
            return
        act = action.get("action")
        value = action.get("value")

        if act == "play":
            if value is None:
                if not self.music_player.is_playing_music():
                    self.music_player.play()
                song_name = self.music_player.get_current_music_name()
                self._append_system(f"🎵 正在播放：{song_name}")
            elif isinstance(value, int):
                self.music_player.play(index=value - 1)
                song_name = self.music_player.get_current_music_name()
                self._append_system(f"🎵 正在播放第 {value} 首：{song_name}")
            else:
                success = self.music_player.play(song_name=str(value))
                if success:
                    song_name = self.music_player.get_current_music_name()
                    self._append_system(f"🎵 正在播放：{song_name}")
                else:
                    self._append_system(f"⚠️ 未找到歌曲「{value}」")
        elif act == "pause":
            self.music_player.pause()
            self._append_system("⏸ 音乐已暂停")
        elif act == "stop":
            self.music_player.stop()
            self._append_system("⏹ 音乐已停止")
        elif act == "prev":
            self.music_player.previous()
            song_name = self.music_player.get_current_music_name()
            self._append_system(f"⏮ 上一首：{song_name}")
        elif act == "next":
            self.music_player.next()
            song_name = self.music_player.get_current_music_name()
            self._append_system(f"⏭ 下一首：{song_name}")
        elif act == "shuffle":
            self.music_player.shuffle()
            self._append_system("🔀 随机播放模式")
        elif act == "volume" and value is not None:
            vol = int(value) if isinstance(value, str) and value.isdigit() else value
            self.music_player.set_volume(vol / 100.0)
            self._append_system(f"🔊 音量：{vol}%")
        else:
            self._append_system(f"⚠️ 未知音乐指令：{act}")

    # ========== 知识库 ==========

    def add_knowledge(self):
        knowledge = self.knowledge_input.text().strip()
        if knowledge:
            self.knowledge_base.add_knowledge(knowledge)
            self.knowledge_input.clear()
            self._append_system(f"✓ 已添加知识：{knowledge}")

    def view_knowledge(self):
        knowledge_list = self.knowledge_base.get_all_knowledge()
        if knowledge_list:
            self._append_system(f"=== 知识库（共{len(knowledge_list)}条）===")
            for i, k in enumerate(knowledge_list, 1):
                self._append_system(f"{i}. {k}")
        else:
            self._append_system("知识库为空")

    def manage_knowledge(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("知识库管理")
        dialog.resize(520, 420)

        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("选中条目后可删除（知识按行存储，一条一行）："))

        list_widget = QListWidget(dialog)
        layout.addWidget(list_widget)

        def refresh_list():
            list_widget.clear()
            for i, k in enumerate(self.knowledge_base.get_all_knowledge(), 1):
                list_widget.addItem(QListWidgetItem(f"{i}. {k}"))
            if list_widget.count() == 0:
                list_widget.addItem(QListWidgetItem("（知识库为空）"))

        refresh_list()

        btn_layout = QHBoxLayout()
        delete_btn = QPushButton("🗑 删除选中")
        clear_all_btn = QPushButton("⚠️ 清空全部")
        close_btn = QPushButton("关闭")
        btn_layout.addWidget(delete_btn)
        btn_layout.addWidget(clear_all_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(close_btn)
        layout.addLayout(btn_layout)

        def delete_selected():
            row = list_widget.currentRow()
            knowledge = self.knowledge_base.get_all_knowledge()
            if not knowledge:
                return
            if row < 0 or row >= len(knowledge):
                QMessageBox.information(dialog, "提示", "请先选中要删除的条目")
                return
            removed = knowledge[row]
            self.knowledge_base.delete_knowledge(row)
            self._append_system(f"🗑 已删除知识：{removed}")
            refresh_list()

        def clear_all():
            if not self.knowledge_base.get_all_knowledge():
                return
            if QMessageBox.question(dialog, "确认", "确定要清空整个知识库吗？") == QMessageBox.Yes:
                self.knowledge_base.knowledge_data.clear()
                self.knowledge_base._save_knowledge()
                self.knowledge_base._build_index()
                self._append_system("⚠️ 知识库已清空")
                refresh_list()

        delete_btn.clicked.connect(delete_selected)
        clear_all_btn.clicked.connect(clear_all)
        close_btn.clicked.connect(dialog.accept)

        dialog.exec()

    def clear_history(self):
        self.ai_chat.clear_history()
        self.chat_display.clear()
        self._append_system("对话历史已清空")

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if self.input_field.hasFocus():
                self.send_message()
            return
        super().keyPressEvent(event)

    def _header_mouse_press(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def _header_mouse_move(self, event):
        if self._drag_pos and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def _header_mouse_release(self, event):
        self._drag_pos = None
        event.accept()
