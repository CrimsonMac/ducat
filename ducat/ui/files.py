"""Saving a copy of the log, and showing a file in the file manager."""

from pathlib import Path

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QMessageBox

from .. import system

LOGS = "Warframe logs (*.log *.log.gz);;All files (*)"


def show_in_folder(path):
    """Open the file manager with the file selected, or just its folder."""
    if not system.show_in_folder(path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))


def show_log(controller, parent, opened=None):
    """Show a log, normally the current one, in its folder, wherever that is by now."""
    path = opened or controller.log_path
    if not opened and not (path and path.exists()):
        controller.open_log()  # the game may have been installed or moved since
        path = controller.log_path
    if path and path.exists():
        show_in_folder(path)
    else:
        QMessageBox.warning(parent, "No log", f"{path} is not there any more." if path else
                            "Warframe's log was not found. Choose it in Settings.")


def save_log(controller, parent, source=None):
    """Copy a log, normally the current one, to the downloads folder and say where it went."""
    if not (source or controller.log_path):
        QMessageBox.warning(parent, "No log", "Warframe's log was not found. Choose it in Settings.")
        return

    def saved(path, error):
        if error:
            QMessageBox.warning(parent, "Not saved", f"The log could not be copied.\n{error}")
            return
        box = QMessageBox(QMessageBox.Icon.Information, "Log saved", f"Saved as {path.name} in {path.parent}.",
                          QMessageBox.StandardButton.Ok, parent)
        show = box.addButton("Show in folder", QMessageBox.ButtonRole.ActionRole)
        box.exec()
        if box.clickedButton() is show:
            show_in_folder(path)

    controller.jobs.run(lambda: controller.save_log_copy(source=source), saved)
