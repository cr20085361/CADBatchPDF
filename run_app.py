"""CADBatchPDF 主入口（同时支持带工程启动画面的 PyQt6 桌面界面与 --cli 命令行批处理模式）。"""

from __future__ import annotations

import multiprocessing
import sys
import time
from pathlib import Path


def _ensure_src_on_path() -> None:
    if not getattr(sys, "frozen", False):
        src_dir = str(Path(__file__).resolve().parent / "src")
        if src_dir not in sys.path:
            sys.path.insert(0, src_dir)


def main() -> int:
    # Windows 下 PyInstaller 打包多核 ProcessPoolExecutor 必须第一时间调用 freeze_support()
    multiprocessing.freeze_support()
    _ensure_src_on_path()

    argv = sys.argv[1:]
    if any(flag in argv for flag in ("--cli", "--help", "-h", "--version")):
        from cad2pdf.cli import run_cli

        return run_cli(argv)

    from PyQt6.QtCore import QTimer
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QApplication

    from cad2pdf.config_store import load_config
    from cad2pdf.core.autocad_engine import detect_autocad_console
    from cad2pdf.core.dwg_decoder import detect_dwg_decoder
    from cad2pdf.ui.splash import CadSplashScreen
    from cad2pdf.utils.font_resolver import list_available_cjk_fonts
    from cad2pdf.utils.paths import get_resource_path

    app = QApplication(sys.argv)
    icon_path = get_resource_path("icons", "app.ico")
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    initial_paths = [arg for arg in argv if not arg.startswith("-") and Path(arg).exists()]

    splash = CadSplashScreen()
    splash.show()
    app.processEvents()

    t_start = time.perf_counter()
    holder: dict[str, object] = {}

    def _step_1() -> None:
        splash.set_stage(28, "正在加载用户配置与内置 DWG 解码核心...")
        cfg = load_config()
        holder["cfg"] = cfg
        decoder = detect_dwg_decoder(cfg.oda_converter_path)
        splash.set_stage(52, f"已就绪：{decoder.display_name}")
        QTimer.singleShot(140, _step_2)

    def _step_2() -> None:
        splash.set_stage(72, "正在扫描 Windows 国标工程中文字体库...")
        fonts = list_available_cjk_fonts()
        cfg = holder["cfg"]
        detect_autocad_console(cfg.autocad_console_path)
        splash.set_stage(88, f"已加载 {len(fonts)} 套国标工程字体，正在构建主工作台...")
        QTimer.singleShot(120, _step_3)

    def _step_3() -> None:
        from cad2pdf.ui.main_window import MainWindow

        window = MainWindow(initial_inputs=initial_paths)
        holder["window"] = window
        splash.set_stage(100, "初始化完成，正在进入工作台...")

        # 保证启动界面至少展示约 1.1 秒以便用户平滑感知品牌与引擎自检状态，避免一闪而过
        elapsed_ms = int((time.perf_counter() - t_start) * 1000)
        remain_ms = max(180, 1100 - elapsed_ms)

        def _reveal() -> None:
            window.show()
            window.raise_()
            window.activateWindow()
            splash.fade_out_and_close()

        QTimer.singleShot(remain_ms, _reveal)

    QTimer.singleShot(90, _step_1)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
