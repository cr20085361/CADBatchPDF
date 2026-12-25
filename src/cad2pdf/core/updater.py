"""GitHub Releases 自动检测更新、流式下载校验与静默安装升级引擎。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..version import (
    APP_DISPLAY,
    APP_NAME,
    APP_VERSION,
    GITHUB_RELEASES_API,
    GITHUB_RELEASES_URL,
)

_SEMVER_RE = re.compile(r"v?(\d+)(?:\.(\d+))?(?:\.(\d+))?")


@dataclass(frozen=True)
class ReleaseInfo:
    current_version: str
    latest_version: str
    has_update: bool
    release_name: str = ""
    release_notes: str = ""
    published_at: str = ""
    html_url: str = GITHUB_RELEASES_URL
    asset_name: str = ""
    download_url: str = ""
    asset_size_bytes: int = 0
    expected_sha256: str = ""
    status_message: str = ""


def parse_semver(version_str: str) -> tuple[int, int, int]:
    """将 'v1.2.3' / '1.2' 等版本字符串解析为可比较的三元组。"""
    m = _SEMVER_RE.search((version_str or "").strip())
    if not m:
        return (0, 0, 0)
    major = int(m.group(1))
    minor = int(m.group(2) or 0)
    patch = int(m.group(3) or 0)
    return (major, minor, patch)


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    return parse_semver(latest) > parse_semver(current)


def select_installer_asset(assets: list[dict]) -> dict | None:
    """从 GitHub Release assets 中优先选择 Windows 离线安装包 (CADBatchPDF-Setup-*.exe)。"""
    if not assets:
        return None
    # 1. 优先匹配标准 Setup 安装包
    for asset in assets:
        name = str(asset.get("name", ""))
        low = name.lower()
        if low.endswith(".exe") and "setup" in low:
            return asset
    # 2. 次选任意 .exe 资产
    for asset in assets:
        name = str(asset.get("name", "")).lower()
        if name.endswith(".exe"):
            return asset
    return None


def parse_release_payload(
    payload: dict,
    current_version: str = APP_VERSION,
) -> ReleaseInfo:
    """解析 GitHub Releases API JSON 响应为结构化 ReleaseInfo。"""
    tag = str(payload.get("tag_name") or payload.get("name") or "").strip()
    latest_ver = tag.lstrip("vV") if tag else current_version
    newer = is_newer_version(latest_ver, current_version)
    assets = payload.get("assets") or []
    chosen = select_installer_asset(assets) if isinstance(assets, list) else None

    asset_name = str(chosen.get("name", "")) if chosen else ""
    download_url = str(chosen.get("browser_download_url", "")) if chosen else ""
    asset_size = int(chosen.get("size", 0) or 0) if chosen else 0

    expected_sha256 = ""
    if chosen:
        digest = str(chosen.get("digest", "") or "")
        if digest.lower().startswith("sha256:"):
            expected_sha256 = digest.split(":", 1)[1].strip().lower()

    published = str(payload.get("published_at", "") or "")
    if "T" in published:
        published = published.split("T", 1)[0]

    msg = (
        f"发现新版本 v{latest_ver}（当前 v{current_version}）"
        if newer
        else f"当前已是最新版本（v{current_version}）"
    )

    return ReleaseInfo(
        current_version=current_version,
        latest_version=latest_ver,
        has_update=newer,
        release_name=str(payload.get("name") or tag or f"v{latest_ver}"),
        release_notes=str(payload.get("body") or "暂无更新说明。").strip(),
        published_at=published,
        html_url=str(payload.get("html_url") or GITHUB_RELEASES_URL),
        asset_name=asset_name,
        download_url=download_url,
        asset_size_bytes=asset_size,
        expected_sha256=expected_sha256,
        status_message=msg,
    )


def check_latest_release(
    *,
    api_url: str = GITHUB_RELEASES_API,
    current_version: str = APP_VERSION,
    timeout: float = 8.0,
) -> ReleaseInfo:
    """联网查询 GitHub Releases 最新版本信息（无 Release 时友好返回已是最新）。"""
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"{APP_NAME}/{current_version}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            data = json.loads(raw)
        return parse_release_payload(data, current_version=current_version)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return ReleaseInfo(
                current_version=current_version,
                latest_version=current_version,
                has_update=False,
                html_url=GITHUB_RELEASES_URL,
                status_message=f"当前已是最新版本（v{current_version}，远端尚未发布新 Release）",
            )
        raise RuntimeError(f"更新服务器返回错误 (HTTP {exc.code})") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接更新服务器，请检查网络或代理设置 ({exc.reason})") from exc


def get_update_download_dir() -> Path:
    d = Path(tempfile.gettempdir()) / f"{APP_NAME}_Updates"
    d.mkdir(parents=True, exist_ok=True)
    return d


def download_update_installer(
    download_url: str,
    asset_name: str,
    *,
    expected_sha256: str = "",
    dest_dir: Path | None = None,
    on_progress: Callable[[int, int, float], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    timeout: float = 20.0,
) -> Path:
    """流式下载安装包到本地临时目录，支持实时进度/网速回调、取消与 SHA-256 校验。"""
    if not download_url:
        raise ValueError("当前版本未提供可下载的安装包链接。")

    target_dir = dest_dir or get_update_download_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(asset_name or f"{APP_NAME}-Setup-latest.exe").name
    final_path = target_dir / safe_name
    part_path = target_dir / f"{safe_name}.part"

    req = urllib.request.Request(
        download_url,
        headers={"User-Agent": f"{APP_DISPLAY} Updater"},
    )

    hasher = hashlib.sha256()
    downloaded = 0
    t_start = time.perf_counter()

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            with part_path.open("wb") as fh:
                while True:
                    if cancel_check and cancel_check():
                        raise InterruptedError("已取消下载更新。")
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    fh.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    if on_progress:
                        elapsed = max(0.05, time.perf_counter() - t_start)
                        on_progress(downloaded, total, downloaded / elapsed)

        if downloaded <= 0:
            raise RuntimeError("下载的安装包为空文件。")

        if expected_sha256:
            actual = hasher.hexdigest().lower()
            if actual != expected_sha256.lower():
                raise RuntimeError(
                    f"安装包 SHA-256 校验不匹配（期望 {expected_sha256[:12]}...，实际 {actual[:12]}...）"
                )

        part_path.replace(final_path)
        return final_path
    except Exception:
        part_path.unlink(missing_ok=True)
        raise


def launch_silent_installer_update(installer_path: str | Path) -> None:
    """以静默自动升级模式拉起 Inno Setup 安装包（自动关闭旧实例、更新并重启新版）。"""
    path = Path(installer_path)
    if not path.is_file():
        raise FileNotFoundError(f"找不到已下载的安装包：{path}")

    cmd = [
        str(path),
        "/SILENT",
        "/SP-",
        "/CLOSEAPPLICATIONS",
        "/RESTARTAPPLICATIONS",
    ]
    creationflags = 0
    if os.name == "nt":
        creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(cmd, creationflags=creationflags, close_fds=True)
