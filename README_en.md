[中文](README.md) | [English](README_en.md)

# 🐱 Xu's AI Desktop Pet

> An AI-powered desktop companion girl who lives on your screen — watching what you do, playing music, browsing Bilibili, and reacting emotionally to your interactions.

Built with **PySide6 (Qt6) + DeepSeek/OpenAI-compatible LLMs**, this desktop companion runs as animated sprite frames on your desktop. It integrates an **emotion system, AI conversation, proactive chat, music playback, Bilibili interaction, clipboard awareness, alarm reminders, and system monitoring** — all configurable through a graphical launcher.

---

## ✨ Core Features

### 🎭 Emotion × Animation System
- 9 built-in emotions: `Happy / Sad / Melancholy / Tsundere / Arrogant / Scared / Timid / Angry / Flirty`
- Each emotion can be bound to a dedicated animation directory (PNG frames / MP4 / WebM / GIF)
- AI **autonomously detects and triggers emotion switches** via `[EMOTION:xxx]` inline commands
- Configurable "Emotion Temperature" (0–2) controls how frequently the personality shifts

### 🤖 AI Conversation
- Compatible with **DeepSeek / OpenAI / Moonshot** — any OpenAI-protocol API
- Full **Persona** configuration: name, identity, personality, speaking style, catchphrases, thought patterns, attitude, taboos
- **Few-shot dialogue samples** (`data/dialogue_samples.jsonl`) train the AI on target speech patterns
- **BM25 RAG Knowledge Base** (`data/knowledge.txt`) for custom fact injection
- **Persistent chat history** (`data/chat_history.jsonl`) across sessions to avoid repetitive topics
- **Vision model (Qwen-VL)**: paste a screenshot and the pet can describe what it sees

### 💬 WeChat-Style Chat Window
- Frameless window + custom title bar + mouse drag
- **Left/Right bubbles**: user messages (green) on the right, pet messages (white) on the left
- **Avatars & nicknames** loaded from `config.json.chat_display`; local images auto-cropped to center
- System messages displayed centered
- Enter to send, Esc to close, accidental default-button prevention
- Bubble messages persisted to disk

### 📣 Proactive Chat & Floating Bubbles
- AI initiates conversation at configurable intervals
- **Up to 2 quick-reply options** per bubble for seamless interaction
- Triggered by: clipboard changes / new Bilibili interactions / alarm firing
- Strict rule: AI must not play music during proactive chat without explicit user request

### 🎵 Music Player
- Supports MP3 / WAV / OGG / FLAC; auto-scans `data/music/`
- **4 playback modes**: ▶ Single / 🔂 One-loop / 🔁 Sequential / 🎲 Shuffle
- AI can switch tracks, request songs, or adjust volume via `[MUSIC:...]` commands
- Playlist reorganized into **⏮ Previous · 🎵 Now Playing · ⏭ Next** three-section layout
- Currently playing track features a **sine-wave breathing animation** (red-orange-green gradient)
- Auto-detects track end via `poll_end()` (200 ms timer), continues per mode

### 📺 Bilibili Interaction Monitor
- Polls for: likes, coins, favorites, @mentions, DMs, comments
- **Pet Talk** mode: AI takes over comment-section replies with configurable blacklist, rate limits, and own-videos-only filters
- Auto-pauses requests when rate-limited to avoid account bans
- Pet proactively notifies you of new interactions via floating bubbles

### ⏰ Alarm
- Set alarms with natural language: "Wake me at 7:30" → AI outputs `[ALARM:set:07:30]`
- Fires a **highest-priority bubble** that suppresses all other notifications
- Supports "Remind me in N minutes" with automatic time conversion

### 📋 Clipboard Awareness
- Monitors system clipboard for changes
- Text → injected into proactive-chat context (AI references it naturally)
- Screenshots → sent to vision model for image-aware responses

### 🖥 System Monitoring
- Right-click to view CPU / Memory / GPU usage
- NVIDIA GPU temperature support (requires `pynvml`)

### 🛠 Graphical Launcher
- **Zero manual config editing**: `launcher.py` provides 5 tabs covering all settings:
  - 🤖 AI Model (API Key / Base URL / Model Name / Vision Model)
  - 🎨 Appearance & Animation (default animation, FPS, emotion-animation mapping, chat avatar/nickname)
  - 💬 Behavior (proactive-chat interval, music directory, full Pet Talk parameters)
  - 📺 Bilibili (SESSDATA, bili_jct, poll interval)
  - 🎭 Persona (8 character-setup fields)
- One-click save & launch
- Config validation, reset-to-defaults, and startup-failure diagnostics

---

## 🏗 Project Structure
```
├── launcher.py # Graphical config launcher (packaged entry point) ├── main.py # Desktop pet main entry ├── build.py # PyInstaller packaging script ├── gui-demo.py # Early prototype ├── config.json # Global configuration ├── requirements.txt # Dependencies │ ├── core/ # UI-free logic layer │ ├── ai_chat.py # AI chat / emotion / music / alarm command parsing │ ├── knowledge_base.py # BM25 RAG knowledge base │ ├── music_player.py # Music player (with playback modes) │ ├── bilibili_monitor.py # Bilibili API monitor │ └── logger.py # Unified logging (with excepthook) │ ├── ui/ # Qt UI layer │ ├── desktop_pet.py # Pet body, animation, context menu, system integration │ ├── chat_dialog.py # WeChat-style chat window │ ├── music_control.py # Playlist panel │ ├── speech_bubble.py # Proactive-chat floating bubble │ └── video_processor.py # MP4/WebM frame decoding (ffmpeg pipe) │ ├── data/ │ ├── music/ # Music library (~110 tracks) │ ├── avatars/ # Chat avatar images │ ├── knowledge.txt # RAG knowledge source │ ├── dialogue_samples.jsonl # Few-shot samples │ └── chat_history.jsonl # Persistent chat history │ ├── appendix/ │ └── png_frames/ # Emotion animation directories (PNG frames each) │ ├── scripts/ # Asset processing tools (cutout, batch, etc.) ├── tool/ # Utility scripts (GIF resize, etc.) ├── logs/ # Runtime logs └── build_dist/ # Packaging output (staging / work / output)
```
---

