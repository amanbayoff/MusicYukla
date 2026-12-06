"""Yuklashlar sahifasi: navbat (partiyalar), progress, xatolar, tarix."""
from __future__ import annotations

import datetime
import os

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QHeaderView,
                               QProgressBar, QStackedWidget, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from app.i18n import t
from app.models import ST_CANCEL, ST_DONE, ST_ERR, ST_RUN, ST_SKIP, ST_WAIT

from .pages import ScrollPage
from .theme import C
from .widgets import ask, button, label

_ST_KEY = {ST_WAIT: "st_wait", ST_RUN: "st_run", ST_DONE: "st_done", ST_ERR: "st_error",
           ST_SKIP: "st_skip", ST_CANCEL: "st_cancel"}


def open_folder(path: str):
    if not path:
        return
    target = path if os.path.isdir(path) else os.path.dirname(path)
    if os.name == "nt" and os.path.isfile(path):
        import subprocess
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        return
    QDesktopServices.openUrl(QUrl.fromLocalFile(target))


class BatchCard(QFrame):
    def __init__(self, batch, manager, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.batch = batch
        self.manager = manager
        self.title = label(batch.name, "H3")
        self.state = label("", "Muted")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.stats = label("", "Small")
        self.btn_cancel = button(t("cancel"))
        self.btn_retry = button(t("retry_failed"))
        self.btn_open = button(t("open_folder"), "Primary", "folder")
        self.errors = label("", "Small", wrap=True)
        self.errors.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["#", t("songs"), ""])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        hdr = self.tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.tree.setColumnWidth(2, 260)
        self.items: dict[str, QTreeWidgetItem] = {}
        for i, it in enumerate(batch.items, 1):
            row = QTreeWidgetItem([str(i), f"{it.track.artist_text} - {it.track.title}", ""])
            self.items[it.track.video_id] = row
            self.tree.addTopLevelItem(row)
        self.tree.setFixedHeight(min(300, 34 + 30 * len(batch.items)))
        self.tree.setVisible(True)
        self.btn_toggle = button("▾", "Link")
        self.btn_toggle.clicked.connect(self._toggle_tree)

        top = QHBoxLayout()
        top.addWidget(self.title)
        top.addSpacing(10)
        top.addWidget(self.state)
        top.addStretch(1)
        top.addWidget(self.btn_cancel)
        top.addWidget(self.btn_retry)
        top.addWidget(self.btn_open)
        top.addWidget(self.btn_toggle)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(8)
        lay.addLayout(top)
        lay.addWidget(self.bar)
        lay.addWidget(self.stats)
        lay.addWidget(self.errors)
        lay.addWidget(self.tree)

        self.btn_cancel.clicked.connect(lambda: manager.cancel(batch.id))
        self.btn_retry.clicked.connect(lambda: manager.retry_failed(batch.id))
        self.btn_open.clicked.connect(self._open)
        for it in batch.items:
            self.update_item(it.track.video_id)
        self.update_batch()

    def _toggle_tree(self):
        self.tree.setVisible(not self.tree.isVisible())
        self.btn_toggle.setText("▾" if self.tree.isVisible() else "▸")

    def _open(self):
        b = self.batch
        open_folder(b.zip_path if b.zip_path else (b.target_dir or b.out_dir))

    def update_item(self, video_id: str):
        row = self.items.get(video_id)
        it = next((x for x in self.batch.items if x.track.video_id == video_id), None)
        if row is None or it is None:
            return
        txt = t(_ST_KEY.get(it.status, "st_wait"))
        if it.status == ST_RUN:
            txt += f" {int(it.progress * 100)}%"
        if it.message:
            txt += f" — {it.message}"
        row.setText(2, txt)
        row.setToolTip(2, it.message or txt)
        row.setToolTip(1, it.path or "")
        col = {ST_DONE: C["ok"], ST_ERR: C["err"], ST_RUN: C["text"]}.get(it.status, C["text2"])
        row.setForeground(2, QColor(col))

    def update_batch(self):
        b = self.batch
        c = b.counts()
        self.bar.setValue(int(b.overall() * 1000))
        self.stats.setText(t("batch_stats", done=c[ST_DONE], total=b.total, err=c[ST_ERR], skip=c[ST_SKIP]))
        self.state.setText(t("batch_done") if b.finished else t("batch_running"))
        failed = [x for x in b.items if x.status in (ST_ERR, ST_CANCEL)]
        self.btn_cancel.setVisible(not b.finished)
        self.btn_retry.setVisible(b.finished and bool(failed))
        self.btn_open.setVisible(b.finished and c[ST_DONE] > 0)
        errs = [x for x in b.items if x.status == ST_ERR]
        if b.finished and errs:
            lines = [f"• {x.track.title}: {x.message}" for x in errs[:8]]
            if len(errs) > 8:
                lines.append(f"… +{len(errs) - 8}")
            self.errors.setText(t("errors_list") + "\n" + "\n".join(lines))
            self.errors.setStyleSheet(f"color: {C['err']};")
            self.errors.show()
        else:
            self.errors.hide()
        if b.finished and b.zip_path:
            self.stats.setText(self.stats.text() + " · " + t("zip_saved", path=b.zip_path))


