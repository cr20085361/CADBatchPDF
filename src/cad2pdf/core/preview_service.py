"""零外部依赖 CAD / PDF 内置预览服务（支持未转换 DWG/DXF 即时矢量预览、PDF 高清动态缩放与文本搜索）。"""

from __future__ import annotations

import hashlib
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from ..models import ColorMode, ConvertConfig
from .dwg_decoder import batch_decode_dwgs_to_dxf, create_ascii_sandbox_dir
from .pdf_backend import render_dxf_to_pdf


@dataclass
class PreviewDocumentInfo:
    source_path: str
    preview_pdf_path: str
    is_exported_pdf: bool
    page_count: int
    bookmarks: list[tuple[int, str, int]] = field(default_factory=list)  # (level, title, page_1based)
    vector_path_count: int = 0
    extracted_char_count: int = 0
    raster_image_count: int = 0
    page_size_mm: tuple[float, float] = (0.0, 0.0)
    warnings: list[str] = field(default_factory=list)


@dataclass
class RenderedPageImage:
    png_bytes: bytes
    width_px: int
    height_px: int
    page_width_pt: float
    page_height_pt: float
    dpi: int


class PreviewService:
    """管理会话级预览缓存，无需外部 PDF 阅读器或 AutoCAD 即可在软件内预览图纸与 PDF。"""

    def __init__(self, cache_root: Path | None = None) -> None:
        self._owns_cache = cache_root is None
        if cache_root is None:
            self._cache_dir = Path(tempfile.mkdtemp(prefix="cadbatch_preview_"))
        else:
            self._cache_dir = Path(cache_root)
            self._cache_dir.mkdir(parents=True, exist_ok=True)

    @property
    def cache_dir(self) -> Path:
        return self._cache_dir

    def cleanup(self) -> None:
        if self._owns_cache and self._cache_dir.exists():
            shutil.rmtree(self._cache_dir, ignore_errors=True)

    def _cache_key_for_cad(self, source_path: Path, config: ConvertConfig) -> str:
        stat = source_path.stat()
        raw = (
            f"{source_path.resolve()}|{stat.st_mtime_ns}|{stat.st_size}|"
            f"{config.color_mode.value}|{config.space_mode.value}|"
            f"{config.page_size}|{config.margin_mm}|{config.preferred_cjk_font}|"
            f"{config.lineweight_scale}|{config.min_lineweight_pt}|{config.filter_outliers}"
        )
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]

    def prepare_preview(
        self,
        source_path: str | Path,
        config: ConvertConfig,
        *,
        existing_pdf_path: str | Path | None = None,
    ) -> PreviewDocumentInfo:
        """准备指定文件（PDF / DXF / DWG）的内置预览文档信息。

        - 若输入本身为 .pdf 或已提供存在的 existing_pdf_path，直接零拷贝打开；
        - 若为未转换的 .dxf / .dwg，则使用内置矢量引擎渲染至临时缓存 PDF（相同配置命中缓存毫秒返回）。
        """
        src = Path(source_path)
        warnings: list[str] = []

        if src.suffix.lower() == ".pdf" and src.is_file():
            pdf_path = src
            is_exported = True
        elif existing_pdf_path and Path(existing_pdf_path).is_file():
            pdf_path = Path(existing_pdf_path)
            is_exported = True
        else:
            if not src.is_file():
                raise FileNotFoundError(f"找不到待预览文件：{src}")
            is_exported = False
            key = self._cache_key_for_cad(src, config)
            cached_pdf = self._cache_dir / f"preview_{key}.pdf"
            if not cached_pdf.is_file() or cached_pdf.stat().st_size == 0:
                warnings = self._render_cad_to_cache_pdf(src, cached_pdf, config)
            pdf_path = cached_pdf

        return self._inspect_preview_pdf(str(src), pdf_path, is_exported, warnings)

    def _render_cad_to_cache_pdf(
        self,
        source_path: Path,
        target_pdf: Path,
        config: ConvertConfig,
    ) -> list[str]:
        ext = source_path.suffix.lower()
        if ext == ".dxf":
            _, warnings = render_dxf_to_pdf(source_path, target_pdf, config)
            return warnings

        if ext == ".dwg":
            sandbox = create_ascii_sandbox_dir("cadpreview_dwg_")
            try:
                decoded, errors, _ = batch_decode_dwgs_to_dxf(
                    [source_path],
                    sandbox,
                    explicit_oda_path=config.oda_converter_path,
                )
                dxf_path = decoded.get(str(source_path))
                if not dxf_path or not dxf_path.is_file():
                    err = errors.get(str(source_path), "DWG 解码失败")
                    raise RuntimeError(err)
                _, warnings = render_dxf_to_pdf(dxf_path, target_pdf, config)
                return warnings
            finally:
                shutil.rmtree(sandbox, ignore_errors=True)

        raise ValueError(f"不支持预览的文件格式：{ext}")

    @staticmethod
    def _inspect_preview_pdf(
        source_path: str,
        pdf_path: Path,
        is_exported: bool,
        warnings: list[str],
    ) -> PreviewDocumentInfo:
        doc = pymupdf.open(str(pdf_path))
        try:
            page_count = len(doc)
            if page_count == 0:
                raise RuntimeError("预览文档为空，没有可显示的页面")

            raw_toc = doc.get_toc() or []
            bookmarks: list[tuple[int, str, int]] = [
                (int(item[0]), str(item[1]), int(item[2]))
                for item in raw_toc
                if len(item) >= 3
            ]

            first_page = doc[0]
            rect = first_page.rect
            pt_to_mm = 25.4 / 72.0
            page_size_mm = (round(rect.width * pt_to_mm, 1), round(rect.height * pt_to_mm, 1))

            vec_count = len(first_page.get_drawings())
            img_count = len(first_page.get_images(full=True))
            txt = first_page.get_text("text") or ""
            char_count = len("".join(txt.split()))

            return PreviewDocumentInfo(
                source_path=source_path,
                preview_pdf_path=str(pdf_path),
                is_exported_pdf=is_exported,
                page_count=page_count,
                bookmarks=bookmarks,
                vector_path_count=vec_count,
                extracted_char_count=char_count,
                raster_image_count=img_count,
                page_size_mm=page_size_mm,
                warnings=list(warnings),
            )
        finally:
            doc.close()

    @staticmethod
    def render_page(
        pdf_path: str | Path,
        page_index: int = 0,
        *,
        dpi: int = 150,
        rotation_deg: int = 0,
    ) -> RenderedPageImage:
        """按指定 DPI 将 PDF 单页渲染为无损 PNG 字节流，支持动态高清重绘与 90° 旋转。"""
        doc = pymupdf.open(str(pdf_path))
        try:
            idx = max(0, min(page_index, len(doc) - 1))
            page = doc[idx]
            safe_dpi = max(72, min(int(dpi), 420))
            scale = safe_dpi / 72.0
            mat = pymupdf.Matrix(scale, scale).prerotate(rotation_deg % 360)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            return RenderedPageImage(
                png_bytes=pix.tobytes("png"),
                width_px=pix.width,
                height_px=pix.height,
                page_width_pt=float(page.rect.width),
                page_height_pt=float(page.rect.height),
                dpi=safe_dpi,
            )
        finally:
            doc.close()

    @staticmethod
    def search_page_text(
        pdf_path: str | Path,
        page_index: int,
        query: str,
    ) -> list[tuple[float, float, float, float]]:
        """在指定 PDF 页中搜索文本，返回归一化页面比例坐标 [(x0_ratio, y0_ratio, x1_ratio, y1_ratio), ...]。"""
        q = (query or "").strip()
        if not q:
            return []
        doc = pymupdf.open(str(pdf_path))
        try:
            idx = max(0, min(page_index, len(doc) - 1))
            page = doc[idx]
            pr = page.rect
            if pr.width <= 0 or pr.height <= 0:
                return []
            rects = page.search_for(q)
            out: list[tuple[float, float, float, float]] = []
            for r in rects:
                out.append(
                    (
                        r.x0 / pr.width,
                        r.y0 / pr.height,
                        r.x1 / pr.width,
                        r.y1 / pr.height,
                    )
                )
            return out
        finally:
            doc.close()

    @staticmethod
    def extract_page_text(pdf_path: str | Path, page_index: int = 0) -> str:
        """提取指定页面的全部可选中文本内容（供一键复制校验）。"""
        doc = pymupdf.open(str(pdf_path))
        try:
            idx = max(0, min(page_index, len(doc) - 1))
            return (doc[idx].get_text("text") or "").strip()
        finally:
            doc.close()
