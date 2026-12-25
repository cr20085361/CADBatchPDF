"""生成 CADBatchPDF 1024x1024 超采样精密工程蓝图矢量应用图标（PNG + 多分辨率 ICO）。"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import QApplication


def render_master_icon(size: int = 1024) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)

    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    pad = size * 0.055
    box = QRectF(pad, pad, size - 2 * pad, size - 2 * pad)
    radius = size * 0.215

    # 1. 柔和外阴影
    for i in range(6, 0, -1):
        sr = box.adjusted(-i * 3, -i * 1.5 + 8, i * 3, i * 3.5 + 10)
        sp = QPainterPath()
        sp.addRoundedRect(sr, radius + i * 2, radius + i * 2)
        p.fillPath(sp, QColor(9, 25, 61, 18 - i * 2))

    # 2. 主圆角方框裁剪 + 深海工程蓝图渐变
    clip = QPainterPath()
    clip.addRoundedRect(box, radius, radius)
    p.save()
    p.setClipPath(clip)

    bg = QLinearGradient(box.topLeft(), box.bottomRight())
    bg.setColorAt(0.0, QColor("#0B1F52"))
    bg.setColorAt(0.52, QColor("#153B96"))
    bg.setColorAt(1.0, QColor("#2563EB"))
    p.fillRect(box, bg)

    # 左上高亮径向光晕
    glow = QRadialGradient(QPointF(box.left() + box.width() * 0.28, box.top() + box.height() * 0.24), size * 0.58)
    glow.setColorAt(0.0, QColor(96, 165, 250, 115))
    glow.setColorAt(1.0, QColor(96, 165, 250, 0))
    p.fillRect(box, glow)

    # 3. 精致蓝图坐标网格
    step = size / 12.0
    p.setPen(QPen(QColor(191, 219, 254, 34), size * 0.003))
    for k in range(1, 12):
        pos = k * step
        p.drawLine(QPointF(pos, 0), QPointF(pos, size))
        p.drawLine(QPointF(0, pos), QPointF(size, pos))

    # 4. 左上精密机械法兰 CAD 工程图（同心圆 + 节圆 + 6 均布孔 + 中心十字线 + 尺寸标注弧）
    cx = size * 0.42
    cy = size * 0.43
    r_outer = size * 0.255
    r_pitch = size * 0.185
    r_inner = size * 0.105

    # 外圆和内孔
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 238), size * 0.017))
    p.drawEllipse(QPointF(cx, cy), r_outer, r_outer)
    p.setPen(QPen(QColor(219, 234, 254, 225), size * 0.013))
    p.drawEllipse(QPointF(cx, cy), r_inner, r_inner)

    # 节圆虚线
    pitch_pen = QPen(QColor(147, 197, 253, 190), size * 0.008, Qt.PenStyle.DashLine)
    pitch_pen.setDashPattern([4, 3])
    p.setPen(pitch_pen)
    p.drawEllipse(QPointF(cx, cy), r_pitch, r_pitch)

    # 中心十字线
    axis_pen = QPen(QColor(186, 230, 253, 185), size * 0.007, Qt.PenStyle.DashDotLine)
    p.setPen(axis_pen)
    p.drawLine(QPointF(cx - r_outer * 1.24, cy), QPointF(cx + r_outer * 1.24, cy))
    p.drawLine(QPointF(cx, cy - r_outer * 1.24), QPointF(cx, cy + r_outer * 1.24))

    # 6 个安装孔
    p.setPen(QPen(QColor("#FFFFFF"), size * 0.011))
    p.setBrush(QColor(15, 42, 107, 180))
    for k in range(6):
        ang = math.radians(k * 60 + 30)
        hx = cx + r_pitch * math.cos(ang)
        hy = cy + r_pitch * math.sin(ang)
        p.drawEllipse(QPointF(hx, hy), size * 0.024, size * 0.024)

    # 5. 右下角立体纯白折角 PDF 矢量卡片
    sheet = QRectF(size * 0.45, size * 0.44, size * 0.43, size * 0.44)
    fold = size * 0.105
    sr = size * 0.042

    sheet_path = QPainterPath()
    sheet_path.moveTo(sheet.left() + sr, sheet.top())
    sheet_path.lineTo(sheet.right() - fold, sheet.top())
    sheet_path.lineTo(sheet.right(), sheet.top() + fold)
    sheet_path.lineTo(sheet.right(), sheet.bottom() - sr)
    sheet_path.quadTo(sheet.right(), sheet.bottom(), sheet.right() - sr, sheet.bottom())
    sheet_path.lineTo(sheet.left() + sr, sheet.bottom())
    sheet_path.quadTo(sheet.left(), sheet.bottom(), sheet.left(), sheet.bottom() - sr)
    sheet_path.lineTo(sheet.left(), sheet.top() + sr)
    sheet_path.quadTo(sheet.left(), sheet.top(), sheet.left() + sr, sheet.top())

    # 卡片柔和投影
    for i in range(4, 0, -1):
        p.save()
        p.translate(-i * 3, i * 5)
        p.fillPath(sheet_path, QColor(9, 25, 61, 34 - i * 5))
        p.restore()

    # 卡片本体
    sheet_grad = QLinearGradient(sheet.topLeft(), sheet.bottomRight())
    sheet_grad.setColorAt(0.0, QColor("#FFFFFF"))
    sheet_grad.setColorAt(1.0, QColor("#F1F5F9"))
    p.fillPath(sheet_path, sheet_grad)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(203, 213, 225, 220), size * 0.006))
    p.drawPath(sheet_path)

    # 折角
    fold_path = QPainterPath()
    fold_path.moveTo(sheet.right() - fold, sheet.top())
    fold_path.lineTo(sheet.right() - fold, sheet.top() + fold)
    fold_path.lineTo(sheet.right(), sheet.top() + fold)
    fold_path.closeSubpath()
    p.fillPath(fold_path, QColor("#CBD5E1"))

    # 卡片内迷你矢量圆弧与文本线条（象征纯矢量+可选文字）
    p.setPen(QPen(QColor("#1D4ED8"), size * 0.012, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    mini_cx = sheet.left() + sheet.width() * 0.34
    mini_cy = sheet.top() + sheet.height() * 0.31
    p.drawEllipse(QPointF(mini_cx, mini_cy), size * 0.056, size * 0.056)
    p.setPen(QPen(QColor("#64748B"), size * 0.010, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(
        QPointF(sheet.left() + sheet.width() * 0.14, sheet.top() + sheet.height() * 0.54),
        QPointF(sheet.right() - sheet.width() * 0.14, sheet.top() + sheet.height() * 0.54),
    )

    # 醒目朱红 PDF 丝带徽章
    badge = QRectF(
        sheet.left() + sheet.width() * 0.08,
        sheet.bottom() - sheet.height() * 0.34,
        sheet.width() * 0.84,
        sheet.height() * 0.255,
    )
    bp = QPainterPath()
    bp.addRoundedRect(badge, size * 0.028, size * 0.028)
    badge_grad = QLinearGradient(badge.topLeft(), badge.bottomRight())
    badge_grad.setColorAt(0.0, QColor("#EF4444"))
    badge_grad.setColorAt(1.0, QColor("#B91C1C"))
    p.fillPath(bp, badge_grad)

    font = QFont("Segoe UI")
    font.setPixelSize(int(size * 0.095))
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(badge, Qt.AlignmentFlag.AlignCenter, "PDF")

    p.restore()

    # 顶部高光边框
    p.setPen(QPen(QColor(255, 255, 255, 90), size * 0.008))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(box, radius, radius)

    p.end()
    return img


def main() -> None:
    app = QApplication(sys.argv)
    project_root = Path(__file__).resolve().parents[1]
    icons_dir = project_root / "assets" / "icons"
    icons_dir.mkdir(parents=True, exist_ok=True)

    master_png = icons_dir / "app_icon_1024.png"
    icon_256_png = icons_dir / "app_icon_256.png"
    icon_ico = icons_dir / "app.ico"

    qimg = render_master_icon(1024)
    qimg.save(str(master_png), "PNG")

    pil_master = Image.open(master_png).convert("RGBA")
    pil_256 = pil_master.resize((256, 256), Image.Resampling.LANCZOS)
    pil_256.save(icon_256_png, "PNG")

    pil_master.save(
        icon_ico,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    # 清理临时 1024 中间大图，保留 256 PNG 与多分辨率 ICO
    master_png.unlink(missing_ok=True)
    print(f"Generated {icon_256_png} ({icon_256_png.stat().st_size} B) and {icon_ico} ({icon_ico.stat().st_size} B)")
    app.quit()


if __name__ == "__main__":
    main()