class DownloadsPage(ScrollPage):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, with_actions=False, parent=parent)
        self.manager = ctx.manager
        self.cards: dict[str, BatchCard] = {}
        self.lay.addWidget(label(t("nav_downloads"), "H1"))

        tabs = QHBoxLayout()
        self.grp = QButtonGroup(self)
        self.tab_q = button(t("queue"), "Chip")
        self.tab_h = button(t("history"), "Chip")
        for i, b in enumerate((self.tab_q, self.tab_h)):
            b.setCheckable(True)
            self.grp.addButton(b, i)
            tabs.addWidget(b)
        self.tab_q.setChecked(True)
        tabs.addStretch(1)
        self.btn_cancel_all = button(t("cancel_all"))
        self.btn_clear = button(t("clear_finished"))
        self.btn_folder = button(t("open_folder"), None, "folder")
        self.btn_clear_hist = button(t("clear_history"))
        for b in (self.btn_cancel_all, self.btn_clear, self.btn_folder, self.btn_clear_hist):
            tabs.addWidget(b)
        self.lay.addLayout(tabs)

        self.stack = QStackedWidget()
        # navbat
        qw = QWidget()
        self.qlay = QVBoxLayout(qw)
        self.qlay.setContentsMargins(0, 0, 0, 0)
        self.qlay.setSpacing(14)
        self.empty = label(t("no_downloads"), "Muted")
        self.qlay.addWidget(self.empty)
        self.qlay.addStretch(1)
        self.stack.addWidget(qw)
        # tarix
        self.hist = QTreeWidget()
        self.hist.setColumnCount(3)
        self.hist.setHeaderLabels(["", t("songs"), ""])
        self.hist.setRootIsDecorated(False)
        self.hist.setUniformRowHeights(True)
        h = self.hist.header()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.hist.setColumnWidth(2, 320)
        self.hist.itemDoubleClicked.connect(lambda it, _c: open_folder(it.data(0, Qt.ItemDataRole.UserRole)))
        self.hist.setMinimumHeight(500)
        self.stack.addWidget(self.hist)
        self.lay.addWidget(self.stack, 1)

        self.grp.idClicked.connect(self._tab)
        self.btn_cancel_all.clicked.connect(lambda: self.manager.cancel(None))
        self.btn_clear.clicked.connect(self._clear_finished)
        self.btn_folder.clicked.connect(lambda: open_folder(self._ensure_dir()))
        self.btn_clear_hist.clicked.connect(self._clear_history)

        self.manager.batch_added.connect(self._added)
        self.manager.item_changed.connect(self._item)
        self.manager.batch_changed.connect(self._batch)
        self.manager.batch_finished.connect(self._batch)
        self.manager.history_changed.connect(self._hist_dirty)
        self._hist_stale = True
        for b in self.manager.batches:
            self._added(b)
        self._tab(0)

    def _ensure_dir(self):
        d = self.manager.out_dir()
        os.makedirs(d, exist_ok=True)
        return d

    def _tab(self, i):
        self.stack.setCurrentIndex(i)
        self.tab_q.setChecked(i == 0)
        self.tab_h.setChecked(i == 1)
        self.btn_cancel_all.setVisible(i == 0)
        self.btn_clear.setVisible(i == 0)
        self.btn_clear_hist.setVisible(i == 1)
        if i == 1:
            self._fill_history()

    def _added(self, batch):
        card = BatchCard(batch, self.manager)
        self.cards[batch.id] = card
        self.qlay.insertWidget(0, card)
        self.empty.hide()

    def _item(self, bid, vid):
        c = self.cards.get(bid)
        if c:
            c.update_item(vid)

    def _batch(self, bid):
        c = self.cards.get(bid)
        if c:
            c.update_batch()

    def _clear_finished(self):
        self.manager.clear_finished()
        for bid in list(self.cards):
            if not self.manager.get(bid):
                self.cards.pop(bid).deleteLater()
        self.empty.setVisible(not self.cards)

    def _hist_dirty(self):
        self._hist_stale = True
        if self.stack.currentIndex() == 1:
            self._fill_history()

    def _fill_history(self):
        if not self._hist_stale:
            return
        self._hist_stale = False
        self.hist.clear()
        items = self.ctx.history.recent(500)
        if not items:
            self.hist.addTopLevelItem(QTreeWidgetItem(["", t("hist_empty"), ""]))
            return
        for x in items:
            when = datetime.datetime.fromtimestamp(x.get("time", 0)).strftime("%d.%m.%Y %H:%M")
            it = QTreeWidgetItem([when, f"{x.get('artist', '')} - {x.get('title', '')}", x.get("path", "")])
            it.setData(0, Qt.ItemDataRole.UserRole, x.get("path", ""))
            it.setToolTip(2, x.get("path", ""))
            self.hist.addTopLevelItem(it)

    def _clear_history(self):
        if ask(self, t("clear_history"), t("clear_history_q")):
            self.ctx.history.clear()
            self._hist_stale = True
            self._fill_history()
            self.ctx.refresh_lists()
