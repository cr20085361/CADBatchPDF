"""统一批量任务编排器：引擎路由、输出映射、单文件导出、合并书签与取消控制。"""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Callable, Sequence

from ..models import (
    BatchSummary,
    ConvertConfig,
    EngineType,
    FileJob,
    FileResult,
    OutputLocationMode,
)
from ..utils.paths import resolve_output_pdf_path
from .autocad_engine import run_autocad_batch
from .builtin_engine import run_builtin_batch
from .dwg_decoder import create_ascii_sandbox_dir
from .pdf_merger import merge_pdfs_with_bookmarks


class BatchOrchestrator:
    """负责协调一次批量 CAD -> PDF 转换的完整生命周期。"""

    def run(
        self,
        jobs: Sequence[FileJob],
        config: ConvertConfig,
        *,
        on_stage: Callable[[str], None] | None = None,
        on_file_started: Callable[[str], None] | None = None,
        on_file_done: Callable[[FileResult], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> BatchSummary:
        t0 = time.perf_counter()
        if not jobs:
            return BatchSummary(
                total_files=0,
                succeeded=0,
                failed=0,
                cancelled=False,
                total_elapsed_ms=0,
            )

        if not config.export_individual and not config.merge_to_single_pdf:
            return BatchSummary(
                total_files=len(jobs),
                succeeded=0,
                failed=len(jobs),
                cancelled=False,
                total_elapsed_ms=0,
                error_message="请至少勾选「逐文件导出 PDF」或「合并为多页 PDF」中的一项。",
            )

        temp_individual_dir: Path | None = None
        if not config.export_individual:
            # 仅输出合并 PDF 时，单页 PDF 暂存于临时目录，合并后自动清理
            temp_individual_dir = create_ascii_sandbox_dir("cadbatch_mergeonly_")

        target_pdf_map: dict[str, Path] = {}
        used_paths: set[str] = set()
        for idx, job in enumerate(jobs, start=1):
            if temp_individual_dir is not None:
                target_pdf_map[job.source_path] = temp_individual_dir / f"part_{idx:05d}.pdf"
            else:
                target_pdf_map[job.source_path] = resolve_output_pdf_path(
                    job,
                    output_mode=config.output_mode,
                    output_dir=config.output_dir,
                    used_paths=used_paths,
                    overwrite_existing=config.overwrite_existing,
                )

        try:
            if config.engine == EngineType.AUTOCAD:
                results = run_autocad_batch(
                    jobs,
                    target_pdf_map,
                    config,
                    on_stage=on_stage,
                    on_file_started=on_file_started,
                    on_file_done=on_file_done,
                    cancel_check=cancel_check,
                )
            else:
                results = run_builtin_batch(
                    jobs,
                    target_pdf_map,
                    config,
                    on_stage=on_stage,
                    on_file_started=on_file_started,
                    on_file_done=on_file_done,
                    cancel_check=cancel_check,
                )

            cancelled = bool(cancel_check and cancel_check())
            succeeded_results = [r for r in results if r.success and r.output_pdf_path]
            failed_count = sum(1 for r in results if not r.success)

            merged_path_str: str | None = None
            merged_pages = 0
            merged_bookmarks = 0
            merge_error = ""

            if config.merge_to_single_pdf and succeeded_results and not cancelled:
                if on_stage:
                    on_stage(f"正在合并 {len(succeeded_results)} 份图纸并生成图号书签...")
                try:
                    merged_out = self._resolve_merged_pdf_path(jobs, config)
                    entries = [
                        (Path(r.source_path).stem, r.output_pdf_path)
                        for r in succeeded_results
                        if r.output_pdf_path
                    ]
                    out_p, merged_pages, merged_bookmarks = merge_pdfs_with_bookmarks(
                        entries,
                        merged_out,
                        sort_naturally=True,
                    )
                    merged_path_str = str(out_p)
                except Exception as exc:
                    merge_error = f"合并多页 PDF 失败: {exc}"

            # 若仅导出合并版，清理单文件输出路径引用避免 UI 点击已删除临时文件
            if temp_individual_dir is not None:
                for r in results:
                    if r.success:
                        r.output_pdf_path = merged_path_str

            total_ms = int((time.perf_counter() - t0) * 1000)
            return BatchSummary(
                total_files=len(jobs),
                succeeded=len(succeeded_results),
                failed=failed_count,
                cancelled=cancelled,
                total_elapsed_ms=total_ms,
                results=results,
                merged_pdf_path=merged_path_str,
                merged_page_count=merged_pages,
                merged_bookmark_count=merged_bookmarks,
                error_message=merge_error,
            )
        finally:
            if temp_individual_dir is not None:
                shutil.rmtree(temp_individual_dir, ignore_errors=True)

    @staticmethod
    def _resolve_merged_pdf_path(
        jobs: Sequence[FileJob],
        config: ConvertConfig,
    ) -> Path:
        raw_name = (config.merged_pdf_name or "合并图纸集.pdf").strip()
        if not raw_name.lower().endswith(".pdf"):
            raw_name += ".pdf"

        if config.output_mode == OutputLocationMode.SAME_DIR or not config.output_dir.strip():
            first_parent = Path(jobs[0].source_path).parent
            return first_parent / raw_name
        return Path(config.output_dir) / raw_name
