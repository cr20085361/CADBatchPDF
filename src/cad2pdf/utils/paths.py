"""路径解析、自然排序、DWG 版本嗅探与输出路径映射工具。"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Iterable

from ..models import FileJob, OutputLocationMode

SUPPORTED_EXTENSIONS = {".dwg", ".dxf"}

DWG_VERSION_LABELS = {
    "AC1009": "R11/R12",
    "AC1012": "R13",
    "AC1014": "R14",
    "AC1015": "AutoCAD 2000",
    "AC1018": "AutoCAD 2004",
    "AC1021": "AutoCAD 2007",
    "AC1024": "AutoCAD 2010",
    "AC1027": "AutoCAD 2013",
    "AC1032": "AutoCAD 2018+",
}

_NATURAL_SPLIT_RE = re.compile(r"(\d+)")


def natural_sort_key(text: str) -> list[int | str]:
    """自然排序键：确保 支撑管2 排在 支撑管10 之前。"""
    parts = _NATURAL_SPLIT_RE.split(text.lower())
    key: list[int | str] = []
    for part in parts:
        if part.isdigit():
            key.append(int(part))
        else:
            key.append(part)
    return key


def get_app_root() -> Path:
    """返回应用根目录（兼容源码运行与 PyInstaller 打包运行）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


def get_resource_path(*relative_parts: str) -> Path:
    """定位打包或源码环境下的静态资源路径。"""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass).joinpath(*relative_parts))
    app_root = get_app_root()
    candidates.append(app_root.joinpath(*relative_parts))
    candidates.append(app_root.joinpath("_internal", *relative_parts))
    candidates.append(app_root.joinpath("assets", *relative_parts))
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


def detect_cad_version(file_path: str | Path) -> str:
    """快速嗅探 DWG/DXF 文件头版本号。"""
    path = Path(file_path)
    ext = path.suffix.lower()
    if ext == ".dxf":
        return "DXF"
    if ext != ".dwg":
        return ext.lstrip(".").upper() or "UNKNOWN"
    try:
        with path.open("rb") as fh:
            header = fh.read(6).decode("ascii", errors="ignore").strip()
        if header in DWG_VERSION_LABELS:
            return f"{header} ({DWG_VERSION_LABELS[header]})"
        if header.startswith("AC10"):
            return header
    except OSError:
        pass
    return "DWG"


def collect_cad_jobs(
    inputs: Iterable[str | Path],
    recursive: bool = True,
) -> list[FileJob]:
    """扫描文件或文件夹，去重、自然排序并保留相对目录层级。"""
    seen: set[str] = set()
    jobs: list[FileJob] = []

    for raw in inputs:
        p = Path(raw).resolve()
        if not p.exists():
            continue
        if p.is_file():
            if p.suffix.lower() in SUPPORTED_EXTENSIONS:
                norm = os.path.normcase(str(p))
                if norm not in seen:
                    seen.add(norm)
                    jobs.append(
                        FileJob(
                            source_path=str(p),
                            relative_dir="",
                            dwg_version=detect_cad_version(p),
                            file_size_bytes=p.stat().st_size,
                        )
                    )
        elif p.is_dir():
            iterator = p.rglob("*") if recursive else p.glob("*")
            for child in iterator:
                if not child.is_file():
                    continue
                if child.suffix.lower() not in SUPPORTED_EXTENSIONS:
                    continue
                resolved = child.resolve()
                norm = os.path.normcase(str(resolved))
                if norm in seen:
                    continue
                seen.add(norm)
                rel_parent = resolved.parent.relative_to(p)
                rel_str = "" if str(rel_parent) == "." else str(rel_parent)
                jobs.append(
                    FileJob(
                        source_path=str(resolved),
                        relative_dir=rel_str,
                        dwg_version=detect_cad_version(resolved),
                        file_size_bytes=resolved.stat().st_size,
                    )
                )

    jobs.sort(
        key=lambda j: (
            natural_sort_key(j.relative_dir),
            natural_sort_key(Path(j.source_path).name),
        )
    )
    return jobs


def resolve_output_pdf_path(
    job: FileJob,
    output_mode: OutputLocationMode,
    output_dir: str | Path,
    used_paths: set[str] | None = None,
    overwrite_existing: bool = True,
) -> Path:
    """根据输出模式计算目标 PDF 路径，支持平铺防重名冲突。"""
    src = Path(job.source_path)
    stem = src.stem

    if output_mode == OutputLocationMode.SAME_DIR or not str(output_dir).strip():
        target_dir = src.parent
    elif output_mode == OutputLocationMode.CUSTOM_TREE and job.relative_dir:
        target_dir = Path(output_dir) / job.relative_dir
    else:
        target_dir = Path(output_dir)

    candidate = target_dir / f"{stem}.pdf"
    if used_paths is not None:
        norm = os.path.normcase(str(candidate.resolve(strict=False)))
        idx = 2
        while norm in used_paths or (not overwrite_existing and candidate.exists()):
            candidate = target_dir / f"{stem}_{idx}.pdf"
            norm = os.path.normcase(str(candidate.resolve(strict=False)))
            idx += 1
        used_paths.add(norm)
    elif not overwrite_existing and candidate.exists():
        idx = 2
        while candidate.exists():
            candidate = target_dir / f"{stem}_{idx}.pdf"
            idx += 1

    return candidate


def format_file_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"
