[中文](README.md) | [English](README_en.md)

# 🐱 Xu的AI桌宠 (Xu's AI Desktop Pet)

> 一只住在桌面上、能陪你看屏幕、放歌、刷 B 站、被你调教情绪的 AI 少女桌宠。

基于 **PySide6 (Qt6) + DeepSeek/OpenAI 兼容大模型**构建的桌面伴侣程序。以动画序列帧的形式常驻桌面，融合**情感系统、AI 对话、主动搭话、音乐播放、B 站互动、剪贴板感知、闹钟提醒、系统监控**等能力，配套图形化启动器一键配置发布。

---

## ✨ 核心特性

### 🎭 情感 × 动画系统
- 内置 9 种情感：`开心 / 悲伤 / 忧郁 / 傲娇 / 狂傲 / 恐惧 / 懦弱 / 愤怒 / 色情`
- 每种情感可绑定专属动画目录（PNG 序列帧 / MP4 / WebM / GIF）
- AI 根据对话内容**自主判断并调用情感切换指令** `[EMOTION:xxx]`
- 支持"情感温度"（0~2），控制人格变化频率

### 🤖 AI 对话
- 兼容 **DeepSeek / OpenAI / Moonshot** 等任意 OpenAI 协议 API
- **人设 (Persona)** 完整配置：名字、身份、性格、说话风格、口头禅、思维方式、态度、禁忌
- **Few-shot 对话样本** (`data/dialogue_samples.jsonl`) 让 AI 学习目标人物说话方式
- **BM25 RAG 知识库** (`data/knowledge.txt`) 支持自定义事实注入
- **对话历史持久化** (`data/chat_history.jsonl`)，跨会话回溯，避免重复话题
- **视觉模型（Qwen-VL）**：剪贴板截图直接扔给桌宠就能看图说话

### 💬 微信风格聊天窗
- 无边框 + 自定义标题栏 + 鼠标拖拽
- **左右气泡**：用户右侧绿、桌宠左侧白
- **头像 + 昵称**从 `config.json.chat_display` 读取，支持本地图片自动中心裁剪
- 系统提示消息居中显示
- Enter 发送、Esc 关闭、防误触默认按钮
- 支持气泡消息同步落盘

### 📣 主动搭话 & 悬浮气泡
- 定时（可配置间隔）AI 主动开口说话
- **最多 2 个快捷回复选项**，用户点击继续对话
- 剪贴板内容变化 / B 站新互动 / 闹钟到点均可触发即时搭话
- 严格规则：AI 不得在主动搭话时私放音乐（需用户明示）

### 🎵 音乐播放器
- 支持 MP3 / WAV / OGG / FLAC，自动扫描 `data/music/`
- **4 种播放模式**：▶ 单曲播放 / 🔂 单曲循环 / 🔁 顺序循环 / 🎲 随机播放
- AI 可通过 `[MUSIC:...]` 指令直接切歌、点歌、调音量
- 播放列表按 **⏮ 上一首 · 🎵 正在播放 · ⏭ 下一首** 三段式重排
- 正在播放曲目**正弦曲线呼吸动画**（红橙绿渐变）
- 播完自动 `poll_end()` 检测（200ms 定时器），按模式续播

### 📺 B 站互动监控
- 轮询点赞、投币、收藏、@、私信、评论
- **Pet Talk** 模式：AI 接管评论区自动回复，可配置黑名单、频率限制、仅自己视频等
- 触发频率限制时自动暂停请求，避免封号
- 有新互动时桌宠会主动弹气泡告诉你

### ⏰ 闹钟
- 用自然语言设置："7 点半叫我起床" → AI 输出 `[ALARM:set:07:30]`
- 到点弹出**最高优先级气泡**，抑制其他一切气泡
- 支持"N 分钟后提醒我"自动换算

### 📋 剪贴板感知
- 监听系统剪贴板变化
- 文字 → 融入主动搭话上下文（AI 自然引用）
- 截图 → 交给视觉模型识图后回应

### 🖥 系统监控
- 右键查看 CPU / 内存 / GPU 使用率
- 如需读取系统显卡信息（温度、使用率），需要 NVIDIA 显卡

### 🛠 图形化启动器
- **零配置文件手写**：`launcher.py` 提供 5 个 Tab 覆盖所有配置：
  - 🤖 AI 模型（API Key / Base URL / 模型名 / 视觉模型）
  - 🎨 外观与动画（默认动画、帧率、情感动画映射、聊天昵称头像）
  - 💬 行为设置（搭话间隔、音乐目录、Pet Talk 全套参数）
  - 📺 B 站互动（SESSDATA、bili_jct、轮询间隔）
  - 🎭 人设配置（8 项 Persona 字段）
- 一键保存并启动桌宠
- 支持配置校验、恢复默认、启动失败诊断

---

## 🏗 项目结构

桌宠/ ├── launcher.py # 图形化配置启动器（打包主入口） ├── main.py # 桌宠主程序入口 ├── build.py # PyInstaller 打包脚本 ├── gui-demo.py # 早期原型 ├── config.json # 全局配置 ├── requirements.txt # 依赖清单 │ ├── core/ # 无 UI 的核心逻辑层 │ ├── ai_chat.py # AI 对话 / 情感 / 音乐 / 闹钟指令解析 │ ├── knowledge_base.py # BM25 RAG 知识库 │ ├── music_player.py # 音乐播放器（含播放模式） │ ├── bilibili_monitor.py # B 站 API 监控 │ └── logger.py # 统一日志（含 excepthook） │ ├── ui/ # Qt 界面层 │ ├── desktop_pet.py # 桌宠本体、动画、右键菜单、系统集成 │ ├── chat_dialog.py # 微信风格聊天窗 │ ├── music_control.py # 播放列表面板 │ ├── speech_bubble.py # 主动搭话悬浮气泡 │ └── video_processor.py # MP4/WebM 帧解码（ffmpeg 管道） │ ├── data/ │ ├── music/ # 音乐曲库（约 110 首） │ ├── avatars/ # 聊天头像图片 │ ├── knowledge.txt # RAG 知识源 │ ├── dialogue_samples.jsonl # Few-shot 样本 │ └── chat_history.jsonl # 对话历史持久化 │ ├── appendix/ │ └── png_frames/ # 各情感动画目录（每目录若干 PNG） │ ├── scripts/ # 素材处理脚本（抠图、批处理等） ├── tool/ # 辅助小工具（GIF 缩放等） ├── logs/ # 运行日志 └── build_dist/ # 打包输出（staging / work / output）

