"""The desktop's side of the desk link: finds the running NineS, sends requests, and falls back to the saved data
(read-only) while NineS is not running."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkReply, QNetworkRequest

from desktop import saved

logger = logging.getLogger(__name__)
PING_MS = 4000
QUIET_PINGS = 2                       # this many unanswered pings in a row = NineS is not running


class EngineLink(QObject):
    """`call(name, params)` answers through `answered(id, json)`. `state` is "connecting", "on" or "off"."""
    answered = Signal(int, str)
    stateChanged = Signal()

    def __init__(self, data_dir: Path, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.data_dir = Path(data_dir)
        self._net = QNetworkAccessManager(self)
        self._net.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))      # it never leaves this PC
        self._state, self._version, self._missed, self._last_id = "connecting", "", 0, 0
        self._waiting: dict[int, QNetworkReply] = {}
        self._timer = QTimer(self)
        self._timer.setInterval(PING_MS)
        self._timer.timeout.connect(self.ping)

    def start(self) -> None:
        self._timer.start()
        self.ping()

    @Property(str, notify=stateChanged)
    def state(self) -> str:
        return self._state

    @Property(str, notify=stateChanged)
    def version(self) -> str:
        return self._version

    def _set(self, state: str, version: str = "") -> None:
        if (state, version) != (self._state, self._version):
            self._state, self._version = state, version
            self.stateChanged.emit()

    def _note(self) -> Optional[dict]:
        try:
            note = json.loads((self.data_dir / "desk_link.json").read_text(encoding="utf-8"))
            return note if isinstance(note.get("port"), int) and note.get("key") else None
        except (OSError, ValueError, AttributeError):
            return None

    def _send(self, name: str, params: dict, done: Callable[[dict], None], timeout_ms: int = 0) -> Optional[QNetworkReply]:
        note = self._note()
        if note is None:
            return None
        request = QNetworkRequest(QUrl(f"http://127.0.0.1:{note['port']}/desk/{name}"))
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        request.setRawHeader(b"x-desk-key", str(note["key"]).encode("ascii", "ignore"))
        if timeout_ms:
            request.setTransferTimeout(timeout_ms)
        reply = self._net.post(request, json.dumps(params).encode("utf-8"))

        def finished() -> None:
            body = bytes(reply.readAll().data()) if reply.isOpen() else b""      # a stopped request is closed already
            try:
                got = json.loads(body) if body else None
            except ValueError:
                got = None
            if not isinstance(got, dict) or "ok" not in got:
                got = {"ok": False, "down": True, "error": "NineS stopped answering. It may be restarting."}
            reply.deleteLater()
            done(got)
        reply.finished.connect(finished)
        return reply

    @Slot()
    def ping(self) -> None:
        def done(got: dict) -> None:
            if got.get("ok"):
                self._missed = 0
                self._set("on", str(got["data"].get("version") or ""))
            else:
                self._silent()
        if self._send("ping", {}, done, timeout_ms=3500) is None:
            self._silent()

    def _silent(self) -> None:
        self._missed += 1
        if self._missed >= QUIET_PINGS or self._state == "connecting":
            self._set("off")

    @Slot(str, str, result=int)
    def call(self, name: str, params: str) -> int:
        self._last_id += 1
        ident = self._last_id
        try:
            data: Any = json.loads(params) if params else {}
        except ValueError:
            data = {}

        def done(got: dict) -> None:
            self._waiting.pop(ident, None)
            if got.get("down"):
                old = saved.answer(self.data_dir, name, data)
                got = old or got
            self.answered.emit(ident, json.dumps(got, ensure_ascii=False))
        reply = self._send(name, data, done)
        if reply is not None:
            self._waiting[ident] = reply
        else:
            QTimer.singleShot(0, lambda: done({"ok": False, "down": True,
                                               "error": "NineS isn't running. Start it to use this."}))
        return ident

    @Slot(int)
    def cancel(self, ident: int) -> None:
        reply = self._waiting.pop(ident, None)
        if reply is not None:
            reply.abort()
