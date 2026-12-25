"""纯矢量 + 原生可选中文字 PDF 端到端集成测试（兼容开源环境合成图纸与本地 DWG 样例）。"""

from pathlib import Path

import ezdxf
import pymupdf
import pytest

from cad2pdf.core.dwg_decoder import detect_dwg_decoder
from cad2pdf.core.orchestrator import BatchOrchestrator
from cad2pdf.models import ColorMode, ConvertConfig, OutputLocationMode
from cad2pdf.utils.paths import collect_cad_jobs

LOCAL_SAMPLE_DIR = Path(__file__).resolve().parents[1] / "CAD样例"


def _create_synthetic_engineering_dxf(path: Path, part_code: str, part_name: str) -> Path:
    """生成一份标准机械零件 DXF（含外框、法兰圆孔、中文标题栏、Ø/± 符号与 90° 竖向文字）。"""
    doc = ezdxf.new("R2018")
    msp = doc.modelspace()
    doc.styles.add("ENG_STYLE", font="simsun.ttc", dxfattribs={"width": 0.7})

    # 图框与零件轮廓
    msp.add_lwpolyline([(0, 0), (297, 0), (297, 210), (0, 210)], close=True)
    msp.add_circle((120, 115), radius=45)
    msp.add_circle((120, 115), radius=20)
    msp.add_line((65, 115), (175, 115))
    msp.add_line((120, 60), (120, 170))

    # 水平中文与工程符号文字
    msp.add_text(
        part_code,
        dxfattribs={"height": 5.0, "style": "ENG_STYLE", "insert": (210, 28)},
    )
    msp.add_text(
        part_name,
        dxfattribs={"height": 5.0, "style": "ENG_STYLE", "insert": (210, 16)},
    )
    msp.add_mtext(
        "技术要求：\\P1. 未注公差 %%p0.1；\\P2. 主孔 %%c40 倒角 45%%d。",
        dxfattribs={"char_height": 3.5, "style": "ENG_STYLE", "insert": (20, 42)},
    )
    # 90° 竖向尺寸文字
    msp.add_text(
        "%%c90",
        dxfattribs={"height": 4.0, "rotation": 90, "style": "ENG_STYLE", "insert": (60, 110)},
    )
    doc.saveas(str(path))
    return path


def test_synthetic_dxf_batch_vector_and_selectable_text(tmp_path: Path):
    in_dir = tmp_path / "cad_in"
    out_dir = tmp_path / "pdf_out"
    in_dir.mkdir()

    _create_synthetic_engineering_dxf(in_dir / "PART-001 连接法兰.dxf", "PART-001", "连接法兰")
    _create_synthetic_engineering_dxf(in_dir / "PART-002 支撑底板.dxf", "PART-002", "支撑底板")

    jobs = collect_cad_jobs([in_dir], recursive=False)
    assert len(jobs) == 2

    config = ConvertConfig(
        color_mode=ColorMode.MONOCHROME,
        output_mode=OutputLocationMode.CUSTOM_FLAT,
        output_dir=str(out_dir),
        export_individual=True,
        merge_to_single_pdf=True,
        merged_pdf_name="工程图纸合集.pdf",
    )

    summary = BatchOrchestrator().run(jobs, config)
    assert summary.cancelled is False
    assert summary.error_message == ""
    assert summary.succeeded == 2
    assert summary.failed == 0

    for res in summary.results:
        assert res.success, res.error_message
        assert res.raster_image_count == 0
        assert res.vector_path_count > 0
        assert res.extracted_char_count >= 20

    pdf1 = out_dir / "PART-001 连接法兰.pdf"
    doc = pymupdf.open(str(pdf1))
    try:
        txt = doc[0].get_text("text")
        assert "PART-001" in txt
        assert "连接法兰" in txt
        assert "±0.1" in txt
        assert "Ø40" in txt
        assert "Ø90" in txt
    finally:
        doc.close()

    assert summary.merged_pdf_path and Path(summary.merged_pdf_path).is_file()
    assert summary.merged_page_count == 2
    assert summary.merged_bookmark_count == 2


@pytest.mark.skipif(not LOCAL_SAMPLE_DIR.is_dir(), reason="未提供本地可选 DWG 回归目录")
def test_local_dwg_corpus_if_present(tmp_path: Path):
    decoder = detect_dwg_decoder()
    if decoder.kind == "none":
        pytest.skip("当前环境未安装 ODA / LibreDWG 解码器")

    jobs = collect_cad_jobs([LOCAL_SAMPLE_DIR], recursive=True)
    if not jobs:
        pytest.skip("本地样例目录中无 CAD 文件")

    out_dir = tmp_path / "local_dwg_out"
    config = ConvertConfig(
        color_mode=ColorMode.MONOCHROME,
        output_mode=OutputLocationMode.CUSTOM_FLAT,
        output_dir=str(out_dir),
        export_individual=True,
        merge_to_single_pdf=True,
        merged_pdf_name="本地批量回归合集.pdf",
    )
    summary = BatchOrchestrator().run(jobs, config)
    assert summary.failed == 0
    assert summary.succeeded == len(jobs)
    for res in summary.results:
        assert res.raster_image_count == 0
        assert res.vector_path_count >= 50
        assert res.extracted_char_count >= 50
    assert summary.merged_page_count >= len(jobs)
    assert summary.merged_bookmark_count == len(jobs)
