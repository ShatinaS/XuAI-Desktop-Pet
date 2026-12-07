import os
import sys
import logging
import logging.handlers


def _get_app_root() -> str:
    """获取应用根目录，兼容 PyInstaller 打包和源码运行"""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


_ROOT = _get_app_root()
LOG_DIR = os.path.join(_ROOT, "logs")
LOG_FILE = os.path.join(LOG_DIR, "pet.log")

_configured = False


class _TeeStream:
    """把写入 stdout/stderr 的内容按行同时转发到日志文件。

    这样项目中大量已存在的 print() 调试输出无需改动即可落盘，方便排错。
    """

    def __init__(self, stream, logger: logging.Logger, level: int):
        self.stream = stream
        self.logger = logger
        self.level = level
        self._buffer = ""

    def write(self, text):
        if self.stream is not None:
            try:
                self.stream.write(text)
            except Exception:
                pass
        self._buffer += text
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            line = line.rstrip("\r")
            if line.strip():
                self.logger.log(self.level, line)

    def flush(self):
        if self.stream is not None:
            try:
                self.stream.flush()
            except Exception:
                pass

    def isatty(self):
        return False


def setup_logging(level=logging.INFO, capture_stdout=True) -> logging.Logger:
    """初始化全局日志系统，重复调用安全。"""
    global _configured
    logger = logging.getLogger("desktop_pet")
    if _configured:
        return logger

    os.makedirs(LOG_DIR, exist_ok=True)

    fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(funcName)s:%(lineno)d | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    file_handler = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)

    console_stream = sys.__stdout__ or sys.stdout
    if console_stream is not None:
        console_handler = logging.StreamHandler(console_stream)
        console_handler.setFormatter(fmt)
        root.addHandler(console_handler)

    logger.info("=" * 60)
    logger.info(f"桌宠启动，日志文件: {LOG_FILE}")

    if capture_stdout:
        sys.stdout = _TeeStream(sys.__stdout__ or sys.stdout, logger, logging.INFO)
        sys.stderr = _TeeStream(sys.__stderr__ or sys.stderr, logger, logging.ERROR)

    _configured = True
    return logger


def get_logger(name: str) -> logging.Logger:
    """获取命名 logger，未初始化时自动完成全局配置。"""
    if not _configured:
        setup_logging()
    return logging.getLogger(name)


def install_excepthook():
    """安装全局异常钩子，把未捕获异常写入日志（GUI 崩溃排错的关键）。"""
    logger = get_logger("desktop_pet.uncaught")

    def hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            logger.info("收到 KeyboardInterrupt，程序退出")
            return
        logger.critical("未捕获异常:", exc_info=(exc_type, exc_value, exc_tb))

    sys.excepthook = hook
