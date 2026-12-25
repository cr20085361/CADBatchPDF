"""检查更新与一键下载自动升级 PyQt6 对话框。"""

from __future__ import annotations

import threading
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)

from ..core.updater import (
    ReleaseInfo,
    check_latest_release,
    download_update_installer,
    launch_silent_installer_update,
)
from ..utils.paths import format_file_size
from ..version import APP_DISPLAY, APP_VERSION, GITHUB_RELEASES_URL
from .theme import APP_QSS


class UpdateCheckThread(QThread):
    checked = pyqtSignal(object)  # ReleaseInfo
    failed = pyqtSignal(str)

    def __init__(self, timeout: float = 8.0, parent=None) -> None:
        super().__init__(parent)
        self._timeout = timeout

    def run(self) -> None:
        try:
            info = check_latest_release(timeout=self._timeout)
            self.checked.emit(info)
        except Exception as exc:
            self.failed.emit(str(exc))


class _UpdateDownloadThread(QThread):
    progress = pyqtSignal(object, object, float)  # downloaded, total, speed_bps
    finished_ok = pyqtSignal(str)  # installer_path
    failed = pyqtSignal(str)

    def __init__(self, info: ReleaseInfo, parent=None) -> None:
        super().__init__(parent)
        self._info = info
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            path = download_update_installer(
                self._info.download_url,
                self._info.asset_name,
                expected_sha256=self._info.expected_sha256,
                on_progress=lambda d, t, spd: self.progress.emit(d, t, spd),
                cancel_check=self._cancel_event.is_set,
            )
            self.finished_ok.emit(str(path))
        except InterruptedError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"下载失败：{exc}")


