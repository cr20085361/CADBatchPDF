"""DWG -> UTF-8 DXF 统一解码层（ODA File Converter 批处理 + LibreDWG 兜底）。"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from ..utils.paths import get_app_root, get_resource_path


@dataclass(frozen=True)
class DecoderBackendInfo:
    kind: str  # "oda" | "libredwg" | "none"
    executable: str
    display_name: str


def find_oda_converter(explicit_path: str = "") -> Path | None:
    """按优先级自动查找 ODAFileConverter.exe（用户指定 > 内置 runtime > 系统安装）。"""
    candidates: list[Path] = []

    if explicit_path and explicit_path.strip():
        p = Path(explicit_path.strip())
        if p.is_dir():
            candidates.append(p / "ODAFileConverter.exe")
        else:
            candidates.append(p)

    # 内置离线 runtime 目录
    for rel in (
        ("runtime", "oda", "ODAFileConverter.exe"),
        ("oda", "ODAFileConverter.exe"),
    ):
        candidates.append(get_resource_path(*rel))
        candidates.append(get_app_root().joinpath(*rel))

    # 常见 Windows 安装位置（按版本号倒序优先最新版）
    for base_str in (
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
    ):
        oda_root = Path(base_str) / "ODA"
        if oda_root.is_dir():
            found = sorted(
                oda_root.glob("ODAFileConverter*/ODAFileConverter.exe"),
                reverse=True,
            )
            candidates.extend(found)

    which_oda = shutil.which("ODAFileConverter.exe") or shutil.which("ODAFileConverter")
    if which_oda:
        candidates.append(Path(which_oda))

    for cand in candidates:
        if cand.is_file():
            return cand.resolve()
    return None


def find_libredwg_converter() -> Path | None:
    """查找内置或系统 PATH 中的 LibreDWG dwg2dxf.exe。"""
    candidates = [
        get_resource_path("runtime", "libredwg", "dwg2dxf.exe"),
        get_app_root() / "runtime" / "libredwg" / "dwg2dxf.exe",
    ]
    which_exe = shutil.which("dwg2dxf.exe") or shutil.which("dwg2dxf")
    if which_exe:
        candidates.append(Path(which_exe))
    for cand in candidates:
        if cand.is_file():
            return cand.resolve()
    return None


def detect_dwg_decoder(explicit_oda_path: str = "") -> DecoderBackendInfo:
    """检测当前可用的最优 DWG 解码器。"""
    oda = find_oda_converter(explicit_oda_path)
    if oda is not None:
        return DecoderBackendInfo(
            kind="oda",
            executable=str(oda),
            display_name=f"ODA 矢量解码核心 ({oda.parent.name})",
        )
    libredwg = find_libredwg_converter()
    if libredwg is not None:
        return DecoderBackendInfo(
            kind="libredwg",
            executable=str(libredwg),
            display_name="LibreDWG 开源解码核心",
        )
    return DecoderBackendInfo(
        kind="none",
        executable="",
        display_name="未检测到 DWG 解码器（仅支持 .dxf 直接转换）",
    )


def _creation_flags() -> int:
    if os.name == "nt":
        return subprocess.CREATE_NO_WINDOW
    return 0


def batch_decode_dwgs_to_dxf(
    dwg_files: Sequence[str | Path],
    work_dir: Path,
    explicit_oda_path: str = "",
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[dict[str, Path], dict[str, str], DecoderBackendInfo]:
    """将一批 DWG 文件在纯 ASCII 安全沙箱目录中无损解码为 UTF-8 DXF。

    返回:
        (source_path -> decoded_dxf_path, source_path -> error_message, backend_info)
    """
    decoded: dict[str, Path] = {}
    errors: dict[str, str] = {}
    backend = detect_dwg_decoder(explicit_oda_path)

    if not dwg_files:
        return decoded, errors, backend

    if backend.kind == "none":
        msg = "未检测到内置 ODA File Converter 或 LibreDWG，无法解码 .dwg 文件。"
        for f in dwg_files:
            errors[str(f)] = msg
        return decoded, errors, backend

    in_dir = work_dir / "dwg_in"
    out_dir = work_dir / "dxf_out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 映射为纯 ASCII 文件名，彻底免疫中文/空格/全角括号路径问题
    ascii_map: list[tuple[str, Path, Path]] = []
    for idx, src in enumerate(dwg_files, start=1):
        src_path = Path(src)
        safe_stem = f"cad_{idx:05d}"
        safe_dwg = in_dir / f"{safe_stem}.dwg"
        safe_dxf = out_dir / f"{safe_stem}.dxf"
        try:
            try:
                os.link(src_path, safe_dwg)
            except OSError:
                shutil.copy2(src_path, safe_dwg)
            ascii_map.append((str(src), safe_dwg, safe_dxf))
        except Exception as exc:
            errors[str(src)] = f"准备临时文件失败: {exc}"

    if not ascii_map:
        return decoded, errors, backend

    if cancel_check and cancel_check():
        return decoded, errors, backend

    if backend.kind == "oda":
        cmd = [
            backend.executable,
            str(in_dir),
            str(out_dir),
            "ACAD2018",
            "DXF",
            "0",
            "1",
            "*.dwg",
        ]
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=_creation_flags(),
            )
            while proc.poll() is None:
                if cancel_check and cancel_check():
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    return decoded, errors, backend
                try:
                    proc.wait(timeout=0.15)
                except subprocess.TimeoutExpired:
                    continue
            if proc.returncode not in (0, None):
                stderr_text = (proc.stderr.read() if proc.stderr else b"").decode(
                    "utf-8", errors="ignore"
                )
                for src_str, _, safe_dxf in ascii_map:
                    if not safe_dxf.is_file():
                        errors[src_str] = (
                            f"ODA 解码失败 (exit={proc.returncode}): {stderr_text.strip()}"
                        )
        except Exception as exc:
            for src_str, _, _ in ascii_map:
                errors[src_str] = f"调用 ODA 解码器异常: {exc}"
            return decoded, errors, backend

        for src_str, _, safe_dxf in ascii_map:
            if safe_dxf.is_file() and safe_dxf.stat().st_size > 0:
                decoded[src_str] = safe_dxf
            elif src_str not in errors:
                errors[src_str] = "ODA 未生成有效 DXF 文件（原图纸可能已损坏或受密码保护）"

    elif backend.kind == "libredwg":
        for src_str, safe_dwg, safe_dxf in ascii_map:
            if cancel_check and cancel_check():
                break
            cmd = [backend.executable, "--as=r2018", "-o", str(safe_dxf), str(safe_dwg)]
            try:
                res = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=60,
                    creationflags=_creation_flags(),
                )
                if safe_dxf.is_file() and safe_dxf.stat().st_size > 0:
                    decoded[src_str] = safe_dxf
                else:
                    err = res.stderr.decode("utf-8", errors="ignore").strip()
                    errors[src_str] = f"LibreDWG 解码失败: {err or f'exit={res.returncode}'}"
            except Exception as exc:
                errors[src_str] = f"LibreDWG 执行异常: {exc}"

    return decoded, errors, backend


def create_ascii_sandbox_dir(prefix: str = "cad2pdf_") -> Path:
    """在系统临时目录下创建纯 ASCII 工作目录。"""
    base = Path(tempfile.gettempdir())
    # 确保临时目录路径自身为 ASCII，若用户名为中文则回退到 ProgramData/Temp 或盘符根临时目录
    try:
        str(base).encode("ascii")
        target_parent = base
    except UnicodeEncodeError:
        fallback = Path(os.environ.get("SystemDrive", "C:") + "\\Temp")
        fallback.mkdir(parents=True, exist_ok=True)
        target_parent = fallback
    return Path(tempfile.mkdtemp(prefix=prefix, dir=str(target_parent)))
