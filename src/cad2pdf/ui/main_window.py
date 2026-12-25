"""CADBatchPDF 主窗口：拖拽批量导入、双引擎配置、极速并发出图与一键查看。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Sequence

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QDragEnterEvent, QDropEvent, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config_store import load_config, save_config
from ..core.autocad_engine import detect_autocad_console
from ..core.dwg_decoder import detect_dwg_decoder
from ..core.preview_service import PreviewService
from ..models import (
    BatchSummary,
    ColorMode,
    ConvertConfig,
    EngineType,
    FileJob,
    FileResult,
    OutputLocationMode,
)
from ..utils.paths import (
    collect_cad_jobs,
    format_file_size,
    get_resource_path,
    natural_sort_key,
)
from ..version import APP_DISPLAY, APP_SUBTITLE
from .preview_dialog import DrawingPreviewDialog, PreviewEntry
from .theme import APP_QSS
from .update_dialog import UpdateCheckThread, UpdateDialog
from .widgets import AboutDialog, AdvancedSettingsDialog, DropZoneWidget
from .worker_thread import BatchConvertWorker


class MainWindow(QMainWindow):
    def __init__(self, initial_inputs: Sequence[str] | None = None) -> None:
        super().__init__()
        self.setWindowTitle(APP_DISPLAY)
        self.resize(1160, 740)
        self.setMinimumSize(960, 620)
        self.setAcceptDrops(True)

        icon_path = get_resource_path("icons", "app.ico")
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))

        self.setStyleSheet(APP_QSS)

        self.config: ConvertConfig = load_config()
        self._jobs: list[FileJob] = []
        self._job_row_by_source: dict[str, int] = {}
        self._results_by_source: dict[str, FileResult] = {}
        self._worker: BatchConvertWorker | None = None
        self._last_summary: BatchSummary | None = None
        self._preview_service = PreviewService()
        self._latest_release_info = None
        self._bg_update_thread: UpdateCheckThread | None = None

        self._build_ui()
        self._apply_config_to_ui()
        self._refresh_engine_badges()

        if initial_inputs:
            self.add_paths(initial_inputs)

        if self.config.auto_check_updates:
            QTimer.singleShot(2500, self._start_silent_update_check)

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. 顶部品牌与引擎状态栏
        header = QFrame()
        header.setObjectName("HeaderBar")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 12, 18, 12)

        brand_icon_lbl = QLabel()
        brand_icon_lbl.setFixedSize(36, 36)
        for icon_name in ("app_icon_256.png", "app.ico"):
            ic_file = get_resource_path("icons", icon_name)
            if ic_file.is_file():
                pm = QPixmap(str(ic_file))
                if not pm.isNull():
                    brand_icon_lbl.setPixmap(
                        pm.scaled(
                            36,
                            36,
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
                    break

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = QLabel(APP_DISPLAY)
        title_lbl.setObjectName("AppTitleLabel")
        sub_lbl = QLabel(APP_SUBTITLE)
        sub_lbl.setObjectName("AppSubtitleLabel")
        title_col.addWidget(title_lbl)
        title_col.addWidget(sub_lbl)

        self.engine_badge = QLabel("引擎检测中...")
        self.engine_badge.setObjectName("EngineBadge")

        self.btn_update = QPushButton("检查更新")
        self.btn_update.clicked.connect(self._open_update_dialog)
        self.btn_advanced = QPushButton("高级设置")
        self.btn_advanced.clicked.connect(self._open_advanced_settings)
        self.btn_about = QPushButton("关于")
        self.btn_about.clicked.connect(self._open_about)

        header_layout.addWidget(brand_icon_lbl)
        header_layout.addSpacing(10)
        header_layout.addLayout(title_col)
        header_layout.addStretch()
        header_layout.addWidget(self.engine_badge)
        header_layout.addSpacing(10)
        header_layout.addWidget(self.btn_update)
        header_layout.addWidget(self.btn_advanced)
        header_layout.addWidget(self.btn_about)
        root_layout.addWidget(header)

        # 2. 中部左右主体区
        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(16, 14, 16, 12)
        body_layout.setSpacing(14)

        # 左侧：文件工具栏 + 拖拽区 / 队列表格
        left_card = QFrame()
        left_card.setObjectName("CardFrame")
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(14, 12, 14, 12)
        left_layout.setSpacing(10)

        tool_row = QHBoxLayout()
        tool_row.setSpacing(8)
        self.btn_add_files = QPushButton("+ 添加文件")
        self.btn_add_files.clicked.connect(self._choose_files)
        self.btn_add_folder = QPushButton("+ 添加文件夹")
        self.btn_add_folder.clicked.connect(self._choose_folder)
        self.chk_recursive = QCheckBox("含子目录")
        self.chk_recursive.setChecked(True)
        self.btn_remove = QPushButton("移除选中")
        self.btn_remove.clicked.connect(self._remove_selected)
        self.btn_clear = QPushButton("清空列表")
        self.btn_clear.clicked.connect(self._clear_all)
        self.btn_preview_selected = QPushButton("内置预览")
        self.btn_preview_selected.setEnabled(False)
        self.btn_preview_selected.clicked.connect(self._preview_selected_row)
        self.btn_retry_failed = QPushButton("↻ 仅重试失败")
        self.btn_retry_failed.setEnabled(False)
        self.btn_retry_failed.clicked.connect(self._retry_failed_only)

        tool_row.addWidget(self.btn_add_files)
        tool_row.addWidget(self.btn_add_folder)
        tool_row.addWidget(self.chk_recursive)
        tool_row.addStretch()
        tool_row.addWidget(self.btn_preview_selected)
        tool_row.addWidget(self.btn_retry_failed)
        tool_row.addWidget(self.btn_remove)
        tool_row.addWidget(self.btn_clear)
        left_layout.addLayout(tool_row)

        self.queue_stack = QStackedWidget()
        self.drop_zone = DropZoneWidget()
        self.drop_zone.clicked.connect(self._choose_files)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["图纸文件名", "格式/版本", "大小", "状态与矢量/文字校验", "耗时", "操作"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.cellDoubleClicked.connect(self._on_table_double_click)

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(5, 86)

        self.queue_stack.addWidget(self.drop_zone)
        self.queue_stack.addWidget(self.table)
        left_layout.addWidget(self.queue_stack, 1)

        self.queue_summary_lbl = QLabel("当前队列：0 份图纸（可直接将 DWG/DXF 或整个目录拖入窗口）")
        self.queue_summary_lbl.setObjectName("HintLabel")
        left_layout.addWidget(self.queue_summary_lbl)

        body_layout.addWidget(left_card, 1)

        # 右侧：出图配置与主操作区
        right_card = QFrame()
        right_card.setObjectName("CardFrame")
        right_card.setFixedWidth(340)
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(16, 14, 16, 14)
        right_layout.setSpacing(10)

        # 引擎选择
        lbl_eng = QLabel("1. 转换引擎")
        lbl_eng.setObjectName("SectionTitle")
        self.radio_builtin = QRadioButton("内置零依赖极速引擎（推荐默认）")
        self.radio_autocad = QRadioButton("本机 AutoCAD 原生无头引擎")
        self.lbl_engine_detail = QLabel("")
        self.lbl_engine_detail.setObjectName("HintLabel")
        self.lbl_engine_detail.setWordWrap(True)
        right_layout.addWidget(lbl_eng)
        right_layout.addWidget(self.radio_builtin)
        right_layout.addWidget(self.radio_autocad)
        right_layout.addWidget(self.lbl_engine_detail)

        right_layout.addWidget(self._make_divider())

        # 出图颜色样式
        lbl_color = QLabel("2. 出图颜色样式")
        lbl_color.setObjectName("SectionTitle")
        self.color_combo = QComboBox()
        self.color_combo.addItem("纯黑白工程出图（标准线宽，推荐）", ColorMode.MONOCHROME.value)
        self.color_combo.addItem("彩色原样（白底自动增对比度）", ColorMode.COLOR.value)
        self.color_combo.addItem("工程灰度出图", ColorMode.GRAYSCALE.value)
        right_layout.addWidget(lbl_color)
        right_layout.addWidget(self.color_combo)

        right_layout.addWidget(self._make_divider())

        # 导出方式（单文件 + 合并）
        lbl_mode = QLabel("3. 导出方式")
        lbl_mode.setObjectName("SectionTitle")
        self.chk_individual = QCheckBox("逐文件导出同名 PDF")
        self.chk_merge = QCheckBox("一键合并为多页 PDF（自动生成图号书签）")
        self.chk_merge.toggled.connect(self._on_merge_toggled)

        merge_name_row = QHBoxLayout()
        merge_name_row.addWidget(QLabel("合并文件名:"))
        self.edit_merged_name = QLineEdit()
        self.edit_merged_name.setPlaceholderText("合并图纸集.pdf")
        merge_name_row.addWidget(self.edit_merged_name)

        right_layout.addWidget(lbl_mode)
        right_layout.addWidget(self.chk_individual)
        right_layout.addWidget(self.chk_merge)
        right_layout.addLayout(merge_name_row)

        right_layout.addWidget(self._make_divider())

        # 输出目录
        lbl_out = QLabel("4. 输出位置")
        lbl_out.setObjectName("SectionTitle")
        self.output_mode_combo = QComboBox()
        self.output_mode_combo.addItem("输出到指定目录（保留原文件夹层级）", OutputLocationMode.CUSTOM_TREE.value)
        self.output_mode_combo.addItem("输出到指定目录（全部平铺）", OutputLocationMode.CUSTOM_FLAT.value)
        self.output_mode_combo.addItem("直接输出到原 DWG 同级目录", OutputLocationMode.SAME_DIR.value)
        self.output_mode_combo.currentIndexChanged.connect(self._on_output_mode_changed)

        out_dir_row = QHBoxLayout()
        self.edit_output_dir = QLineEdit()
        self.edit_output_dir.setPlaceholderText("请选择输出文件夹...")
        self.btn_browse_out = QPushButton("选择...")
        self.btn_browse_out.clicked.connect(self._choose_output_dir)
        out_dir_row.addWidget(self.edit_output_dir)
        out_dir_row.addWidget(self.btn_browse_out)

        right_layout.addWidget(lbl_out)
        right_layout.addWidget(self.output_mode_combo)
        right_layout.addLayout(out_dir_row)

        right_layout.addStretch()

        # 主转换按钮与结果快捷按钮
        self.btn_start = QPushButton("开始极速批量转换")
        self.btn_start.setObjectName("PrimaryButton")
        self.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start.clicked.connect(self._on_start_or_cancel)
        right_layout.addWidget(self.btn_start)

        quick_row = QHBoxLayout()
        self.btn_open_out_dir = QPushButton("打开输出目录")
        self.btn_open_out_dir.setEnabled(False)
        self.btn_open_out_dir.clicked.connect(self._open_output_folder)
        self.btn_open_merged = QPushButton("预览合并 PDF")
        self.btn_open_merged.setObjectName("SuccessButton")
        self.btn_open_merged.setVisible(False)
        self.btn_open_merged.clicked.connect(self._open_merged_pdf)
        quick_row.addWidget(self.btn_open_out_dir)
        quick_row.addWidget(self.btn_open_merged)
        right_layout.addLayout(quick_row)

        body_layout.addWidget(right_card, 0)
        root_layout.addWidget(body, 1)

        # 3. 底部进度条与状态栏
        footer = QFrame()
        footer.setObjectName("HeaderBar")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(18, 8, 18, 10)
        footer_layout.setSpacing(12)

        self.lbl_stage = QLabel("就绪：拖入 DWG/DXF 文件或文件夹即可开始批量转换")
        self.lbl_stage.setMinimumWidth(280)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.lbl_stats = QLabel("成功 0 | 失败 0")
        self.lbl_stats.setStyleSheet("font-weight: 600; color: #334155;")

        footer_layout.addWidget(self.lbl_stage, 1)
        footer_layout.addWidget(self.progress_bar, 1)
        footer_layout.addWidget(self.lbl_stats)
        root_layout.addWidget(footer)

    @staticmethod
    def _make_divider() -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color: #E2E8F0;")
        return line

    def _apply_config_to_ui(self) -> None:
        if self.config.engine == EngineType.AUTOCAD:
            self.radio_autocad.setChecked(True)
        else:
            self.radio_builtin.setChecked(True)

        cidx = self.color_combo.findData(self.config.color_mode.value)
        if cidx >= 0:
            self.color_combo.setCurrentIndex(cidx)

        self.chk_individual.setChecked(self.config.export_individual)
        self.chk_merge.setChecked(self.config.merge_to_single_pdf)
        self.edit_merged_name.setText(self.config.merged_pdf_name or "合并图纸集.pdf")
        self.edit_merged_name.setEnabled(self.config.merge_to_single_pdf)

        oidx = self.output_mode_combo.findData(self.config.output_mode.value)
        if oidx >= 0:
            self.output_mode_combo.setCurrentIndex(oidx)
        self.edit_output_dir.setText(self.config.output_dir)
        self._on_output_mode_changed()

    def _collect_config_from_ui(self) -> ConvertConfig:
        self.config.engine = (
            EngineType.AUTOCAD if self.radio_autocad.isChecked() else EngineType.BUILTIN
        )
        self.config.color_mode = ColorMode(self.color_combo.currentData())
        self.config.export_individual = self.chk_individual.isChecked()
        self.config.merge_to_single_pdf = self.chk_merge.isChecked()
        self.config.merged_pdf_name = self.edit_merged_name.text().strip() or "合并图纸集.pdf"
        self.config.output_mode = OutputLocationMode(self.output_mode_combo.currentData())
        self.config.output_dir = self.edit_output_dir.text().strip()
        return self.config

    def _refresh_engine_badges(self) -> None:
        decoder = detect_dwg_decoder(self.config.oda_converter_path)
        acad = detect_autocad_console(self.config.autocad_console_path)

        self.engine_badge.setText(f"内置内核: {decoder.display_name}")
        if acad.available:
            self.radio_autocad.setText(f"{acad.display_name}（可用）")
            self.radio_autocad.setEnabled(True)
            self.lbl_engine_detail.setText(
                f"内置引擎支持免装 CAD 极速矢量输出；同时已检测到 {acad.display_name}，可随时切换。"
            )
        else:
            self.radio_autocad.setText("本机 AutoCAD 原生无头引擎（未安装）")
            self.radio_autocad.setEnabled(False)
            if self.radio_autocad.isChecked():
                self.radio_builtin.setChecked(True)
            self.lbl_engine_detail.setText(
                "未检测到本机 AutoCAD，已自动启用零依赖内置矢量引擎（全矢量路径 + 可选中中文）。"
            )

    def _on_merge_toggled(self, checked: bool) -> None:
        self.edit_merged_name.setEnabled(checked)

    def _on_output_mode_changed(self) -> None:
        mode = OutputLocationMode(self.output_mode_combo.currentData())
        needs_dir = mode != OutputLocationMode.SAME_DIR
        self.edit_output_dir.setEnabled(needs_dir)
        self.btn_browse_out.setEnabled(needs_dir)

    # ---------------- 拖拽与文件导入 ----------------

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self.add_paths(paths)
            event.acceptProposedAction()

    def _choose_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "选择 CAD 图纸文件",
            "",
            "CAD 图纸 (*.dwg *.dxf);;所有文件 (*.*)",
        )
        if files:
            self.add_paths(files)

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择包含 CAD 图纸的文件夹")
        if folder:
            self.add_paths([folder])

    def _choose_output_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "选择 PDF 输出目录",
            self.edit_output_dir.text().strip(),
        )
        if folder:
            self.edit_output_dir.setText(folder)

    def add_paths(self, raw_paths: Sequence[str]) -> None:
        new_jobs = collect_cad_jobs(raw_paths, recursive=self.chk_recursive.isChecked())
        if not new_jobs:
            QMessageBox.information(
                self,
                APP_DISPLAY,
                "未在所选内容中找到有效的 .dwg 或 .dxf 图纸文件。",
            )
            return

        existing_norms = {os.path.normcase(j.source_path) for j in self._jobs}
        added = 0
        for job in new_jobs:
            norm = os.path.normcase(job.source_path)
            if norm not in existing_norms:
                existing_norms.add(norm)
                self._jobs.append(job)
                added += 1

        self._jobs.sort(
            key=lambda j: (
                natural_sort_key(j.relative_dir),
                natural_sort_key(Path(j.source_path).name),
            )
        )

        # 若尚未设置输出目录，自动默认设置为首个输入目录旁的 "PDF导出" 子目录，真正做到零配置一键转换
        if not self.edit_output_dir.text().strip() and self._jobs:
            first_input = Path(raw_paths[0]).resolve()
            base_dir = first_input if first_input.is_dir() else first_input.parent
            self.edit_output_dir.setText(str(base_dir / "PDF导出"))
            if first_input.is_dir() and self.edit_merged_name.text().strip() in (
                "",
                "合并图纸集.pdf",
            ):
                self.edit_merged_name.setText(f"{first_input.name}_图纸合集.pdf")

        self._rebuild_table()
        self.lbl_stage.setText(f"已添加 {added} 份图纸（队列共 {len(self._jobs)} 份），点击右侧按钮即可极速转换")

    def _rebuild_table(self) -> None:
        self._job_row_by_source.clear()
        self.table.setRowCount(len(self._jobs))

        for row, job in enumerate(self._jobs):
            self._job_row_by_source[job.source_path] = row
            p = Path(job.source_path)
            display_name = str(Path(job.relative_dir) / p.name) if job.relative_dir else p.name

            name_item = QTableWidgetItem(display_name)
            name_item.setToolTip(job.source_path)
            ver_item = QTableWidgetItem(job.dwg_version)
            size_item = QTableWidgetItem(format_file_size(job.file_size_bytes))
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            self.table.setItem(row, 0, name_item)
            self.table.setItem(row, 1, ver_item)
            self.table.setItem(row, 2, size_item)

            prev_res = self._results_by_source.get(job.source_path)
            if prev_res is not None:
                self._render_result_row(row, prev_res)
            else:
                self.table.setItem(row, 3, QTableWidgetItem("等待转换"))
                self.table.setItem(row, 4, QTableWidgetItem("-"))
                self._set_preview_action_button(row, "预览")

        self.queue_stack.setCurrentIndex(1 if self._jobs else 0)
        self.btn_preview_selected.setEnabled(bool(self._jobs))
        total_size = sum(j.file_size_bytes for j in self._jobs)
        self.queue_summary_lbl.setText(
            f"当前队列：{len(self._jobs)} 份图纸（共 {format_file_size(total_size)}）  |  提示：点击「预览」或双击任意行，即可在软件内直接预览图纸/PDF"
        )
        self._update_retry_button()

    def _set_preview_action_button(self, row: int, label: str = "预览") -> None:
        btn = QPushButton(label)
        btn.setStyleSheet("padding: 2px 10px; font-size: 12px;")
        btn.clicked.connect(lambda _chk=False, r=row: self._open_builtin_preview_at(r))
        self.table.setCellWidget(row, 5, btn)

    def _remove_selected(self) -> None:
        rows = sorted(
            {idx.row() for idx in self.table.selectionModel().selectedRows()},
            reverse=True,
        )
        if not rows:
            return
        for row in rows:
            if 0 <= row < len(self._jobs):
                src = self._jobs[row].source_path
                self._results_by_source.pop(src, None)
                del self._jobs[row]
        self._rebuild_table()

    def _clear_all(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        self._jobs.clear()
        self._results_by_source.clear()
        self._last_summary = None
        self.btn_open_merged.setVisible(False)
        self.progress_bar.setValue(0)
        self.lbl_stats.setText("成功 0 | 失败 0")
        self._rebuild_table()

    # ---------------- 批量转换执行与回调 ----------------

    def _on_start_or_cancel(self) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.request_cancel()
            self.btn_start.setEnabled(False)
            self.btn_start.setText("正在取消...")
            self.lbl_stage.setText("正在停止剩余任务，请稍候...")
            return

        if not self._jobs:
            QMessageBox.information(self, APP_DISPLAY, "请先拖入或添加待转换的 CAD 文件。")
            return

        self._start_batch(self._jobs)

    def _retry_failed_only(self) -> None:
        failed_jobs = [
            j
            for j in self._jobs
            if j.source_path in self._results_by_source
            and not self._results_by_source[j.source_path].success
        ]
        if failed_jobs:
            self._start_batch(failed_jobs)

    def _start_batch(self, target_jobs: Sequence[FileJob]) -> None:
        cfg = self._collect_config_from_ui()
        if not cfg.export_individual and not cfg.merge_to_single_pdf:
            QMessageBox.warning(
                self,
                APP_DISPLAY,
                "请至少勾选「逐文件导出同名 PDF」或「一键合并为多页 PDF」中的一项。",
            )
            return

        if cfg.output_mode != OutputLocationMode.SAME_DIR and not cfg.output_dir:
            QMessageBox.warning(self, APP_DISPLAY, "请先选择 PDF 输出目录，或切换为「输出到原 DWG 同级目录」。")
            return

        save_config(cfg)

        for job in target_jobs:
            self._results_by_source.pop(job.source_path, None)
            row = self._job_row_by_source.get(job.source_path)
            if row is not None:
                self.table.setItem(row, 3, QTableWidgetItem("排队中..."))
                self.table.setItem(row, 4, QTableWidgetItem("-"))
                self.table.removeCellWidget(row, 5)
                self.table.setItem(row, 5, QTableWidgetItem(""))

        self._set_running_ui_state(True, len(target_jobs))

        self._worker = BatchConvertWorker(target_jobs, cfg, parent=self)
        self._worker.stage_changed.connect(self._on_stage_changed)
        self._worker.file_started.connect(self._on_file_started)
        self._worker.file_finished.connect(self._on_file_finished)
        self._worker.batch_finished.connect(self._on_batch_finished)
        self._worker.start()

    def _set_running_ui_state(self, running: bool, total_count: int = 0) -> None:
        for w in (
            self.btn_add_files,
            self.btn_add_folder,
            self.btn_remove,
            self.btn_clear,
            self.btn_advanced,
            self.radio_builtin,
            self.color_combo,
            self.chk_individual,
            self.chk_merge,
            self.output_mode_combo,
        ):
            w.setEnabled(not running)
        if not running:
            self._refresh_engine_badges()
            self._on_output_mode_changed()
            self._on_merge_toggled(self.chk_merge.isChecked())

        if running:
            self.btn_retry_failed.setEnabled(False)
            self.btn_open_merged.setVisible(False)
            self.btn_start.setObjectName("DangerButton")
            self.btn_start.setText("取消转换")
            self.btn_start.setEnabled(True)
            self.progress_bar.setRange(0, max(1, total_count))
            self.progress_bar.setValue(0)
            self.lbl_stats.setText(f"0 / {total_count}")
        else:
            self.btn_start.setObjectName("PrimaryButton")
            self.btn_start.setText("开始极速批量转换")
            self.btn_start.setEnabled(True)
        # 刷新 QSS 对象名样式
        self.btn_start.style().unpolish(self.btn_start)
        self.btn_start.style().polish(self.btn_start)

    def _on_stage_changed(self, msg: str) -> None:
        self.lbl_stage.setText(msg)

    def _on_file_started(self, source_path: str) -> None:
        row = self._job_row_by_source.get(source_path)
        if row is not None:
            item = QTableWidgetItem("转换中...")
            item.setForeground(QColor("#1D4ED8"))
            self.table.setItem(row, 3, item)

    def _on_file_finished(self, res: FileResult) -> None:
        self._results_by_source[res.source_path] = res
        row = self._job_row_by_source.get(res.source_path)
        if row is not None:
            self._render_result_row(row, res)

        done_count = self.progress_bar.value() + 1
        self.progress_bar.setValue(min(done_count, self.progress_bar.maximum()))
        succ = sum(1 for r in self._results_by_source.values() if r.success)
        fail = sum(1 for r in self._results_by_source.values() if not r.success)
        self.lbl_stats.setText(f"成功 {succ} | 失败 {fail}")

    def _render_result_row(self, row: int, res: FileResult) -> None:
        if res.success:
            if res.raster_image_count == 0 and res.extracted_char_count > 0:
                status_text = (
                    f"✔ 纯矢量({res.vector_path_count}) · 可选文字({res.extracted_char_count}字)"
                )
            elif res.raster_image_count == 0:
                status_text = f"✔ 纯矢量({res.vector_path_count})"
            else:
                status_text = f"✔ 已导出 ({res.page_count}页)"
            item = QTableWidgetItem(status_text)
            item.setForeground(QColor("#059669"))
            if res.warnings:
                item.setToolTip("\n".join(res.warnings))
            self.table.setItem(row, 3, item)

            time_item = QTableWidgetItem(f"{res.elapsed_ms / 1000:.2f} s")
            time_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 4, time_item)
            self._set_preview_action_button(row, "预览 PDF")
        else:
            item = QTableWidgetItem(f"✖ 失败: {res.error_message}")
            item.setForeground(QColor("#DC2626"))
            item.setToolTip(res.error_message)
            self.table.setItem(row, 3, item)
            self.table.setItem(row, 4, QTableWidgetItem(f"{res.elapsed_ms / 1000:.2f} s"))
            self._set_preview_action_button(row, "预览")

    def _on_batch_finished(self, summary: BatchSummary) -> None:
        self._last_summary = summary
        self._set_running_ui_state(False)
        self._update_retry_button()

        elapsed_s = summary.total_elapsed_ms / 1000.0
        if summary.cancelled:
            self.lbl_stage.setText(
                f"已取消：已完成 {summary.succeeded}/{summary.total_files} 份，用时 {elapsed_s:.2f} 秒"
            )
        elif summary.error_message:
            self.lbl_stage.setText(f"完成但存在提示：{summary.error_message}")
        else:
            extra = ""
            if summary.merged_pdf_path:
                extra = f"，已合并 {summary.merged_page_count} 页（含 {summary.merged_bookmark_count} 个图号书签）"
            self.lbl_stage.setText(
                f"全部完成：成功 {summary.succeeded}/{summary.total_files} 份，总耗时 {elapsed_s:.2f} 秒{extra}"
            )

        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100 if not summary.cancelled else self.progress_bar.value())
        self.lbl_stats.setText(
            f"成功 {summary.succeeded} | 失败 {summary.failed} | 用时 {elapsed_s:.2f}s"
        )

        self.btn_open_out_dir.setEnabled(summary.succeeded > 0)
        if summary.merged_pdf_path and Path(summary.merged_pdf_path).is_file():
            self.btn_open_merged.setVisible(True)
        else:
            self.btn_open_merged.setVisible(False)

        if summary.error_message:
            QMessageBox.warning(self, APP_DISPLAY, summary.error_message)

    def _update_retry_button(self) -> None:
        has_failed = any(not r.success for r in self._results_by_source.values())
        self.btn_retry_failed.setEnabled(has_failed)

    # ---------------- 内置预览、辅助弹窗与快捷打开 ----------------

    def _preview_selected_row(self) -> None:
        if not self._jobs:
            return
        selected = self.table.selectionModel().selectedRows()
        row = selected[0].row() if selected else 0
        self._open_builtin_preview_at(row)

    def _open_builtin_preview_at(self, row: int) -> None:
        if not (0 <= row < len(self._jobs)):
            return
        cfg = self._collect_config_from_ui()
        entries: list[PreviewEntry] = []
        for job in self._jobs:
            res = self._results_by_source.get(job.source_path)
            existing_pdf = (
                res.output_pdf_path
                if (res and res.success and res.output_pdf_path and Path(res.output_pdf_path).is_file())
                else None
            )
            entries.append(
                PreviewEntry(
                    source_path=job.source_path,
                    display_name=Path(job.source_path).name,
                    existing_pdf_path=existing_pdf,
                )
            )
        dlg = DrawingPreviewDialog(
            self._preview_service,
            entries,
            row,
            cfg,
            parent=self,
        )
        dlg.exec()

    def _on_table_double_click(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._jobs):
            self._open_builtin_preview_at(row)

    def _open_local_file(self, path: str) -> None:
        if Path(path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _open_output_folder(self) -> None:
        cfg = self._collect_config_from_ui()
        if cfg.output_mode != OutputLocationMode.SAME_DIR and cfg.output_dir:
            target = Path(cfg.output_dir)
            if target.exists():
                self._open_local_file(str(target))
                return
        if self._last_summary:
            for r in self._last_summary.results:
                if r.success and r.output_pdf_path:
                    self._open_local_file(str(Path(r.output_pdf_path).parent))
                    return

    def _open_merged_pdf(self) -> None:
        if self._last_summary and self._last_summary.merged_pdf_path:
            merged_p = Path(self._last_summary.merged_pdf_path)
            if merged_p.is_file():
                cfg = self._collect_config_from_ui()
                entry = PreviewEntry(
                    source_path=str(merged_p),
                    display_name=merged_p.name,
                    existing_pdf_path=str(merged_p),
                )
                dlg = DrawingPreviewDialog(
                    self._preview_service,
                    [entry],
                    0,
                    cfg,
                    parent=self,
                )
                dlg.exec()

    def _open_advanced_settings(self) -> None:
        self._collect_config_from_ui()
        dlg = AdvancedSettingsDialog(self.config, parent=self)
        if dlg.exec():
            dlg.apply_to_config(self.config)
            save_config(self.config)
            self._refresh_engine_badges()

    def _start_silent_update_check(self) -> None:
        if self._bg_update_thread and self._bg_update_thread.isRunning():
            return
        t = UpdateCheckThread(timeout=5.0, parent=self)
        t.checked.connect(self._on_silent_update_checked)
        self._bg_update_thread = t
        t.start()

    def _on_silent_update_checked(self, info) -> None:
        self._latest_release_info = info
        if info.has_update:
            self.btn_update.setText(f"发现新版 v{info.latest_version}")
            self.btn_update.setObjectName("SuccessButton")
            self.btn_update.style().unpolish(self.btn_update)
            self.btn_update.style().polish(self.btn_update)

    def _open_update_dialog(self) -> None:
        preloaded = (
            self._latest_release_info
            if (self._latest_release_info and self._latest_release_info.has_update)
            else None
        )
        UpdateDialog(preloaded_info=preloaded, parent=self).exec()

    def _open_about(self) -> None:
        self._collect_config_from_ui()
        AboutDialog(self.config, parent=self).exec()

    def closeEvent(self, event) -> None:
        if self._worker and self._worker.isRunning():
            reply = QMessageBox.question(
                self,
                APP_DISPLAY,
                "当前仍有 CAD 图纸正在转换中，确定要中断并退出吗？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._worker.request_cancel()
            self._worker.wait(3000)
        save_config(self._collect_config_from_ui())
        self._preview_service.cleanup()
        super().closeEvent(event)
