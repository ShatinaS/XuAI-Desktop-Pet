"""
桌宠打包脚本
用法: python build.py [--no-music] [--onefile]

功能:
  1. 创建纯净的构建目录（清除所有敏感数据）
  2. 保留动画素材和可选的音乐文件
  3. 使用 PyInstaller 打包为 exe

选项:
  --no-music    不打包音乐文件（减小体积，用户可自行放入）
  --onefile     打包为单个 exe（启动慢，不推荐；默认为目录模式）
"""
import os
import sys
import json
import shutil
import subprocess
import argparse
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.resolve()
BUILD_DIR = PROJECT_ROOT / "build_dist"
STAGING_DIR = BUILD_DIR / "staging"
OUTPUT_DIR = BUILD_DIR / "output"

SENSITIVE_CONFIG_KEYS = {
    "api_key": "",
    "vision": {"api_key": "", "api_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-vl-plus"},
    "bilibili": {"sessdata": "", "bili_jct": "", "interval_seconds": 20, "enabled": False},
    "pet_talk": {
        "enabled": False, "interval_seconds": 30, "max_replies_per_cycle": 5,
        "reply_cooldown_seconds": 3, "announce_takeover": True, "auto_read": True,
        "history_context": 12, "blacklist_uids": [], "whitelist_uids": [],
        "reply_comments": True, "comment_business_types": [1],
        "max_comment_replies_per_cycle": 3, "comment_cooldown_seconds": 5,
        "comment_blacklist_uids": [], "only_own_videos": True
    },
}

SOURCE_FILES = [
    "launcher.py",
    "main.py",
    "requirements.txt",
]

SOURCE_DIRS = [
    "core",
    "ui",
]

ASSET_DIRS = [
    "appendix/png_frames",
]


def clean_dir(path: Path):
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def copy_source_files():
    print("[1/6] 复制源代码文件...")
    for f in SOURCE_FILES:
        src = PROJECT_ROOT / f
        if src.exists():
            shutil.copy2(src, STAGING_DIR / f)
            print(f"  ✓ {f}")
        else:
            print(f"  ✗ 缺失: {f}")

    for d in SOURCE_DIRS:
        src = PROJECT_ROOT / d
        dst = STAGING_DIR / d
        if src.exists():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            print(f"  ✓ {d}/")


def copy_assets(include_music: bool):
    print("[2/6] 复制素材文件...")
    for d in ASSET_DIRS:
        src = PROJECT_ROOT / d
        dst = STAGING_DIR / d
        if src.exists():
            shutil.copytree(src, dst)
            file_count = sum(1 for _ in dst.rglob("*") if _.is_file())
            print(f"  ✓ {d}/ ({file_count} 个文件)")

    data_dir = STAGING_DIR / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    # 复制聊天头像资源（config.json 里 chat_display 引用的实际图片）
    src_avatars = PROJECT_ROOT / "data" / "avatars"
    dst_avatars = data_dir / "avatars"
    if src_avatars.exists():
        shutil.copytree(src_avatars, dst_avatars)
        file_count = sum(1 for _ in dst_avatars.rglob("*") if _.is_file())
        print(f"  ✓ data/avatars/ ({file_count} 个文件)")
    else:
        dst_avatars.mkdir(parents=True, exist_ok=True)
        print("  ✓ data/avatars/ (空目录，用户可自行放入)")

    if include_music:
        src_music = PROJECT_ROOT / "data" / "music"
        dst_music = data_dir / "music"
        if src_music.exists():
            print("  复制音乐文件（可能需要较长时间）...")
            shutil.copytree(src_music, dst_music)
            file_count = sum(1 for _ in dst_music.rglob("*") if _.is_file())
            print(f"  ✓ data/music/ ({file_count} 个文件)")
    else:
        (data_dir / "music").mkdir(exist_ok=True)
        (data_dir / "music" / "在此放入音乐文件.txt").write_text(
            "将 .mp3/.wav/.ogg/.flac 文件放入此目录即可被桌宠识别播放。",
            encoding="utf-8"
        )
        print("  ✓ data/music/ (空目录，用户自行放入)")

    (data_dir / "chat_history.jsonl").write_text("", encoding="utf-8")
    print("  ✓ data/chat_history.jsonl (已清空)")

    src_samples = PROJECT_ROOT / "data" / "dialogue_samples.jsonl"
    if src_samples.exists():
        shutil.copy2(src_samples, data_dir / "dialogue_samples.jsonl")
        print("  ✓ data/dialogue_samples.jsonl")

    src_knowledge = PROJECT_ROOT / "data" / "knowledge.txt"
    if src_knowledge.exists():
        shutil.copy2(src_knowledge, data_dir / "knowledge.txt")
        print("  ✓ data/knowledge.txt")


