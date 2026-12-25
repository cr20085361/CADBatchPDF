"""Windows 工程字体发现与 CAD SHX/TrueType 智能映射。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .paths import get_resource_path


@dataclass(frozen=True)
class FontOption:
    label: str
    key: str
    path: str


# 按机械/结构国标制图视觉还原度排序的优先中文字体候选
PREFERRED_CJK_FONT_CANDIDATES: list[tuple[str, str, list[str]]] = [
    ("汉仪长仿宋 (国标机械推荐)", "hyswlongfangsong", ["hyswlongfangsong.ttf"]),
    ("仿宋 (FangSong)", "simfang", ["simfang.ttf", "stfangso.ttf"]),
    ("宋体 (SimSun)", "simsun", ["simsun.ttc", "simsun.ttf"]),
    ("黑体 (SimHei)", "simhei", ["simhei.ttf"]),
    ("微软雅黑 (Microsoft YaHei)", "msyh", ["msyh.ttc", "msyh.ttf"]),
    ("楷体 (KaiTi)", "simkai", ["simkai.ttf", "stkaiti.ttf"]),
]

# 常见英文/数字工程字体候选
PREFERRED_LATIN_FONT_CANDIDATES: list[str] = [
    "arial.ttf",
    "arialn.ttf",
    "calibri.ttf",
    "tahoma.ttf",
]

# CAD SHX / 常见样式字体名 -> 本地字体 key 映射
CAD_FONT_NAME_MAP: dict[str, str] = {
    "gbcbig": "hyswlongfangsong",
    "gbcbig.shx": "hyswlongfangsong",
    "gbenor": "hyswlongfangsong",
    "gbenor.shx": "hyswlongfangsong",
    "hztxt": "simfang",
    "hztxt.shx": "simfang",
    "hzdx": "simfang",
    "hzdx.shx": "simfang",
    "tssdchn": "simfang",
    "tssdchn.shx": "simfang",
    "tssdeng": "hyswlongfangsong",
    "tssdeng.shx": "hyswlongfangsong",
    "fangsong": "simfang",
    "fangsong_gb2312": "simfang",
    "仿宋": "simfang",
    "仿宋_gb2312": "simfang",
    "simsun": "simsun",
    "宋体": "simsun",
    "nsimsun": "simsun",
    "新宋体": "simsun",
    "simhei": "simhei",
    "黑体": "simhei",
    "microsoft yahei": "msyh",
    "微软雅黑": "msyh",
    "kaiti": "simkai",
    "楷体": "simkai",
    "simkai": "simkai",
    "hyswlongfangsong": "hyswlongfangsong",
    "长仿宋": "hyswlongfangsong",
    "txt": "hyswlongfangsong",
    "txt.shx": "hyswlongfangsong",
    "simplex": "hyswlongfangsong",
    "simplex.shx": "hyswlongfangsong",
    "isocp": "hyswlongfangsong",
    "isocp.shx": "hyswlongfangsong",
    "romans": "hyswlongfangsong",
    "romans.shx": "hyswlongfangsong",
}


def _font_search_dirs() -> list[Path]:
    dirs: list[Path] = []
    bundled = get_resource_path("fonts")
    if bundled.is_dir():
        dirs.append(bundled)
    windir = os.environ.get("WINDIR", r"C:\Windows")
    win_fonts = Path(windir) / "Fonts"
    if win_fonts.is_dir():
        dirs.append(win_fonts)
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        user_fonts = Path(local_appdata) / "Microsoft" / "Windows" / "Fonts"
        if user_fonts.is_dir():
            dirs.append(user_fonts)
    return dirs


@lru_cache(maxsize=1)
def _scan_font_files() -> dict[str, Path]:
    mapping: dict[str, Path] = {}
    for directory in _font_search_dirs():
        try:
            for item in directory.iterdir():
                if item.is_file() and item.suffix.lower() in {".ttf", ".ttc", ".otf"}:
                    key = item.name.lower()
                    if key not in mapping:
                        mapping[key] = item
        except OSError:
            continue
    return mapping


def list_available_cjk_fonts() -> list[FontOption]:
    """列出当前系统可用的中文工程字体供 UI 选择。"""
    files = _scan_font_files()
    options: list[FontOption] = []
    for label, key, candidates in PREFERRED_CJK_FONT_CANDIDATES:
        for fname in candidates:
            if fname in files:
                options.append(FontOption(label=label, key=key, path=str(files[fname])))
                break
    return options


def resolve_font_path(
    cad_font_hint: str = "",
    preferred_cjk_font: str = "AUTO",
) -> Path | None:
    """根据 CAD 字体提示和用户偏好解析最佳 TrueType 字体文件。"""
    files = _scan_font_files()
    available_by_key = {opt.key: Path(opt.path) for opt in list_available_cjk_fonts()}

    # 1. 若用户显式指定了首选中文字体（非 AUTO），直接优先使用
    pref = (preferred_cjk_font or "AUTO").strip()
    if pref and pref.upper() != "AUTO":
        pref_path = Path(pref)
        if pref_path.is_file():
            return pref_path
        if pref.lower() in available_by_key:
            return available_by_key[pref.lower()]
        if pref.lower() in files:
            return files[pref.lower()]

    # 2. 按 CAD 原样式字体 / SHX 名称智能匹配
    hint_raw = (cad_font_hint or "").strip().lower()
    if hint_raw:
        hint_base = Path(hint_raw).name
        if hint_base in files:
            return files[hint_base]
        mapped_key = CAD_FONT_NAME_MAP.get(hint_base) or CAD_FONT_NAME_MAP.get(
            Path(hint_base).stem
        )
        if mapped_key and mapped_key in available_by_key:
            return available_by_key[mapped_key]

    # 3. 回退到最佳可用中文工程字体（兼容中英文和 Ø ± ° 符号）
    for _, key, _ in PREFERRED_CJK_FONT_CANDIDATES:
        if key in available_by_key:
            return available_by_key[key]

    # 4. 最终兜底任意英文字体
    for fname in PREFERRED_LATIN_FONT_CANDIDATES:
        if fname in files:
            return files[fname]

    return None
