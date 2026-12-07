# launcher.py
"""桌宠启动器：图形化配置 + 一键启动"""
import os
import sys
import json

from PySide6.QtCore import Qt, QProcess, QObject, QEvent
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QFormLayout, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox,
    QCheckBox, QPushButton, QLabel, QMessageBox, QFileDialog, QGroupBox,
    QTextEdit, QScrollArea, QFrame
)
from core.logger import setup_logging, get_logger

CONFIG_PATH = "config.json"
PNG_FRAMES_DIR = "appendix/png_frames"

DEFAULT_CONFIG = {
    "api_provider": "deepseek",
    "api_key": "",
    "api_base_url": "https://api.deepseek.com",
    "model": "deepseek-chat",
    "vision": {"api_key": "", "api_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-vl-plus"},
    "default_animation": "",
    "emotion_temperature": 1.0,
    "default_emotion": "开心",
    "proactive_chat": {"interval_seconds": 30},
    "music_dir": "data/music",
    "chat_display": {
        "pet": {"nickname": "真寻", "avatar": "data/avatars/pet.png"},
        "user": {"nickname": "主人", "avatar": "data/avatars/user.png"},
    },
    "bilibili": {"sessdata": "", "bili_jct": "", "interval_seconds": 20, "enabled": False},
    "pet_talk": {
        "enabled": False, "interval_seconds": 30, "max_replies_per_cycle": 5,
        "reply_cooldown_seconds": 3, "announce_takeover": True, "auto_read": True,
        "history_context": 12, "blacklist_uids": [], "whitelist_uids": [],
        "reply_comments": True, "comment_business_types": [1],
        "max_comment_replies_per_cycle": 3, "comment_cooldown_seconds": 5,
        "comment_blacklist_uids": [], "only_own_videos": True
    },
    "emotion_animations": {},
    "emotions": {
        "开心": "用欢快、活泼的语气回答，多用感叹号和可爱的表情",
        "悲伤": "用悲伤、低落的语气回答，表现出委屈和难过",
        "忧郁": "用忧郁、沉思的语气回答，带有诗意和感伤",
        "傲娇": "用傲娇的语气回答，嘴上说不要但身体很诚实",
        "狂傲": "用狂妄、傲慢的语气回答，表现出自信和张狂",
        "恐惧": "用害怕、紧张的语气回答，表现出胆怯和不安",
        "懦弱": "用懦弱、犹豫的语气回答，缺乏自信和决断力",
        "愤怒": "用生气、愤怒的语气回答，表现出不满和恼火",
        "色情": "用暧昧、挑逗的语气回答，带有暗示性（注意：需要内容过滤）"
    },
    "persona": {
        "name": "绪山真寻",
        "identity": "一个害羞的但内心细腻、想法大胆、男性思维的小女孩",
        "personality": "傲娇、病态，虽然懦弱但仍依旧病态爱着主人，时常思念自己的妹妹'绪山美波里'",
        "speech_style": "在听到一些大胆话语、或者感到害羞时用会使用'嗒咩'来抒发自己的情感，偶尔冒出日语/英语单词",
        "catchphrases": ["憋坏身体可不好", "让我看看！"],
        "thinking_pattern": "从男性的思维看待，但会然发现自己是个女孩，而出现短暂的语言矛盾",
        "attitude": "对主人非常容易害羞，但又总是会大胆地说出些惊人的网络用语，称呼主人为主人",
        "taboos": "时常病娇地想和主人贴贴"
    }
}


def load_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
            cfg = json.load(f)
        merged = json.loads(json.dumps(DEFAULT_CONFIG))
        merged.update(cfg)
        return merged
    return json.loads(json.dumps(DEFAULT_CONFIG))


def save_config(cfg: dict):
    with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def scan_animations() -> list:
    if not os.path.isdir(PNG_FRAMES_DIR):
        return []
    return sorted([
        name for name in os.listdir(PNG_FRAMES_DIR)
        if os.path.isdir(os.path.join(PNG_FRAMES_DIR, name))
    ])


class _NoWheelFilter(QObject):
    """吞掉滚轮事件：避免鼠标在滚动页面上滑过下拉框/数值框时误改值。"""
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel:
            event.ignore()
            return True
        return False


class LauncherWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("桌宠启动器")
        self.setMinimumSize(720, 720)
        self.resize(760, 780)
        self.config = load_config()
        self._build_ui()
        self._load_config_to_ui()

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setSpacing(10)

        title_label = QLabel("🐱 桌宠配置启动器")
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet("font-size: 20px; font-weight: bold; padding: 8px;")
        layout.addWidget(title_label)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        self.tabs.addTab(self._build_tab_api(), "🤖 AI 模型")
        self.tabs.addTab(self._build_tab_appearance(), "🎨 外观与动画")
        self.tabs.addTab(self._build_tab_behavior(), "💬 行为设置")
        self.tabs.addTab(self._build_tab_bilibili(), "📺 B站互动")
        self.tabs.addTab(self._build_tab_persona(), "🎭 人设配置")

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.btn_reset = QPushButton("恢复默认")
        self.btn_reset.clicked.connect(self._on_reset)
        btn_layout.addWidget(self.btn_reset)

        self.btn_save_only = QPushButton("仅保存配置")
        self.btn_save_only.clicked.connect(self._on_save_only)
        btn_layout.addWidget(self.btn_save_only)

        self.btn_launch = QPushButton("🚀 保存并启动桌宠")
        self.btn_launch.setStyleSheet("font-weight: bold; padding: 8px 24px;")
        self.btn_launch.clicked.connect(self._on_launch)
        btn_layout.addWidget(self.btn_launch)
        layout.addLayout(btn_layout)

        # 全局禁用下拉/数值控件的滚轮改值行为（滚动交给 QScrollArea）
        self._disable_wheel_focus()

    def _disable_wheel_focus(self):
        filt = _NoWheelFilter(self)
        for cls in (QComboBox, QSpinBox, QDoubleSpinBox):
            for w in self.findChildren(cls):
                w.setFocusPolicy(Qt.ClickFocus)
                w.installEventFilter(filt)

    # ===== AI 模型配置页 =====
    def _build_tab_api(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        grp_main = QGroupBox("主模型（必填）")
        form = QFormLayout(grp_main)

        self.edit_api_provider = QLineEdit()
        self.edit_api_provider.setPlaceholderText("例如: deepseek, openai, moonshot...")
        form.addRow("API 提供商:", self.edit_api_provider)

        self.edit_api_key = QLineEdit()
        self.edit_api_key.setPlaceholderText("sk-xxxxxxxxxxxxxxxx")
        self.edit_api_key.setEchoMode(QLineEdit.Password)
        form.addRow("API Key *:", self.edit_api_key)

        self.chk_show_key = QCheckBox("显示 API Key")
        self.chk_show_key.toggled.connect(
            lambda on: self.edit_api_key.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
        )
        form.addRow("", self.chk_show_key)

        self.edit_api_base_url = QLineEdit()
        self.edit_api_base_url.setPlaceholderText("https://api.deepseek.com")
        form.addRow("API Base URL:", self.edit_api_base_url)

        self.edit_model = QLineEdit()
        self.edit_model.setPlaceholderText("deepseek-chat")
        form.addRow("模型名称 *:", self.edit_model)

        layout.addWidget(grp_main)

        grp_vision = QGroupBox("视觉模型（选填，用于识别截图）")
        form_v = QFormLayout(grp_vision)

        self.edit_vision_api_key = QLineEdit()
        self.edit_vision_api_key.setPlaceholderText("留空则不启用视觉功能")
        self.edit_vision_api_key.setEchoMode(QLineEdit.Password)
        form_v.addRow("Vision API Key:", self.edit_vision_api_key)

        self.edit_vision_base_url = QLineEdit()
        form_v.addRow("Vision Base URL:", self.edit_vision_base_url)

        self.edit_vision_model = QLineEdit()
        self.edit_vision_model.setPlaceholderText("qwen-vl-plus")
        form_v.addRow("Vision Model:", self.edit_vision_model)

        layout.addWidget(grp_vision)
        layout.addStretch()
        return w

    # ===== 外观与动画配置页 =====
    def _build_tab_appearance(self) -> QWidget:
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        grp_anim = QGroupBox("动画设置")
        form = QFormLayout(grp_anim)

        self.combo_default_anim = QComboBox()
        form.addRow("默认动画 *:", self.combo_default_anim)

        self.spin_fps = QSpinBox()
        self.spin_fps.setRange(10, 60)
        self.spin_fps.setValue(30)
        form.addRow("动画帧率 (FPS):", self.spin_fps)

        layout.addWidget(grp_anim)

        grp_emotion = QGroupBox("情感动画映射")
        emo_layout = QFormLayout(grp_emotion)

        self.combo_default_emotion = QComboBox()
        emo_layout.addRow("默认情感:", self.combo_default_emotion)

        self.spin_emotion_temp = QDoubleSpinBox()
        self.spin_emotion_temp.setRange(0.0, 2.0)
        self.spin_emotion_temp.setSingleStep(0.1)
        self.spin_emotion_temp.setDecimals(1)
        emo_layout.addRow("情感温度 (0~2):", self.spin_emotion_temp)

        self.emotion_anim_combos = {}
        animations = scan_animations()
        for emotion in self.config.get("emotions", {}).keys():
            combo = QComboBox()
            combo.addItem("（不绑定）", "")
            for a in animations:
                combo.addItem(a, a)
            self.emotion_anim_combos[emotion] = combo
            emo_layout.addRow(f"{emotion}:", combo)

        layout.addWidget(grp_emotion)

        # ========== 聊天显示（头像 + 昵称） ==========
        grp_chat = QGroupBox("💬 聊天显示")
        chat_form = QFormLayout(grp_chat)

        self.edit_pet_nickname = QLineEdit()
        self.edit_pet_nickname.setPlaceholderText("桌宠在聊天窗中的昵称")
        chat_form.addRow("桌宠昵称:", self.edit_pet_nickname)

        pet_avatar_row = QHBoxLayout()
        self.edit_pet_avatar = QLineEdit()
        self.edit_pet_avatar.setPlaceholderText("例如: data/avatars/pet.png")
        btn_pet_avatar = QPushButton("选择图片...")
        btn_pet_avatar.setFixedWidth(90)
        btn_pet_avatar.clicked.connect(lambda: self._browse_image(self.edit_pet_avatar))
        self.pet_avatar_preview = QLabel("👤")
        self.pet_avatar_preview.setFixedSize(44, 44)
        self.pet_avatar_preview.setMinimumHeight(44)
        self.pet_avatar_preview.setAlignment(Qt.AlignCenter)
        self.pet_avatar_preview.setStyleSheet(
            "QLabel { border: 1px solid #bbb; border-radius: 22px; background: #f5f5f5; }"
        )
        pet_avatar_row.addWidget(self.edit_pet_avatar, 1)
        pet_avatar_row.addWidget(btn_pet_avatar)
        pet_avatar_row.addWidget(self.pet_avatar_preview)
        chat_form.addRow("桌宠头像:", pet_avatar_row)
        self.edit_pet_avatar.textChanged.connect(
            lambda t: self._update_avatar_preview(t, self.pet_avatar_preview)
        )

        self.edit_user_nickname = QLineEdit()
        self.edit_user_nickname.setPlaceholderText("用户在聊天窗中的昵称")
        chat_form.addRow("用户昵称:", self.edit_user_nickname)

        user_avatar_row = QHBoxLayout()
        self.edit_user_avatar = QLineEdit()
        self.edit_user_avatar.setPlaceholderText("例如: data/avatars/user.png")
        btn_user_avatar = QPushButton("选择图片...")
        btn_user_avatar.setFixedWidth(90)
        btn_user_avatar.clicked.connect(lambda: self._browse_image(self.edit_user_avatar))
        self.user_avatar_preview = QLabel("👤")
        self.user_avatar_preview.setFixedSize(44, 44)
        self.user_avatar_preview.setMinimumHeight(44)
        self.user_avatar_preview.setAlignment(Qt.AlignCenter)
        self.user_avatar_preview.setStyleSheet(
            "QLabel { border: 1px solid #bbb; border-radius: 22px; background: #f5f5f5; }"
        )
        user_avatar_row.addWidget(self.edit_user_avatar, 1)
        user_avatar_row.addWidget(btn_user_avatar)
        user_avatar_row.addWidget(self.user_avatar_preview)
        chat_form.addRow("用户头像:", user_avatar_row)
        self.edit_user_avatar.textChanged.connect(
            lambda t: self._update_avatar_preview(t, self.user_avatar_preview)
        )

        tip = QLabel("提示：头像建议正方形；非正方形会由程序自动中心裁剪。")
        tip.setStyleSheet("color:#666; font-size:12px;")
        tip.setWordWrap(True)
        chat_form.addRow("", tip)

        layout.addWidget(grp_chat)
        layout.addStretch()

        # ===== 滚动包裹，避免组被压扁 =====
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(content)
        return scroll

    # ===== 行为设置页 =====
    def _build_tab_behavior(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        grp_proactive = QGroupBox("主动搭话")
        form_p = QFormLayout(grp_proactive)
        self.spin_proactive_interval = QSpinBox()
        self.spin_proactive_interval.setRange(0, 3600)
        self.spin_proactive_interval.setSuffix(" 秒 (0=关闭)")
        form_p.addRow("搭话间隔:", self.spin_proactive_interval)
        layout.addWidget(grp_proactive)

        grp_music = QGroupBox("音乐播放器")
        form_m = QFormLayout(grp_music)
        music_row = QHBoxLayout()
        self.edit_music_dir = QLineEdit()
        btn_browse_music = QPushButton("浏览...")
        btn_browse_music.clicked.connect(lambda: self._browse_dir(self.edit_music_dir))
        music_row.addWidget(self.edit_music_dir)
        music_row.addWidget(btn_browse_music)
        form_m.addRow("音乐目录:", music_row)
        layout.addWidget(grp_music)

        grp_pet_talk = QGroupBox("B站宠物互动 (Pet Talk)")
        form_pt = QFormLayout(grp_pet_talk)
        self.chk_pet_talk_enabled = QCheckBox("启用")
        form_pt.addRow("", self.chk_pet_talk_enabled)

        self.spin_pt_interval = QSpinBox()
        self.spin_pt_interval.setRange(5, 600)
        self.spin_pt_interval.setSuffix(" 秒")
        form_pt.addRow("轮询间隔:", self.spin_pt_interval)

        self.spin_pt_max_replies = QSpinBox()
        self.spin_pt_max_replies.setRange(1, 50)
        form_pt.addRow("每轮最多回复:", self.spin_pt_max_replies)

        self.spin_pt_cooldown = QSpinBox()
        self.spin_pt_cooldown.setRange(1, 60)
        self.spin_pt_cooldown.setSuffix(" 秒")
        form_pt.addRow("回复冷却:", self.spin_pt_cooldown)

        self.chk_pt_announce = QCheckBox("接管时发公告")
        form_pt.addRow("", self.chk_pt_announce)

        self.chk_pt_auto_read = QCheckBox("自动朗读")
        form_pt.addRow("", self.chk_pt_auto_read)

        self.spin_pt_history = QSpinBox()
        self.spin_pt_history.setRange(0, 50)
        form_pt.addRow("上下文历史条数:", self.spin_pt_history)

        self.chk_pt_reply_comments = QCheckBox("回复评论")
        form_pt.addRow("", self.chk_pt_reply_comments)

        self.chk_pt_only_own = QCheckBox("仅自己视频")
        form_pt.addRow("", self.chk_pt_only_own)

        layout.addWidget(grp_pet_talk)
        layout.addStretch()
        return w

    # ===== B站互动页 =====
    def _build_tab_bilibili(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        grp = QGroupBox("B站监控（需要 Cookie 信息）")
        form = QFormLayout(grp)

        self.chk_bili_enabled = QCheckBox("启用 B站互动监控")
        form.addRow("", self.chk_bili_enabled)

        self.edit_bili_sessdata = QLineEdit()
        self.edit_bili_sessdata.setPlaceholderText("从浏览器 Cookie 获取 SESSDATA")
        self.edit_bili_sessdata.setEchoMode(QLineEdit.Password)
        form.addRow("SESSDATA:", self.edit_bili_sessdata)

        self.chk_show_sessdata = QCheckBox("显示 SESSDATA")
        self.chk_show_sessdata.toggled.connect(
            lambda on: self.edit_bili_sessdata.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
        )
        form.addRow("", self.chk_show_sessdata)

        self.edit_bili_jct = QLineEdit()
        self.edit_bili_jct.setPlaceholderText("bili_jct（CSRF Token）")
        form.addRow("bili_jct:", self.edit_bili_jct)

        self.spin_bili_interval = QSpinBox()
        self.spin_bili_interval.setRange(10, 600)
        self.spin_bili_interval.setSuffix(" 秒")
        form.addRow("轮询间隔:", self.spin_bili_interval)

        layout.addWidget(grp)
        layout.addStretch()
        return w

    # ===== 人设配置页 =====
    def _build_tab_persona(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        grp = QGroupBox("桌宠人设")
        form = QFormLayout(grp)

        self.edit_persona_name = QLineEdit()
        form.addRow("名字:", self.edit_persona_name)

        self.edit_persona_identity = QTextEdit()
        self.edit_persona_identity.setMaximumHeight(60)
        form.addRow("身份描述:", self.edit_persona_identity)

        self.edit_persona_personality = QTextEdit()
        self.edit_persona_personality.setMaximumHeight(60)
        form.addRow("性格:", self.edit_persona_personality)

        self.edit_persona_speech = QTextEdit()
        self.edit_persona_speech.setMaximumHeight(60)
        form.addRow("说话风格:", self.edit_persona_speech)

        self.edit_persona_catchphrases = QLineEdit()
        self.edit_persona_catchphrases.setPlaceholderText("多个口头禅用逗号分隔")
        form.addRow("口头禅:", self.edit_persona_catchphrases)

        self.edit_persona_thinking = QTextEdit()
        self.edit_persona_thinking.setMaximumHeight(60)
        form.addRow("思维方式:", self.edit_persona_thinking)

        self.edit_persona_attitude = QTextEdit()
        self.edit_persona_attitude.setMaximumHeight(60)
        form.addRow("对用户态度:", self.edit_persona_attitude)

        self.edit_persona_taboos = QLineEdit()
        form.addRow("禁忌:", self.edit_persona_taboos)

        layout.addWidget(grp)
        layout.addStretch()
        return w

    # ===== 加载配置到 UI =====
    def _load_config_to_ui(self):
        cfg = self.config

        self.edit_api_provider.setText(cfg.get("api_provider", ""))
        self.edit_api_key.setText(cfg.get("api_key", ""))
        self.edit_api_base_url.setText(cfg.get("api_base_url", ""))
        self.edit_model.setText(cfg.get("model", ""))

        vision = cfg.get("vision", {})
        self.edit_vision_api_key.setText(vision.get("api_key", ""))
        self.edit_vision_base_url.setText(vision.get("api_base_url", ""))
        self.edit_vision_model.setText(vision.get("model", ""))

        animations = scan_animations()
        self.combo_default_anim.clear()
        for a in animations:
            self.combo_default_anim.addItem(a, a)
        default_anim = cfg.get("default_animation", "")
        if default_anim in animations:
            self.combo_default_anim.setCurrentIndex(animations.index(default_anim))

        emotions = cfg.get("emotions", {})
        self.combo_default_emotion.clear()
        for e in emotions.keys():
            self.combo_default_emotion.addItem(e, e)
        default_emotion = cfg.get("default_emotion", "")
        if default_emotion in list(emotions.keys()):
            self.combo_default_emotion.setCurrentIndex(list(emotions.keys()).index(default_emotion))

        self.spin_emotion_temp.setValue(cfg.get("emotion_temperature", 1.0))

        emotion_anims = cfg.get("emotion_animations", {})
        for emotion, combo in self.emotion_anim_combos.items():
            anim = emotion_anims.get(emotion, "")
            idx = combo.findData(anim)
            if idx >= 0:
                combo.setCurrentIndex(idx)

        proactive = cfg.get("proactive_chat", {})
        self.spin_proactive_interval.setValue(proactive.get("interval_seconds", 30))

        self.edit_music_dir.setText(cfg.get("music_dir", "data/music"))

        chat_display = cfg.get("chat_display", {}) or {}
        pet_cfg = chat_display.get("pet", {}) or {}
        user_cfg = chat_display.get("user", {}) or {}
        self.edit_pet_nickname.setText(pet_cfg.get("nickname", ""))
        self.edit_pet_avatar.setText(pet_cfg.get("avatar", ""))
        self.edit_user_nickname.setText(user_cfg.get("nickname", ""))
        self.edit_user_avatar.setText(user_cfg.get("avatar", ""))
        # 预览（setText 已触发 textChanged，这里再刷一次以覆盖空/存在判断）
        self._update_avatar_preview(self.edit_pet_avatar.text(), self.pet_avatar_preview)
        self._update_avatar_preview(self.edit_user_avatar.text(), self.user_avatar_preview)

        pet_talk = cfg.get("pet_talk", {})
        self.chk_pet_talk_enabled.setChecked(pet_talk.get("enabled", False))
        self.spin_pt_interval.setValue(pet_talk.get("interval_seconds", 30))
        self.spin_pt_max_replies.setValue(pet_talk.get("max_replies_per_cycle", 5))
        self.spin_pt_cooldown.setValue(pet_talk.get("reply_cooldown_seconds", 3))
        self.chk_pt_announce.setChecked(pet_talk.get("announce_takeover", True))
        self.chk_pt_auto_read.setChecked(pet_talk.get("auto_read", True))
        self.spin_pt_history.setValue(pet_talk.get("history_context", 12))
        self.chk_pt_reply_comments.setChecked(pet_talk.get("reply_comments", True))
        self.chk_pt_only_own.setChecked(pet_talk.get("only_own_videos", True))

        bili = cfg.get("bilibili", {})
        self.chk_bili_enabled.setChecked(bili.get("enabled", False))
        self.edit_bili_sessdata.setText(bili.get("sessdata", ""))
        self.edit_bili_jct.setText(bili.get("bili_jct", ""))
        self.spin_bili_interval.setValue(bili.get("interval_seconds", 20))

        persona = cfg.get("persona", {})
        self.edit_persona_name.setText(persona.get("name", ""))
        self.edit_persona_identity.setPlainText(persona.get("identity", ""))
        self.edit_persona_personality.setPlainText(persona.get("personality", ""))
        self.edit_persona_speech.setPlainText(persona.get("speech_style", ""))
        self.edit_persona_catchphrases.setText("，".join(persona.get("catchphrases", [])))
        self.edit_persona_thinking.setPlainText(persona.get("thinking_pattern", ""))
        self.edit_persona_attitude.setPlainText(persona.get("attitude", ""))
        self.edit_persona_taboos.setText(persona.get("taboos", ""))

    # ===== 从 UI 收集配置 =====
    def _collect_config(self) -> dict:
        cfg = json.loads(json.dumps(self.config))

        cfg["api_provider"] = self.edit_api_provider.text().strip()
        cfg["api_key"] = self.edit_api_key.text().strip()
        cfg["api_base_url"] = self.edit_api_base_url.text().strip()
        cfg["model"] = self.edit_model.text().strip()

        cfg["vision"] = {
            "api_key": self.edit_vision_api_key.text().strip(),
            "api_base_url": self.edit_vision_base_url.text().strip(),
            "model": self.edit_vision_model.text().strip(),
        }

        cfg["default_animation"] = self.combo_default_anim.currentData() or ""
        cfg["default_emotion"] = self.combo_default_emotion.currentData() or "开心"
        cfg["emotion_temperature"] = self.spin_emotion_temp.value()

        cfg["emotion_animations"] = {}
        for emotion, combo in self.emotion_anim_combos.items():
            cfg["emotion_animations"][emotion] = combo.currentData() or ""

        cfg["proactive_chat"] = {"interval_seconds": self.spin_proactive_interval.value()}
        cfg["music_dir"] = self.edit_music_dir.text().strip()

        cfg["chat_display"] = {
            "pet": {
                "nickname": self.edit_pet_nickname.text().strip(),
                "avatar": self.edit_pet_avatar.text().strip().replace("\\", "/"),
            },
            "user": {
                "nickname": self.edit_user_nickname.text().strip(),
                "avatar": self.edit_user_avatar.text().strip().replace("\\", "/"),
            },
        }

        cfg["pet_talk"] = {
            "enabled": self.chk_pet_talk_enabled.isChecked(),
            "interval_seconds": self.spin_pt_interval.value(),
            "max_replies_per_cycle": self.spin_pt_max_replies.value(),
            "reply_cooldown_seconds": self.spin_pt_cooldown.value(),
            "announce_takeover": self.chk_pt_announce.isChecked(),
            "auto_read": self.chk_pt_auto_read.isChecked(),
            "history_context": self.spin_pt_history.value(),
            "blacklist_uids": cfg.get("pet_talk", {}).get("blacklist_uids", []),
            "whitelist_uids": cfg.get("pet_talk", {}).get("whitelist_uids", []),
            "reply_comments": self.chk_pt_reply_comments.isChecked(),
            "comment_business_types": cfg.get("pet_talk", {}).get("comment_business_types", [1]),
            "max_comment_replies_per_cycle": cfg.get("pet_talk", {}).get("max_comment_replies_per_cycle", 3),
            "comment_cooldown_seconds": cfg.get("pet_talk", {}).get("comment_cooldown_seconds", 5),
            "comment_blacklist_uids": cfg.get("pet_talk", {}).get("comment_blacklist_uids", []),
            "only_own_videos": self.chk_pt_only_own.isChecked(),
        }

        cfg["bilibili"] = {
            "sessdata": self.edit_bili_sessdata.text().strip(),
            "bili_jct": self.edit_bili_jct.text().strip(),
            "interval_seconds": self.spin_bili_interval.value(),
            "enabled": self.chk_bili_enabled.isChecked(),
        }

        catchphrases = [s.strip() for s in self.edit_persona_catchphrases.text().replace("，", ",").split(",") if s.strip()]
        cfg["persona"] = {
            "name": self.edit_persona_name.text().strip(),
            "identity": self.edit_persona_identity.toPlainText().strip(),
            "personality": self.edit_persona_personality.toPlainText().strip(),
            "speech_style": self.edit_persona_speech.toPlainText().strip(),
            "catchphrases": catchphrases,
            "thinking_pattern": self.edit_persona_thinking.toPlainText().strip(),
            "attitude": self.edit_persona_attitude.toPlainText().strip(),
            "taboos": self.edit_persona_taboos.text().strip(),
        }

        return cfg

    # ===== 验证必填项 =====
    def _validate(self, cfg: dict) -> list:
        errors = []
        if not cfg.get("api_key"):
            errors.append("API Key 不能为空（AI 模型页）")
        if not cfg.get("model"):
            errors.append("模型名称不能为空（AI 模型页）")
        if not cfg.get("api_base_url"):
            errors.append("API Base URL 不能为空（AI 模型页）")
        if not cfg.get("default_animation"):
            errors.append("请选择默认动画（外观与动画页）")
        elif not os.path.isdir(os.path.join(PNG_FRAMES_DIR, cfg["default_animation"])):
            errors.append(f"默认动画目录不存在: {cfg['default_animation']}")
        if cfg.get("bilibili", {}).get("enabled") and not cfg.get("bilibili", {}).get("sessdata"):
            errors.append("启用了B站监控但未填写 SESSDATA（B站互动页）")
        return errors

    # ===== 事件处理 =====
    def _browse_dir(self, line_edit: QLineEdit):
        d = QFileDialog.getExistingDirectory(self, "选择目录", line_edit.text())
        if d:
            line_edit.setText(d)

    def _browse_image(self, line_edit: QLineEdit):
        start = line_edit.text().strip() or ""
        path, _ = QFileDialog.getOpenFileName(
            self, "选择头像图片", start,
            "图片文件 (*.png *.jpg *.jpeg *.bmp *.webp *.gif);;所有文件 (*.*)"
        )
        if not path:
            return
        # 项目内的图片转为相对路径，方便打包分发
        try:
            project_dir = os.path.dirname(os.path.abspath(__file__))
            rel = os.path.relpath(path, project_dir)
            if not rel.startswith(".."):
                path = rel.replace("\\", "/")
        except Exception:
            path = path.replace("\\", "/")
        line_edit.setText(path)

    def _update_avatar_preview(self, path: str, label: QLabel):
        path = (path or "").strip()
        if not path:
            label.setPixmap(QPixmap())
            label.setText("👤")
            return
        abs_path = path if os.path.isabs(path) else os.path.join(
            os.path.dirname(os.path.abspath(__file__)), path
        )
        if not os.path.exists(abs_path):
            label.setPixmap(QPixmap())
            label.setText("❓")
            return
        pix = QPixmap(abs_path)
        if pix.isNull():
            label.setPixmap(QPixmap())
            label.setText("❌")
            return
        side = min(pix.width(), pix.height())
        x = (pix.width() - side) // 2
        y = (pix.height() - side) // 2
        square = pix.copy(x, y, side, side).scaled(
            42, 42, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        label.setPixmap(square)

    def _on_reset(self):
        reply = QMessageBox.question(self, "确认", "确定要恢复所有配置为默认值吗？\n（不会立即保存，需点击保存按钮）")
        if reply == QMessageBox.Yes:
            self.config = json.loads(json.dumps(DEFAULT_CONFIG))
            self._load_config_to_ui()

    def _on_save_only(self):
        cfg = self._collect_config()
        errors = self._validate(cfg)
        if errors:
            QMessageBox.warning(self, "配置有误", "以下必填项未正确填写：\n\n" + "\n".join(f"• {e}" for e in errors))
            return
        save_config(cfg)
        self.config = cfg
        QMessageBox.information(self, "成功", "配置已保存到 config.json ✅")

    def _on_launch(self):
        cfg = self._collect_config()
        errors = self._validate(cfg)
        if errors:
            QMessageBox.warning(self, "配置有误", "以下必填项未正确填写：\n\n" + "\n".join(f"• {e}" for e in errors))
            return
        save_config(cfg)
        self.config = cfg

        logger = get_logger("launcher")
        logger.info("用户确认配置，正在启动桌宠...")

        import subprocess
        import tempfile

        self.btn_launch.setEnabled(False)
        self.btn_launch.setText("⏳ 正在启动...")

        error_log = os.path.join(tempfile.gettempdir(), "desktop_pet_startup_err.log")
        err_file = open(error_log, "w", encoding="utf-8")

        if getattr(sys, 'frozen', False):
            exe_path = sys.executable
            self._pet_proc = subprocess.Popen(
                [exe_path, "--run-pet"],
                cwd=os.path.dirname(exe_path),
                stdout=err_file,
                stderr=err_file,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
            )
        else:
            project_dir = os.path.dirname(os.path.abspath(__file__))
            self._pet_proc = subprocess.Popen(
                [sys.executable, "main.py"],
                cwd=project_dir,
                stdout=err_file,
                stderr=err_file,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
            )

        self._err_file_handle = err_file
        self._error_log_path = error_log

        from PySide6.QtCore import QTimer
        QTimer.singleShot(2500, self._check_pet_started)

    def _check_pet_started(self):
        logger = get_logger("launcher")
        proc = self._pet_proc

        if proc.poll() is not None:
            self._err_file_handle.close()
            error_msg = ""
            try:
                with open(self._error_log_path, "r", encoding="utf-8", errors="replace") as f:
                    error_msg = f.read().strip()
            except Exception:
                pass
            if not error_msg:
                crash_log = os.path.join(os.path.dirname(sys.executable) if getattr(sys, 'frozen', False)
                                         else os.path.dirname(os.path.abspath(__file__)),
                                         "logs", "pet_crash.log")
                try:
                    with open(crash_log, "r", encoding="utf-8", errors="replace") as f:
                        error_msg = f.read().strip()
                except Exception:
                    pass
            if not error_msg:
                log_file = os.path.join(os.path.dirname(sys.executable) if getattr(sys, 'frozen', False)
                                        else os.path.dirname(os.path.abspath(__file__)),
                                        "logs", "pet.log")
                try:
                    with open(log_file, "r", encoding="utf-8", errors="replace") as f:
                        lines = f.readlines()
                    error_msg = "".join(lines[-20:]).strip()
                except Exception:
                    pass
            error_msg = error_msg or "未知错误（无输出）"
            logger.error(f"桌宠启动失败（退出码 {proc.returncode}）:\n{error_msg}")
            QMessageBox.critical(self, "启动失败",
                                 f"桌宠进程启动后立即退出（代码 {proc.returncode}）：\n\n{error_msg[:800]}")
            self.btn_launch.setEnabled(True)
            self.btn_launch.setText("🚀 保存并启动桌宠")
            return

        logger.info("桌宠进程已确认启动，启动器退出")
        self._err_file_handle.close()
        self.close()


def main():
    if getattr(sys, 'frozen', False):
        os.chdir(os.path.dirname(sys.executable))

    if "--run-pet" in sys.argv:
        sys.argv.remove("--run-pet")
        try:
            from main import main as pet_main
            pet_main()
        except Exception as e:
            import traceback
            err_msg = traceback.format_exc()
            try:
                from core.logger import get_logger
                get_logger("launcher.pet").critical(f"桌宠进程启动异常:\n{err_msg}")
            except Exception:
                pass
            err_path = os.path.join(os.path.dirname(sys.executable) if getattr(sys, 'frozen', False)
                                    else os.path.dirname(os.path.abspath(__file__)),
                                    "logs", "pet_crash.log")
            os.makedirs(os.path.dirname(err_path), exist_ok=True)
            with open(err_path, "w", encoding="utf-8") as f:
                f.write(err_msg)
            sys.exit(1)
        return

    setup_logging()
    install_excepthook = __import__("core.logger", fromlist=["install_excepthook"]).install_excepthook
    install_excepthook()

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = LauncherWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()


