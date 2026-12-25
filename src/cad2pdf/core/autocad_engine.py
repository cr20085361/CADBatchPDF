"""本机 AutoCAD 无头控制台 (accoreconsole.exe) 自动检测与并发原生出图引擎。"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from ..models import ColorMode, ConvertConfig, FileJob, FileResult, SpaceMode
from ..utils.pdf_inspector import inspect_pdf_quality
from .dwg_decoder import create_ascii_sandbox_dir


@dataclass(frozen=True)
class AutoCADInfo:
    available: bool
    console_path: str = ""
    display_name: str = "未检测到本机 AutoCAD"


def detect_autocad_console(explicit_path: str = "") -> AutoCADInfo:
    """自动检测本机 AutoCAD accoreconsole.exe（优先最新版）。"""
    candidates: list[Path] = []

    if explicit_path and explicit_path.strip():
        p = Path(explicit_path.strip())
        if p.is_dir():
            candidates.append(p / "accoreconsole.exe")
        else:
            candidates.append(p)

    # 1. 扫描 Windows 注册表 Autodesk AutoCAD 安装路径
    if os.name == "nt":
        try:
            import winreg

            reg_root = r"SOFTWARE\Autodesk\AutoCAD"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_root) as root_key:
                sub_count = winreg.QueryInfoKey(root_key)[0]
                ver_names = [winreg.EnumKey(root_key, i) for i in range(sub_count)]
                for ver in sorted(ver_names, reverse=True):
                    with winreg.OpenKey(root_key, ver) as ver_key:
                        prod_count = winreg.QueryInfoKey(ver_key)[0]
                        for j in range(prod_count):
                            prod = winreg.EnumKey(ver_key, j)
                            try:
                                with winreg.OpenKey(ver_key, prod) as prod_key:
                                    acad_loc, _ = winreg.QueryValueEx(prod_key, "AcadLocation")
                                    if acad_loc:
                                        candidates.append(Path(acad_loc) / "accoreconsole.exe")
                            except OSError:
                                continue
        except OSError:
            pass

    # 2. 扫描常见安装目录（C/D/E/F 盘）
    for drive in ("C:", "D:", "E:", "F:"):
        autodesk_dir = Path(f"{drive}\\Program Files\\Autodesk")
        if autodesk_dir.is_dir():
            found = sorted(
                autodesk_dir.glob("AutoCAD */accoreconsole.exe"),
                reverse=True,
            )
            candidates.extend(found)

    which_exe = shutil.which("accoreconsole.exe")
    if which_exe:
        candidates.append(Path(which_exe))

    for cand in candidates:
        if cand.is_file():
            resolved = cand.resolve()
            return AutoCADInfo(
                available=True,
                console_path=str(resolved),
                display_name=f"本机 {resolved.parent.name} 无头引擎",
            )

    return AutoCADInfo(available=False)


def _build_autocad_plot_script(
    output_pdf_ascii: Path,
    config: ConvertConfig,
) -> str:
    """生成 AutoCAD 无头命令行绘图脚本 (.scr)，支持黑白/彩色与文字可选中优化。"""
    ctb = "monochrome.ctb" if config.color_mode == ColorMode.MONOCHROME else "acad.ctb"
    if config.color_mode == ColorMode.GRAYSCALE:
        ctb = "grayscale.ctb"

    pdf_escaped = str(output_pdf_ascii).replace("\\", "/")
    lines: list[str] = [
        "CMDDIA 0",
        "FILEDIA 0",
        "BACKGROUNDPLOT 0",
        # PDFSHX=1 可在原生输出中保留 SHX 文字为可检索 PDF 注释
        "PDFSHX 1",
    ]

    # 可选：在临时副本中将 SHX 样式临时切换为系统仿宋 TrueType，保证 PDF 中文字直接可选中
    if config.autocad_force_selectable_shx:
        lines.append(
            '(vl-load-com)(vlax-for s (vla-get-TextStyles (vla-get-ActiveDocument (vlax-get-acad-object))) '
            '(if (wcmatch (strcase (vla-get-FontFile s)) "*.SHX") '
            '(vl-catch-all-apply (function vla-SetFont) (list s "FangSong" :vlax-false :vlax-false 134 0))))'
        )

    if config.space_mode == SpaceMode.MODEL:
        lines.append("TILEMODE 1")

    paper_map = {
        "A4": "ISO full bleed A4 (297.00 x 210.00 MM)",
        "A3": "ISO full bleed A3 (420.00 x 297.00 MM)",
        "A2": "ISO full bleed A2 (594.00 x 420.00 MM)",
        "A1": "ISO full bleed A1 (841.00 x 594.00 MM)",
        "A0": "ISO full bleed A0 (1189.00 x 841.00 MM)",
    }
    paper = paper_map.get(config.page_size.upper(), paper_map["A3"])

    # -PLOT 详细模式命令行序列
    lines.extend(
        [
            "-PLOT",
            "Y",  # 详细打印配置
            "",  # 当前布局/模型
            "DWG To PDF.pc3",
            paper,
            "M",  # 毫米
            "L",  # 横向
            "N",  # 不反向打印
            "E",  # 范围 (Extents)
            "F",  # 布满图纸 (Fit)
            "C",  # 居中打印 (Center)
            "Y",  # 使用打印样式表
            ctb,
            "Y",  # 打印线宽
            "A",  # 按显示着色打印（模型空间）
            pdf_escaped,
            "N",  # 不保存对页面设置的修改
            "Y",  # 继续打印
            "QUIT",
            "Y",
            "",
        ]
    )
    return "\r\n".join(lines)


def _plot_single_via_accore(
    console_exe: str,
    source_path: str,
    target_pdf_path: Path,
    sandbox_dir: Path,
    idx: int,
    config: ConvertConfig,
    engine_label: str,
) -> FileResult:
    t0 = time.perf_counter()
    job_dir = sandbox_dir / f"ac_{idx:05d}"
    job_dir.mkdir(parents=True, exist_ok=True)
    src = Path(source_path)
    safe_in = job_dir / f"in_{idx:05d}{src.suffix.lower()}"
    safe_pdf = job_dir / f"out_{idx:05d}.pdf"
    scr_file = job_dir / f"plot_{idx:05d}.scr"

    try:
        shutil.copy2(src, safe_in)
        scr_file.write_text(_build_autocad_plot_script(safe_pdf, config), encoding="utf-8")
        cmd = [
            console_exe,
            "/i",
            str(safe_in),
            "/s",
            str(scr_file),
            "/l",
            "zh-CN",
        ]
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=120,
            creationflags=creationflags,
        )
        if not safe_pdf.is_file() or safe_pdf.stat().st_size == 0:
            err_log = (res.stdout + b"\n" + res.stderr).decode("utf-8", errors="ignore").strip()
            raise RuntimeError(
                f"AutoCAD 无头出图未生成 PDF (exit={res.returncode}): {err_log[-300:]}"
            )

        target_pdf_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(safe_pdf), str(target_pdf_path))
        report = inspect_pdf_quality(target_pdf_path)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return FileResult(
            source_path=source_path,
            output_pdf_path=str(target_pdf_path),
            success=True,
            elapsed_ms=elapsed_ms,
            engine_used=engine_label,
            page_count=report.page_count,
            vector_path_count=report.vector_path_count,
            extracted_char_count=report.extracted_char_count,
            raster_image_count=report.raster_image_count,
        )
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return FileResult(
            source_path=source_path,
            output_pdf_path=None,
            success=False,
            elapsed_ms=elapsed_ms,
            engine_used=engine_label,
            error_message=str(exc),
        )


def run_autocad_batch(
    jobs: Sequence[FileJob],
    target_pdf_map: dict[str, Path],
    config: ConvertConfig,
    *,
    on_stage: Callable[[str], None] | None = None,
    on_file_started: Callable[[str], None] | None = None,
    on_file_done: Callable[[FileResult], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> list[FileResult]:
    """使用本机 AutoCAD accoreconsole.exe 并发批量出图。"""
    info = detect_autocad_console(config.autocad_console_path)
    if not info.available:
        results: list[FileResult] = []
        for job in jobs:
            res = FileResult(
                source_path=job.source_path,
                output_pdf_path=None,
                success=False,
                elapsed_ms=0,
                engine_used="AutoCAD 原生引擎",
                error_message="未检测到本机 AutoCAD (accoreconsole.exe)，请切换回「内置零依赖引擎」或在高级设置中指定路径。",
            )
            results.append(res)
            if on_file_done:
                on_file_done(res)
        return results

    sandbox_dir = create_ascii_sandbox_dir("cadbatch_acad_")
    results_by_source: dict[str, FileResult] = {}
    # accoreconsole 每个实例较占内存，默认限制并发为 min(CPU//2, 4)
    cpu = os.cpu_count() or 4
    workers = (
        config.max_workers
        if config.max_workers and config.max_workers > 0
        else max(1, min(cpu // 2 or 1, 4))
    )
    workers = min(workers, max(1, len(jobs)))

    if on_stage:
        on_stage(f"正在调用 {info.display_name}（{workers} 路并发）批量出图...")

    try:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            future_map = {}
            for idx, job in enumerate(jobs, start=1):
                if cancel_check and cancel_check():
                    break
                if on_file_started:
                    on_file_started(job.source_path)
                fut = executor.submit(
                    _plot_single_via_accore,
                    info.console_path,
                    job.source_path,
                    target_pdf_map[job.source_path],
                    sandbox_dir,
                    idx,
                    config,
                    info.display_name,
                )
                future_map[fut] = job.source_path

            pending = set(future_map.keys())
            while pending:
                if cancel_check and cancel_check():
                    for f in pending:
                        f.cancel()
                    break
                done, pending = wait(pending, timeout=0.2, return_when=FIRST_COMPLETED)
                for fut in done:
                    src = future_map[fut]
                    try:
                        res = fut.result()
                    except Exception as exc:
                        res = FileResult(
                            source_path=src,
                            output_pdf_path=None,
                            success=False,
                            elapsed_ms=0,
                            engine_used=info.display_name,
                            error_message=str(exc),
                        )
                    results_by_source[src] = res
                    if on_file_done:
                        on_file_done(res)
    finally:
        shutil.rmtree(sandbox_dir, ignore_errors=True)

    return [results_by_source[j.source_path] for j in jobs if j.source_path in results_by_source]
