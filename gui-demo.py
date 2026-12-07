import os
import platform
import sys
import threading
from PySide6.QtCore import Qt, QTimer, QPoint
from PySide6.QtGui import QPixmap, QMovie, QAction
from PySide6.QtWidgets import QApplication, QWidget, QLabel, QMenu, QDialog, QVBoxLayout
from typing import Literal
from pathlib import Path
import psutil

try:
    import pynvml

    pynvml.nvmlInit()
    handle = pynvml.nvmlDeviceGetHandleByIndex(0)

except ImportError:
    print("pynvml 未安装，无法监控 GPU 信息。")
    handle = None

SHOW_TYPES = ["image", "gif"]
ALLOW_RIGHT_CHANGES = ["gif"]
LITER_TYPES = Literal["image", "gif"]


class SequenceData():
    def __init__(self, files, type: LITER_TYPES = "image", imageTimerMS=100) -> None:
        self.files = []
        self.type = type
        self.imageTimerMS = imageTimerMS

        if len(files) == 0:
            raise Exception("未提供媒体素材。")
        if type == "image":
            ext_needs = [".png", ".jpg", ".jpeg"]
        elif type == "gif":
            ext_needs = [".gif"]
        else:
            raise Exception(f"意料之外的错误-异常类型检测：{type}")

        for f in files:
            if not os.path.exists(f):
                raise Exception(f"资源:【{f}】 不存在。")
            if Path(f).suffix.lower() not in ext_needs:
                raise Exception(f"文件后缀检测不通过（{ext_needs}）：{f}")
            abs_path = os.path.abspath(f)
            self.files.append(abs_path)


class InfoDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("系统信息")
        layout = QVBoxLayout()
        self.info_label = QLabel(self)
        layout.addWidget(self.info_label)
        self.setLayout(layout)


class DesktopPet(QWidget):
    def __init__(self, sequenceData: SequenceData):
        super().__init__()
        self.sequenceData = sequenceData
        self.current_frame = 0
        self.videoIndex = 0
        self.maxVideoIndex = len(sequenceData.files) - 1
        self.pet_images = []
        self.movie = None
        self.label = QLabel(self)
        self.init()

    def init(self):
        # 設定無窗、釘選在畫面上
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        # 设置
        if self.sequenceData.type == "image":
            for f in self.sequenceData.files:
                self.pet_images.append(QPixmap(f))
            self.label.setPixmap(self.pet_images[self.current_frame])
            self.label.resize(self.pet_images[self.current_frame].size())

            # 切換图片
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.updateAnimation)
            self.timer.start(self.sequenceData.imageTimerMS)
        elif self.sequenceData.type in ["gif"]:
            print(self.sequenceData.files[0])
            self.movie = QMovie(self.sequenceData.files[0])
            self.label.setMovie(self.movie)
            self.movie.start()
            self.movie.frameChanged.connect(self.resizeToMovie)

        # 拖拉用的位置
        self.drag_position = QPoint()

    def resizeToMovie(self):
        self.label.resize(self.movie.currentPixmap().size())
        self.resize(self.movie.currentPixmap().size())

    def updateAnimation(self):
        if self.sequenceData.type == "image":
            self.current_frame = (self.current_frame + 1) % len(self.sequenceData.files)
            self.label.setPixmap(self.pet_images[self.current_frame])
            self.label.resize(self.pet_images[self.current_frame].size())

    def videoUpdateAnimation(self):
        nextVideoIndex = self.videoIndex + 1
        if nextVideoIndex > self.maxVideoIndex:
            nextVideoIndex = 0

        self.movie = QMovie(self.sequenceData.files[nextVideoIndex])
        self.label.setMovie(self.movie)
        self.movie.start()
        self.movie.frameChanged.connect(self.resizeToMovie)

        self.videoIndex = nextVideoIndex

    # # 右键菜单
    # def contextMenuEvent(self, event):
    #     # 创建一个右键菜单
    #     menu = QMenu(self)
    #
    #     # 创建菜单项
    #     action1 = QAction('选项1', self)
    #     action2 = QAction('选项2', self)
    #
    #     # 为菜单项绑定槽函数
    #     action1.triggered.connect(self.action1_triggered)
    #     action2.triggered.connect(self.action2_triggered)
    #
    #     # 将菜单项添加到菜单中
    #     menu.addAction(action1)
    #     menu.addAction(action2)
    #
    #     # 在鼠标右键点击的位置显示菜单
    #     menu.exec(event.globalPos())
    #
    # def action1_triggered(self):
    #     print('选项1被点击')
    #
    # def action2_triggered(self):
    #     print('选项2被点击')

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        elif event.button() == Qt.RightButton:
            if self.sequenceData.type in ALLOW_RIGHT_CHANGES:
                self.videoUpdateAnimation()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_position)

    def get_system_info(self):
        # 获取CPU名称
        cpu_name = platform.processor()
        # 获取内存信息
        memory_total = round(psutil.virtual_memory().total / (1024 ** 3), 2)

        # 获取 CPU 使用率
        cpu_percent = psutil.cpu_percent(interval=0.5)
        # 获取内存使用率
        memory_percent = psutil.virtual_memory().percent
        try:
            # 获取 GPU 使用率和温度
            if handle:
                gpu_utilization = pynvml.nvmlDeviceGetUtilizationRates(handle).gpu
                # 获取GPU名称
                gpu_name = pynvml.nvmlDeviceGetName(handle)
                gpu_temp = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
            else:
                gpu_utilization = "N/A"
                gpu_temp = "N/A"
        except Exception as e:
            gpu_utilization = "N/A"
            gpu_temp = "N/A"
            gpu_name = "N/A"
            print(e)

        return cpu_name, cpu_percent, memory_total, memory_percent, gpu_name, gpu_utilization, gpu_temp

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.RightButton:
            a = threading.Thread(target=self.create_cmsg_window)
            a.start()

    def create_cmsg_window(self):
        # 获取 CPU 使用率
        cpu_percent = psutil.cpu_percent(interval=1)

        # 获取 GPU 信息（假设只有一个 NVIDIA GPU）
        try:
            cpu_name, cpu_percent, memory_total, memory_percent, gpu_name, gpu_utilization, gpu_temp = self.get_system_info()
        except Exception as e:
            cpu_name = "N/A"
            gpu_utilization = "N/A"
            gpu_temp = "N/A"
            memory_total = "N/A"
            memory_percent = "N/A"

        # 创建并显示新的对话框
        info_text = f"CPU 名称: {cpu_name}\nCPU 使用率: {cpu_percent}%\n\n内存使用情况：{memory_total}GB|{memory_percent}%\n\nGPU 名称: {gpu_name}\nGPU 使用率: {gpu_utilization}%\nGPU 温度: {gpu_temp}°C"
        dialog = InfoDialog(self)
        dialog.info_label.setText(info_text)
        dialog.exec()


if __name__ == '__main__':
    app = QApplication(sys.argv)

    try:
        gifs = []
        for root, dirs, files in os.walk('appendix/gifs'):
            gifs = [os.path.join(root, file) for file in files]
        sequenceData = SequenceData(gifs, "gif")

        pet = DesktopPet(sequenceData)
        pet.show()
        sys.exit(app.exec())
    except Exception as e:
        print(e)
