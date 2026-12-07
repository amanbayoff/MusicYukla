""""Muammo haqida xabar" oynasi: ism, muammo matni, Yuborish / error.log bilan yuborish."""
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QPlainTextEdit, QVBoxLayout

from app import report
from app.i18n import language, t

from .async_util import run_async
from .widgets import button, label


class ReportDialog(QDialog):
    def __init__(self, parent=None, settings=None, toast=None):
        super().__init__(parent)
        self.settings = settings
        self.toast = toast
        self.setWindowTitle(t("report_title"))
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        lay.addWidget(label(t("report_title"), "H3"))
        lay.addWidget(label(t("report_hint"), "Muted", wrap=True))
        lay.addWidget(label(t("report_name")))
        self.name = QLineEdit()
        self.name.setMaxLength(report.MAX_NAME)
        saved = (settings.get("report_name") if settings is not None else "") or ""
        self.name.setText(saved or report.computer_name())
        self.name.setPlaceholderText(report.computer_name())
        lay.addWidget(self.name)
        lay.addWidget(label(t("report_text")))
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText(t("report_text_ph"))
        self.text.setMinimumHeight(150)
        lay.addWidget(self.text, 1)
        self.status = label("", "Small", wrap=True)
        lay.addWidget(self.status)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_cancel = button(t("cancel"))
        self.btn_log = button(t("report_send_log"), None, "folder")
        self.btn_log.setToolTip(t("report_send_log_tip"))
        self.btn_send = button(t("report_send"), "Primary", "report")
        row.addWidget(self.btn_cancel)
        row.addStretch(1)
        row.addWidget(self.btn_log)
        row.addWidget(self.btn_send)
        lay.addLayout(row)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_send.clicked.connect(lambda: self.submit(False))
        self.btn_log.clicked.connect(lambda: self.submit(True))
        self.btn_log.setEnabled(report.has_log())
        if not report.has_log():
            self.btn_log.setToolTip(t("log_empty"))
        self.result_state = ""

    def submit(self, with_log: bool):
        text = self.text.toPlainText().strip()
        if not with_log and not text:
            self.status.setText(t("report_need_text"))
            return
        if with_log and not self.name.text().strip():
            self.name.setText(report.computer_name())
        wait = report.can_send_now()
        if wait:
            self.status.setText(t("report_wait", n=wait))
            return
        name = self.name.text().strip() or report.computer_name()
        if self.settings is not None:
            self.settings.set("report_name", name)
        self._busy(True)
        self.status.setText(t("report_sending"))
        run_async(report.send, name, text, with_log, language(),
                  on_done=self._done, on_error=lambda e: self._done("queued"))

    def _busy(self, on: bool):
        for b in (self.btn_send, self.btn_log, self.btn_cancel):
            b.setEnabled(not on)
        if not on:
            self.btn_log.setEnabled(report.has_log())

    def _done(self, state):
        self.result_state = state
        self._busy(False)
        msg = t("report_sent") if state == "sent" else t("report_queued")
        if self.toast:
            self.toast(msg)
        self.accept()
