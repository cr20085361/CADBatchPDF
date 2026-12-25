"""自定义 PyQt6 控件：高级设置对话框、关于对话框与拖拽区组件。"""

from __future__ import annotations

import os

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from ..core.autocad_engine import detect_autocad_console
from ..core.dwg_decoder import detect_dwg_decoder
from ..models import ConvertConfig, SpaceMode
from ..utils.font_resolver import list_available_cjk_fonts
from ..version import APP_DISPLAY, APP_PUBLISHER, APP_SUBTITLE, APP_VERSION


class DropZoneWidget(QFrame):
    """空队列时显示的大号拖拽导入区域。"""

    clicked = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(10)

        icon_lbl = QLabel("拖拽 CAD 文件或整个项目文件夹到此处")
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet("font-size: 16px; font-weight: 700; color: #1E3A8A;")

        sub_lbl = QLabel(
            "支持 .dwg / .dxf 批量导入（自动识别子目录与图号自然排序）\n"
            "输出 100% 纯矢量可编辑对象 + 真实可选中/可搜索中文标注 PDF"
        )
        sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub_lbl.setStyleSheet("font-size: 12px; color: #475569; line-height: 1.5;")

        hint_lbl = QLabel("点击此区域选择文件，或使用上方按钮添加整个文件夹")
        hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint_lbl.setStyleSheet("font-size: 12px; color: #2563EB; font-weight: 600;")

        layout.addWidget(icon_lbl)
        layout.addWidget(sub_lbl)
        layout.addWidget(hint_lbl)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class AdvancedSettingsDialog(QDialog):
    """高级出图与引擎路径设置对话框。"""

    def __init__(self, config: ConvertConfig, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"高级出图设置 - {APP_DISPLAY}")
        self.setMinimumWidth(520)
        self._config = config

        root = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        # 导出空间
        self.space_combo = QComboBox()
        self.space_combo.addItem("自动智能识别（推荐：有图纸布局优先，否则模型空间）", SpaceMode.AUTO.value)
        self.space_combo.addItem("仅模型空间 (ModelSpace)", SpaceMode.MODEL.value)
        self.space_combo.addItem("仅布局空间 (Layout)", SpaceMode.LAYOUT.value)
        self.space_combo.addItem("模型空间 + 全部非空布局", SpaceMode.ALL_LAYOUTS.value)
        idx = self.space_combo.findData(config.space_mode.value)
        if idx >= 0:
            self.space_combo.setCurrentIndex(idx)
        form.addRow("导出空间:", self.space_combo)

        # 纸张幅面
        self.page_combo = QComboBox()
        for label, val in [
            ("自动适配图纸原比例与方向（推荐）", "AUTO"),
            ("ISO A4 (297 × 210 mm)", "A4"),
            ("ISO A3 (420 × 297 mm)", "A3"),
            ("ISO A2 (594 × 420 mm)", "A2"),
            ("ISO A1 (841 × 594 mm)", "A1"),
            ("ISO A0 (1189 × 841 mm)", "A0"),
        ]:
            self.page_combo.addItem(label, val)
        pidx = self.page_combo.findData(config.page_size.upper())
        if pidx >= 0:
            self.page_combo.setCurrentIndex(pidx)
        form.addRow("纸张幅面:", self.page_combo)

        # 页边距
        self.margin_spin = QDoubleSpinBox()
        self.margin_spin.setRange(0.0, 30.0)
        self.margin_spin.setSingleStep(1.0)
        self.margin_spin.setSuffix(" mm")
        self.margin_spin.setValue(config.margin_mm)
        form.addRow("页边距:", self.margin_spin)

        # 工程中文字体
        self.font_combo = QComboBox()
        self.font_combo.addItem("自动智能匹配（优先汉仪长仿宋/仿宋/宋体）", "AUTO")
        for opt in list_available_cjk_fonts():
            self.font_combo.addItem(opt.label, opt.key)
        fidx = self.font_combo.findData(config.preferred_cjk_font)
        if fidx >= 0:
            self.font_combo.setCurrentIndex(fidx)
        form.addRow("中文工程字体:", self.font_combo)

        # 线宽缩放与最小线宽
        lw_row = QHBoxLayout()
        self.lw_scale_spin = QDoubleSpinBox()
        self.lw_scale_spin.setRange(0.3, 3.0)
        self.lw_scale_spin.setSingleStep(0.1)
        self.lw_scale_spin.setValue(config.lineweight_scale)
        self.lw_min_spin = QDoubleSpinBox()
        self.lw_min_spin.setRange(0.10, 1.00)
        self.lw_min_spin.setSingleStep(0.05)
        self.lw_min_spin.setSuffix(" pt")
        self.lw_min_spin.setValue(config.min_lineweight_pt)
        lw_row.addWidget(QLabel("倍率:"))
        lw_row.addWidget(self.lw_scale_spin)
        lw_row.addSpacing(12)
        lw_row.addWidget(QLabel("最细保底:"))
        lw_row.addWidget(self.lw_min_spin)
        form.addRow("线宽控制:", lw_row)

        # 并行进程数
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(0, max(16, (os.cpu_count() or 8)))
        self.workers_spin.setSpecialValueText("自动（推荐满核）")
        self.workers_spin.setValue(config.max_workers)
        form.addRow("并行核心数:", self.workers_spin)

        # 离群图元过滤与覆盖选项
        self.outlier_chk = QCheckBox("自动过滤图纸外孤立离群辅助点（防止图纸被缩成小点）")
        self.outlier_chk.setChecked(config.filter_outliers)
        form.addRow("", self.outlier_chk)

        self.overwrite_chk = QCheckBox("同名 PDF 已存在时直接覆盖（取消则自动追加 _2 序号）")
        self.overwrite_chk.setChecked(config.overwrite_existing)
        form.addRow("", self.overwrite_chk)

        self.acad_shx_chk = QCheckBox("AutoCAD 原生引擎中将 SHX 字体临时映射为仿宋（增强文字可选中）")
        self.acad_shx_chk.setChecked(config.autocad_force_selectable_shx)
        form.addRow("", self.acad_shx_chk)

        self.auto_update_chk = QCheckBox("启动时在后台静默检查 GitHub 新版本（内网/离线环境可关闭）")
        self.auto_update_chk.setChecked(config.auto_check_updates)
        form.addRow("", self.auto_update_chk)

        # 自定义 ODA 路径
        oda_row = QHBoxLayout()
        self.oda_edit = QLineEdit(config.oda_converter_path)
        self.oda_edit.setPlaceholderText("留空自动使用内置/系统 ODAFileConverter.exe")
        oda_btn = QPushButton("浏览...")
        oda_btn.clicked.connect(self._browse_oda)
        oda_row.addWidget(self.oda_edit)
        oda_row.addWidget(oda_btn)
        form.addRow("ODA 解码器路径:", oda_row)

        # 自定义 AutoCAD accoreconsole 路径
        acad_row = QHBoxLayout()
        self.acad_edit = QLineEdit(config.autocad_console_path)
        self.acad_edit.setPlaceholderText("留空自动检测本机 AutoCAD accoreconsole.exe")
        acad_btn = QPushButton("浏览...")
        acad_btn.clicked.connect(self._browse_acad)
        acad_row.addWidget(self.acad_edit)
        acad_row.addWidget(acad_btn)
        form.addRow("AutoCAD 控制台:", acad_row)

        root.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("确定")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _browse_oda(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择 ODAFileConverter.exe",
            "",
            "可执行文件 (*.exe)",
        )
        if path:
            self.oda_edit.setText(path)

    def _browse_acad(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择 AutoCAD accoreconsole.exe",
            "",
            "可执行文件 (accoreconsole.exe);;所有文件 (*.*)",
        )
        if path:
            self.acad_edit.setText(path)

    def apply_to_config(self, config: ConvertConfig) -> None:
        config.space_mode = SpaceMode(self.space_combo.currentData())
        config.page_size = str(self.page_combo.currentData())
        config.margin_mm = float(self.margin_spin.value())
        config.preferred_cjk_font = str(self.font_combo.currentData())
        config.lineweight_scale = float(self.lw_scale_spin.value())
        config.min_lineweight_pt = float(self.lw_min_spin.value())
        config.max_workers = int(self.workers_spin.value())
        config.filter_outliers = self.outlier_chk.isChecked()
        config.overwrite_existing = self.overwrite_chk.isChecked()
        config.autocad_force_selectable_shx = self.acad_shx_chk.isChecked()
        config.auto_check_updates = self.auto_update_chk.isChecked()
        config.oda_converter_path = self.oda_edit.text().strip()
        config.autocad_console_path = self.acad_edit.text().strip()


