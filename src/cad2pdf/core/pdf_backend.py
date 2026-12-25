"""自研纯矢量 + 原生可选中文字 PDF 渲染引擎（基于 ezdxf + PyMuPDF）。

设计要点：
1. 几何图元通过 ezdxf UniversalFrontend -> PyMuPdfRenderBackend 全部写入原生 PDF 矢量路径（零光栅化）。
2. 所有文字（TEXT / MTEXT / ATTRIB / DIMENSION 匿名块文字）在 TrueTextRenderPipeline2d.draw_text 拦截，
   保留完整世界变换矩阵（位置、旋转、字宽因子如 0.7、镜像、块嵌套缩放），
   通过 PyMuPDF TextWriter + 嵌入中文 TrueType 字体子集写入真实可选中、可搜索、可编辑的 PDF Text 对象。
"""

from __future__ import annotations

import colorsys
import copy
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import ezdxf
import pymupdf
from ezdxf.addons.drawing import layout as drawing_layout
from ezdxf.addons.drawing.config import (
    BackgroundPolicy,
    ColorPolicy,
    Configuration,
    HatchPolicy,
    LinePolicy,
    LineweightPolicy,
    TextPolicy,
)
from ezdxf.addons.drawing.frontend import UniversalFrontend
from ezdxf.addons.drawing.pipeline import RenderPipeline2d
from ezdxf.addons.drawing.properties import BackendProperties, Properties, RenderContext
from ezdxf.addons.drawing.pymupdf import (
    MM_TO_POINTS,
    PyMuPdfBackend,
    PyMuPdfRenderBackend,
    get_coordinate_output_space,
)
from ezdxf.colors import RGB
from ezdxf.layouts import Layout
from ezdxf.math import BoundingBox2d, Matrix44, Vec2, Vec3

from ..models import ColorMode, ConvertConfig, SpaceMode
from ..utils.font_resolver import resolve_font_path
from ..version import APP_DISPLAY
from .cad_text_decoder import decode_cad_text, format_stacked_tolerance_plain

# 标准 ISO 纸张尺寸（mm，宽 x 高，按横向定义，绘制时自动匹配横竖方向）
STANDARD_PAGE_SIZES_MM: dict[str, tuple[float, float]] = {
    "A4": (297.0, 210.0),
    "A3": (420.0, 297.0),
    "A2": (594.0, 420.0),
    "A1": (841.0, 594.0),
    "A0": (1189.0, 841.0),
}


@dataclass
class RecordedText:
    text: str
    origin: Vec3
    unit_x: Vec3
    unit_y: Vec3
    cap_height: float
    properties: BackendProperties
    font_hint: str
    has_underline: bool = False
    has_overline: bool = False

    def estimate_world_corners(self) -> list[Vec2]:
        """估算该文本在世界坐标系中的 4 个角点，用于防止边缘文字被裁切。"""
        # 粗略按中文全角 1.0x、ASCII 0.6x 估算字符总宽
        char_units = sum(1.05 if ord(ch) > 127 else 0.62 for ch in self.text)
        width = max(0.5, char_units) * self.cap_height
        vx = self.unit_x - self.origin
        vy = self.unit_y - self.origin
        p0 = self.origin - vy * (0.18 * self.cap_height)
        p1 = p0 + vx * width
        p2 = p1 + vy * (1.22 * self.cap_height)
        p3 = p0 + vy * (1.22 * self.cap_height)
        return [Vec2(p0.x, p0.y), Vec2(p1.x, p1.y), Vec2(p2.x, p2.y), Vec2(p3.x, p3.y)]


