"""
清除项目中所有敏感信息的独立脚本。

清理范围：
  1. config.json 中的敏感字段：api_key / vision.api_key / bilibili.sessdata / bilibili.bili_jct
  2. 数据库/聊天记录：data/chat_history.jsonl
  3. 日志：logs/ 下所有 .log / .crash.log 文件
  4. 音乐：data/music/ 下所有音频文件

不会清理：appendix/（动画素材）、data/avatars/（头像）、data/knowledge.txt（知识库）、data/dialogue_samples.jsonl（人设样本）

用法：
    python scripts/clean_project.py          # 交互确认后执行
    python scripts/clean_project.py --yes     # 跳过确认直接执行
    python scripts/clean_project.py --keep-music  # 保留音乐，只清理其余敏感信息
"""

import json
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config.json"
DATA_DIR = PROJECT_ROOT / "data"
LOGS_DIR = PROJECT_ROOT / "logs"
MUSIC_DIR = DATA_DIR / "music"

SENSITIVE_FILE_EXTS = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".MP3", ".WAV", ".OGG", ".FLAC", ".aac", ".wma"}


def confirm(prompt: str, skip: bool) -> bool:
    if skip:
        return True
    return input(f"{prompt} [y/N]: ").strip().lower() == "y"


def clean_config():
    if not CONFIG_PATH.exists():
        print("  ! config.json 不存在，跳过")
        return
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    cfg["api_key"] = ""
    if isinstance(cfg.get("vision"), dict):
        cfg["vision"]["api_key"] = ""
    if isinstance(cfg.get("bilibili"), dict):
        cfg["bilibili"]["sessdata"] = ""
        cfg["bilibili"]["bili_jct"] = ""
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    print("  ✓ config.json (api_key / vision.api_key / SESSDATA / bili_jct 已清空)")


def clean_database():
    chat_history = DATA_DIR / "chat_history.jsonl"
    if chat_history.exists():
        chat_history.write_text("", encoding="utf-8")
        print("  ✓ data/chat_history.jsonl (已清空)")
    else:
        print("  - data/chat_history.jsonl 不存在，跳过")

def clean_logs():
    if not LOGS_DIR.exists():
        print("  - logs/ 不存在，跳过")
        return
    count = 0
    for f in LOGS_DIR.glob("*.log"):
        f.unlink()
        count += 1
    print(f"  ✓ logs/ 已删除 {count} 个日志文件")


def clean_music():
    if not MUSIC_DIR.exists():
        print("  - data/music/ 不存在，跳过")
        return
    count = 0
    for f in MUSIC_DIR.iterdir():
        if f.is_file() and f.suffix.lower() in {e.lower() for e in SENSITIVE_FILE_EXTS}:
            f.unlink()
            count += 1
    print(f"  ✓ data/music/ 已删除 {count} 个音频文件")


def main():
    args = sys.argv[1:]
    skip_confirm = "--yes" in args or "-y" in args
    keep_music = "--keep-music" in args

    print("=" * 50)
    print("Xu的AI桌宠 —— 敏感信息清理脚本")
    print("=" * 50)
    print(f"项目根目录: {PROJECT_ROOT}")
    print("将清理: config.json 敏感字段 / 聊天记录 / 日志" + ("" if keep_music else " / 音乐"))
    print("不会清理: appendix/ 动画素材、data/avatars/ 头像、data/knowledge.txt 知识库、data/dialogue_samples.jsonl")
    print("=" * 50)

    if not confirm("确认执行清理操作？此操作不可撤销", skip_confirm):
        print("已取消，未做任何修改。")
        return

    print("\n[1/4] 清理 config.json ...")
    clean_config()

    print("\n[2/4] 清理数据库/聊天记录 ...")
    clean_database()

    print("\n[3/4] 清理日志 ...")
    clean_logs()

    print("\n[4/4] 清理音乐 ...")
    if keep_music:
        print("  - 已指定 --keep-music，跳过音乐清理")
    else:
        clean_music()

    print("\n全部清理完成。")


if __name__ == "__main__":
    main()
