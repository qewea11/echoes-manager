"""Background QThread worker so network/download/extract never freeze the UI."""

from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal


class TaskWorker(QThread):
    """Run any callable in a background thread with log, progress, result, and error signals."""

    log_signal = Signal(str)
    progress_signal = Signal(int, int)
    done_signal = Signal(object)
    error_signal = Signal(str)

    def __init__(self, fn: Callable[..., Any], *args: Any, pass_callbacks: bool = False, **kwargs: Any) -> None:
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs
        self._pass_callbacks = pass_callbacks

    def run(self) -> None:
        try:
            if self._pass_callbacks:
                self._kwargs.setdefault("log_cb", self.log_signal.emit)
                self._kwargs.setdefault("progress_cb", lambda cur, tot: self.progress_signal.emit(cur, tot))
            result = self._fn(*self._args, **self._kwargs)
            self.done_signal.emit(result)
        except Exception as exc:
            detail = f"{exc}"
            if not detail.strip():
                detail = traceback.format_exc()
            self.error_signal.emit(detail)
