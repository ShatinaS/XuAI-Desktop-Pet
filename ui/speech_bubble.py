from PySide6.QtCore import Qt, Signal, QTimer, QPointF, QRectF
from PySide6.QtGui import QPainter, QColor, QPainterPath, QFont, QPen, QLinearGradient
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QPushButton,
                                QSizePolicy)


class SpeechBubble(QWidget):
    """桌宠主动沟通悬浮气泡：平时隐藏，弹出时显示消息与可点击的快捷回复选项"""

    option_chosen = Signal(str)
    bubble_closed = Signal()
    TIMEOUT_MS = 15000

    # 底部三角指针高度
    TAIL_HEIGHT = 10
    # 圆角半径
    CORNER_RADIUS = 14
    # 阴影边距（给投影留出空间）
    SHADOW_MARGIN = 6

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setObjectName("speechBubble")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._on_timeout)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self.SHADOW_MARGIN + 14,
            self.SHADOW_MARGIN + 12,
            self.SHADOW_MARGIN + 14,
            self.SHADOW_MARGIN + 12 + self.TAIL_HEIGHT
        )
        layout.setSpacing(6)

        self.content_label = QLabel()
        self.content_label.setWordWrap(True)
        self.content_label.setMaximumWidth(260)
        self.content_label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        layout.addWidget(self.content_label)

        self.options_layout = QVBoxLayout()
        self.options_layout.setSpacing(4)
        layout.addLayout(self.options_layout)

        self._font = QFont()
        self._font.setFamily("Microsoft YaHei UI")
        self._font.setStyleStrategy(QFont.PreferAntialias)
        self._font.setPointSize(10)
        self._font.setWeight(QFont.Medium)

        self.setStyleSheet("""
            QLabel {
                color: #3d2c2e;
                font-size: 13px;
                font-family: "Microsoft YaHei UI", "PingFang SC", "Hiragino Sans GB", sans-serif;
                font-weight: 500;
                background: transparent;
                border: none;
            }
            QPushButton {
                color: #d4526e;
                background-color: rgba(255, 235, 240, 220);
                border: 1.5px solid rgba(244, 143, 177, 180);
                border-radius: 10px;
                padding: 6px 14px;
                font-size: 12px;
                font-family: "Microsoft YaHei UI", "PingFang SC", "Hiragino Sans GB", sans-serif;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: rgba(255, 182, 193, 180);
                color: #ffffff;
                border: 1.5px solid rgba(244, 100, 150, 220);
            }
        """)

    def paintEvent(self, event):
        """手动绘制气泡背景，确保在任何桌面背景下都清晰可见"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        rect = QRectF(
            self.SHADOW_MARGIN,
            self.SHADOW_MARGIN,
            self.width() - 2 * self.SHADOW_MARGIN,
            self.height() - 2 * self.SHADOW_MARGIN - self.TAIL_HEIGHT
        )

        path = QPainterPath()
        path.addRoundedRect(rect, self.CORNER_RADIUS, self.CORNER_RADIUS)

        tail_x = rect.width() * 0.35 + rect.x()
        tail_path = QPainterPath()
        tail_path.moveTo(tail_x, rect.bottom() - 1)
        tail_path.lineTo(tail_x + 6, rect.bottom() + self.TAIL_HEIGHT)
        tail_path.lineTo(tail_x + 14, rect.bottom() - 1)
        tail_path.closeSubpath()
        path.addPath(tail_path)

        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        gradient.setColorAt(0.0, QColor(255, 252, 250, 250))
        gradient.setColorAt(0.5, QColor(255, 245, 248, 248))
        gradient.setColorAt(1.0, QColor(255, 240, 245, 246))

        painter.fillPath(path, gradient)

        pen = QPen(QColor(244, 143, 177, 200), 2.0)
        painter.setPen(pen)
        painter.drawPath(path)

        painter.setPen(Qt.NoPen)
        highlight = QPainterPath()
        highlight_rect = QRectF(rect.x() + 4, rect.y() + 2, rect.width() - 8, rect.height() * 0.4)
        highlight.addRoundedRect(highlight_rect, self.CORNER_RADIUS - 2, self.CORNER_RADIUS - 2)
        highlight_path = QPainterPath()
        highlight_path.addPath(highlight)
        highlight_path.addPath(path)
        highlight_path = highlight_path.subtracted(highlight_path.intersected(highlight_path))
        inner_glow = QPainterPath()
        inner_glow.addRoundedRect(
            QRectF(rect.x() + 3, rect.y() + 2, rect.width() - 6, rect.height() * 0.35),
            self.CORNER_RADIUS - 1, self.CORNER_RADIUS - 1
        )
        painter.fillPath(inner_glow, QColor(255, 255, 255, 60))

        painter.end()

    def show_message(self, text: str, options: list = None):
        """显示气泡内容并重置自动隐藏计时"""
        self._hide_timer.stop()
        self._clear_options()
        self.content_label.setText(text)
        self.content_label.setFont(self._font)
        for opt in (options or [])[:3]:
            btn = QPushButton(opt)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFont(self._font)
            btn.clicked.connect(lambda checked=False, o=opt: self._on_option(o))
            self.options_layout.addWidget(btn)
        self.layout().activate()
        self.adjustSize()
        if self.isVisible():
            self.hide()
        self.show()
        self.raise_()
        self.repaint()
        self._hide_timer.start(self.TIMEOUT_MS)

    def _on_timeout(self):
        """15 秒无反馈：自动隐藏并通知桌宠本轮对话结束，重新开始计时"""
        self.hide()
        self.bubble_closed.emit()

    def _on_option(self, option: str):
        self.hide()
        self.option_chosen.emit(option)

    def _clear_options(self):
        while self.options_layout.count():
            item = self.options_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.hide()
            self.bubble_closed.emit()
        super().mousePressEvent(event)
