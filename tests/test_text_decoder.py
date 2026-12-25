"""AutoCAD 文本控制符、编码转义与机械公差解析单元测试。"""

from cad2pdf.core.cad_text_decoder import (
    decode_cad_text,
    decode_unicode_and_mif,
    format_stacked_tolerance_plain,
)


def test_engineering_symbols_decode():
    res = decode_cad_text("4-%%c12.5 %%p0.05 倒角45%%d")
    assert res.text == "4-Ø12.5 ±0.05 倒角45°"
    assert not res.has_underline
    assert not res.has_overline


def test_underline_and_overline_flags():
    res = decode_cad_text("%%u基准面A%%u")
    assert res.text == "基准面A"
    assert res.has_underline is True

    res2 = decode_cad_text("%%o最大实体%%o")
    assert res2.text == "最大实体"
    assert res2.has_overline is True


def test_unicode_and_mif_chinese_decoding():
    # \U+76F4 = 直, \M+5BFA0 -> GBK 0xBF 0xA0 ("拷") / 0xBF 0xDA ("口")
    assert decode_unicode_and_mif(r"\U+53E3\U+9762") == "口面"
    assert decode_unicode_and_mif(r"\M+5BFDA\M+5C3E6") == "口面"


def test_stacked_tolerance_plain():
    assert format_stacked_tolerance_plain(r"20\S+0.02^-0.01;") == "20+0.02/-0.01"
    assert format_stacked_tolerance_plain(r"R\S1/2;") == "R1/2"
