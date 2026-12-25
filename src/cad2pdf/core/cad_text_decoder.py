"""AutoCAD 文本控制符、编码转义与机械公差解析器。"""

from __future__ import annotations

import re
from dataclasses import dataclass

# \U+XXXX Unicode 转义
_RE_UNICODE = re.compile(r"\\U\+([0-9A-Fa-f]{4})")
# \M+nXXXX AutoCAD MIF/CIF 多字节汉字编码 (n=5 为简体中文 GBK/CP936)
_RE_MIF = re.compile(r"\\M\+([1-5])([0-9A-Fa-f]{4})")
# %%nnn ASCII/字符编码
_RE_PERCENT_NUM = re.compile(r"%%(\d{3})")
# %%c / %%d / %%p 等工程控制码
_RE_PERCENT_CODE = re.compile(r"%%([cCdDpPuUoOkK%])")
# 堆叠公差/分数 \S+0.02^-0.01; 或 \S+0.1/0; 或 \S1#2;
_RE_STACKED = re.compile(r"\\S([^;^/#]*)([\^/#])([^;]*);")

_MIF_CODEPAGES = {
    "1": "cp932",  # Shift-JIS
    "2": "cp950",  # Big5
    "3": "cp949",  # Wansung
    "4": "cp1361",  # Johab
    "5": "gb18030",  # Simplified Chinese (GBK/GB18030)
}


@dataclass(frozen=True)
class DecodedTextResult:
    text: str
    has_underline: bool = False
    has_overline: bool = False


def decode_unicode_and_mif(raw: str) -> str:
    """解码 AutoCAD \\U+XXXX 与 \\M+5XXXX 编码为标准 Unicode 字符串。"""
    if not raw:
        return ""

    def _replace_mif(match: re.Match[str]) -> str:
        cp_id, hex_val = match.group(1), match.group(2)
        encoding = _MIF_CODEPAGES.get(cp_id, "gb18030")
        try:
            data = bytes.fromhex(hex_val)
            return data.decode(encoding)
        except Exception:
            return match.group(0)

    def _replace_unicode(match: re.Match[str]) -> str:
        try:
            return chr(int(match.group(1), 16))
        except Exception:
            return match.group(0)

    out = _RE_MIF.sub(_replace_mif, raw)
    out = _RE_UNICODE.sub(_replace_unicode, out)
    return out


def decode_cad_text(raw: str) -> DecodedTextResult:
    """将 AutoCAD TEXT/MTEXT 片段解码为干净、可显示且可选中的 Unicode 文本。"""
    if not raw:
        return DecodedTextResult(text="")

    text = decode_unicode_and_mif(raw)
    has_underline = False
    has_overline = False

    def _replace_percent(match: re.Match[str]) -> str:
        nonlocal has_underline, has_overline
        code = match.group(1).lower()
        if code == "c":
            return "Ø"
        if code == "d":
            return "°"
        if code == "p":
            return "±"
        if code == "u":
            has_underline = True
            return ""
        if code == "o":
            has_overline = True
            return ""
        if code == "k":
            return ""
        if code == "%":
            return "%"
        return ""

    text = _RE_PERCENT_CODE.sub(_replace_percent, text)

    def _replace_percent_num(match: re.Match[str]) -> str:
        try:
            val = int(match.group(1))
            if val == 129:
                return "Ø"
            if val == 176:
                return "°"
            if val == 177:
                return "±"
            if 32 <= val <= 255:
                return chr(val)
        except Exception:
            pass
        return ""

    text = _RE_PERCENT_NUM.sub(_replace_percent_num, text)

    # 将残留的 MTEXT 换行/不间断空格规范化
    text = text.replace("\\~", " ").replace("\xa0", " ")
    # 移除不可见控制字符（保留正常字符）
    text = "".join(ch for ch in text if ch >= " " or ch == "\t")

    return DecodedTextResult(
        text=text,
        has_underline=has_underline,
        has_overline=has_overline,
    )


def format_stacked_tolerance_plain(raw: str) -> str:
    """将残留未展开的 \\S上^下; 堆叠公差转为可读且可选中文本形式。"""
    if "\\S" not in raw:
        return raw

    def _repl(match: re.Match[str]) -> str:
        top = match.group(1).strip()
        sep = match.group(2)
        bottom = match.group(3).strip()
        if sep == "/":
            return f"{top}/{bottom}"
        if top and bottom:
            return f"{top}/{bottom}"
        return top or bottom

    return _RE_STACKED.sub(_repl, raw)
