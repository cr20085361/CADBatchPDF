"""零依赖内置极速引擎：批量解码 DWG + 多核 ProcessPoolExecutor 并行渲染矢量 PDF。"""

from __future__ import annotations

import os
import shutil
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path
from typing import Callable, Sequence

from ..models import ConvertConfig, FileJob, FileResult
from ..utils.pdf_inspector import inspect_pdf_quality
from .dwg_decoder import batch_decode_dwgs_to_dxf, create_ascii_sandbox_dir
from .pdf_backend import render_dxf_to_pdf


def _render_single_dxf_worker(
    source_path: str,
    dxf_path: str,
    target_pdf_path: str,
    config_dict: dict,
    engine_label: str,
) -> FileResult:
    """独立子进程执行的单个 DXF -> 纯矢量可选中文字 PDF 渲染任务。"""
    t0 = time.perf_counter()
    try:
        cfg = ConvertConfig.from_dict(config_dict)
        pages, warnings = render_dxf_to_pdf(dxf_path, target_pdf_path, cfg)
        report = inspect_pdf_quality(target_pdf_path)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return FileResult(
            source_path=source_path,
            output_pdf_path=target_pdf_path,
            success=True,
            elapsed_ms=elapsed_ms,
            engine_used=engine_label,
            page_count=pages,
            vector_path_count=report.vector_path_count,
            extracted_char_count=report.extracted_char_count,
            raster_image_count=report.raster_image_count,
            warnings=warnings,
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


def resolve_worker_count(requested: int, task_count: int) -> int:
    cpu = os.cpu_count() or 4
    if requested and requested > 0:
        limit = requested
    else:
        limit = min(cpu, 8)
    return max(1, min(limit, max(1, task_count)))


def run_builtin_batch(
    jobs: Sequence[FileJob],
    target_pdf_map: dict[str, Path],
    config: ConvertConfig,
    *,
    on_stage: Callable[[str], None] | None = None,
    on_file_started: Callable[[str], None] | None = None,
    on_file_done: Callable[[FileResult], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> list[FileResult]:
    """执行零依赖内置极速批量转换。"""
    if not jobs:
        return []

    sandbox_dir = create_ascii_sandbox_dir("cadbatch_builtin_")
    results_by_source: dict[str, FileResult] = {}

    try:
        dwg_sources: list[str] = []
        dxf_ready: dict[str, Path] = {}

        for job in jobs:
            ext = Path(job.source_path).suffix.lower()
            if ext == ".dxf":
                dxf_ready[job.source_path] = Path(job.source_path)
            else:
                dwg_sources.append(job.source_path)

        engine_label = "内置矢量引擎"

        # 阶段 1：批量解码 DWG -> UTF-8 DXF（单次批处理极速完成）
        if dwg_sources:
            if on_stage:
                on_stage(f"正在极速解码 {len(dwg_sources)} 份 DWG 图纸...")
            t_decode = time.perf_counter()
            decoded_map, decode_errors, decoder_info = batch_decode_dwgs_to_dxf(
                dwg_sources,
                sandbox_dir,
                explicit_oda_path=config.oda_converter_path,
                cancel_check=cancel_check,
            )
            decode_ms_avg = int(
                ((time.perf_counter() - t_decode) * 1000) / max(1, len(dwg_sources))
            )
            engine_label = f"内置引擎 ({decoder_info.kind.upper()})"
            dxf_ready.update(decoded_map)

            for src, err in decode_errors.items():
                res = FileResult(
                    source_path=src,
                    output_pdf_path=None,
                    success=False,
                    elapsed_ms=decode_ms_avg,
                    engine_used=engine_label,
                    error_message=err,
                )
                results_by_source[src] = res
                if on_file_done:
                    on_file_done(res)

        if cancel_check and cancel_check():
            return _ordered_results(jobs, results_by_source)

        # 阶段 2：多核并发渲染纯矢量 + 原生可选中文字 PDF
        render_items: list[tuple[str, str, str]] = []
        for job in jobs:
            if job.source_path in dxf_ready:
                out_pdf = target_pdf_map[job.source_path]
                render_items.append(
                    (job.source_path, str(dxf_ready[job.source_path]), str(out_pdf))
                )

        if not render_items:
            return _ordered_results(jobs, results_by_source)

        workers = resolve_worker_count(config.max_workers, len(render_items))
        if on_stage:
            on_stage(f"正在使用 {workers} 个并行核心生成纯矢量可选文字 PDF...")

        cfg_dict = config.to_dict()

        if workers == 1:
            for src, dxf_p, out_p in render_items:
                if cancel_check and cancel_check():
                    break
                if on_file_started:
                    on_file_started(src)
                res = _render_single_dxf_worker(src, dxf_p, out_p, cfg_dict, engine_label)
                results_by_source[src] = res
                if on_file_done:
                    on_file_done(res)
        else:
            with ProcessPoolExecutor(max_workers=workers) as executor:
                future_map = {}
                for src, dxf_p, out_p in render_items:
                    if cancel_check and cancel_check():
                        break
                    if on_file_started:
                        on_file_started(src)
                    fut = executor.submit(
                        _render_single_dxf_worker,
                        src,
                        dxf_p,
                        out_p,
                        cfg_dict,
                        engine_label,
                    )
                    future_map[fut] = src

                pending = set(future_map.keys())
                while pending:
                    if cancel_check and cancel_check():
                        for f in pending:
                            f.cancel()
                        break
                    done, pending = wait(pending, timeout=0.15, return_when=FIRST_COMPLETED)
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
                                engine_used=engine_label,
                                error_message=f"子进程渲染异常: {exc}",
                            )
                        results_by_source[src] = res
                        if on_file_done:
                            on_file_done(res)

        return _ordered_results(jobs, results_by_source)
    finally:
        shutil.rmtree(sandbox_dir, ignore_errors=True)


def _ordered_results(
    jobs: Sequence[FileJob],
    by_source: dict[str, FileResult],
) -> list[FileResult]:
    out: list[FileResult] = []
    for job in jobs:
        if job.source_path in by_source:
            out.append(by_source[job.source_path])
    return out