class UpdateDialog(QDialog):
    """检查更新、展示 Release 日志、下载进度并一键自动安装重启的对话框。"""

    def __init__(self, preloaded_info: ReleaseInfo | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"检查更新 - {APP_DISPLAY}")
        self.setMinimumWidth(520)
        self.setStyleSheet(APP_QSS)

        self._info: ReleaseInfo | None = preloaded_info
        self._check_thread: UpdateCheckThread | None = None
        self._dl_thread: _UpdateDownloadThread | None = None
        self._downloaded_installer: str = ""

        self._build_ui()

        if preloaded_info is not None:
            self._apply_release_info(preloaded_info)
        else:
            self._start_check()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # 顶部版本状态卡
        card = QFrame()
        card.setObjectName("CardFrame")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(6)

        self.lbl_status = QLabel("正在连接 GitHub 检查最新版本...")
        self.lbl_status.setStyleSheet("font-size: 15px; font-weight: 700; color: #0F172A;")
        self.lbl_versions = QLabel(f"当前版本：v{APP_VERSION}")
        self.lbl_versions.setObjectName("HintLabel")
        card_layout.addWidget(self.lbl_status)
        card_layout.addWidget(self.lbl_versions)
        root.addWidget(card)

        # 更新日志
        lbl_notes = QLabel("版本更新说明")
        lbl_notes.setObjectName("SectionTitle")
        self.notes_view = QTextBrowser()
        self.notes_view.setMinimumHeight(150)
        self.notes_view.setMaximumHeight(240)
        self.notes_view.setStyleSheet(
            "QTextBrowser { background-color: #FFFFFF; border: 1px solid #DCE3EC; "
            "border-radius: 8px; padding: 8px; }"
        )
        self.notes_view.setPlainText("正在获取版本信息...")
        root.addWidget(lbl_notes)
        root.addWidget(self.notes_view)

        # 下载进度区（下载时显示）
        self.progress_widget = QFrame()
        pw_layout = QVBoxLayout(self.progress_widget)
        pw_layout.setContentsMargins(0, 0, 0, 0)
        pw_layout.setSpacing(6)
        self.lbl_dl_detail = QLabel("准备下载...")
        self.lbl_dl_detail.setObjectName("HintLabel")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        pw_layout.addWidget(self.lbl_dl_detail)
        pw_layout.addWidget(self.progress_bar)
        self.progress_widget.setVisible(False)
        root.addWidget(self.progress_widget)

        # 底部操作按钮
        btn_row = QHBoxLayout()
        self.btn_open_web = QPushButton("打开发布页")
        self.btn_open_web.clicked.connect(self._open_release_page)
        self.btn_recheck = QPushButton("重新检测")
        self.btn_recheck.clicked.connect(self._start_check)

        self.btn_action = QPushButton("立即下载并自动更新")
        self.btn_action.setObjectName("PrimaryButton")
        self.btn_action.setEnabled(False)
        self.btn_action.clicked.connect(self._on_primary_action)

        self.btn_close = QPushButton("关闭")
        self.btn_close.clicked.connect(self.close)

        btn_row.addWidget(self.btn_open_web)
        btn_row.addWidget(self.btn_recheck)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_action)
        btn_row.addWidget(self.btn_close)
        root.addLayout(btn_row)

    def _start_check(self) -> None:
        if self._check_thread and self._check_thread.isRunning():
            return
        self.lbl_status.setText("正在连接 GitHub 检查最新版本...")
        self.lbl_status.setStyleSheet("font-size: 15px; font-weight: 700; color: #1D4ED8;")
        self.btn_recheck.setEnabled(False)
        self.btn_action.setEnabled(False)
        self.progress_widget.setVisible(False)

        t = UpdateCheckThread(timeout=8.0, parent=self)
        t.checked.connect(self._on_check_ok)
        t.failed.connect(self._on_check_failed)
        self._check_thread = t
        t.start()

    def _on_check_ok(self, info: ReleaseInfo) -> None:
        self.btn_recheck.setEnabled(True)
        self._apply_release_info(info)

    def _on_check_failed(self, err: str) -> None:
        self.btn_recheck.setEnabled(True)
        self.lbl_status.setText("检查更新失败")
        self.lbl_status.setStyleSheet("font-size: 15px; font-weight: 700; color: #DC2626;")
        self.notes_view.setPlainText(
            f"{err}\n\n提示：如果是内网离线环境，可忽略此提示，本地 CAD 转换功能不受任何影响。"
        )

    def _apply_release_info(self, info: ReleaseInfo) -> None:
        self._info = info
        if info.has_update:
            self.lbl_status.setText(f"发现新版本 v{info.latest_version}")
            self.lbl_status.setStyleSheet("font-size: 15px; font-weight: 700; color: #059669;")
            size_part = f"  ·  安装包大小 {format_file_size(info.asset_size_bytes)}" if info.asset_size_bytes else ""
            date_part = f"  ·  发布于 {info.published_at}" if info.published_at else ""
            self.lbl_versions.setText(
                f"当前版本：v{info.current_version}  →  最新版本：v{info.latest_version}{date_part}{size_part}"
            )
            self.notes_view.setMarkdown(info.release_notes or "暂无更新日志。")
            if info.download_url:
                self.btn_action.setText("立即下载并自动更新")
                self.btn_action.setEnabled(True)
            else:
                self.btn_action.setText("前往 GitHub 下载")
                self.btn_action.setEnabled(True)
        else:
            self.lbl_status.setText(info.status_message or f"当前已是最新版本（v{info.current_version}）")
            self.lbl_status.setStyleSheet("font-size: 15px; font-weight: 700; color: #0F172A;")
            self.lbl_versions.setText(f"当前版本：v{info.current_version}  ·  最新远端版本：v{info.latest_version}")
            self.notes_view.setMarkdown(info.release_notes or "当前软件已为最新稳定版本，无需更新。")
            self.btn_action.setText("已是最新版本")
            self.btn_action.setEnabled(False)

    def _on_primary_action(self) -> None:
        if self._dl_thread and self._dl_thread.isRunning():
            self._dl_thread.request_cancel()
            self.btn_action.setEnabled(False)
            self.btn_action.setText("正在取消...")
            return

        if self._downloaded_installer and Path(self._downloaded_installer).is_file():
            self._install_and_restart()
            return

        if self._info is None or not self._info.has_update:
            return

        if not self._info.download_url:
            self._open_release_page()
            return

        # 开始后台下载安装包
        self.progress_widget.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.lbl_dl_detail.setText(f"正在下载 {self._info.asset_name} ...")
        self.btn_recheck.setEnabled(False)
        self.btn_action.setObjectName("DangerButton")
        self.btn_action.setText("取消下载")
        self.btn_action.style().unpolish(self.btn_action)
        self.btn_action.style().polish(self.btn_action)

        t = _UpdateDownloadThread(self._info, parent=self)
        t.progress.connect(self._on_download_progress)
        t.finished_ok.connect(self._on_download_ok)
        t.failed.connect(self._on_download_failed)
        self._dl_thread = t
        t.start()

    def _on_download_progress(self, downloaded: int, total: int, speed_bps: float) -> None:
        speed_txt = f"{format_file_size(int(speed_bps))}/s"
        if total > 0:
            pct = int(min(100, downloaded * 100 / total))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(pct)
            self.lbl_dl_detail.setText(
                f"正在下载：{format_file_size(downloaded)} / {format_file_size(total)}  ({pct}% · {speed_txt})"
            )
        else:
            self.progress_bar.setRange(0, 0)
            self.lbl_dl_detail.setText(f"已下载：{format_file_size(downloaded)}  ({speed_txt})")

    def _on_download_ok(self, installer_path: str) -> None:
        self._downloaded_installer = installer_path
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.lbl_dl_detail.setText("下载并校验完成！即将静默安装并自动重启至新版本。")

        self.btn_action.setObjectName("SuccessButton")
        self.btn_action.setText("立即安装并重启")
        self.btn_action.setEnabled(True)
        self.btn_action.style().unpolish(self.btn_action)
        self.btn_action.style().polish(self.btn_action)
        self.btn_recheck.setEnabled(True)

        reply = QMessageBox.question(
            self,
            APP_DISPLAY,
            f"新版本安装包已下载完成！\n\n是否立即自动关闭当前程序、静默更新至 v{self._info.latest_version if self._info else ''} 并重新启动？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._install_and_restart()

    def _on_download_failed(self, err: str) -> None:
        self.lbl_dl_detail.setText(err)
        self.btn_recheck.setEnabled(True)
        self.btn_action.setObjectName("PrimaryButton")
        self.btn_action.setText("重新下载更新")
        self.btn_action.setEnabled(True)
        self.btn_action.style().unpolish(self.btn_action)
        self.btn_action.style().polish(self.btn_action)

    def _install_and_restart(self) -> None:
        try:
            launch_silent_installer_update(self._downloaded_installer)
            # 退出当前应用以便安装程序无锁覆盖升级并自动重启新版
            QApplication.quit()
        except Exception as exc:
            QMessageBox.critical(self, APP_DISPLAY, f"启动自动更新程序失败：{exc}")

    def _open_release_page(self) -> None:
        url = self._info.html_url if (self._info and self._info.html_url) else GITHUB_RELEASES_URL
        QDesktopServices.openUrl(QUrl(url))

    def closeEvent(self, event) -> None:
        if self._dl_thread and self._dl_thread.isRunning():
            self._dl_thread.request_cancel()
            self._dl_thread.wait(2000)
        super().closeEvent(event)