---

## 🚀 快速开始

### 1. 环境准备

- **Python 3.12.14**（开发与测试环境）
- **Windows 10 / 11**
- 推荐 NVIDIA GPU（用于系统监控）
- 系统需可访问 `ffmpeg`（MP4/WebM 播放）

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

### 3. 配置

- **图形化**：双击 `launcher.py` → 填 API Key / 选默认动画 / 保存并启动
- **手动**：直接编辑 `config.json`

### 4. 运行

```bash
python launcher.py # 通过启动器进入
python main.py # 直接跑桌宠主程序
```
  
### 5. 首次运行注意

- 把动画帧图放到 `appendix/png_frames/<动画名>/`
- 把音乐放到 `data/music/`
- 把头像放到 `data/avatars/`，并在启动器"💬 聊天显示"里选上
- B 站互动需要浏览器 F12 拿到 `SESSDATA` 和 `bili_jct`

---

## ⚙️ 配置说明

`config.json` 主要节：

| 字段 | 说明 |
|------|------|
| `api_provider / api_key / api_base_url / model` | 主对话模型 |
| `vision.*` | 视觉模型（识图对话） |
| `default_animation / fps` | 常态桌宠动画与帧率 |
| `emotions / emotion_animations` | 情感定义与动画映射 |
| `emotion_temperature` | AI 情感变化敏感度（0~2） |
| `persona.*` | 8 项人设字段 |
| `proactive_chat.interval_seconds` | 主动搭话间隔（0=关闭） |
| `music_dir` | 曲库目录 |
| `chat_display.pet / user` | 聊天窗昵称、头像 |
| `bilibili.*` | B 站监控凭据与开关 |
| `pet_talk.*` | B 站评论区 AI 接管策略 |

---

## 📦 打包发布

使用根目录下的 `build.py`（基于 PyInstaller）：

| 用途 | 命令 |
|------|------|
| **标准打包（推荐，目录模式）** | `python build.py` |
| **不含音乐（减小体积）** | `python build.py --no-music` |
| **单文件 exe（启动慢）** | `python build.py --onefile` |
| 查看帮助 | `python build.py -h` |

**产物位置**：`build_dist/output/桌宠/`（目录模式）或 `build_dist/output/桌宠.exe`（单文件模式）。

**打包脚本做的事**：
1. 拷贝源码 (`launcher.py`, `main.py`, `core/`, `ui/`)
2. 拷贝素材 (`appendix/png_frames/`, `data/music/`, `data/avatars/`, `dialogue_samples.jsonl`, `knowledge.txt`)
3. **自动清除敏感字段**：`api_key` / `SESSDATA` / `bili_jct` / `chat_history.jsonl`
4. 生成 `.spec` 并调用 PyInstaller
5. 输出到 `build_dist/output/`

**双进程架构**：打包后的 exe 支持 `--run-pet` 参数，启动器通过 `subprocess.Popen([exe_path, "--run-pet"], ...)` 拉起桌宠主进程，兼容源码 / 打包两种模式。

---

## 🧠 AI 指令协议

桌宠与 AI 之间通过**回复末尾方括号指令**通信，用户不可见：

| 指令 | 作用 |
|------|------|
| `[EMOTION:开心]` | 切换情感 |
| `[MUSIC:play]` / `[MUSIC:play:3]` / `[MUSIC:play:歌名]` | 播放 |
| `[MUSIC:next]` / `[MUSIC:prev]` / `[MUSIC:pause]` / `[MUSIC:stop]` | 播放控制 |
| `[MUSIC:shuffle]` / `[MUSIC:volume:80]` | 随机 / 音量 |
| `[ALARM:set:07:30]` / `[ALARM:cancel]` | 闹钟 |
| `[OPT:选项文字]` | 主动搭话气泡的快捷回复按钮 |

程序层有**兜底逻辑**：用户明显要求换歌但 AI 忘记输出指令时，强制 `next` 保证体验。

---

## 🩺 故障排查

- **桌宠启动后立即闪退**：查看 `logs/pet_crash.log` 或 `logs/pet.log`；启动器会弹窗显示最后 20 行日志。
- **头像不生效**：确认 `config.json.chat_display.*.avatar` 路径存在；文件缺失会自动降级为 emoji。
- **B 站互动没反应**：检查 `SESSDATA` 是否填写；触发过 `-509` 会被限流 60 秒。
- **动画卡顿**：右键桌宠 → 降低帧率；避免同时运行过多 PySide 定时器。
- **音乐切歌不生效**：检查播放模式是否为"单曲播放"（播完会停）；确保 `pygame` 已正确安装。

---

## 📜 许可与致谢

本项目为个人学习与娱乐用途。角色形象「绪山真寻」出自《お兄ちゃんはおしまい！》（于日本 Boocha 原作）。所有 AI 能力由第三方大模型 API 提供，请遵守各 API 服务商条款。

---

<p align="center">💜 让 AI 真正住进你的桌面</p>

