# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller --onedir 打包配置：将 CADBatchPDF 及其内置矢量渲染与图标资源打包为独立目录。"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

PROJECT_ROOT = Path(SPECPATH).resolve().parent
SRC_DIR = PROJECT_ROOT / "src"
ICON_FILE = PROJECT_ROOT / "assets" / "icons" / "app.ico"

datas = [
    (str(PROJECT_ROOT / "assets" / "icons"), "icons"),
]
datas += collect_data_files("ezdxf")

hiddenimports = (
    collect_submodules("ezdxf.addons.drawing")
    + [
        "pymupdf",
        "cad2pdf.core.builtin_engine",
        "cad2pdf.core.autocad_engine",
        "cad2pdf.core.pdf_backend",
        "cad2pdf.core.pdf_merger",
        "cad2pdf.core.dwg_decoder",
        "cad2pdf.core.orchestrator",
        "cad2pdf.core.preview_service",
        "cad2pdf.core.updater",
        "cad2pdf.ui.preview_dialog",
        "cad2pdf.ui.update_dialog",
        "cad2pdf.cli",
    ]
)

a = Analysis(
    [str(PROJECT_ROOT / "run_app.py")],
    pathex=[str(SRC_DIR)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "scipy",
        "pandas",
        "PySide6",
        "pytest",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CADBatchPDF",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ICON_FILE) if ICON_FILE.is_file() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CADBatchPDF",
)
