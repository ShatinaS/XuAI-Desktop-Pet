import os
import sys
import cv2
import shutil
import subprocess
import numpy as np
from pathlib import Path
from typing import Optional
from PIL import Image

from PySide6.QtCore import Qt, QThread, Signal, QMimeData
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QPixmap
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QWidget,
    QLabel, QPushButton, QSpinBox, QComboBox, QFileDialog,
    QProgressBar, QTextEdit, QGroupBox, QFormLayout, QLineEdit
)


class WatermarkRemovalWorker(QThread):
    """去水印工作线程"""
    progress = Signal(int)
    finished = Signal(bool, str)
    log = Signal(str)
    
    def __init__(self, input_path: str, output_path: str, x: int, y: int, 
                 width: int, height: int, method: str = 'ffmpeg'):
        super().__init__()
        self.input_path = input_path
        self.output_path = output_path
        self.x = x
        self.y = y
        self.width = width
        self.height = height
        self.method = method
        self._is_running = True
    
    def stop(self):
        self._is_running = False
    
    def run(self):
        try:
            self.log.emit(f"开始处理: {self.input_path}")
            
            if self.method == 'ffmpeg':
                self._run_ffmpeg()
            else:
                self._run_opencv()
                
        except Exception as e:
            self.finished.emit(False, str(e))
    
    def _run_ffmpeg(self):
        cmd = [
            'ffmpeg',
            '-i', self.input_path,
            '-vf', f'delogo=x={self.x}:y={self.y}:w={self.width}:h={self.height}',
            '-c:a', 'copy',
            '-y',
            self.output_path
        ]
        
        self.log.emit("使用FFmpeg去水印...")
        result = subprocess.run(cmd, capture_output=True, text=True, 
                               encoding='utf-8', errors='ignore')
        
        if result.returncode == 0:
            self.progress.emit(100)
            self.finished.emit(True, self.output_path)
        else:
            self.finished.emit(False, result.stderr)
    
    def _run_opencv(self):
        cap = cv2.VideoCapture(self.input_path)
        if not cap.isOpened():
            self.finished.emit(False, f"无法打开视频: {self.input_path}")
            return
        
        fps = int(cap.get(cv2.CAP_PROP_FPS))
        frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        frame_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        out = cv2.VideoWriter(self.output_path, fourcc, fps, (frame_width, frame_height))
        
        mask = np.zeros((frame_height, frame_width), dtype=np.uint8)
        mask[self.y:self.y+self.height, self.x:self.x+self.width] = 255
        
        self.log.emit(f"使用OpenCV去水印，共 {total_frames} 帧...")
        frame_count = 0
        
        while self._is_running:
            ret, frame = cap.read()
            if not ret:
                break
            
            frame_count += 1
            repaired = cv2.inpaint(frame, mask, inpaintRadius=3, flags=cv2.INPAINT_NS)
            out.write(repaired)
            
            if frame_count % 5 == 0:
                percent = frame_count * 100 // total_frames
                self.progress.emit(percent)
        
        cap.release()
        out.release()
        
        if self._is_running:
            self.finished.emit(True, self.output_path)
        else:
            self.finished.emit(False, "用户取消")


