"""Saving a copy of the log, and showing a file in the file manager."""

from pathlib import Path

from PyQt6.QtCore import QMetaType, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QMessageBox

LOGS = "Warframe logs (*.log *.log.gz);;All files (*)"


def show_in_folder(path):
    """Open the file manager with the file selected, or just its folder."""
    try:
        from PyQt6.QtDBus import QDBusArgument, QDBusConnection, QDBusMessage
        bus = QDBusConnection.sessionBus()  # first: this also registers the type used below
        call = QDBusMessage.createMethodCall("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                                             "org.freedesktop.FileManager1", "ShowItems")
        # A plain list would go out as a list of variants, which file managers refuse.
        files = QDBusArgument()
        files.add([QUrl.fromLocalFile(str(path)).toString()], QMetaType.Type.QStringList.value)
        call.setArguments([files, ""])
        reply = bus.call(call, timeout=3000)
        if reply.type() != QDBusMessage.MessageType.ErrorMessage:
            return
    except ImportError:
        pass
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))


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
