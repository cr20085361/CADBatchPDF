"""多页合并器与图号书签目录测试。"""

from pathlib import Path

import pymupdf

from cad2pdf.core.pdf_merger import merge_pdfs_with_bookmarks


def _create_dummy_pdf(path: Path, text: str) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=200, height=150)
    page.insert_text((20, 40), text, fontsize=14)
    doc.save(str(path))
    doc.close()
    return path


def test_merge_natural_order_and_bookmarks(tmp_path: Path):
    p10 = _create_dummy_pdf(tmp_path / "p10.pdf", "Part 10")
    p2 = _create_dummy_pdf(tmp_path / "p2.pdf", "Part 2")
    p1 = _create_dummy_pdf(tmp_path / "p1.pdf", "Part 1")

    merged_out = tmp_path / "merged.pdf"
    out_path, page_count, bm_count = merge_pdfs_with_bookmarks(
        [
            ("支撑管10", p10),
            ("支撑管2", p2),
            ("支撑管1", p1),
        ],
        merged_out,
        sort_naturally=True,
    )

    assert out_path.is_file()
    assert page_count == 3
    assert bm_count == 3

    doc = pymupdf.open(str(out_path))
    try:
        toc = doc.get_toc()
        assert [row[1] for row in toc] == ["支撑管1", "支撑管2", "支撑管10"]
        assert [row[2] for row in toc] == [1, 2, 3]
        assert "Part 1" in doc[0].get_text()
        assert "Part 2" in doc[1].get_text()
        assert "Part 10" in doc[2].get_text()
    finally:
        doc.close()
