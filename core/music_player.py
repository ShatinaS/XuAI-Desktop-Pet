import os
import pygame
from typing import List, Optional
import random


class MusicPlayer:
    # 播放模式常量
    MODE_SINGLE = "single"
    MODE_SINGLE_LOOP = "single_loop"
    MODE_ORDER_LOOP = "order_loop"
    MODE_RANDOM = "random"

    MODE_LABELS = {
        MODE_SINGLE: "▶ 单曲播放",
        MODE_SINGLE_LOOP: "🔂 单曲循环",
        MODE_ORDER_LOOP: "🔁 顺序循环",
        MODE_RANDOM: "🎲 随机播放",
    }

    def __init__(self, music_dir: str = "data/music"):
        self.music_dir = music_dir
        self.playlist: List[str] = []
        self.current_index = 0
        self.previous_index = -1
        self.is_playing = False
        self.is_paused = False
        self.volume = 0.5
        self.play_mode = self.MODE_ORDER_LOOP
        self._was_busy = False
        self.playlist_version = 0

        pygame.mixer.init()
        pygame.mixer.music.set_volume(self.volume)

        self.scan_music_files()

    def scan_music_files(self):
        if not os.path.exists(self.music_dir):
            os.makedirs(self.music_dir, exist_ok=True)
            self.playlist_version += 1
            return

        supported_formats = ('.mp3', '.wav', '.ogg', '.flac')
        self.playlist = []

        for root, _, files in os.walk(self.music_dir):
            for file in files:
                if file.lower().endswith(supported_formats):
                    self.playlist.append(os.path.join(root, file))

        self.playlist.sort()
        self.playlist_version += 1

    def play(self, index: Optional[int] = None, song_name: Optional[str] = None):
        if not self.playlist:
            return False

        if song_name:
            matched = None
            for i, path in enumerate(self.playlist):
                if song_name.lower() in os.path.basename(path).lower():
                    matched = i
                    break
            if matched is None:
                return False
            if matched != self.current_index:
                self.previous_index = self.current_index
            index = matched

        if index is not None:
            if index != self.current_index:
                self.previous_index = self.current_index
            self.current_index = index
        elif self.is_paused:
            pygame.mixer.music.unpause()
            self.is_playing = True
            self.is_paused = False
            return True

        if 0 <= self.current_index < len(self.playlist):
            try:
                pygame.mixer.music.stop()
                pygame.mixer.music.load(self.playlist[self.current_index])
                pygame.mixer.music.play()
                self.is_playing = True
                self.is_paused = False
                self._was_busy = True
                return True
            except Exception as e:
                print(f"播放失败: {e}")
                return False
        return False

    def pause(self):
        if self.is_playing and not self.is_paused:
            pygame.mixer.music.pause()
            self.is_paused = True

    def stop(self):
        pygame.mixer.music.stop()
        self.is_playing = False
        self.is_paused = False

    def next(self):
        if not self.playlist:
            return
        self.previous_index = self.current_index
        self.current_index = (self.current_index + 1) % len(self.playlist)
        self.play(index=self.current_index)

    def previous(self):
        if not self.playlist:
            return
        self.previous_index = self.current_index
        self.current_index = (self.current_index - 1) % len(self.playlist)
        self.play(index=self.current_index)

    def set_volume(self, volume: float):
        self.volume = max(0.0, min(1.0, volume))
        pygame.mixer.music.set_volume(self.volume)

    def shuffle(self):
        # 记录打乱前正在播放的那首（用路径锚定，因为下标会失效）
        old_path = None
        if 0 <= self.current_index < len(self.playlist):
            old_path = self.playlist[self.current_index]

        random.shuffle(self.playlist)

        # 打乱后按路径重新定位"上一曲"
        if old_path is not None and old_path in self.playlist:
            prev_pos = self.playlist.index(old_path)
            # 如果旧歌恰好被随机到新位置 0（即与新 current 重合），不视为上一曲
            self.previous_index = prev_pos if prev_pos != 0 else -1
        else:
            self.previous_index = -1

        self.current_index = 0
        self.playlist_version += 1
        if self.is_playing:
            self.play(index=self.current_index)

    def play_random(self):
        if not self.playlist:
            return False
        new_idx = random.randint(0, len(self.playlist) - 1)
        if new_idx != self.current_index:
            self.previous_index = self.current_index
        self.current_index = new_idx
        return self.play(index=self.current_index)

    def get_previous_index(self) -> int:
        if 0 <= self.previous_index < len(self.playlist):
            return self.previous_index
        return -1

    def get_next_index(self) -> int:
        if not self.playlist:
            return -1
        if self.play_mode == self.MODE_SINGLE:
            return -1
        if self.play_mode == self.MODE_SINGLE_LOOP:
            return self.current_index
        if self.play_mode == self.MODE_ORDER_LOOP:
            return (self.current_index + 1) % len(self.playlist)
        return -1

    def get_current_music_name(self) -> str:
        if not self.playlist or self.current_index >= len(self.playlist):
            return "无音乐"
        return os.path.basename(self.playlist[self.current_index])

    def get_playlist(self) -> List[str]:
        return [os.path.basename(m) for m in self.playlist]

    def get_playlist_with_paths(self) -> List[dict]:
        return [{"name": os.path.basename(m), "path": m, "index": i} for i, m in enumerate(self.playlist)]

    def is_playing_music(self) -> bool:
        return self.is_playing and not self.is_paused

    def get_music_info(self) -> str:
        if not self.playlist:
            return f"音乐目录：{self.music_dir}\n该目录下没有音乐文件"

        info = f"音乐目录：{self.music_dir}\n"
        info += f"共有 {len(self.playlist)} 首歌曲：\n"
        for i, song in enumerate(self.playlist, 1):
            info += f"{i}. {os.path.basename(song)}\n"
        return info

    # ========== 播放模式 ==========

    def set_play_mode(self, mode: str) -> bool:
        if mode in self.MODE_LABELS:
            self.play_mode = mode
            return True
        return False

    def get_play_mode(self) -> str:
        return self.play_mode

    def get_play_mode_label(self) -> str:
        return self.MODE_LABELS.get(self.play_mode, "未知")

    def poll_end(self) -> bool:
        """由外部定时器周期调用，检测当前曲目是否自然播完。
        返回 True 表示本次调用触发了 on_song_finished。"""
        if not self.is_playing or self.is_paused:
            self._was_busy = False
            return False
        try:
            busy = pygame.mixer.music.get_busy()
        except Exception:
            return False
        ended = self._was_busy and not busy
        self._was_busy = busy
        if ended:
            self.on_song_finished()
            return True
        return False

    def on_song_finished(self):
        """根据当前播放模式决定下一步动作"""
        if not self.playlist:
            return
        if self.play_mode == self.MODE_SINGLE:
            self.stop()
        elif self.play_mode == self.MODE_SINGLE_LOOP:
            self.play(index=self.current_index)
        elif self.play_mode == self.MODE_ORDER_LOOP:
            self.next()
        elif self.play_mode == self.MODE_RANDOM:
            self.play_random()