class AboutDialog(QDialog):
    """关于对话框：展示唯一版本源名称、版本与当前检测到的双引擎状态。"""

    def __init__(self, config: ConvertConfig, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"关于 {APP_DISPLAY}")
        self.setFixedWidth(470)

        decoder = detect_dwg_decoder(config.oda_converter_path)
        acad = detect_autocad_console(config.autocad_console_path)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        title = QLabel(APP_DISPLAY)
        title.setStyleSheet("font-size: 20px; font-weight: 700; color: #0F172A;")
        sub = QLabel(APP_SUBTITLE)
        sub.setStyleSheet("font-size: 13px; color: #475569;")

        info_box = QFrame()
        info_box.setObjectName("CardFrame")
        info_layout = QVBoxLayout(info_box)
        info_layout.setSpacing(6)
        info_layout.addWidget(QLabel(f"软件版本:  {APP_VERSION}"))
        info_layout.addWidget(QLabel(f"发布方:      {APP_PUBLISHER}"))
        info_layout.addWidget(QLabel(f"内置解码器:  {decoder.display_name}"))
        info_layout.addWidget(
            QLabel(
                f"AutoCAD 引擎:  {acad.display_name if acad.available else '未检测到（使用内置引擎不受影响）'}"
            )
        )
        info_layout.addWidget(
            QLabel("PDF 特性:    100% 纯矢量路径 + 真实可选中/可搜索 TrueType 文本")
        )

        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        btn_box.button(QDialogButtonBox.StandardButton.Ok).setText("关闭")
        btn_box.accepted.connect(self.accept)

        layout.addWidget(title)
        layout.addWidget(sub)
        layout.addWidget(info_box)
        layout.addWidget(btn_box)
