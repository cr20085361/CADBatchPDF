"""用户配置持久化存储 (%APPDATA%\\CADBatchPDF\\config.json)。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from .models import ConvertConfig
from .version import APP_NAME


def get_config_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata) / APP_NAME
    else:
        base = Path.home() / f".{APP_NAME.lower()}"
    return base / "config.json"


def load_config() -> ConvertConfig:
    path = get_config_path()
    if not path.is_file():
        return ConvertConfig()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return ConvertConfig.from_dict(raw)
    except Exception:
        pass
    return ConvertConfig()


def save_config(config: ConvertConfig) -> Path:
    path = get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(config.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path
