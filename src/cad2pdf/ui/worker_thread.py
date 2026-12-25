"""后台批量转换 QThread 桥接，确保 UI 丝滑响应并支持随时优雅取消。"""

from __future__ import annotations

import threading
from typing import Sequence

from PyQt6.QtCore import QThread, pyqtSignal

from ..core.orchestrator import BatchOrchestrator
from ..models import BatchSummary, ConvertConfig, FileJob, FileResult


class BatchConvertWorker(QThread):
    stage_changed = pyqtSignal(str)
    file_started = pyqtSignal(str)
    file_finished = pyqtSignal(object)  # FileResult
    batch_finished = pyqtSignal(object)  # BatchSummary

    def __init__(
        self,
        jobs: Sequence[FileJob],
        config: ConvertConfig,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._jobs = list(jobs)
        self._config = config
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def run(self) -> None:
        orchestrator = BatchOrchestrator()
        summary = orchestrator.run(
            self._jobs,
            self._config,
            on_stage=lambda msg: self.stage_changed.emit(msg),
            on_file_started=lambda src: self.file_started.emit(src),
            on_file_done=lambda res: self.file_finished.emit(res),
            cancel_check=self.is_cancelled,
        )
        self.batch_finished.emit(summary)