class CutoutWorker(QThread):
    """人物抠图工作线程"""
    progress = Signal(int)
    finished = Signal(bool, str)
    log = Signal(str)
    
    def __init__(self, input_path: str, output_path: str, 
                 model: str = 'isnet-anime', output_format: str = 'webm'):
        super().__init__()
        self.input_path = input_path
        self.output_path = output_path
        self.model = model
        self.output_format = output_format
        self._is_running = True
    
    def stop(self):
        self._is_running = False
    
    def run(self):
        try:
            from rembg import remove, new_session
            
            self.log.emit(f"开始抠图: {self.input_path}")
            self.log.emit(f"使用模型: {self.model}")
            
            cap = cv2.VideoCapture(self.input_path)
            if not cap.isOpened():
                self.finished.emit(False, f"无法打开视频: {self.input_path}")
                return
            
            fps = int(cap.get(cv2.CAP_PROP_FPS)) or 30
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            
            output_dir = Path(self.output_path).parent
            temp_dir = output_dir / "temp_frames"
            temp_dir.mkdir(parents=True, exist_ok=True)
            
            self.log.emit("正在加载模型...")
            session = new_session(self.model)
            
            self.log.emit(f"开始处理，共 {total_frames} 帧...")
            frame_count = 0
            
            while self._is_running:
                ret, frame = cap.read()
                if not ret:
                    break
                
                frame_count += 1
                
                rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                pil_frame = Image.fromarray(rgb_frame)
                result = remove(pil_frame, session=session)
                result_array = np.array(result)
                bgra_frame = cv2.cvtColor(result_array, cv2.COLOR_RGBA2BGRA)
                
                frame_path = temp_dir / f"frame_{frame_count:06d}.png"
                success, encoded = cv2.imencode('.png', bgra_frame)
                if success:
                    encoded.tofile(str(frame_path))
                
                if frame_count % 5 == 0:
                    percent = frame_count * 100 // total_frames
                    self.progress.emit(percent)
            
            cap.release()
            
            if not self._is_running:
                shutil.rmtree(temp_dir, ignore_errors=True)
                self.finished.emit(False, "用户取消")
                return
            
            self.log.emit("正在合成视频...")
            self.progress.emit(95)
            
            if self.output_format == 'webm':
                cmd = [
                    'ffmpeg', '-framerate', str(fps),
                    '-start_number', '1',
                    '-i', str(temp_dir / 'frame_%06d.png'),
                    '-c:v', 'libvpx-vp9', '-pix_fmt', 'yuva420p',
                    '-b:v', '2M', '-auto-alt-ref', '0',
                    '-y', self.output_path
                ]
            else:
                cmd = [
                    'ffmpeg', '-framerate', str(fps),
                    '-start_number', '1',
                    '-i', str(temp_dir / 'frame_%06d.png'),
                    '-c:v', 'prores_ks', '-profile:v', '4444',
                    '-pix_fmt', 'yuva444p10le',
                    '-y', self.output_path
                ]
            
            subprocess.run(cmd, check=True, capture_output=True, text=True,
                          encoding='utf-8', errors='ignore')
            
            shutil.rmtree(temp_dir, ignore_errors=True)
            self.progress.emit(100)
            self.finished.emit(True, self.output_path)
            
        except ImportError:
            self.finished.emit(False, "缺少 rembg 库，请安装: pip install rembg onnxruntime")
        except Exception as e:
            self.finished.emit(False, str(e))