class TrueTextRecorder(PyMuPdfBackend):
    """扩展 PyMuPdfBackend：同时记录矢量几何与原生文本对象。"""

    def __init__(self, config: ConvertConfig) -> None:
        super().__init__()
        self.convert_config = config
        self.recorded_texts: list[RecordedText] = []
        self._font_cache: dict[str, tuple[pymupdf.Font, float]] = {}

    def record_native_text(self, item: RecordedText) -> None:
        self.recorded_texts.append(item)

    def _get_pymupdf_font(self, font_hint: str) -> tuple[pymupdf.Font, float]:
        """加载并缓存 PyMuPDF TrueType 字体及其精确大写字高比 (cap_height / em)。"""
        resolved = resolve_font_path(
            cad_font_hint=font_hint,
            preferred_cjk_font=self.convert_config.preferred_cjk_font,
        )
        cache_key = str(resolved) if resolved else "__builtin_china_s__"
        if cache_key in self._font_cache:
            return self._font_cache[cache_key]

        if resolved and resolved.is_file():
            font = pymupdf.Font(fontfile=str(resolved))
        else:
            font = pymupdf.Font("china-s")

        # 精确测量字体的大写高度比，保证文字尺寸严格贴合 CAD 设定字高
        cap_ratio = 0.74
        try:
            bbox = font.glyph_bbox(ord("H"))
            if bbox and bbox.y1 > 0.35:
                cap_ratio = float(bbox.y1)
            elif getattr(font, "ascender", 0) > 0.4:
                cap_ratio = float(font.ascender) * 0.86
        except Exception:
            pass
        cap_ratio = max(0.55, min(0.95, cap_ratio))
        self._font_cache[cache_key] = (font, cap_ratio)
        return font, cap_ratio

    def _map_color_rgb(self, hex_color: str) -> tuple[float, float, float]:
        """根据出图颜色模式调整白底上的线条/文字颜色，防止亮黄/白线不可见。"""
        mode = self.convert_config.color_mode
        if mode == ColorMode.MONOCHROME:
            return (0.0, 0.0, 0.0)

        rgb = RGB.from_hex(hex_color).to_floats()
        r, g, b = rgb
        luma = 0.299 * r + 0.587 * g + 0.114 * b

        if mode == ColorMode.GRAYSCALE:
            # 防止极浅灰在白纸上看不清
            v = min(luma, 0.62)
            return (v, v, v)

        # ColorMode.COLOR: 白底自适应高对比度（将纯白翻黑，将亮黄/亮青压深）
        if luma > 0.92 and max(r, g, b) - min(r, g, b) < 0.08:
            return (0.0, 0.0, 0.0)
        if luma > 0.70:
            h, l, s = colorsys.rgb_to_hls(r, g, b)
            new_l = min(l * 0.58, 0.48)
            return colorsys.hls_to_rgb(h, new_l, min(1.0, s * 1.1))
        return (r, g, b)

    def _compute_smart_bbox(
        self,
        player,
        warnings: list[str],
    ) -> BoundingBox2d:
        """计算渲染包围盒，并支持过滤远离主图框的孤立离群辅助点。"""
        base_bbox = player.bbox()
        if not base_bbox.has_data:
            bbox = BoundingBox2d()
            for item in self.recorded_texts:
                bbox.extend(item.estimate_world_corners())
            return bbox

        if not self.convert_config.filter_outliers:
            combined = BoundingBox2d(base_bbox)
            for item in self.recorded_texts:
                combined.extend(item.estimate_world_corners())
            return combined

        # 基于玩家记录的原始几何中心点做稳健 IQR 抗离群检测
        sample_xs: list[float] = []
        sample_ys: list[float] = []
        try:
            for record in player.records:
                if hasattr(record, "data") and record.data is not None:
                    data = record.data
                    if hasattr(data, "extents"):
                        e_min, e_max = data.extents()
                        sample_xs.extend([e_min.x, e_max.x])
                        sample_ys.extend([e_min.y, e_max.y])
                    elif isinstance(data, Vec2):
                        sample_xs.append(data.x)
                        sample_ys.append(data.y)
        except Exception:
            pass

        if len(sample_xs) >= 40:
            xs_sorted = sorted(sample_xs)
            ys_sorted = sorted(sample_ys)
            n = len(xs_sorted)
            q02_x, q98_x = xs_sorted[int(n * 0.02)], xs_sorted[int(n * 0.98)]
            q02_y, q98_y = ys_sorted[int(n * 0.02)], ys_sorted[int(n * 0.98)]
            core_w = max(q98_x - q02_x, 1e-3)
            core_h = max(q98_y - q02_y, 1e-3)
            full_w = base_bbox.size.x
            full_h = base_bbox.size.y

            if full_w > core_w * 4.5 or full_h > core_h * 4.5:
                pad_x = core_w * 0.35
                pad_y = core_h * 0.35
                core_box = BoundingBox2d(
                    [
                        Vec2(q02_x - pad_x, q02_y - pad_y),
                        Vec2(q98_x + pad_x, q98_y + pad_y),
                    ]
                )
                # 仅保留落在主图扩展范围内的实体重建精确主图包围盒
                refined = BoundingBox2d()
                for x, y in zip(sample_xs, sample_ys):
                    pt = Vec2(x, y)
                    if core_box.inside(pt):
                        refined.extend([pt])
                if refined.has_data and refined.size.x > 0 and refined.size.y > 0:
                    for item in self.recorded_texts:
                        p = Vec2(item.origin.x, item.origin.y)
                        if core_box.inside(p):
                            refined.extend(item.estimate_world_corners())
                    warnings.append("检测到图纸外孤立离群图元，已自动聚焦主图框区域")
                    return refined

        combined = BoundingBox2d(base_bbox)
        for item in self.recorded_texts:
            combined.extend(item.estimate_world_corners())
        return combined

    def _build_page_spec(self, render_box: BoundingBox2d) -> drawing_layout.Page:
        """根据配置和图纸宽高比自动计算最合理的 PDF 页面尺寸与方向。"""
        margin = max(0.0, float(self.convert_config.margin_mm))
        margins = drawing_layout.Margins.all(margin)
        dx = max(render_box.size.x, 1e-3)
        dy = max(render_box.size.y, 1e-3)
        landscape = dx >= dy

        size_key = (self.convert_config.page_size or "AUTO").upper()
        if size_key in STANDARD_PAGE_SIZES_MM:
            long_side, short_side = STANDARD_PAGE_SIZES_MM[size_key]
            w_mm, h_mm = (long_side, short_side) if landscape else (short_side, long_side)
            return drawing_layout.Page(
                w_mm,
                h_mm,
                units=drawing_layout.Units.mm,
                margins=margins,
            )

        # AUTO 模式：自动按标准幅面比例自适应尺寸（保证 1:1 或接近 A3/A4/A2 的工程可读尺寸）
        # 如果图纸本身尺寸在合理 mm 范围内（150mm ~ 1500mm，机械工程图 1:1 常见），直接保留真实物理幅面
        max_dim = max(dx, dy)
        min_dim = min(dx, dy)
        if 140.0 <= max_dim <= 1300.0 and min_dim >= 80.0:
            return drawing_layout.Page(
                dx + 2 * margin,
                dy + 2 * margin,
                units=drawing_layout.Units.mm,
                margins=margins,
            )

        # 否则按 A3 标准长边 420mm 等比缩放页面，确保极小或超大坐标系图纸都拥有清晰的工程幅面
        aspect = dx / dy
        if landscape:
            w_mm = 420.0
            h_mm = max(148.0, min(420.0, 420.0 / aspect))
        else:
            h_mm = 420.0
            w_mm = max(148.0, min(420.0, 420.0 * aspect))
        return drawing_layout.Page(
            w_mm,
            h_mm,
            units=drawing_layout.Units.mm,
            margins=margins,
        )

    def render_to_document(
        self,
        target_doc: pymupdf.Document,
        warnings: list[str],
    ) -> bool:
        """将当前录制内容渲染为 target_doc 中的一页纯矢量 + 原生可选文字 PDF。"""
        player = self.player()
        render_box = self._compute_smart_bbox(player, warnings)
        if not render_box.has_data or (
            render_box.size.x < 1e-6 and render_box.size.y < 1e-6
        ):
            return False

        page_spec = self._build_page_spec(render_box)
        settings = drawing_layout.Settings(
            fit_page=True,
            crop_at_margins=False,
            output_layers=True,
        )

        output_layout = drawing_layout.Layout(render_box, flip_y=True)
        final_page = output_layout.get_final_page(page_spec, settings)
        settings = copy.copy(settings)
        settings.output_coordinate_space = get_coordinate_output_space(final_page)

        placement_matrix = output_layout.get_placement_matrix(
            final_page, settings=settings, top_origin=True
        )
        player.transform(placement_matrix)

        render_backend = _StyledPyMuPdfRenderBackend(
            final_page,
            settings,
            convert_config=self.convert_config,
            color_mapper=self._map_color_rgb,
        )
        player.replay(render_backend)

        # 在矢量图形之上写入所有原生可选中 TrueType PDF 文本
        self._replay_native_texts(render_backend, placement_matrix)

        # 将渲染好的页面合入目标文档
        target_doc.insert_pdf(render_backend.doc)
        render_backend.doc.close()
        return True

    def _replay_native_texts(
        self,
        render_backend: _StyledPyMuPdfRenderBackend,
        placement_matrix: Matrix44,
    ) -> None:
        """将全部拦截的文字以真实 PDF Text 对象写入页面（严格保持位置/旋转/字宽因子/颜色）。"""
        page = render_backend.page
        underline_shape = page.new_shape()
        has_decor_lines = False

        for item in self.recorded_texts:
            if not item.text or not item.text.strip():
                continue

            q0 = placement_matrix.transform(item.origin)
            qx = placement_matrix.transform(item.unit_x)
            qy = placement_matrix.transform(item.unit_y)

            vx_x = qx.x - q0.x
            vx_y = qx.y - q0.y
            vy_x = qy.x - q0.x
            vy_y = qy.y - q0.y

            sy = math.hypot(vy_x, vy_y)
            sx = math.hypot(vx_x, vx_y)
            if sy < 1e-6 or sx < 1e-6:
                continue

            cap_pt = item.cap_height * sy
            if cap_pt < 0.3:
                continue

            font, cap_ratio = self._get_pymupdf_font(item.font_hint)
            fontsize = max(0.5, cap_pt / cap_ratio)

            # 计算 2x2 线性变换矩阵：
            # 页面坐标为 +Y 向下，而 PDF 内部文本矩阵 Tm 为 +Y 向上，
            # 经 Y 轴共轭变换 F * M_page * F 后，非对角项 b, c 需取反，
            # 确保 0° / 90° / 180° / 270° / 任意角度标注文字与字宽因子全部精准对齐。
            a = vx_x / sy
            b = -vx_y / sy
            c = vy_x / sy
            d = -vy_y / sy

            anchor = pymupdf.Point(q0.x, q0.y)
            morph_mat = pymupdf.Matrix(a, b, c, d, 0.0, 0.0)
            color = self._map_color_rgb(item.properties.color)
            ocg = render_backend.get_optional_content_group(item.properties.layer)

            try:
                tw = pymupdf.TextWriter(page.rect)
                tw.append(anchor, item.text, font=font, fontsize=fontsize)
                tw.write_text(
                    page,
                    color=color,
                    overlay=True,
                    morph=(anchor, morph_mat),
                    oc=ocg,
                )

                # 若存在 %%u 下划线或 %%o 上划线，在矢量层同步补画精确线段（使用页面坐标向量）
                if item.has_underline or item.has_overline:
                    text_len_pt = font.text_length(item.text, fontsize=fontsize)
                    ux_page_x = vx_x / sy
                    ux_page_y = vx_y / sy
                    uy_page_x = vy_x / sy
                    uy_page_y = vy_y / sy
                    if item.has_underline:
                        off = -0.15 * cap_pt
                        p_start = pymupdf.Point(
                            q0.x + uy_page_x * off,
                            q0.y + uy_page_y * off,
                        )
                        p_end = pymupdf.Point(
                            p_start.x + ux_page_x * text_len_pt,
                            p_start.y + ux_page_y * text_len_pt,
                        )
                        underline_shape.draw_line(p_start, p_end)
                        underline_shape.finish(
                            color=color,
                            width=max(0.25, cap_pt * 0.06),
                            oc=ocg,
                        )
                        has_decor_lines = True
                    if item.has_overline:
                        off = 1.15 * cap_pt
                        p_start = pymupdf.Point(
                            q0.x + uy_page_x * off,
                            q0.y + uy_page_y * off,
                        )
                        p_end = pymupdf.Point(
                            p_start.x + ux_page_x * text_len_pt,
                            p_start.y + ux_page_y * text_len_pt,
                        )
                        underline_shape.draw_line(p_start, p_end)
                        underline_shape.finish(
                            color=color,
                            width=max(0.25, cap_pt * 0.06),
                            oc=ocg,
                        )
                        has_decor_lines = True
            except Exception:
                # 单条异常文本绝不中断整页渲染，兜底用内置 china-s 字体重试
                try:
                    fallback_font = pymupdf.Font("china-s")
                    tw = pymupdf.TextWriter(page.rect)
                    tw.append(anchor, item.text, font=fallback_font, fontsize=fontsize)
                    tw.write_text(
                        page,
                        color=color,
                        overlay=True,
                        morph=(anchor, morph_mat),
                        oc=ocg,
                    )
                except Exception:
                    continue

        if has_decor_lines:
            underline_shape.commit()


