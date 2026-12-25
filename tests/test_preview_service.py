"""零外部依赖 CAD / PDF 内置预览服务测试（未转换实时预览、缓存命中、旋转渲染与文本检索）。"""

from pathlib import Path

import ezdxf

from cad2pdf.core.pdf_merger import merge_pdfs_with_bookmarks
from cad2pdf.core.preview_service import PreviewService
from cad2pdf.models import ColorMode, ConvertConfig


def _make_sample_dxf(path: Path, code: str, title: str) -> Path:
    doc = ezdxf.new("R2018")
    msp = doc.modelspace()
    doc.styles.add("S1", font="simsun.ttc", dxfattribs={"width": 0.7})
    msp.add_lwpolyline([(0, 0), (200, 0), (200, 140), (0, 140)], close=True)
    msp.add_circle((80, 75), radius=30)
    msp.add_text(code, dxfattribs={"height": 6.0, "style": "S1", "insert": (120, 20)})
    msp.add_text(title, dxfattribs={"height": 6.0, "style": "S1", "insert": (120, 32)})
    msp.add_text("%%c60 %%p0.05", dxfattribs={"height": 5.0, "style": "S1", "insert": (60, 112)})
    doc.saveas(str(path))
    return path


def test_unconverted_dxf_preview_and_cache_reuse(tmp_path: Path):
    dxf = _make_sample_dxf(tmp_path / "FLANGE-001.dxf", "FLANGE-001", "安装法兰")
    svc = PreviewService(cache_root=tmp_path / "cache")
    try:
        cfg_mono = ConvertConfig(color_mode=ColorMode.MONOCHROME)
        info1 = svc.prepare_preview(dxf, cfg_mono)
        assert info1.is_exported_pdf is False
        assert info1.page_count == 1
        assert info1.raster_image_count == 0
        assert info1.vector_path_count > 0
        assert info1.extracted_char_count >= 10

        # 相同配置再次预览应直接命中缓存 PDF 路径
        info2 = svc.prepare_preview(dxf, cfg_mono)
        assert info2.preview_pdf_path == info1.preview_pdf_path

        # 切换彩色模式应生成独立缓存文件
        cfg_color = ConvertConfig(color_mode=ColorMode.COLOR)
        info3 = svc.prepare_preview(dxf, cfg_color)
        assert info3.preview_pdf_path != info1.preview_pdf_path

        # 渲染 0° 与 90° 页面图像
        img0 = svc.render_page(info1.preview_pdf_path, 0, dpi=144, rotation_deg=0)
        img90 = svc.render_page(info1.preview_pdf_path, 0, dpi=144, rotation_deg=90)
        assert len(img0.png_bytes) > 1000
        assert img0.width_px > img0.height_px
        assert img90.height_px > img90.width_px

        # 内置文本搜索与提取
        hits = svc.search_page_text(info1.preview_pdf_path, 0, "Ø60")
        assert len(hits) >= 1
        x0, y0, x1, y1 = hits[0]
        assert 0.0 <= x0 < x1 <= 1.0
        assert 0.0 <= y0 < y1 <= 1.0
        full_txt = svc.extract_page_text(info1.preview_pdf_path, 0)
        assert "FLANGE-001" in full_txt
        assert "安装法兰" in full_txt
    finally:
        svc.cleanup()


def test_merged_bookmarked_pdf_direct_preview(tmp_path: Path):
    svc = PreviewService(cache_root=tmp_path / "cache")
    cfg = ConvertConfig()
    try:
        dxf1 = _make_sample_dxf(tmp_path / "P1.dxf", "P1", "法兰1")
        dxf2 = _make_sample_dxf(tmp_path / "P2.dxf", "P2", "法兰2")
        p1 = svc.prepare_preview(dxf1, cfg).preview_pdf_path
        p2 = svc.prepare_preview(dxf2, cfg).preview_pdf_path
        merged_pdf = tmp_path / "all.pdf"
        merge_pdfs_with_bookmarks([("P1 法兰1", p1), ("P2 法兰2", p2)], merged_pdf)

        info = svc.prepare_preview(merged_pdf, cfg)
        assert info.is_exported_pdf is True
        assert info.page_count == 2
        assert [bm[1] for bm in info.bookmarks] == ["P1 法兰1", "P2 法兰2"]
        assert "法兰2" in svc.extract_page_text(info.preview_pdf_path, 1)
    finally:
        svc.cleanup()