## 🚀 Quick Start

### 1. Prerequisites

| Requirement | Details |
|-------------|---------|
| Python | 3.12.14 (development & testing environment) |
| OS | Windows 10 / 11 |
| GPU | NVIDIA required if you need GPU monitoring (temperature, usage) |
| ffmpeg | Must be on system PATH (for MP4/WebM playback) |

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```
### 3. Configure

- **GUI**: Run `launcher.py` → fill API Key / select default animation → Save & Launch
- **Manual**: Edit `config.json` directly

### 4. Run
```bash
python launcher.py # Launch via graphical launcher python main.py # Run pet directly
```

### 5. First Run Checklist

- [ ] Place animation frames in `appendix/png_frames/<animation_name>/`
- [ ] Place music files in `data/music/`
- [ ] Place avatar images in `data/avatars/` and select them in the launcher
- [ ] For Bilibili features, obtain `SESSDATA` and `bili_jct` via browser DevTools (F12)

---

## ⚙️ Configuration Reference

Key fields in `config.json`:

| Field | Description |
|-------|-------------|
| `api_provider / api_key / api_base_url / model` | Main conversation model |
| `vision.*` | Vision model (image-aware chat) |
| `default_animation / fps` | Idle animation and frame rate |
| `emotions / emotion_animations` | Emotion definitions and animation mappings |
| `emotion_temperature` | AI emotion-shift sensitivity (0–2) |
| `persona.*` | 8 persona fields |
| `proactive_chat.interval_seconds` | Proactive-chat interval (0 = disabled) |
| `music_dir` | Music library directory |
| `chat_display.pet / user` | Chat window nicknames and avatars |
| `bilibili.*` | Bilibili credentials and toggles |
| `pet_talk.*` | Bilibili comment-section AI takeover strategy |

---

## 📦 Packaging & Release

Use `build.py` in the project root (PyInstaller-based):

| Purpose | Command |
|---------|---------|
| **Standard build (recommended, directory mode)** | `python build.py` |
| **Exclude music (smaller size)** | `python build.py --no-music` |
| **Single-file exe (slower startup)** | `python build.py --onefile` |
| Show help | `python build.py -h` |

**Output location**: `build_dist/output/DesktopPet/` (directory mode) or `build_dist/output/DesktopPet.exe` (single-file mode).

**What the build script does**:
1. Copies source code (`launcher.py`, `main.py`, `core/`, `ui/`)
2. Copies assets (`appendix/png_frames/`, `data/music/`, `data/avatars/`, `dialogue_samples.jsonl`, `knowledge.txt`)
3. **Auto-strips sensitive fields**: `api_key` / `SESSDATA` / `bili_jct` / `chat_history.jsonl`
4. Generates `.spec` and invokes PyInstaller
5. Outputs to `build_dist/output/`

**Dual-process architecture**: The packaged exe supports a `--run-pet` argument. The launcher spawns the pet process via `subprocess.Popen([exe_path, "--run-pet"], ...)`, compatible with both source-run and packaged modes.

---

## 🧠 AI Command Protocol

The pet communicates with the AI layer through **bracket commands appended to responses** (invisible to users):

| Command | Effect |
|---------|--------|
| `[EMOTION:开心]` | Switch emotion (value is the emotion key in config) |
| `[MUSIC:play]` / `[MUSIC:play:3]` / `[MUSIC:play:SongName]` | Play music (index or name) |
| `[MUSIC:next]` / `[MUSIC:prev]` / `[MUSIC:pause]` / `[MUSIC:stop]` | Playback control |
| `[MUSIC:shuffle]` / `[MUSIC:volume:80]` | Shuffle / Volume (0–100) |
| `[ALARM:set:07:30]` / `[ALARM:cancel]` | Set / cancel alarm |
| `[OPT:option text]` | Quick-reply button in proactive-chat bubbles |

> **Note**: Emotion keys in commands use the values defined in `config.json.emotions` (Chinese by default). The program layer includes **fallback logic**: if the user clearly asks to skip a track but the AI forgets to emit the command, the system forces `next` to maintain UX.

---

## 🩺 Troubleshooting

| Symptom | Solution |
|---------|----------|
| Pet crashes on startup | Check `logs/pet_crash.log` or `logs/pet.log`; the launcher shows the last 20 lines |
| Avatar not showing | Verify path in `config.json` → `chat_display.*.avatar`; missing files fall back to emoji |
| Bilibili unresponsive | Confirm `SESSDATA` is set; error `-509` triggers a 60s rate-limit pause |
| Animation stuttering | Right-click pet → lower FPS; reduce concurrent PySide timers |
| Music won't switch | Ensure mode is not "Single"; verify `pygame` is installed |

---

## 📜 License & Acknowledgments

This project is for **personal learning and entertainment** purposes only.

The character design is inspired by *Onimai: I'm Now Your Sister!* (お兄ちゃんはおしまい！) by Bonbori (ぼんぼり). All AI capabilities are provided by third-party LLM APIs — please comply with each provider's terms of service.

---

<p align="center">💜 Let AI truly live on your desktop</p>