class _StyledPyMuPdfRenderBackend(PyMuPdfRenderBackend):
    """增强 PyMuPdfRenderBackend：支持自定义最小线宽保底与高对比度颜色映射。"""

    def __init__(
        self,
        page: drawing_layout.Page,
        settings: drawing_layout.Settings,
        *,
        convert_config: ConvertConfig,
        color_mapper,
    ) -> None:
        super().__init__(page, settings)
        self._convert_config = convert_config
        self._color_mapper = color_mapper
        self.abs_min_stroke_width = max(0.10, float(convert_config.min_lineweight_pt))
        self.lineweight_scaling = max(0.2, float(convert_config.lineweight_scale))

    def set_background(self, color: str) -> None:
        # 工程图纸 PDF 采用标准白纸透明底，不绘制覆盖整页的背景矩形，
        # 既避免在黑白模式下把背景涂黑，也方便在 Illustrator/PDF 编辑器中直接编辑矢量对象。
        return

    def resolve_color(self, color: str) -> tuple[float, float, float]:
        key = color[:7]
        cached = self._color_cache.get(key)
        if cached is not None:
            return cached
        mapped = self._color_mapper(color)
        self._color_cache[key] = mapped
        return mapped


class TrueTextRenderPipeline2d(RenderPipeline2d):
    """自定义 2D 渲染管线：几何走原生矢量路径，文字直接记录为原生可选中 PDF 文本。"""

    def __init__(self, recorder: TrueTextRecorder) -> None:
        super().__init__(recorder)
        self._text_recorder = recorder

    def draw_text(
        self,
        text: str,
        transform: Matrix44,
        properties: Properties,
        cap_height: float,
        dxftype: str = "TEXT",
    ) -> None:
        if not text or not text.strip():
            return
        if self.config.text_policy == TextPolicy.IGNORE:
            return

        cleaned = format_stacked_tolerance_plain(text)
        decoded = decode_cad_text(cleaned)
        if not decoded.text.strip():
            return

        origin = transform.transform(Vec3(0.0, 0.0, 0.0))
        unit_x = transform.transform(Vec3(1.0, 0.0, 0.0))
        unit_y = transform.transform(Vec3(0.0, 1.0, 0.0))

        # 若当前处于 Viewport 裁剪区内，同步将文字锚点变换并过滤裁剪区外文本
        if self.clipping_portal.is_active:
            try:
                vp_origin = self.clipping_portal.transform_point(Vec2(origin.x, origin.y))
                if not self.clipping_portal.is_inside(vp_origin):
                    return
                vp_ux = self.clipping_portal.transform_point(Vec2(unit_x.x, unit_x.y))
                vp_uy = self.clipping_portal.transform_point(Vec2(unit_y.x, unit_y.y))
                origin = Vec3(vp_origin.x, vp_origin.y, 0.0)
                unit_x = Vec3(vp_ux.x, vp_ux.y, 0.0)
                unit_y = Vec3(vp_uy.x, vp_uy.y, 0.0)
            except Exception:
                pass

        font_hint = ""
        if properties.font is not None:
            font_hint = (
                getattr(properties.font, "filename", "")
                or getattr(properties.font, "family", "")
                or ""
            )

        backend_props = self.get_backend_properties(properties)
        self._text_recorder.record_native_text(
            RecordedText(
                text=decoded.text,
                origin=origin,
                unit_x=unit_x,
                unit_y=unit_y,
                cap_height=max(cap_height, 1e-4),
                properties=backend_props,
                font_hint=font_hint,
                has_underline=decoded.has_underline,
                has_overline=decoded.has_overline,
            )
        )