class VideoProcessorDialog(QDialog):
    """视频处理对话框"""
    
    def __init__(self, parent=None, initial_file: Optional[str] = None):
        super().__init__(parent)
        self.setWindowTitle("🎬 视频处理工具")
        self.setMinimumSize(600, 500)
        self.setAcceptDrops(True)
        
        self.current_worker = None
        self.init_ui()
        
        if initial_file:
            self.set_video_file(initial_file)
    
    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # 文件选择区域
        file_group = QGroupBox("📁 视频文件")
        file_layout = QHBoxLayout(file_group)
        
        self.file_label = QLabel("请拖拽视频文件到此处，或点击选择")
        self.file_label.setStyleSheet("color: gray; padding: 10px;")
        self.file_label.setAlignment(Qt.AlignCenter)
        self.file_label.setMinimumHeight(60)
        self.file_label.setStyleSheet("""
            QLabel {
                border: 2px dashed #aaa;
                border-radius: 8px;
                padding: 15px;
                color: #666;
            }
        """)
        
        select_btn = QPushButton("选择文件")
        select_btn.clicked.connect(self.select_file)
        
        file_layout.addWidget(self.file_label, 1)
        file_layout.addWidget(select_btn)
        
        layout.addWidget(file_group)
        
        # 标签页
        tabs = QTabWidget()
        tabs.addTab(self._create_watermark_tab(), "🔲 去水印")
        tabs.addTab(self._create_cutout_tab(), "✂️ 人物抠图")
        layout.addWidget(tabs)
        
        # 进度条
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)
        
        # 日志输出
        log_group = QGroupBox("📋 处理日志")
        log_layout = QVBoxLayout(log_group)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(120)
        log_layout.addWidget(self.log_text)
        layout.addWidget(log_group)
        
        # 按钮区域
        btn_layout = QHBoxLayout()
        
        self.start_btn = QPushButton("▶️ 开始处理")
        self.start_btn.clicked.connect(self.start_processing)
        self.start_btn.setEnabled(False)
        self.start_btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                padding: 10px 20px;
                border-radius: 5px;
                font-weight: bold;
            }
            QPushButton:disabled {
                background-color: #cccccc;
            }
        """)
        
        self.stop_btn = QPushButton("⏹️ 停止")
        self.stop_btn.clicked.connect(self.stop_processing)
        self.stop_btn.setEnabled(False)
        
        self.open_output_btn = QPushButton("📂 打开输出目录")
        self.open_output_btn.clicked.connect(self.open_output_folder)
        self.open_output_btn.setEnabled(False)
        
        btn_layout.addWidget(self.start_btn)
        btn_layout.addWidget(self.stop_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(self.open_output_btn)
        
        layout.addLayout(btn_layout)
        
        self.current_tab = tabs
        self.video_path = None
        self.output_path = None
    
    def _create_watermark_tab(self) -> QWidget:
        widget = QWidget()
        layout = QFormLayout(widget)
        
        # 预览按钮
        preview_layout = QHBoxLayout()
        self.preview_btn = QPushButton("📸 提取预览帧")
        self.preview_btn.clicked.connect(self.preview_frame)
        self.preview_label = QLabel()
        self.preview_label.setMaximumSize(320, 180)
        self.preview_label.setAlignment(Qt.AlignCenter)
        preview_layout.addWidget(self.preview_btn)
        preview_layout.addWidget(self.preview_label)
        layout.addRow("预览:", preview_layout)
        
        # 水印区域参数
        self.x_spin = QSpinBox()
        self.x_spin.setRange(0, 10000)
        self.x_spin.setValue(0)
        layout.addRow("X 坐标:", self.x_spin)
        
        self.y_spin = QSpinBox()
        self.y_spin.setRange(0, 10000)
        self.y_spin.setValue(0)
        layout.addRow("Y 坐标:", self.y_spin)
        
        self.width_spin = QSpinBox()
        self.width_spin.setRange(1, 10000)
        self.width_spin.setValue(200)
        layout.addRow("宽度:", self.width_spin)
        
        self.height_spin = QSpinBox()
        self.height_spin.setRange(1, 10000)
        self.height_spin.setValue(50)
        layout.addRow("高度:", self.height_spin)
        
        # 方法选择
        self.method_combo = QComboBox()
        self.method_combo.addItems(["ffmpeg (快速)", "opencv (效果更好)"])
        layout.addRow("去水印方法:", self.method_combo)
        
        # 视频信息显示
        self.video_info_label = QLabel("选择视频后显示信息")
        self.video_info_label.setStyleSheet("color: #666;")
        layout.addRow("视频信息:", self.video_info_label)
        
        return widget
    
    def _create_cutout_tab(self) -> QWidget:
        widget = QWidget()
        layout = QFormLayout(widget)
        
        # 模型选择
        self.model_combo = QComboBox()
        self.model_combo.addItems([
            "isnet-anime (动漫推荐)",
            "u2net (通用)",
            "u2netp (轻量快速)",
            "u2net_human_seg (人像)",
            "silueta (轮廓优化)",
            "birefnet-portrait (发丝细节)"
        ])
        layout.addRow("抠图模型:", self.model_combo)
        
        # 输出格式
        self.format_combo = QComboBox()
        self.format_combo.addItems(["webm (透明视频)", "mov (ProRes 4444)"])
        layout.addRow("输出格式:", self.format_combo)
        
        # 说明
        info_label = QLabel(
            "💡 提示:\n"
            "• 动漫/卡通人物推荐使用 isnet-anime 模型\n"
            "• 处理速度较慢，请耐心等待\n"
            "• 输出视频带有透明通道"
        )
        info_label.setStyleSheet("color: #666; padding: 10px;")
        info_label.setWordWrap(True)
        layout.addRow(info_label)
        
        return widget
    
    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.file_label.setStyleSheet("""
                QLabel {
                    border: 2px dashed #4CAF50;
                    border-radius: 8px;
                    padding: 15px;
                    color: #4CAF50;
                    background-color: #f0fff0;
                }
            """)
    
    def dragLeaveEvent(self, event):
        self.file_label.setStyleSheet("""
            QLabel {
                border: 2px dashed #aaa;
                border-radius: 8px;
                padding: 15px;
                color: #666;
            }
        """)
    
    def dropEvent(self, event: QDropEvent):
        urls = event.mimeData().urls()
        if urls:
            file_path = urls[0].toLocalFile()
            if self._is_video_file(file_path):
                self.set_video_file(file_path)
            else:
                self.log("⚠ 请拖拽视频文件 (mp4, avi, mov, mkv)")
        
        self.file_label.setStyleSheet("""
            QLabel {
                border: 2px dashed #aaa;
                border-radius: 8px;
                padding: 15px;
                color: #666;
            }
        """)
    
    def _is_video_file(self, path: str) -> bool:
        video_exts = {'.mp4', '.avi', '.mov', '.mkv', '.wmv', '.flv', '.webm'}
        return Path(path).suffix.lower() in video_exts
    
    def select_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择视频文件", "",
            "视频文件 (*.mp4 *.avi *.mov *.mkv *.wmv *.flv *.webm);;所有文件 (*)"
        )
        if file_path:
            self.set_video_file(file_path)
    
    def set_video_file(self, file_path: str):
        self.video_path = file_path
        self.file_label.setText(f"📹 {Path(file_path).name}")
        self.file_label.setStyleSheet("""
            QLabel {
                border: 2px solid #4CAF50;
                border-radius: 8px;
                padding: 15px;
                color: #333;
                background-color: #f8fff8;
            }
        """)
        
        # 获取视频信息
        info = self._get_video_info(file_path)
        if info:
            self.video_info_label.setText(
                f"{info['width']}x{info['height']} | {info['fps']}FPS | "
                f"{info['total_frames']}帧 | {info['duration']:.1f}秒"
            )
        
        # 设置输出路径
        input_path = Path(file_path)
        create_dir = input_path.parent / "create"
        create_dir.mkdir(parents=True, exist_ok=True)
        
        self.start_btn.setEnabled(True)
        self.log(f"已选择: {file_path}")
    
    def _get_video_info(self, video_path: str) -> Optional[dict]:
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return None
        
        info = {
            'width': int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            'height': int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            'fps': int(cap.get(cv2.CAP_PROP_FPS)),
            'total_frames': int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
            'duration': int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) / max(cap.get(cv2.CAP_PROP_FPS), 1)
        }
        cap.release()
        return info
    
    def preview_frame(self):
        if not self.video_path:
            self.log("⚠ 请先选择视频文件")
            return
        
        cap = cv2.VideoCapture(self.video_path)
        if not cap.isOpened():
            self.log("⚠ 无法打开视频")
            return
        
        # 读取中间帧
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.set(cv2.CAP_PROP_POS_FRAMES, total // 2)
        ret, frame = cap.read()
        cap.release()
        
        if ret:
            # 保存临时文件
            temp_path = Path(self.video_path).parent / "temp_preview.png"
            cv2.imencode('.png', frame)[1].tofile(str(temp_path))
            
            # 显示预览
            pixmap = QPixmap(str(temp_path))
            scaled = pixmap.scaled(320, 180, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.preview_label.setPixmap(scaled)
            
            # 删除临时文件
            temp_path.unlink(missing_ok=True)
            
            self.log(f"✓ 预览帧已提取，视频尺寸: {frame.shape[1]}x{frame.shape[0]}")
            self.log("  请在预览图上估算水印位置坐标")
    
    def start_processing(self):
        if not self.video_path:
            self.log("⚠ 请先选择视频文件")
            return
        
        input_path = Path(self.video_path)
        create_dir = input_path.parent / "create"
        create_dir.mkdir(parents=True, exist_ok=True)
        
        current_index = self.current_tab.currentIndex()
        
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.progress_bar.setValue(0)
        self.log_text.clear()
        
        if current_index == 0:  # 去水印
            self.output_path = str(create_dir / f"{input_path.stem}_cleaned.mp4")
            method = 'ffmpeg' if self.method_combo.currentIndex() == 0 else 'opencv'
            
            self.current_worker = WatermarkRemovalWorker(
                self.video_path, self.output_path,
                self.x_spin.value(), self.y_spin.value(),
                self.width_spin.value(), self.height_spin.value(),
                method
            )
        else:  # 抠图
            model = self.model_combo.currentText().split(" ")[0]
            fmt = 'webm' if 'webm' in self.format_combo.currentText() else 'mov'
            ext = '.webm' if fmt == 'webm' else '.mov'
            self.output_path = str(create_dir / f"{input_path.stem}_cutout{ext}")
            
            self.current_worker = CutoutWorker(
                self.video_path, self.output_path, model, fmt
            )
        
        self.current_worker.progress.connect(self.progress_bar.setValue)
        self.current_worker.log.connect(self.log)
        self.current_worker.finished.connect(self.on_processing_finished)
        self.current_worker.start()
    
    def stop_processing(self):
        if self.current_worker:
            self.current_worker.stop()
            self.log("⏹️ 正在停止...")
    
    def on_processing_finished(self, success: bool, message: str):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.open_output_btn.setEnabled(success)
        
        if success:
            self.log(f"✓ 处理完成: {message}")
            self.progress_bar.setValue(100)
        else:
            self.log(f"✗ 处理失败: {message}")
        
        self.current_worker = None
    
    def open_output_folder(self):
        if self.output_path:
            folder = str(Path(self.output_path).parent)
            if sys.platform == 'win32':
                os.startfile(folder)
            elif sys.platform == 'darwin':
                subprocess.run(['open', folder])
            else:
                subprocess.run(['xdg-open', folder])
    
    def log(self, message: str):
        self.log_text.append(message)
    
    def closeEvent(self, event):
        if self.current_worker and self.current_worker.isRunning():
            self.current_worker.stop()
            self.current_worker.wait(3000)
        event.accept()
