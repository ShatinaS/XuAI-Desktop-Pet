import os
import sys
import json
import tempfile
from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication
from ui.desktop_pet import DesktopPet
from core.logger import setup_logging, get_logger, install_excepthook

_instance_lock = None


def get_base_dir() -> str:
    """获取应用程序基础目录，兼容 PyInstaller 打包和源码运行"""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


class SequenceData:
    def __init__(self, animations: dict, default_name: str, type: str = "png"):
        self.type = type
        self.animations = {}
        for name, files in animations.items():
            valid = sorted(os.path.abspath(f) for f in files if os.path.exists(f))
            if valid:
                self.animations[name] = valid

        if default_name not in self.animations and self.animations:
            default_name = next(iter(self.animations))
        self.default_name = default_name
        self.files = self.animations.get(default_name, [])


def load_png_animations(base_dir: str) -> dict:
    """扫描 base_dir，每个子目录作为一套动画，返回 {动画名: [帧文件列表]}"""
    animations = {}
    if not os.path.isdir(base_dir):
        return animations
    for name in os.listdir(base_dir):
        sub = os.path.join(base_dir, name)
        if not os.path.isdir(sub):
            continue
        frames = [
            os.path.join(sub, f) for f in os.listdir(sub)
            if f.lower().endswith('.png')
        ]
        if frames:
            animations[name] = sorted(frames)
    return animations


def main():
    global _instance_lock

    base_dir = get_base_dir()
    os.chdir(base_dir)

    setup_logging()
    install_excepthook()
    logger = get_logger("main")

    app = QApplication(sys.argv)

    _instance_lock = QLockFile(os.path.join(tempfile.gettempdir(), "xuai_desktop_pet.lock"))
    _instance_lock.setStaleLockTime(0)
    if not _instance_lock.tryLock(100):
        logger.warning("桌宠已经在运行了，请勿重复启动！")
        return

    try:
        config_path = os.path.join(base_dir, "config.json")
        if not os.path.exists(config_path):
            logger.error(f"配置文件 {config_path} 不存在，请先通过启动器创建配置文件！")
            return

        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)

        png_dir = os.path.join(base_dir, "appendix", "png_frames")
        animations = load_png_animations(png_dir)
        if not animations:
            logger.error(f"未找到 PNG 序列帧！目录: {png_dir}")
            return

        default_name = config.get("default_animation", "")
        sequence_data = SequenceData(animations, default_name, "png")
        logger.info(f"已加载动画: {list(animations.keys())}，常态动画: {sequence_data.default_name}")

        pet = DesktopPet(sequence_data, config_path)
        pet.show()

        sys.exit(app.exec())

    except Exception as e:
        logger.exception(f"启动失败：{e}")


if __name__ == '__main__':
    main()
