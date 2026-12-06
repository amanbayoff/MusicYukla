"""Fon vazifalari: oyna qotmasligi uchun tarmoq so'rovlari QThreadPool da bajariladi."""
from __future__ import annotations

import traceback

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

_active: set = set()
_pool = QThreadPool()
_pool.setMaxThreadCount(8)


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(object)
    progress = Signal(object)


class _Task(QRunnable):
    def __init__(self, fn, args, kwargs, with_progress):
        super().__init__()
        self.setAutoDelete(False)
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.with_progress = with_progress
        self.signals = _Signals()

    def run(self):
        try:
            if self.with_progress:
                self.kwargs["progress"] = self.signals.progress.emit
            res = self.fn(*self.args, **self.kwargs)
        except Exception as e:  # noqa: BLE001
            e._tb = traceback.format_exc()
            self.signals.failed.emit(e)
        else:
            self.signals.done.emit(res)


def run_async(fn, *args, on_done=None, on_error=None, on_progress=None, **kwargs) -> _Task:
    task = _Task(fn, args, kwargs, with_progress=on_progress is not None)
    _active.add(task)

    def _finish(*_):
        _active.discard(task)

    if on_done:
        task.signals.done.connect(on_done)
    if on_error:
        task.signals.failed.connect(on_error)
    if on_progress:
        task.signals.progress.connect(on_progress)
    task.signals.done.connect(_finish)
    task.signals.failed.connect(_finish)
    _pool.start(task)
    return task


def wait_all(ms: int = 30000) -> bool:
    return _pool.waitForDone(ms)
