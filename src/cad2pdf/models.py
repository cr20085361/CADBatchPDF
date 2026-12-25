"""核心数据模型与配置契约。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class EngineType(str, Enum):
    BUILTIN = "builtin"  # 零依赖内置纯矢量+可选文字引擎（默认）
    AUTOCAD = "autocad"  # 本机 AutoCAD accoreconsole 原生引擎


class ColorMode(str, Enum):
    MONOCHROME = "monochrome"  # 纯黑白工程出图（默认）
    COLOR = "color"  # 彩色原样（白底高对比度自适应）
    GRAYSCALE = "grayscale"  # 工程灰度


class SpaceMode(str, Enum):
    AUTO = "auto"  # 自动智能选择（有图元的布局优先，否则模型空间）
    MODEL = "model"  # 仅模型空间
    LAYOUT = "layout"  # 仅布局空间
    ALL_LAYOUTS = "all"  # 模型空间 + 全部非空布局


class OutputLocationMode(str, Enum):
    SAME_DIR = "same_dir"  # 输出到原 DWG 同级目录
    CUSTOM_FLAT = "flat"  # 输出到指定目录（平铺）
    CUSTOM_TREE = "tree"  # 输出到指定目录（保留原文件夹层级）


@dataclass
class ConvertConfig:
    engine: EngineType = EngineType.BUILTIN
    color_mode: ColorMode = ColorMode.MONOCHROME
    space_mode: SpaceMode = SpaceMode.AUTO
    page_size: str = "AUTO"  # AUTO / A4 / A3 / A2 / A1 / A0
    margin_mm: float = 5.0
    lineweight_scale: float = 1.0
    min_lineweight_pt: float = 0.15
    filter_outliers: bool = True
    preferred_cjk_font: str = "AUTO"
    output_mode: OutputLocationMode = OutputLocationMode.CUSTOM_TREE
    output_dir: str = ""
    export_individual: bool = True
    merge_to_single_pdf: bool = False
    merged_pdf_name: str = "合并图纸集.pdf"
    max_workers: int = 0  # 0 = 自动 min(CPU核数, 8)
    autocad_console_path: str = ""
    autocad_force_selectable_shx: bool = True
    oda_converter_path: str = ""
    overwrite_existing: bool = True
    auto_check_updates: bool = True

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["engine"] = self.engine.value
        data["color_mode"] = self.color_mode.value
        data["space_mode"] = self.space_mode.value
        data["output_mode"] = self.output_mode.value
        return data

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ConvertConfig":
        data = dict(raw)
        if "engine" in data:
            try:
                data["engine"] = EngineType(data["engine"])
            except ValueError:
                data["engine"] = EngineType.BUILTIN
        if "color_mode" in data:
            try:
                data["color_mode"] = ColorMode(data["color_mode"])
            except ValueError:
                data["color_mode"] = ColorMode.MONOCHROME
        if "space_mode" in data:
            try:
                data["space_mode"] = SpaceMode(data["space_mode"])
            except ValueError:
                data["space_mode"] = SpaceMode.AUTO
        if "output_mode" in data:
            try:
                data["output_mode"] = OutputLocationMode(data["output_mode"])
            except ValueError:
                data["output_mode"] = OutputLocationMode.CUSTOM_TREE
        valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        return cls(**filtered)


@dataclass
class FileJob:
    source_path: str
    relative_dir: str = ""
    dwg_version: str = ""
    file_size_bytes: int = 0


@dataclass
class FileResult:
    source_path: str
    output_pdf_path: str | None
    success: bool
    elapsed_ms: int
    engine_used: str
    page_count: int = 0
    vector_path_count: int = 0
    extracted_char_count: int = 0
    raster_image_count: int = 0
    error_message: str = ""
    warnings: list[str] = field(default_factory=list)


@dataclass
class BatchSummary:
    total_files: int
    succeeded: int
    failed: int
    cancelled: bool
    total_elapsed_ms: int
    results: list[FileResult] = field(default_factory=list)
    merged_pdf_path: str | None = None
    merged_page_count: int = 0
    merged_bookmark_count: int = 0
    error_message: str = ""
