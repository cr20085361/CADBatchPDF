"""高颜值工程蓝图风启动界面 (SplashScreen)：矢量绘制蓝图动效 + 真实引擎自检进度。"""

from __future__ import annotations

import math

from PyQt6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import QApplication, QWidget

from ..utils.paths import get_resource_path
from ..version import APP_NAME, APP_SUBTITLE, APP_VERSION


class CadSplashScreen(QWidget):
    """无边框圆角工程蓝图启动画面，支持 HiDPI 矢量绘制、实时进度与平滑淡出。"""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.SplashScreen
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(620, 368)

        self._progress: float = 0.0
        self._target_progress: float = 0.0
        self._status_text: str = "正在初始化矢量渲染核心..."
        self._scan_phase: float = 0.0
        self._icon_pixmap: QPixmap | None = self._load_brand_icon()
        self._fade_anim: QPropertyAnimation | None = None

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._on_tick)
        self._anim_timer.start()

        self._center_on_screen()

    @staticmethod
    def _load_brand_icon() -> QPixmap | None:
        for name in ("app_icon_256.png", "app.ico"):
            p = get_resource_path("icons", name)
            if p.is_file():
                pm = QPixmap(str(p))
                if not pm.isNull():
                    return pm
        return None

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - self.width()) // 2
            y = geo.y() + (geo.height() - self.height()) // 2
            self.move(x, y)

    def set_stage(self, progress: float, status_text: str) -> None:
        self._target_progress = max(0.0, min(100.0, float(progress)))
        self._status_text = status_text
        self.update()

    def _on_tick(self) -> None:
        self._scan_phase = (self._scan_phase + 0.025) % 1.0
        if abs(self._target_progress - self._progress) > 0.2:
            self._progress += (self._target_progress - self._progress) * 0.22
        else:
            self._progress = self._target_progress
        self.update()

    def fade_out_and_close(self, on_finished=None) -> None:
        self._target_progress = 100.0
        self._progress = 100.0
        self.update()
        self._anim_timer.stop()

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity")
        self._fade_anim.setDuration(220)
        self._fade_anim.setStartValue(1.0)
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def _done() -> None:
            self.close()
            if on_finished is not None:
                on_finished()

        self._fade_anim.finished.connect(_done)
        self._fade_anim.start()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        margin = 14
        card = QRectF(margin, margin, self.width() - 2 * margin, self.height() - 2 * margin)
        radius = 18.0

        # 1. 柔和多层悬浮阴影
        for step in range(5, 0, -1):
            shadow_rect = card.adjusted(-step * 1.4, -step * 0.8 + 3, step * 1.4, step * 1.8 + 3)
            sp = QPainterPath()
            sp.addRoundedRect(shadow_rect, radius + step, radius + step)
            painter.fillPath(sp, QColor(15, 23, 42, 16 - step * 2))

        # 2. 卡片裁剪区与深蓝精密工程蓝图渐变底色
        clip_path = QPainterPath()
        clip_path.addRoundedRect(card, radius, radius)
        painter.save()
        painter.setClipPath(clip_path)

        bg_grad = QLinearGradient(card.topLeft(), card.bottomRight())
        bg_grad.setColorAt(0.0, QColor("#09193D"))
        bg_grad.setColorAt(0.55, QColor("#112D6B"))
        bg_grad.setColorAt(1.0, QColor("#1A47A8"))
        painter.fillRect(card, bg_grad)

        # 右上角柔和蓝图光晕
        glow = QRadialGradient(QPointF(card.right() - 120, card.top() + 95), 220)
        glow.setColorAt(0.0, QColor(96, 165, 250, 68))
        glow.setColorAt(1.0, QColor(96, 165, 250, 0))
        painter.fillRect(card, glow)

        # 3. 精密 CAD 工程坐标网格（次网格 + 主网格）
        minor_pen = QPen(QColor(147, 197, 253, 18), 1.0)
        major_pen = QPen(QColor(147, 197, 253, 34), 1.0)
        grid_step = 18
        x = int(card.left())
        idx = 0
        while x <= int(card.right()):
            painter.setPen(major_pen if idx % 5 == 0 else minor_pen)
            painter.drawLine(x, int(card.top()), x, int(card.bottom()))
            x += grid_step
            idx += 1
        y = int(card.top())
        idx = 0
        while y <= int(card.bottom()):
            painter.setPen(major_pen if idx % 5 == 0 else minor_pen)
            painter.drawLine(int(card.left()), y, int(card.right()), y)
            y += grid_step
            idx += 1

        # 4. 四角精密工程图框角标
        bracket_pen = QPen(QColor(191, 219, 254, 95), 1.4)
        painter.setPen(bracket_pen)
        b_pad = 16
        b_len = 14
        tl = QPointF(card.left() + b_pad, card.top() + b_pad)
        tr = QPointF(card.right() - b_pad, card.top() + b_pad)
        bl = QPointF(card.left() + b_pad, card.bottom() - b_pad)
        br = QPointF(card.right() - b_pad, card.bottom() - b_pad)
        for pt, dx, dy in [
            (tl, b_len, b_len),
            (tr, -b_len, b_len),
            (bl, b_len, -b_len),
            (br, -b_len, -b_len),
        ]:
            painter.drawLine(pt, QPointF(pt.x() + dx, pt.y()))
            painter.drawLine(pt, QPointF(pt.x(), pt.y() + dy))

        # 5. 右侧机械法兰 CAD 蓝图 -> 纯矢量 PDF 图纸矢量艺术区
        self._draw_blueprint_to_pdf_motif(painter, card)

        # 6. 左侧品牌图标、软件名、版本号、标语与特性徽章
        self._draw_brand_content(painter, card)

        # 7. 底部实时加载状态与发光进度条
        self._draw_progress_footer(painter, card)

        painter.restore()

        # 卡片外描边高光
        border_pen = QPen(QColor(191, 219, 254, 95), 1.2)
        painter.setPen(border_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(card, radius, radius)

    def _draw_blueprint_to_pdf_motif(self, painter: QPainter, card: QRectF) -> None:
        """在右侧绘制机械法兰 CAD 工程图转换为纯矢量 PDF 文档的动态矢量视觉。"""
        cx = card.right() - 150.0
        cy = card.top() + 132.0

        # 外圈同心法兰草图线
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(191, 219, 254, 155), 1.6))
        painter.drawEllipse(QPointF(cx, cy), 64, 64)
        painter.setPen(QPen(QColor(147, 197, 253, 120), 1.1, Qt.PenStyle.DashDotLine))
        painter.drawEllipse(QPointF(cx, cy), 48, 48)
        painter.setPen(QPen(QColor(219, 234, 254, 175), 1.4))
        painter.drawEllipse(QPointF(cx, cy), 28, 28)

        # 中心十字点划线
        painter.setPen(QPen(QColor(147, 197, 253, 130), 1.0, Qt.PenStyle.DashDotLine))
        painter.drawLine(QPointF(cx - 78, cy), QPointF(cx + 78, cy))
        painter.drawLine(QPointF(cx, cy - 78), QPointF(cx, cy + 78))

        # 6 个均布安装孔（呼应真实天线结构法兰图）
        painter.setPen(QPen(QColor(224, 242, 254, 180), 1.2))
        for k in range(6):
            angle = math.radians(k * 60 + 30)
            hx = cx + 48 * math.cos(angle)
            hy = cy + 48 * math.sin(angle)
            painter.drawEllipse(QPointF(hx, hy), 5.2, 5.2)

        # 顶部尺寸标注线 (Ø128)
        dim_y = cy - 78
        painter.setPen(QPen(QColor(125, 211, 252, 165), 1.0))
        painter.drawLine(QPointF(cx - 64, cy - 8), QPointF(cx - 64, dim_y - 4))
        painter.drawLine(QPointF(cx + 64, cy - 8), QPointF(cx + 64, dim_y - 4))
        painter.drawLine(QPointF(cx - 64, dim_y), QPointF(cx + 64, dim_y))
        dim_font = QFont("Segoe UI", 8)
        dim_font.setBold(True)
        painter.setFont(dim_font)
        painter.setPen(QColor(186, 230, 253, 210))
        painter.drawText(
            QRectF(cx - 40, dim_y - 16, 80, 15),
            Qt.AlignmentFlag.AlignCenter,
            "Ø128 ±0.05",
        )

        # 动态矢量扫描光束（表现极速矢量解析）
        scan_x = (cx - 72) + self._scan_phase * 150.0
        scan_grad = QLinearGradient(scan_x - 24, cy, scan_x + 4, cy)
        scan_grad.setColorAt(0.0, QColor(56, 189, 248, 0))
        scan_grad.setColorAt(1.0, QColor(56, 189, 248, 85))
        painter.fillRect(QRectF(scan_x - 24, cy - 72, 28, 144), scan_grad)
        painter.setPen(QPen(QColor(125, 211, 252, 185), 1.2))
        painter.drawLine(QPointF(scan_x + 3, cy - 70), QPointF(scan_x + 3, cy + 70))

        # 右下角精致纯白 PDF 成品图纸浮卡
        sheet = QRectF(card.right() - 106, card.top() + 148, 72, 86)
        fold = 16.0
        sheet_path = QPainterPath()
        sheet_path.moveTo(sheet.left() + 8, sheet.top())
        sheet_path.lineTo(sheet.right() - fold, sheet.top())
        sheet_path.lineTo(sheet.right(), sheet.top() + fold)
        sheet_path.lineTo(sheet.right(), sheet.bottom() - 8)
        sheet_path.quadTo(sheet.right(), sheet.bottom(), sheet.right() - 8, sheet.bottom())
        sheet_path.lineTo(sheet.left() + 8, sheet.bottom())
        sheet_path.quadTo(sheet.left(), sheet.bottom(), sheet.left(), sheet.bottom() - 8)
        sheet_path.lineTo(sheet.left(), sheet.top() + 8)
        sheet_path.quadTo(sheet.left(), sheet.top(), sheet.left() + 8, sheet.top())

        # 图纸浮卡阴影
        painter.save()
        painter.translate(2, 4)
        painter.fillPath(sheet_path, QColor(9, 25, 61, 110))
        painter.restore()

        painter.fillPath(sheet_path, QColor("#FFFFFF"))
        painter.setPen(QPen(QColor("#CBD5E1"), 1.0))
        painter.drawPath(sheet_path)

        # 折角三角
        fold_path = QPainterPath()
        fold_path.moveTo(sheet.right() - fold, sheet.top())
        fold_path.lineTo(sheet.right() - fold, sheet.top() + fold)
        fold_path.lineTo(sheet.right(), sheet.top() + fold)
        fold_path.closeSubpath()
        painter.fillPath(fold_path, QColor("#E2E8F0"))

        # 图纸内部迷你矢量几何与可选中文字线条
        painter.setPen(QPen(QColor("#1E3A8A"), 1.2))
        painter.drawEllipse(QPointF(sheet.left() + 26, sheet.top() + 30), 11, 11)
        painter.drawLine(QPointF(sheet.left() + 12, sheet.top() + 30), QPointF(sheet.left() + 40, sheet.top() + 30))
        painter.drawLine(QPointF(sheet.left() + 26, sheet.top() + 16), QPointF(sheet.left() + 26, sheet.top() + 44))
        painter.setPen(QPen(QColor("#64748B"), 1.2))
        painter.drawLine(QPointF(sheet.left() + 12, sheet.top() + 50), QPointF(sheet.right() - 12, sheet.top() + 50))
        painter.drawLine(QPointF(sheet.left() + 12, sheet.top() + 57), QPointF(sheet.right() - 22, sheet.top() + 57))

        # 红色 PDF 徽章
        badge_rect = QRectF(sheet.left() + 10, sheet.bottom() - 23, sheet.width() - 20, 17)
        bp = QPainterPath()
        bp.addRoundedRect(badge_rect, 4, 4)
        painter.fillPath(bp, QColor("#DC2626"))
        pdf_font = QFont("Segoe UI", 8)
        pdf_font.setBold(True)
        painter.setFont(pdf_font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, "PDF")

    def _draw_brand_content(self, painter: QPainter, card: QRectF) -> None:
        left = card.left() + 34.0
        top = card.top() + 42.0

        # 顶部图标 + 名称 + 版本号胶囊
        icon_size = 62
        if self._icon_pixmap is not None:
            scaled = self._icon_pixmap.scaled(
                icon_size,
                icon_size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(int(left), int(top - 2), scaled)

        text_x = left + icon_size + 16
        title_font = QFont("Segoe UI", 22)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(
            QRectF(text_x, top - 2, 260, 34),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            APP_NAME,
        )

        # 版本徽章
        ver_rect = QRectF(text_x, top + 34, 72, 21)
        vp = QPainterPath()
        vp.addRoundedRect(ver_rect, 10, 10)
        painter.fillPath(vp, QColor(56, 189, 248, 52))
        painter.setPen(QPen(QColor(125, 211, 252, 165), 1.0))
        painter.drawPath(vp)
        ver_font = QFont("Segoe UI", 9)
        ver_font.setBold(True)
        painter.setFont(ver_font)
        painter.setPen(QColor("#E0F2FE"))
        painter.drawText(ver_rect, Qt.AlignmentFlag.AlignCenter, f"v{APP_VERSION}")

        # 副标题
        sub_font = QFont("Microsoft YaHei UI", 11)
        painter.setFont(sub_font)
        painter.setPen(QColor("#DBEAFE"))
        painter.drawText(
            QRectF(left, top + 78, 340, 26),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            APP_SUBTITLE,
        )

        # 三枚精简特性标签
        pill_font = QFont("Microsoft YaHei UI", 9)
        painter.setFont(pill_font)
        pills = ["纯矢量可编辑", "原生可选中文字", "多核离线极速"]
        px = left
        py = top + 116
        for text in pills:
            pw = 100 if len(text) >= 7 else 92
            rect = QRectF(px, py, pw, 25)
            pp = QPainterPath()
            pp.addRoundedRect(rect, 12, 12)
            painter.fillPath(pp, QColor(255, 255, 255, 24))
            painter.setPen(QPen(QColor(191, 219, 254, 85), 1.0))
            painter.drawPath(pp)
            painter.setPen(QColor("#F8FAFC"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
            px += pw + 8

        # 简要工程说明
        desc_font = QFont("Microsoft YaHei UI", 9)
        painter.setFont(desc_font)
        painter.setPen(QColor(191, 219, 254, 195))
        painter.drawText(
            QRectF(left, top + 154, 325, 42),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
            "专为结构与机械工程师打造：支持整目录拖拽批处理、\n国标中文字体与公差精准还原、一键合并图号书签集。",
        )

    def _draw_progress_footer(self, painter: QPainter, card: QRectF) -> None:
        left = card.left() + 34.0
        right = card.right() - 34.0
        bar_y = card.bottom() - 34.0
        bar_w = right - left
        bar_h = 5.0

        # 状态文本与百分比
        status_font = QFont("Microsoft YaHei UI", 9)
        painter.setFont(status_font)
        painter.setPen(QColor("#E2E8F0"))
        painter.drawText(
            QRectF(left, bar_y - 24, bar_w - 60, 20),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self._status_text,
        )

        pct_font = QFont("Segoe UI", 9)
        pct_font.setBold(True)
        painter.setFont(pct_font)
        painter.setPen(QColor("#7DD3FC"))
        painter.drawText(
            QRectF(right - 56, bar_y - 24, 56, 20),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            f"{int(round(self._progress))}%",
        )

        # 进度条底槽
        track = QPainterPath()
        track.addRoundedRect(QRectF(left, bar_y, bar_w, bar_h), 2.5, 2.5)
        painter.fillPath(track, QColor(255, 255, 255, 38))

        # 进度条发光填充
        fill_w = max(0.0, bar_w * (self._progress / 100.0))
        if fill_w > 1.0:
            fill_rect = QRectF(left, bar_y, fill_w, bar_h)
            fill_path = QPainterPath()
            fill_path.addRoundedRect(fill_rect, 2.5, 2.5)
            fg = QLinearGradient(fill_rect.topLeft(), fill_rect.topRight())
            fg.setColorAt(0.0, QColor("#38BDF8"))
            fg.setColorAt(1.0, QColor("#93C5FD"))
            painter.fillPath(fill_path, fg)