def generate_clean_config():
    print("[3/6] 生成纯净配置文件（已清除敏感数据）...")
    src_config = PROJECT_ROOT / "config.json"
    if src_config.exists():
        with open(src_config, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    else:
        cfg = {}

    cfg["api_key"] = ""
    cfg["api_provider"] = cfg.get("api_provider", "deepseek")
    cfg["api_base_url"] = cfg.get("api_base_url", "https://api.deepseek.com")
    cfg["model"] = cfg.get("model", "deepseek-chat")

    if "vision" in cfg:
        cfg["vision"]["api_key"] = ""
    else:
        cfg["vision"] = {"api_key": "", "api_base_url": "", "model": ""}

    if "bilibili" in cfg:
        cfg["bilibili"]["sessdata"] = ""
        cfg["bilibili"]["bili_jct"] = ""
        cfg["bilibili"]["enabled"] = False

    if "pet_talk" in cfg:
        cfg["pet_talk"]["enabled"] = False
        cfg["pet_talk"]["blacklist_uids"] = []
        cfg["pet_talk"]["whitelist_uids"] = []

    # 对外发布时重置聊天显示为默认值，保留字段结构但清空个性化内容
    cfg["chat_display"] = {
        "pet": {"nickname": "真寻", "avatar": "data/avatars/pet.png"},
        "user": {"nickname": "用户", "avatar": "data/avatars/user.png"},
    }

    with open(STAGING_DIR / "config.json", "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    print("  ✓ config.json (API Key/SESSDATA/聊天记录/聊天昵称已清除)")


def create_logs_dir():
    logs_dir = STAGING_DIR / "logs"
    logs_dir.mkdir(exist_ok=True)
    (logs_dir / ".gitkeep").write_text("")
    print("  ✓ logs/ (空目录)")


def generate_spec_file(onefile: bool):
    print("[4/6] 生成 PyInstaller spec 文件...")

    hidden_imports = [
        "PySide6.QtCore",
        "PySide6.QtGui",
        "PySide6.QtWidgets",
        "openai",
        "pygame",
        "psutil",
        "requests",
        "tiktoken",
        "PIL",
        "numpy",
        "cv2",
    ]

    datas = [
        ("appendix/png_frames", "appendix/png_frames"),
        ("data", "data"),
        ("config.json", "."),
    ]

    if onefile:
        mode = "onefile"
        spec_content = f"""# -*- mode: python ; coding: utf-8 -*-
# 桌宠打包配置 - 单文件模式（启动较慢）

block_cipher = None

a = Analysis(
    ['launcher.py'],
    pathex=[],
    binaries=[],
    datas={datas!r},
    hiddenimports={hidden_imports!r},
    hookspath=[],
    hooksconfig={{}},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='桌宠',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)
"""
    else:
        mode = "onedir"
        spec_content = f"""# -*- mode: python ; coding: utf-8 -*-
# 桌宠打包配置 - 目录模式（推荐，启动快）

block_cipher = None

a = Analysis(
    ['launcher.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports={hidden_imports!r},
    hookspath=[],
    hooksconfig={{}},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='桌宠',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='桌宠',
)
"""

    spec_path = STAGING_DIR / "desktop_pet.spec"
    spec_path.write_text(spec_content, encoding="utf-8")
    print(f"  ✓ desktop_pet.spec ({mode} 模式)")
    return spec_path


def run_pyinstaller(spec_path: Path, onefile: bool):
    print("[5/6] 执行 PyInstaller 打包（请耐心等待）...")
    cmd = [
        sys.executable, "-m", "PyInstaller",
        str(spec_path),
        "--distpath", str(OUTPUT_DIR),
        "--workpath", str(BUILD_DIR / "work"),
        "--noconfirm",
        "--clean",
    ]
    print(f"  命令: {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=str(STAGING_DIR))
    if result.returncode != 0:
        print("\n  ✗ PyInstaller 打包失败！请检查上方错误信息。")
        sys.exit(1)
    print("  ✓ 打包完成")


def finalize_output(onefile: bool):
    print("[6/6] 整理输出目录...")

    if onefile:
        exe_path = OUTPUT_DIR / "桌宠.exe"
        if exe_path.exists():
            print(f"\n{'='*60}")
            print(f"  🎉 打包成功！")
            print(f"  输出文件: {exe_path}")
            print(f"  文件大小: {exe_path.stat().st_size / 1024 / 1024:.1f} MB")
            print(f"{'='*60}")
    else:
        dist_dir = OUTPUT_DIR / "桌宠"
        if dist_dir.exists():
            assets_src = STAGING_DIR / "appendix"
            assets_dst = dist_dir / "appendix"
            if assets_src.exists() and not assets_dst.exists():
                shutil.copytree(assets_src, assets_dst)
                print("  ✓ 复制动画素材到输出目录")

            data_src = STAGING_DIR / "data"
            data_dst = dist_dir / "data"
            if data_src.exists() and not data_dst.exists():
                shutil.copytree(data_src, data_dst)
                print("  ✓ 复制数据文件到输出目录")

            config_src = STAGING_DIR / "config.json"
            config_dst = dist_dir / "config.json"
            if config_src.exists() and not config_dst.exists():
                shutil.copy2(config_src, config_dst)
                print("  ✓ 复制配置文件到输出目录")

            (dist_dir / "logs").mkdir(exist_ok=True)

            total_size = sum(f.stat().st_size for f in dist_dir.rglob("*") if f.is_file())
            print(f"\n{'='*60}")
            print(f"  🎉 打包成功！")
            print(f"  输出目录: {dist_dir}")
            print(f"  总大小:   {total_size / 1024 / 1024:.1f} MB")
            print(f"  启动方式: 双击 桌宠.exe 或 dist/桌宠/桌宠.exe")
            print(f"{'='*60}")
            print(f"\n  ⚠️  首次运行需在启动器中填写 API Key 等必填配置")
        else:
            print("  ✗ 输出目录不存在，打包可能失败")


def main():
    parser = argparse.ArgumentParser(description="桌宠打包脚本")
    parser.add_argument("--no-music", action="store_true", help="不打包音乐文件（减小体积）")
    parser.add_argument("--onefile", action="store_true", help="打包为单个 exe（不推荐）")
    args = parser.parse_args()

    print(f"""
╔══════════════════════════════════════════════════╗
║         🐱 桌宠打包工具 v1.0                    ║
╠══════════════════════════════════════════════════╣
║  模式: {'单文件 (onefile)' if args.onefile else '目录 (onedir) - 推荐':<38}║
║  音乐: {'不包含' if args.no_music else '包含':<40}║
║  敏感数据: 将全部清除                           ║
╚══════════════════════════════════════════════════╝
""")

    # 检查 PyInstaller
    try:
        subprocess.run([sys.executable, "-m", "PyInstaller", "--version"],
                       capture_output=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("  ⚠ 未检测到 PyInstaller，正在安装...")
        subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller"], check=True)
        print("  ✓ PyInstaller 安装完成\n")

    clean_dir(BUILD_DIR)
    clean_dir(STAGING_DIR)
    clean_dir(OUTPUT_DIR)

    copy_source_files()
    copy_assets(include_music=not args.no_music)
    generate_clean_config()
    create_logs_dir()
    spec_path = generate_spec_file(onefile=args.onefile)
    run_pyinstaller(spec_path, onefile=args.onefile)
    finalize_output(onefile=args.onefile)


if __name__ == "__main__":
    main()
