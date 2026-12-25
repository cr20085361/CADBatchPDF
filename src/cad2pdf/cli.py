"""CADBatchPDF 命令行批处理模式（适用于自动化测试与工程师脚本集成）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .core.orchestrator import BatchOrchestrator
from .models import ColorMode, ConvertConfig, EngineType, OutputLocationMode, SpaceMode
from .utils.paths import collect_cad_jobs
from .version import APP_DISPLAY


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="CADBatchPDF",
        description=f"{APP_DISPLAY} - CAD 极速批量转纯矢量可选中文字 PDF 工具",
    )
    parser.add_argument(
        "--cli",
        action="store_true",
        help="以无界面命令行批处理模式运行",
    )
    parser.add_argument(
        "-i",
        "--input",
        nargs="+",
        default=[],
        help="待转换的 DWG/DXF 文件或文件夹路径（可传多个）",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="",
        help="输出目录（留空则输出到原文件同级目录）",
    )
    parser.add_argument(
        "--flat",
        action="store_true",
        help="输出到指定目录时平铺文件（默认保持原文件夹层级）",
    )
    parser.add_argument(
        "--no-recursive",
        action="store_true",
        help="扫描文件夹时不递归子目录",
    )
    parser.add_argument(
        "--engine",
        choices=["builtin", "autocad"],
        default="builtin",
        help="转换引擎：builtin（默认零依赖）或 autocad（本机 AutoCAD 无头内核）",
    )
    parser.add_argument(
        "--color",
        choices=["monochrome", "color", "grayscale"],
        default="monochrome",
        help="出图颜色模式（默认 monochrome 纯黑白工程出图）",
    )
    parser.add_argument(
        "--space",
        choices=["auto", "model", "layout", "all"],
        default="auto",
        help="导出空间：auto / model / layout / all",
    )
    parser.add_argument(
        "--page-size",
        choices=["AUTO", "A4", "A3", "A2", "A1", "A0"],
        default="AUTO",
        help="纸张幅面（默认 AUTO 自动适配）",
    )
    parser.add_argument(
        "--merge",
        action="store_true",
        help="同时合并为一个带图号书签的多页 PDF",
    )
    parser.add_argument(
        "--merge-only",
        action="store_true",
        help="仅输出合并后的多页 PDF，不保留单文件 PDF",
    )
    parser.add_argument(
        "--merged-name",
        default="合并图纸集.pdf",
        help="合并多页 PDF 的文件名",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=0,
        help="并行进程数（0 表示自动匹配 CPU 核心数）",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=APP_DISPLAY,
    )
    return parser


def run_cli(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if not args.input:
        parser.error("命令行模式必须通过 --input 指定至少一个 DWG/DXF 文件或文件夹。")

    jobs = collect_cad_jobs(args.input, recursive=not args.no_recursive)
    if not jobs:
        print("未在指定路径中找到任何 .dwg 或 .dxf 文件。", file=sys.stderr)
        return 2

    if not args.output:
        out_mode = OutputLocationMode.SAME_DIR
    elif args.flat:
        out_mode = OutputLocationMode.CUSTOM_FLAT
    else:
        out_mode = OutputLocationMode.CUSTOM_TREE

    config = ConvertConfig(
        engine=EngineType(args.engine),
        color_mode=ColorMode(args.color),
        space_mode=SpaceMode(args.space),
        page_size=args.page_size,
        output_mode=out_mode,
        output_dir=args.output,
        export_individual=not args.merge_only,
        merge_to_single_pdf=bool(args.merge or args.merge_only),
        merged_pdf_name=args.merged_name,
        max_workers=args.workers,
    )

    print(f"[{APP_DISPLAY}] 发现 {len(jobs)} 份 CAD 图纸，开始批量转换...")

    def _on_stage(msg: str) -> None:
        print(f"  -> {msg}")

    def _on_done(res) -> None:
        name = Path(res.source_path).name
        if res.success:
            print(
                f"  [OK] {name} ({res.elapsed_ms} ms | 矢量={res.vector_path_count} | "
                f"可选字符={res.extracted_char_count} | 图片={res.raster_image_count})"
            )
        else:
            print(f"  [FAIL] {name}: {res.error_message}", file=sys.stderr)

    summary = BatchOrchestrator().run(
        jobs,
        config,
        on_stage=_on_stage,
        on_file_done=_on_done,
    )

    print(
        f"完成: 成功 {summary.succeeded}/{summary.total_files}, "
        f"失败 {summary.failed}, 总耗时 {summary.total_elapsed_ms / 1000:.2f}s"
    )
    if summary.merged_pdf_path:
        print(
            f"合并 PDF: {summary.merged_pdf_path} "
            f"({summary.merged_page_count} 页, {summary.merged_bookmark_count} 个图号书签)"
        )
    if summary.error_message:
        print(f"错误: {summary.error_message}", file=sys.stderr)
        return 1
    return 0 if summary.failed == 0 else 1
