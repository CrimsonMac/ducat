"""Looking for a new version, and installing it."""

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser, QVBoxLayout

from .. import APP_NAME, __version__
from ..update import PAGE
from .widgets import label, tint


class UpdateDialog(QDialog):
    def __init__(self, updater, parent=None):
        super().__init__(parent)
        self.updater = updater
        self.setWindowTitle("Update")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(480, 340)
        box = QVBoxLayout(self)
        self.title = label(bold=True, bigger=2, wrap=True)
        self.text = label(wrap=True)
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.update_button = buttons.addButton("Update now", QDialogButtonBox.ButtonRole.ActionRole)
        self.update_button.clicked.connect(updater.install)
        self.page_button = buttons.addButton("Open download page", QDialogButtonBox.ButtonRole.ActionRole)
        self.page_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(PAGE)))
        buttons.rejected.connect(self.reject)
        for widget in (self.title, self.text):
            box.addWidget(widget)
        box.addWidget(self.notes, 1)
        box.addStretch()
        box.addWidget(buttons)
        updater.changed.connect(self._show)
        self._show()
        if not updater.release:
            updater.check()

    def _show(self):
        u, release = self.updater, self.updater.release
        self.title.setText(f"{APP_NAME} {release.version} is available" if release else
                           f"{APP_NAME} is up to date" if u.checked and not u.problem else APP_NAME)
        self.text.setText(u.busy or u.problem or (
            f"You have {__version__}. " + ("Ducat closes, updates and starts again. Your settings and history stay."
                                           if u.can_install else "This copy was not installed the usual way, so "
                                           "download the new version yourself.") if release else f"You have {__version__}."))
        tint(self.text, "bad" if u.problem else "")
        self.notes.setVisible(bool(release and release.notes))
        if release:
            self.notes.setMarkdown(release.notes)
        self.update_button.setVisible(u.can_install)
        self.update_button.setEnabled(not u.busy)
        self.page_button.setVisible(bool(release) and (not u.can_install or bool(u.problem)))