def _select_target_layouts(doc: ezdxf.document.Drawing, mode: SpaceMode) -> list[Layout]:
    """按空间模式选择需要导出的布局列表。"""
    msp = doc.modelspace()
    paper_layouts = [
        lyt for lyt in doc.layouts if lyt.name.lower() != "model" and len(lyt) > 0
    ]

    if mode == SpaceMode.MODEL:
        return [msp]
    if mode == SpaceMode.LAYOUT:
        return paper_layouts if paper_layouts else [msp]
    if mode == SpaceMode.ALL_LAYOUTS:
        targets: list[Layout] = []
        if len(msp) > 0:
            targets.append(msp)
        targets.extend(paper_layouts)
        return targets if targets else [msp]

    # SpaceMode.AUTO: 若存在有实质图元的布局空间则优先布局，否则导出模型空间
    # 注意：部分 SolidWorks/AutoCAD 导出文件的 Layout 仅含 1 个空 Viewport，此处检测 > 1 个图元才视为有效图纸布局
    meaningful_paper = [lyt for lyt in paper_layouts if len(lyt) > 1]
    if meaningful_paper:
        return meaningful_paper
    return [msp]


def _build_ezdxf_config(config: ConvertConfig) -> Configuration:
    if config.color_mode == ColorMode.MONOCHROME:
        color_policy = ColorPolicy.BLACK
    elif config.color_mode == ColorMode.GRAYSCALE:
        color_policy = ColorPolicy.GRAYSCALE
    else:
        color_policy = ColorPolicy.COLOR_SWAP_BW

    return Configuration(
        color_policy=color_policy,
        custom_fg_color="#000000",
        background_policy=BackgroundPolicy.WHITE,
        custom_bg_color="#ffffff",
        line_policy=LinePolicy.ACCURATE,
        hatch_policy=HatchPolicy.NORMAL,
        lineweight_policy=LineweightPolicy.ABSOLUTE,
        lineweight_scaling=max(0.2, float(config.lineweight_scale)),
        min_lineweight=max(0.4, float(config.min_lineweight_pt) * 300.0 / 72.0),
        text_policy=TextPolicy.FILLING,
        circle_approximation_count=128,
        max_flattening_distance=0.05,
        hatching_timeout=15.0,
    )


