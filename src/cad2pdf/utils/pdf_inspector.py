"""PDF 输出质量检查器：验证纯矢量、非光栅图片及真实可选中文字。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf


@dataclass
class PdfQualityReport:
    page_count: int
    vector_path_count: int
    extracted_char_count: int
    raster_image_count: int
    sample_text: str


def inspect_pdf_quality(pdf_path: str | Path) -> PdfQualityReport:
    """使用 PyMuPDF 反向检查生成的 PDF 的矢量对象、光栅图片与可提取文本数量。"""
    path = Path(pdf_path)
    doc = pymupdf.open(str(path))
    try:
        page_count = len(doc)
        vector_count = 0
        char_count = 0
        image_count = 0
        snippets: list[str] = []

        for page in doc:
            drawings = page.get_drawings()
            vector_count += len(drawings)
            images = page.get_images(full=True)
            image_count += len(images)
            txt = page.get_text("text") or ""
            stripped = "".join(txt.split())
            char_count += len(stripped)
            if txt.strip() and len(snippets) < 3:
                snippets.append(txt.strip()[:200])

        return PdfQualityReport(
            page_count=page_count,
            vector_path_count=vector_count,
            extracted_char_count=char_count,
            raster_image_count=image_count,
            sample_text="\n".join(snippets),
        )
    finally:
        doc.close()
