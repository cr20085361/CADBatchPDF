"""内置零外部依赖 CAD / PDF 交互式预览窗口（滚轮缩放、平移、动态高清重绘、书签目录与 Ctrl+F 文本检索）。"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from PyQt6.QtCore import QPointF, QRectF, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QDesktopServices,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..core.preview_service import PreviewDocumentInfo, PreviewService, RenderedPageImage
from ..models import ColorMode, ConvertConfig
from ..version import APP_DISPLAY
from .theme import APP_QSS


@dataclass
class PreviewEntry:
    """预览队列中的单个条目（可为未转换 DWG/DXF、已导出单页 PDF 或合并多页 PDF）。"""

    source_path: str
    display_name: str
    existing_pdf_path: str | None = None


class _PreviewPrepareWorker(QThread):
    finished_ok = pyqtSignal(int, object, object)  # request_id, PreviewDocumentInfo, RenderedPageImage
    finished_err = pyqtSignal(int, str)

    def __init__(
        self,
        request_id: int,
        service: PreviewService,
        entry: PreviewEntry,
        config: ConvertConfig,
        page_index: int = 0,
        dpi: int = 150,
        rotation_deg: int = 0,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._req_id = request_id
        self._service = service
        self._entry = entry
        self._config = copy.deepcopy(config)
        self._page_index = page_index
        self._dpi = dpi
        self._rotation_deg = rotation_deg

    def run(self) -> None:
        try:
            info = self._service.prepare_preview(
                self._entry.source_path,
                self._config,
                existing_pdf_path=self._entry.existing_pdf_path,
            )
            page_idx = max(0, min(self._page_index, info.page_count - 1))
            rendered = self._service.render_page(
                info.preview_pdf_path,
                page_idx,
                dpi=self._dpi,
                rotation_deg=self._rotation_deg,
            )
            self.finished_ok.emit(self._req_id, info, rendered)
        except Exception as exc:
            self.finished_err.emit(self._req_id, str(exc))


class InteractiveDrawingCanvas(QGraphicsView):
    """支持光标中心滚轮缩放、左键拖拽平移、高清矢量重绘与文本高亮的图纸画布。"""

    zoom_changed = pyqtSignal(float)  # 当前逻辑缩放比例 (1.0 = 100%)
    hd_rerender_requested = pyqtSignal(int)  # 建议重绘 DPI

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QBrush(QColor("#DCE3EC")))
        self.setFrameShape(QFrame.Shape.NoFrame)

        self._pixmap_item: QGraphicsPixmapItem | None = None
        self._paper_shadow_item: QGraphicsRectItem | None = None
        self._highlight_items: list[QGraphicsRectItem] = []

        self._base_w_pt: float = 0.0
        self._base_h_pt: float = 0.0
        self._current_dpi: int = 150
        self._rotation_deg: int = 0
        self._logical_zoom: float = 1.0  # 相对 96 DPI (1:1 屏幕物理尺寸)

        self._hd_timer = QTimer(self)
        self._hd_timer.setSingleShot(True)
        self._hd_timer.setInterval(150)
        self._hd_timer.timeout.connect(self._emit_hd_request)

    def set_rendered_page(
        self,
        rendered: RenderedPageImage,
        *,
        rotation_deg: int = 0,
        fit_to_view: bool = False,
        preserve_view: bool = False,
    ) -> None:
        old_center_ratio: tuple[float, float] | None = None
        old_zoom = self._logical_zoom
        if preserve_view and self._pixmap_item is not None:
            old_rect = self._pixmap_item.boundingRect()
            if old_rect.width() > 0 and old_rect.height() > 0:
                vc = self.mapToScene(self.viewport().rect().center())
                old_center_ratio = (vc.x() / old_rect.width(), vc.y() / old_rect.height())

        pm = QPixmap()
        pm.loadFromData(rendered.png_bytes, "PNG")

        self._scene.clear()
        self._highlight_items.clear()

        self._current_dpi = rendered.dpi
        self._rotation_deg = rotation_deg % 360
        self._base_w_pt = rendered.page_width_pt
        self._base_h_pt = rendered.page_height_pt

        # 图纸投影底框
        shadow = QGraphicsRectItem(4, 5, pm.width(), pm.height())
        shadow.setBrush(QBrush(QColor(15, 23, 42, 36)))
        shadow.setPen(QPen(Qt.PenStyle.NoPen))
        shadow.setZValue(-1)
        self._scene.addItem(shadow)
        self._paper_shadow_item = shadow

        item = QGraphicsPixmapItem(pm)
        item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._scene.addItem(item)
        self._pixmap_item = item

        pad = max(60, int(max(pm.width(), pm.height()) * 0.08))
        self._scene.setSceneRect(-pad, -pad, pm.width() + 2 * pad, pm.height() + 2 * pad)

        if fit_to_view:
            self.fit_to_window()
        elif preserve_view and old_center_ratio is not None:
            self._apply_logical_zoom(old_zoom)
            self.centerOn(
                old_center_ratio[0] * pm.width(),
                old_center_ratio[1] * pm.height(),
            )
        else:
            self._apply_logical_zoom(self._logical_zoom)

    def set_search_highlights(
        self,
        normalized_rects: Sequence[tuple[float, float, float, float]],
    ) -> None:
        for it in self._highlight_items:
            self._scene.removeItem(it)
        self._highlight_items.clear()

        if self._pixmap_item is None or not normalized_rects:
            return

        w = self._pixmap_item.pixmap().width()
        h = self._pixmap_item.pixmap().height()
        rot = self._rotation_deg % 360

        first_rect: QRectF | None = None
        for x0, y0, x1, y1 in normalized_rects:
            # 按当前旋转角度将归一化 PDF 页面坐标映射到当前渲染图像坐标
            if rot == 0:
                rx0, ry0, rx1, ry1 = x0, y0, x1, y1
            elif rot == 90:
                rx0, ry0, rx1, ry1 = 1.0 - y1, x0, 1.0 - y0, x1
            elif rot == 180:
                rx0, ry0, rx1, ry1 = 1.0 - x1, 1.0 - y1, 1.0 - x0, 1.0 - y0
            else:  # 270
                rx0, ry0, rx1, ry1 = y0, 1.0 - x1, y1, 1.0 - x0

            rect = QRectF(
                rx0 * w - 2,
                ry0 * h - 2,
                max(6.0, (rx1 - rx0) * w + 4),
                max(6.0, (ry1 - ry0) * h + 4),
            )
            box = QGraphicsRectItem(rect)
            box.setBrush(QBrush(QColor(250, 204, 21, 125)))
            box.setPen(QPen(QColor("#D97706"), 2.0))
            box.setZValue(10)
            self._scene.addItem(box)
            self._highlight_items.append(box)
            if first_rect is None:
                first_rect = rect

        if first_rect is not None:
            self.ensureVisible(first_rect, 80, 80)

    def fit_to_window(self) -> None:
        if self._pixmap_item is None:
            return
        pm_rect = self._pixmap_item.boundingRect()
        if pm_rect.width() <= 0 or pm_rect.height() <= 0:
            return
        vp = self.viewport().rect()
        if vp.width() <= 20 or vp.height() <= 20:
            return
        scale_x = (vp.width() - 36) / pm_rect.width()
        scale_y = (vp.height() - 36) / pm_rect.height()
        view_scale = max(0.05, min(scale_x, scale_y))
        self.resetTransform()
        self.scale(view_scale, view_scale)
        self._logical_zoom = view_scale * (self._current_dpi / 96.0)
        self.centerOn(pm_rect.center())
        self.zoom_changed.emit(self._logical_zoom)

    def zoom_actual_size(self) -> None:
        self._apply_logical_zoom(1.0)
        self._schedule_hd_check()

    def zoom_step(self, factor: float) -> None:
        new_zoom = max(0.15, min(8.0, self._logical_zoom * factor))
        self._apply_logical_zoom(new_zoom)
        self._schedule_hd_check()

    def _apply_logical_zoom(self, target_zoom: float) -> None:
        self._logical_zoom = max(0.15, min(8.0, target_zoom))
        view_scale = self._logical_zoom * (96.0 / max(72, self._current_dpi))
        self.resetTransform()
        self.scale(view_scale, view_scale)
        self.zoom_changed.emit(self._logical_zoom)

    def wheelEvent(self, event) -> None:
        if self._pixmap_item is None:
            super().wheelEvent(event)
            return
        delta = event.angleDelta().y()
        if delta == 0:
            return
        factor = 1.18 if delta > 0 else (1.0 / 1.18)
        new_zoom = max(0.15, min(8.0, self._logical_zoom * factor))
        actual_factor = new_zoom / max(self._logical_zoom, 1e-6)
        self._logical_zoom = new_zoom
        self.scale(actual_factor, actual_factor)
        self.zoom_changed.emit(self._logical_zoom)
        self._schedule_hd_check()

    def _schedule_hd_check(self) -> None:
        # 放大到当前渲染 DPI 之上时，触发后台高清矢量重绘以保持线条文字刀锋锐利
        desired_dpi = int(max(120, min(420, round(self._logical_zoom * 115))))
        if abs(desired_dpi - self._current_dpi) >= 55 and desired_dpi > self._current_dpi:
            self._hd_timer.start()

    def _emit_hd_request(self) -> None:
        desired_dpi = int(max(120, min(420, round(self._logical_zoom * 115))))
        if desired_dpi > self._current_dpi + 35:
            self.hd_rerender_requested.emit(desired_dpi)


class DrawingPreviewDialog(QDialog):
    """内置零外部依赖 CAD / PDF 图纸预览对话框。"""

    def __init__(
        self,
        service: PreviewService,
        entries: Sequence[PreviewEntry],
        current_index: int,
        config: ConvertConfig,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"内置矢量预览 - {APP_DISPLAY}")
        self.resize(1180, 780)
        self.setMinimumSize(880, 580)
        self.setStyleSheet(APP_QSS)

        self._service = service
        self._entries = list(entries)
        self._current_index = max(0, min(current_index, max(0, len(self._entries) - 1)))
        self._config = copy.deepcopy(config)

        self._current_info: PreviewDocumentInfo | None = None
        self._current_page: int = 0
        self._rotation_deg: int = 0
        self._request_seq: int = 0
        self._active_worker: _PreviewPrepareWorker | None = None
        self._last_search_rects: list[tuple[float, float, float, float]] = []

        self._build_ui()
        self._bind_shortcuts()

        if self._entries:
            self._load_current_entry(fit_to_view=True)

    def _build_ui(self) -> None:
        self.canvas = InteractiveDrawingCanvas()
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.canvas.hd_rerender_requested.connect(self._on_hd_rerender)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 1. 顶部操作工具栏
        toolbar = QFrame()
        toolbar.setObjectName("HeaderBar")
        tb_layout = QHBoxLayout(toolbar)
        tb_layout.setContentsMargins(14, 8, 14, 8)
        tb_layout.setSpacing(8)

        # 队列上一张/下一张
        self.btn_prev_file = QPushButton("← 上一张")
        self.btn_prev_file.clicked.connect(self._prev_entry)
        self.btn_next_file = QPushButton("下一张 →")
        self.btn_next_file.clicked.connect(self._next_entry)
        self.lbl_file_title = QLabel("加载中...")
        self.lbl_file_title.setStyleSheet("font-weight: 700; font-size: 14px; color: #0F172A;")

        # 多页 PDF 翻页控件
        self.page_bar = QWidget()
        pb_layout = QHBoxLayout(self.page_bar)
        pb_layout.setContentsMargins(0, 0, 0, 0)
        pb_layout.setSpacing(4)
        self.btn_prev_page = QPushButton("上一页")
        self.btn_prev_page.clicked.connect(self._prev_page)
        self.lbl_page_num = QLabel("1 / 1")
        self.lbl_page_num.setStyleSheet("font-weight: 600; padding: 0 6px; color: #334155;")
        self.btn_next_page = QPushButton("下一页")
        self.btn_next_page.clicked.connect(self._next_page)
        pb_layout.addWidget(self.btn_prev_page)
        pb_layout.addWidget(self.lbl_page_num)
        pb_layout.addWidget(self.btn_next_page)
        self.page_bar.setVisible(False)

        # 缩放与旋转控件
        self.btn_zoom_out = QPushButton("−")
        self.btn_zoom_out.setFixedWidth(32)
        self.btn_zoom_out.clicked.connect(lambda: self.canvas.zoom_step(1.0 / 1.25))
        self.lbl_zoom = QLabel("100%")
        self.lbl_zoom.setFixedWidth(48)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_zoom.setStyleSheet("font-weight: 600; color: #1E293B;")
        self.btn_zoom_in = QPushButton("+")
        self.btn_zoom_in.setFixedWidth(32)
        self.btn_zoom_in.clicked.connect(lambda: self.canvas.zoom_step(1.25))
        self.btn_fit = QPushButton("适合窗口")
        self.btn_fit.clicked.connect(self.canvas.fit_to_window)
        self.btn_actual = QPushButton("1:1")
        self.btn_actual.clicked.connect(self.canvas.zoom_actual_size)
        self.btn_rotate = QPushButton("旋转 90°")
        self.btn_rotate.clicked.connect(self._rotate_90)

        # 预览颜色切换（仅未导出 CAD 实时预览时启用）
        self.color_combo = QComboBox()
        self.color_combo.addItem("黑白预览", ColorMode.MONOCHROME.value)
        self.color_combo.addItem("彩色预览", ColorMode.COLOR.value)
        self.color_combo.addItem("灰度预览", ColorMode.GRAYSCALE.value)
        cidx = self.color_combo.findData(self._config.color_mode.value)
        if cidx >= 0:
            self.color_combo.setCurrentIndex(cidx)
        self.color_combo.currentIndexChanged.connect(self._on_preview_color_changed)

        tb_layout.addWidget(self.btn_prev_file)
        tb_layout.addWidget(self.btn_next_file)
        tb_layout.addSpacing(4)
        tb_layout.addWidget(self.lbl_file_title, 1)
        tb_layout.addWidget(self.page_bar)
        tb_layout.addWidget(self.color_combo)
        tb_layout.addWidget(self.btn_zoom_out)
        tb_layout.addWidget(self.lbl_zoom)
        tb_layout.addWidget(self.btn_zoom_in)
        tb_layout.addWidget(self.btn_fit)
        tb_layout.addWidget(self.btn_actual)
        tb_layout.addWidget(self.btn_rotate)
        root.addWidget(toolbar)

        # 2. 第二行：内置文本搜索栏（Ctrl+F）+ 复制文字 + 外部打开
        search_bar = QFrame()
        search_bar.setStyleSheet("background-color: #F8FAFC; border-bottom: 1px solid #E2E8F0;")
        sb_layout = QHBoxLayout(search_bar)
        sb_layout.setContentsMargins(14, 6, 14, 6)
        sb_layout.setSpacing(8)

        self.edit_search = QLineEdit()
        self.edit_search.setPlaceholderText("Ctrl+F 在当前图纸中检索图号、中文零件名或尺寸（如 Ø、±0.1）...")
        self.edit_search.setMaximumWidth(420)
        self.edit_search.returnPressed.connect(self._run_text_search)
        self.btn_search = QPushButton("搜索高亮")
        self.btn_search.clicked.connect(self._run_text_search)
        self.btn_clear_search = QPushButton("清除")
        self.btn_clear_search.clicked.connect(self._clear_search)
        self.lbl_search_status = QLabel("")
        self.lbl_search_status.setObjectName("HintLabel")

        self.btn_copy_text = QPushButton("复制本页文字")
        self.btn_copy_text.clicked.connect(self._copy_page_text)
        self.btn_open_external = QPushButton("用系统程序打开")
        self.btn_open_external.clicked.connect(self._open_in_external_app)

        sb_layout.addWidget(QLabel("内置文本检索:"))
        sb_layout.addWidget(self.edit_search)
        sb_layout.addWidget(self.btn_search)
        sb_layout.addWidget(self.btn_clear_search)
        sb_layout.addWidget(self.lbl_search_status)
        sb_layout.addStretch()
        sb_layout.addWidget(self.btn_copy_text)
        sb_layout.addWidget(self.btn_open_external)
        root.addWidget(search_bar)

        # 3. 中部主体：左侧书签目录（多页带书签时显示） + 右侧交互图纸画布
        self.splitter = QSplitter(Qt.Orientation.Horizontal)

        self.bookmark_panel = QFrame()
        self.bookmark_panel.setFixedWidth(250)
        self.bookmark_panel.setStyleSheet("background-color: #FFFFFF; border-right: 1px solid #DCE3EC;")
        bm_layout = QVBoxLayout(self.bookmark_panel)
        bm_layout.setContentsMargins(10, 10, 10, 10)
        bm_layout.setSpacing(6)
        bm_title = QLabel("图号书签目录")
        bm_title.setObjectName("SectionTitle")
        self.bookmark_list = QListWidget()
        self.bookmark_list.setStyleSheet(
            "QListWidget { border: 1px solid #E2E8F0; border-radius: 6px; padding: 4px; }"
            "QListWidget::item { padding: 6px 8px; border-radius: 4px; }"
            "QListWidget::item:selected { background-color: #DBEAFE; color: #1D4ED8; font-weight: 600; }"
        )
        self.bookmark_list.itemClicked.connect(self._on_bookmark_clicked)
        bm_layout.addWidget(bm_title)
        bm_layout.addWidget(self.bookmark_list, 1)
        self.bookmark_panel.setVisible(False)

        canvas_container = QWidget()
        cc_layout = QVBoxLayout(canvas_container)
        cc_layout.setContentsMargins(0, 0, 0, 0)
        cc_layout.setSpacing(0)

        self.lbl_loading = QLabel("正在使用内置矢量引擎解析图纸，请稍候...")
        self.lbl_loading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_loading.setStyleSheet(
            "background-color: #EFF6FF; color: #1D4ED8; font-weight: 600; padding: 10px; "
            "border-bottom: 1px solid #BFDBFE;"
        )
        self.lbl_loading.setVisible(False)

        cc_layout.addWidget(self.lbl_loading)
        cc_layout.addWidget(self.canvas, 1)

        self.splitter.addWidget(self.bookmark_panel)
        self.splitter.addWidget(canvas_container)
        self.splitter.setStretchFactor(1, 1)
        root.addWidget(self.splitter, 1)

        # 4. 底部矢量与文字体检信息条
        footer = QFrame()
        footer.setObjectName("HeaderBar")
        f_layout = QHBoxLayout(footer)
        f_layout.setContentsMargins(14, 7, 14, 7)

        self.lbl_meta = QLabel("就绪")
        self.lbl_meta.setObjectName("HintLabel")
        self.lbl_tip = QLabel("滚轮以鼠标为中心缩放  ·  左键拖拽平移  ·  Ctrl+F 检索图纸文字")
        self.lbl_tip.setObjectName("HintLabel")

        f_layout.addWidget(self.lbl_meta, 1)
        f_layout.addWidget(self.lbl_tip)
        root.addWidget(footer)

    def _bind_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)
        QShortcut(QKeySequence("Ctrl++"), self, activated=lambda: self.canvas.zoom_step(1.25))
        QShortcut(QKeySequence("Ctrl+="), self, activated=lambda: self.canvas.zoom_step(1.25))
        QShortcut(QKeySequence("Ctrl+-"), self, activated=lambda: self.canvas.zoom_step(1.0 / 1.25))
        QShortcut(QKeySequence("Ctrl+0"), self, activated=self.canvas.fit_to_window)
        QShortcut(QKeySequence("R"), self, activated=self._rotate_90)
        QShortcut(QKeySequence("Escape"), self, activated=self.close)

    def _focus_search(self) -> None:
        self.edit_search.setFocus()
        self.edit_search.selectAll()

    def _update_nav_buttons(self) -> None:
        multi = len(self._entries) > 1
        self.btn_prev_file.setVisible(multi)
        self.btn_next_file.setVisible(multi)
        self.btn_prev_file.setEnabled(self._current_index > 0)
        self.btn_next_file.setEnabled(self._current_index < len(self._entries) - 1)

        if self._current_info is not None:
            has_multi_pages = self._current_info.page_count > 1
            self.page_bar.setVisible(has_multi_pages)
            self.lbl_page_num.setText(
                f"{self._current_page + 1} / {self._current_info.page_count}"
            )
            self.btn_prev_page.setEnabled(self._current_page > 0)
            self.btn_next_page.setEnabled(
                self._current_page < self._current_info.page_count - 1
            )
            # 仅未导出 CAD 实时预览允许切换预览颜色模式
            self.color_combo.setVisible(not self._current_info.is_exported_pdf)
            self.btn_open_external.setEnabled(self._current_info.is_exported_pdf)
        else:
            self.page_bar.setVisible(False)

    def _load_current_entry(self, *, fit_to_view: bool = True) -> None:
        if not (0 <= self._current_index < len(self._entries)):
            return
        entry = self._entries[self._current_index]
        self._current_page = 0
        self._rotation_deg = 0
        self._last_search_rects.clear()
        self.lbl_search_status.setText("")

        prefix = f"[{self._current_index + 1}/{len(self._entries)}] " if len(self._entries) > 1 else ""
        self.lbl_file_title.setText(f"{prefix}{entry.display_name}")
        self.setWindowTitle(f"{entry.display_name} - 内置预览 ({APP_DISPLAY})")
        self._update_nav_buttons()

        self._request_seq += 1
        req_id = self._request_seq
        self._fit_on_load = fit_to_view

        self.lbl_loading.setText(f"正在使用内置矢量引擎加载「{entry.display_name}」...")
        self.lbl_loading.setVisible(True)

        worker = _PreviewPrepareWorker(
            req_id,
            self._service,
            entry,
            self._config,
            page_index=0,
            dpi=150,
            rotation_deg=0,
            parent=self,
        )
        worker.finished_ok.connect(self._on_prepare_ok)
        worker.finished_err.connect(self._on_prepare_err)
        self._active_worker = worker
        worker.start()

    def _on_prepare_ok(
        self,
        req_id: int,
        info: PreviewDocumentInfo,
        rendered: RenderedPageImage,
    ) -> None:
        if req_id != self._request_seq:
            return
        self.lbl_loading.setVisible(False)
        self._current_info = info
        self._current_page = 0
        self.canvas.set_rendered_page(
            rendered,
            rotation_deg=self._rotation_deg,
            fit_to_view=self._fit_on_load,
        )
        self._populate_bookmarks(info)
        self._update_meta_bar(info)
        self._update_nav_buttons()
        if self.edit_search.text().strip():
            self._run_text_search()

    def _on_prepare_err(self, req_id: int, message: str) -> None:
        if req_id != self._request_seq:
            return
        self.lbl_loading.setText(f"预览失败：{message}")
        self.lbl_loading.setStyleSheet(
            "background-color: #FEF2F2; color: #DC2626; font-weight: 600; padding: 10px; "
            "border-bottom: 1px solid #FECACA;"
        )
        self.lbl_loading.setVisible(True)

    def _populate_bookmarks(self, info: PreviewDocumentInfo) -> None:
        self.bookmark_list.clear()
        if info.bookmarks:
            for _lvl, title, page_1based in info.bookmarks:
                item = QListWidgetItem(title)
                item.setData(Qt.ItemDataRole.UserRole, max(0, page_1based - 1))
                self.bookmark_list.addItem(item)
            self.bookmark_list.setCurrentRow(0)
            self.bookmark_panel.setVisible(True)
        else:
            self.bookmark_panel.setVisible(False)

    def _update_meta_bar(self, info: PreviewDocumentInfo) -> None:
        source_tag = (
            "已导出 PDF 直读"
            if info.is_exported_pdf
            else "内置矢量引擎实时预览（转换前所见即所得）"
        )
        w_mm, h_mm = info.page_size_mm
        self.lbl_meta.setText(
            f"{source_tag}  |  幅面 {w_mm:.0f} × {h_mm:.0f} mm  |  "
            f"矢量路径 {info.vector_path_count}  ·  可选文字 {info.extracted_char_count} 字  ·  "
            f"光栅图片 {info.raster_image_count} 张"
        )

    def _rerender_current_page(
        self,
        *,
        dpi: int = 150,
        fit_to_view: bool = False,
        preserve_view: bool = False,
    ) -> None:
        if self._current_info is None:
            return
        try:
            rendered = self._service.render_page(
                self._current_info.preview_pdf_path,
                self._current_page,
                dpi=dpi,
                rotation_deg=self._rotation_deg,
            )
            self.canvas.set_rendered_page(
                rendered,
                rotation_deg=self._rotation_deg,
                fit_to_view=fit_to_view,
                preserve_view=preserve_view,
            )
            if self._last_search_rects:
                self.canvas.set_search_highlights(self._last_search_rects)
            self._update_nav_buttons()
        except Exception as exc:
            QMessageBox.warning(self, APP_DISPLAY, f"页面渲染失败：{exc}")

    def _on_hd_rerender(self, target_dpi: int) -> None:
        self._rerender_current_page(dpi=target_dpi, fit_to_view=False, preserve_view=True)

    def _on_zoom_changed(self, zoom_ratio: float) -> None:
        self.lbl_zoom.setText(f"{int(round(zoom_ratio * 100))}%")

    def _on_preview_color_changed(self) -> None:
        self._config.color_mode = ColorMode(self.color_combo.currentData())
        if self._current_info is not None and not self._current_info.is_exported_pdf:
            self._load_current_entry(fit_to_view=True)

    def _prev_entry(self) -> None:
        if self._current_index > 0:
            self._current_index -= 1
            self._load_current_entry(fit_to_view=True)

    def _next_entry(self) -> None:
        if self._current_index < len(self._entries) - 1:
            self._current_index += 1
            self._load_current_entry(fit_to_view=True)

    def _prev_page(self) -> None:
        if self._current_info and self._current_page > 0:
            self._current_page -= 1
            self._last_search_rects.clear()
            self._rerender_current_page(dpi=150, fit_to_view=True)
            self._sync_bookmark_selection()

    def _next_page(self) -> None:
        if self._current_info and self._current_page < self._current_info.page_count - 1:
            self._current_page += 1
            self._last_search_rects.clear()
            self._rerender_current_page(dpi=150, fit_to_view=True)
            self._sync_bookmark_selection()

    def _on_bookmark_clicked(self, item: QListWidgetItem) -> None:
        target_page = int(item.data(Qt.ItemDataRole.UserRole))
        if self._current_info and 0 <= target_page < self._current_info.page_count:
            self._current_page = target_page
            self._last_search_rects.clear()
            self._rerender_current_page(dpi=150, fit_to_view=True)

    def _sync_bookmark_selection(self) -> None:
        for row in range(self.bookmark_list.count()):
            item = self.bookmark_list.item(row)
            if int(item.data(Qt.ItemDataRole.UserRole)) == self._current_page:
                self.bookmark_list.setCurrentRow(row)
                break

    def _rotate_90(self) -> None:
        self._rotation_deg = (self._rotation_deg + 90) % 360
        self._rerender_current_page(dpi=150, fit_to_view=True)

    def _run_text_search(self) -> None:
        if self._current_info is None:
            return
        query = self.edit_search.text().strip()
        if not query:
            self._clear_search()
            return
        rects = self._service.search_page_text(
            self._current_info.preview_pdf_path,
            self._current_page,
            query,
        )
        self._last_search_rects = rects
        self.canvas.set_search_highlights(rects)
        if rects:
            self.lbl_search_status.setText(f"本页匹配 {len(rects)} 处")
            self.lbl_search_status.setStyleSheet("color: #059669; font-weight: 600;")
        else:
            self.lbl_search_status.setText("本页未找到匹配文字")
            self.lbl_search_status.setStyleSheet("color: #D97706; font-weight: 600;")

    def _clear_search(self) -> None:
        self.edit_search.clear()
        self._last_search_rects.clear()
        self.canvas.set_search_highlights([])
        self.lbl_search_status.setText("")

    def _copy_page_text(self) -> None:
        if self._current_info is None:
            return
        txt = self._service.extract_page_text(
            self._current_info.preview_pdf_path,
            self._current_page,
        )
        if not txt:
            QMessageBox.information(self, APP_DISPLAY, "当前页面没有可提取的文本内容。")
            return
        QApplication.clipboard().setText(txt)
        self.lbl_search_status.setText(f"已复制本页全部文本（{len(txt)} 字符）")
        self.lbl_search_status.setStyleSheet("color: #1D4ED8; font-weight: 600;")

    def _open_in_external_app(self) -> None:
        if self._current_info and Path(self._current_info.preview_pdf_path).is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._current_info.preview_pdf_path))
