import math
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout,
                                QPushButton, QLabel, QSlider, QListWidget,
                                QListWidgetItem,
                                QGroupBox, QFileDialog, QComboBox)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont
from core.music_player import MusicPlayer


class MusicControl(QWidget):
    def __init__(self, music_player: MusicPlayer, parent=None):
        super().__init__(parent)
        self.music_player = music_player

        self.setWindowTitle("音乐播放器")
        self.resize(500, 700)

        self._state_key = None
        self._breathe_phase = 0.0
        self._role_names = ["▶ 单曲播放", "🔂 单曲循环", "🔁 顺序循环", "🎲 随机播放"]
        self._mode_values = [
            MusicPlayer.MODE_SINGLE,
            MusicPlayer.MODE_SINGLE_LOOP,
            MusicPlayer.MODE_ORDER_LOOP,
            MusicPlayer.MODE_RANDOM,
        ]

        self.init_ui()

        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self.update_ui)
        self.update_timer.start(500)

        # 呼吸动画定时器（约 12.5 fps）
        self._breathe_timer = QTimer(self)
        self._breathe_timer.timeout.connect(self._breathe_tick)
        self._breathe_timer.start(80)

    def init_ui(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        folder_group = QGroupBox("📁 音乐目录")
        folder_layout = QHBoxLayout()
        self.folder_label = QLabel(self.music_player.music_dir)
        self.folder_label.setWordWrap(True)
        folder_btn = QPushButton("选择目录")
        folder_btn.setFixedWidth(80)
        folder_btn.clicked.connect(self.select_music_folder)
        folder_layout.addWidget(self.folder_label, 1)
        folder_layout.addWidget(folder_btn)
        folder_group.setLayout(folder_layout)

        now_playing_group = QGroupBox("🎵 正在播放")
        now_playing_layout = QVBoxLayout()
        self.song_label = QLabel("无音乐")
        self.song_label.setAlignment(Qt.AlignCenter)
        self.song_label.setStyleSheet("QLabel { font-size: 16px; font-weight: bold; padding: 8px; }")
        self.song_label.setWordWrap(True)
        self.status_label = QLabel("未播放")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("QLabel { color: #666; }")
        now_playing_layout.addWidget(self.song_label)
        now_playing_layout.addWidget(self.status_label)
        now_playing_group.setLayout(now_playing_layout)

        # ========== 播放模式 ==========
        mode_group = QGroupBox("🔄 播放模式")
        mode_layout = QHBoxLayout()
        mode_caption = QLabel("模式：")
        self._mode_values = [
            MusicPlayer.MODE_SINGLE,
            MusicPlayer.MODE_SINGLE_LOOP,
            MusicPlayer.MODE_ORDER_LOOP,
            MusicPlayer.MODE_RANDOM,
        ]
        self._mode_names = [MusicPlayer.MODE_LABELS[m] for m in self._mode_values]
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(self._mode_names)
        try:
            self.mode_combo.setCurrentIndex(self._mode_values.index(self.music_player.get_play_mode()))
        except ValueError:
            self.mode_combo.setCurrentIndex(self._mode_values.index(MusicPlayer.MODE_ORDER_LOOP))
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        mode_layout.addWidget(mode_caption)
        mode_layout.addWidget(self.mode_combo, 1)
        mode_group.setLayout(mode_layout)

        control_group = QGroupBox("⏯ 播放控制")
        control_layout = QVBoxLayout()

        row1 = QHBoxLayout()
        prev_btn = QPushButton("⏮ 上一首")
        prev_btn.clicked.connect(self.music_player.previous)
        self.play_pause_btn = QPushButton("▶ 播放")
        self.play_pause_btn.setFixedWidth(90)
        self.play_pause_btn.clicked.connect(self.toggle_play_pause)
        next_btn = QPushButton("下一首 ⏭")
        next_btn.clicked.connect(self.music_player.next)
        row1.addWidget(prev_btn, 1)
        row1.addWidget(self.play_pause_btn)
        row1.addWidget(next_btn, 1)

        row2 = QHBoxLayout()
        stop_btn = QPushButton("⏹ 停止")
        stop_btn.clicked.connect(self.music_player.stop)
        shuffle_btn = QPushButton("🔀 随机")
        shuffle_btn.clicked.connect(self.on_shuffle_clicked)
        refresh_btn = QPushButton("🔄 刷新")
        refresh_btn.clicked.connect(lambda: self.refresh_playlist(rescan=True))
        row2.addWidget(stop_btn, 1)
        row2.addWidget(shuffle_btn, 1)
        row2.addWidget(refresh_btn, 1)

        control_layout.addLayout(row1)
        control_layout.addLayout(row2)
        control_group.setLayout(control_layout)

        volume_group = QGroupBox("🔊 音量")
        volume_layout = QHBoxLayout()
        volume_down_btn = QPushButton("🔉")
        volume_down_btn.clicked.connect(lambda: self.adjust_volume(-10))
        volume_down_btn.setFixedSize(36, 36)
        self.volume_slider = QSlider(Qt.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(50)
        self.volume_slider.valueChanged.connect(self.change_volume)
        self.volume_label = QLabel("50%")
        self.volume_label.setFixedWidth(40)
        self.volume_label.setAlignment(Qt.AlignCenter)
        volume_up_btn = QPushButton("🔊")
        volume_up_btn.clicked.connect(lambda: self.adjust_volume(10))
        volume_up_btn.setFixedSize(36, 36)
        volume_layout.addWidget(volume_down_btn)
        volume_layout.addWidget(self.volume_slider, 1)
        volume_layout.addWidget(self.volume_label)
        volume_layout.addWidget(volume_up_btn)
        volume_group.setLayout(volume_layout)

        self.playlist_group = QGroupBox("📋 播放列表（⏮ 上一首 · 🎵 正在播放 · ⏭ 下一首）")
        playlist_layout = QVBoxLayout()
        self.playlist_widget = QListWidget()
        self.playlist_widget.itemDoubleClicked.connect(self.play_selected)
        self.playlist_count_label = QLabel("共 0 首")
        self.playlist_count_label.setAlignment(Qt.AlignCenter)
        playlist_layout.addWidget(self.playlist_widget, 1)
        playlist_layout.addWidget(self.playlist_count_label)
        self.playlist_group.setLayout(playlist_layout)

        layout.addWidget(folder_group)
        layout.addWidget(now_playing_group)
        layout.addWidget(mode_group)
        layout.addWidget(control_group)
        layout.addWidget(volume_group)
        layout.addWidget(self.playlist_group, 1)

        self.setLayout(layout)
        self.refresh_playlist()

    def toggle_play_pause(self):
        if self.music_player.is_playing_music():
            self.music_player.pause()
        else:
            self.music_player.play()
        self.update_ui()

    def change_volume(self, value):
        self.music_player.set_volume(value / 100.0)
        self.volume_label.setText(f"{value}%")

    def adjust_volume(self, delta):
        new_volume = self.volume_slider.value() + delta
        self.volume_slider.setValue(new_volume)

    def _on_mode_changed(self, idx: int):
        if 0 <= idx < len(self._mode_values):
            self.music_player.set_play_mode(self._mode_values[idx])
            self._state_key = None
            self.refresh_playlist(rescan=False)

    def play_selected(self, item):
        idx = item.data(Qt.UserRole)
        if idx is not None:
            self.music_player.play(index=idx)
        self.update_ui()

    def refresh_playlist(self, rescan: bool = True):
        if rescan:
            self.music_player.scan_music_files()
        self.playlist_widget.clear()
        full = self.music_player.get_playlist_with_paths()
        n = len(full)
        cur = self.music_player.current_index if n else -1
        prev = self.music_player.get_previous_index()
        nxt = self.music_player.get_next_index()

        # current 优先占位；prev/next 若与 current 或彼此重合则退化隐藏
        prev_valid = prev if (0 <= prev < n and prev != cur) else None
        next_valid = nxt if (0 <= nxt < n and nxt != cur and nxt != prev_valid) else None
        cur_valid = cur if 0 <= cur < n else None

        priority = []
        seen = set()
        if prev_valid is not None:
            priority.append((prev_valid, "prev"))
            seen.add(prev_valid)
        if cur_valid is not None:
            priority.append((cur_valid, "current"))
            seen.add(cur_valid)
        if next_valid is not None:
            priority.append((next_valid, "next"))
            seen.add(next_valid)

        others = [(i, "normal") for i in range(n) if i not in seen]
        ordered = priority + others

        prefix_map = {"prev": "⏮ ", "current": "🎵 ", "next": "⏭ ", "normal": "    "}
        for idx, role in ordered:
            name = full[idx]["name"]
            item = QListWidgetItem(prefix_map[role] + name)
            item.setData(Qt.UserRole, idx)
            item.setData(Qt.UserRole + 1, role)
            self.playlist_widget.addItem(item)

        self.playlist_count_label.setText(f"共 {n} 首")
        self._apply_item_colors()

    def _apply_item_colors(self):
        playing = self.music_player.is_playing and not self.music_player.is_paused
        if playing:
            b = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(self._breathe_phase * 2 * math.pi))
        else:
            b = 0.6
        for i in range(self.playlist_widget.count()):
            item = self.playlist_widget.item(i)
            role = item.data(Qt.UserRole + 1)
            font = QFont()
            if role == "current":
                r = int(180 + 60 * (1 - b))
                g = int(90 + 130 * b)
                bl = int(30 + 50 * (1 - b))
                item.setForeground(QColor(r, g, bl))
                font.setBold(True)
                font.setPointSize(11)
            elif role == "prev":
                gray = int(120 + 60 * b)
                item.setForeground(QColor(gray, gray, gray))
                font.setItalic(True)
                font.setPointSize(10)
            elif role == "next":
                blue = int(160 + 70 * b)
                item.setForeground(QColor(60, 130, blue))
                font.setPointSize(10)
            else:
                item.setForeground(QColor(70, 70, 70))
                font.setPointSize(10)
            item.setFont(font)

    def _breathe_tick(self):
        self._breathe_phase = (self._breathe_phase + 0.06) % 1.0
        self._apply_item_colors()

    def on_shuffle_clicked(self):
        self.music_player.shuffle()
        self._state_key = None
        self.refresh_playlist(rescan=False)
        self._append_status_hint("🔀 已重新打乱歌单")

    def _append_status_hint(self, msg: str):
        # 复用状态标签短暂显示，1.5 秒后由 update_timer 覆盖
        self.status_label.setText(msg)

    def update_ui(self):
        self.song_label.setText(self.music_player.get_current_music_name())

        key = (
            self.music_player.current_index,
            self.music_player.get_previous_index(),
            self.music_player.get_next_index(),
            self.music_player.play_mode,
            len(self.music_player.playlist),
            self.music_player.playlist_version,
        )
        if key != self._state_key:
            self._state_key = key
            self.refresh_playlist(rescan=False)

        if self.music_player.is_playing_music():
            self.status_label.setText("▶ 正在播放")
            self.play_pause_btn.setText("⏸ 暂停")
        elif self.music_player.is_paused:
            self.status_label.setText("⏸ 已暂停")
            self.play_pause_btn.setText("▶ 继续")
        else:
            self.status_label.setText("⏹ 未播放")
            self.play_pause_btn.setText("▶ 播放")

    def select_music_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "选择音乐文件夹", self.music_player.music_dir)
        if folder:
            self.music_player.music_dir = folder
            self.music_player.scan_music_files()
            self.folder_label.setText(folder)
            self.refresh_playlist(rescan=True)
