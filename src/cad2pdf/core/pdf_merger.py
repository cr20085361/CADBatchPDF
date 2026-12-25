"""自然排序多页 PDF 合并器（自动生成图号书签目录 TOC）。"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

import pymupdf

from ..utils.paths import natural_sort_key
from ..version import APP_DISPLAY


def merge_pdfs_with_bookmarks(
    pdf_entries: Sequence[tuple[str, str | Path]],
    output_merged_path: str | Path,
    *,
    sort_naturally: bool = True,
) -> tuple[Path, int, int]:
    """将多个 PDF 合并为一个多页 PDF，并为每份原图纸自动添加一级 PDF 书签。

    Args:
        pdf_entries: [(bookmark_title, pdf_file_path), ...]
        output_merged_path: 合并后输出路径
        sort_naturally: 是否按书签名自然排序（确保 0107 < 0108 < ... < 0131）

    Returns:
        (output_path, total_pages, bookmark_count)
    """
    valid_entries = [
        (title, Path(p)) for title, p in pdf_entries if p and Path(p).is_file()
    ]
    if not valid_entries:
        raise ValueError("没有可供合并的有效 PDF 文件")

    if sort_naturally:
        valid_entries.sort(key=lambda item: natural_sort_key(item[0]))

    merged = pymupdf.open()
    toc: list[list] = []
    current_page_1based = 1

    try:
        merged.set_metadata(
            {
                "creator": APP_DISPLAY,
                "producer": f"{APP_DISPLAY} PDF Merger",
                "title": Path(output_merged_path).stem,
            }
        )

        for title, pdf_path in valid_entries:
            src_doc = pymupdf.open(str(pdf_path))
            try:
                page_count = len(src_doc)
                if page_count == 0:
                    continue
                merged.insert_pdf(src_doc)
                toc.append([1, title, current_page_1based])
                current_page_1based += page_count
            finally:
                src_doc.close()

        if len(merged) == 0:
            raise ValueError("所有待合并 PDF 均为空文档")

        if toc:
            merged.set_toc(toc)

        out_path = Path(output_merged_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = out_path.with_suffix(".pdf.tmp")
        merged.save(str(tmp_path), garbage=3, deflate=True)
        tmp_path.replace(out_path)
        return out_path, len(merged), len(toc)
    finally:
        merged.close()