def render_dxf_to_pdf(
    dxf_path: str | Path,
    output_pdf_path: str | Path,
    config: ConvertConfig,
) -> tuple[int, list[str]]:
    """将单个 DXF 文件渲染为纯矢量 + 原生可选中文字 PDF。

    返回:
        (导出页数, warnings 列表)
    """
    warnings: list[str] = []
    doc = ezdxf.readfile(str(dxf_path))
    ez_cfg = _build_ezdxf_config(config)
    layouts = _select_target_layouts(doc, config.space_mode)

    out_pdf = pymupdf.open()
    try:
        out_pdf.set_metadata(
            {
                "creator": APP_DISPLAY,
                "producer": f"{APP_DISPLAY} (PyMuPDF Vector Engine)",
                "title": Path(output_pdf_path).stem,
            }
        )
        ctx = RenderContext(doc)
        rendered_pages = 0

        for lyt in layouts:
            recorder = TrueTextRecorder(config)
            pipeline = TrueTextRenderPipeline2d(recorder)
            frontend = UniversalFrontend(ctx, pipeline, config=ez_cfg)
            frontend.draw_layout(lyt, finalize=True)
            if recorder.render_to_document(out_pdf, warnings):
                rendered_pages += 1

        if rendered_pages == 0:
            raise RuntimeError("图纸中没有可绘制的有效图元（模型空间与布局均为空）")

        # 对嵌入的 TrueType 字体执行子集化压缩，大幅减小 PDF 体积并保证跨机器可选中
        try:
            out_pdf.subset_fonts()
        except Exception:
            pass

        out_path = Path(output_pdf_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        # 原子写入：先写临时文件再替换，避免异常中断留下半成品 PDF
        tmp_pdf = out_path.with_suffix(".pdf.tmp")
        out_pdf.save(str(tmp_pdf), garbage=3, deflate=True)
        tmp_pdf.replace(out_path)
        return rendered_pages, warnings
    finally:
        out_pdf.close()
