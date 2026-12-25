"""路径收集、自然排序、输出目录映射与配置序列化测试。"""

from pathlib import Path

from cad2pdf.models import ColorMode, ConvertConfig, FileJob, OutputLocationMode
from cad2pdf.utils.paths import natural_sort_key, resolve_output_pdf_path
from cad2pdf.version import APP_DISPLAY, APP_NAME, APP_VERSION, INSTALLER_BASENAME


def test_version_constants_consistency():
    assert APP_DISPLAY == f"{APP_NAME} {APP_VERSION}"
    assert INSTALLER_BASENAME == f"{APP_NAME}-Setup-{APP_VERSION}"


def test_natural_sort_key():
    names = ["ANT8.2607.0110.dwg", "ANT8.2607.0102.dwg", "支撑管10.dwg", "支撑管2.dwg"]
    ordered = sorted(names, key=natural_sort_key)
    assert ordered == ["ANT8.2607.0102.dwg", "ANT8.2607.0110.dwg", "支撑管2.dwg", "支撑管10.dwg"]


def test_output_path_resolution_modes(tmp_path: Path):
    src = tmp_path / "proj" / "sub" / "A01 口面连接块.dwg"
    job = FileJob(source_path=str(src), relative_dir="sub")
    out_root = tmp_path / "out"

    p_same = resolve_output_pdf_path(job, OutputLocationMode.SAME_DIR, "")
    assert p_same == src.parent / "A01 口面连接块.pdf"

    p_tree = resolve_output_pdf_path(job, OutputLocationMode.CUSTOM_TREE, out_root)
    assert p_tree == out_root / "sub" / "A01 口面连接块.pdf"

    used: set[str] = set()
    p_flat1 = resolve_output_pdf_path(job, OutputLocationMode.CUSTOM_FLAT, out_root, used_paths=used)
    p_flat2 = resolve_output_pdf_path(job, OutputLocationMode.CUSTOM_FLAT, out_root, used_paths=used)
    assert p_flat1 == out_root / "A01 口面连接块.pdf"
    assert p_flat2 == out_root / "A01 口面连接块_2.pdf"


def test_config_roundtrip():
    cfg = ConvertConfig(
        color_mode=ColorMode.COLOR,
        merge_to_single_pdf=True,
        merged_pdf_name="测试合集.pdf",
        margin_mm=8.0,
    )
    restored = ConvertConfig.from_dict(cfg.to_dict())
    assert restored.color_mode == ColorMode.COLOR
    assert restored.merge_to_single_pdf is True
    assert restored.merged_pdf_name == "测试合集.pdf"
    assert restored.margin_mm == 8.0
