"""Pure-Python thread and signal primitives replacing PyQt6 QThread/pyqtSignal."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable


class Signal:
    """Thread-safe observer list compatible with PyQt signal connect/disconnect/emit."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._slots: list[Callable[..., Any]] = []

    def connect(self, callback: Callable[..., Any]) -> None:
        if not callable(callback):
            return
        with self._lock:
            if callback not in self._slots:
                self._slots.append(callback)

    def disconnect(self, callback: Callable[..., Any] | None = None) -> None:
        with self._lock:
            if callback is None:
                self._slots.clear()
            else:
                self._slots = [slot for slot in self._slots if slot != callback]

    def emit(self, *args: Any) -> None:
        with self._lock:
            slots = list(self._slots)
        for slot in slots:
            try:
                slot(*args)
            except Exception:
                logging.exception("Error in signal callback %r", slot)


class _SignalDescriptor:
    """Per-instance Signal storage when declared as a class attribute (like pyqtSignal)."""

    def __init__(self) -> None:
        self._name = ""

    def __set_name__(self, owner: type, name: str) -> None:
        self._name = f"__signal_{name}"

    def __get__(self, instance: Any, owner: type | None = None) -> Signal | _SignalDescriptor:
        if instance is None:
            return self
        sig = instance.__dict__.get(self._name)
        if sig is None:
            sig = Signal()
            instance.__dict__[self._name] = sig
        return sig


def signal(*_arg_types: Any) -> _SignalDescriptor:
    """Declare a per-instance Signal on a WorkerThread or service class."""
    return _SignalDescriptor()


class WorkerThread:
    """Background worker over threading.Thread with a QThread-compatible interface."""

    finished = signal()

    def __init__(self, parent: Any = None) -> None:
        self._parent = parent
        self._thread: threading.Thread | None = None
        self._running = False
        self._state_lock = threading.Lock()

    def run(self) -> None:
        """Override in subclasses."""

    def start(self) -> None:
        with self._state_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            t = threading.Thread(
                target=self._entry,
                name=f"ntflash-{type(self).__name__}",
                daemon=True,
            )
            self._running = True
            try:
                t.start()
            except Exception:
                self._running = False
                raise
            self._thread = t

    def _entry(self) -> None:
        try:
            self.run()
        finally:
            with self._state_lock:
                self._running = False
            self.finished.emit()

    def isRunning(self) -> bool:
        with self._state_lock:
            t = self._thread
            return bool(self._running or (t is not None and t.is_alive()))

    def wait(self, msecs: int | None = None) -> bool:
        with self._state_lock:
            t = self._thread
        if t is None:
            return True
        if threading.current_thread() is t:
            return False
        timeout = None if msecs is None else max(0.0, msecs / 1000.0)
        t.join(timeout=timeout)
        return not t.is_alive()

    @staticmethod
    def msleep(msecs: int) -> None:
        time.sleep(max(0.0, msecs / 1000.0))

    def disconnect(self) -> None:
        """Disconnect every Signal attached to this worker instance."""
        for cls in type(self).__mro__:
            for attr, val in cls.__dict__.items():
                if isinstance(val, _SignalDescriptor):
                    getattr(self, attr).disconnect()

    def terminate(self) -> None:
        """Request cooperative cancellation if supported (Python threads cannot be force-killed)."""
        cancel = getattr(self, "cancel", None)
        if callable(cancel):
            cancel()
