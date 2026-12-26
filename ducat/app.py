"""Start-up: command line, single instance, tray."""

import argparse
import signal
import sys
import time
import traceback

from PyQt6.QtCore import QLocale, Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import APP_ID, APP_NAME, __version__, system
from .paths import RES_DIR
from .text import counted


def tell_running(message):
    """Pass a message to a copy that is already running. False when there is none."""
    socket = QLocalSocket()
    socket.connectToServer(APP_ID)
    if not socket.waitForConnected(300):
        return False
    socket.write(message)
    socket.waitForBytesWritten(300)
    socket.disconnectFromServer()
    return True


def quit_running():
    """Close the copy that is running and wait until it has saved everything."""
    for _ in range(50):
        if not tell_running(b"quit"):
            return
        time.sleep(0.2)


def import_logs(paths):
    from .core.history import History
    history = History()
    added = history.import_logs(paths)
    history.close()
    print(f"{counted(added, 'new mission')} added to the history.")
    tell_running(b"missions")


class Tray(QSystemTrayIcon):
    def __init__(self, icon, window):
        super().__init__(icon)
        from .ui.files import save_log
        self.window = window
        self.setToolTip(APP_NAME)
        self.menu = QMenu()
        self.menu.addAction(f"Open {APP_NAME}", self.open)
        self.menu.addAction("Save a copy of the log", lambda: save_log(window.controller, None))
        self.menu.addSeparator()
        self.menu.addAction("Quit", QApplication.quit)
        self.setContextMenu(self.menu)
        self.activated.connect(self._clicked)
        self.page = ""  # what the last notification was about
        window.controller.notifier.message.connect(self._notify)
        self.messageClicked.connect(lambda: (window.show_page(self.page), self.open()))

    def _notify(self, title, text, page):
        self.page = page
        self.showMessage(title, text, self.icon())

    def open(self):
        self.window.show()
        self.window.setWindowState(self.window.windowState() & ~Qt.WindowState.WindowMinimized)
        self.window.raise_()
        self.window.activateWindow()

    def _clicked(self, why):
        if why == QSystemTrayIcon.ActivationReason.Trigger:
            if self.window.isActiveWindow():
                self.window.hide()
            else:
                self.open()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="ducat", description="A lightweight Warframe companion.")
    parser.add_argument("--hidden", action="store_true", help="start in the system tray")
    parser.add_argument("--import-logs", nargs="+", metavar="EE.log", help="add missions from saved logs and exit")
    parser.add_argument("--quit", action="store_true", help="close the running copy")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    args = parser.parse_args(argv)
    if args.import_logs:
        import_logs(args.import_logs)
        return 0

    if args.quit:
        quit_running()
        return 0

    # Without a hook of its own, PyQt ends the program at the first error in a handler.
    sys.excepthook = lambda *error: traceback.print_exception(*error)
    # Numbers the same way everywhere: Ducat is in English, whatever the system language.
    QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    if sys.platform == "win32":
        # Otherwise the taskbar groups the window with every other Python program.
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    if tell_running(b"show"):
        return 0
    QLocalServer.removeServer(APP_ID)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(APP_ID)

    from .controller import Controller
    from .ui.window import Window
    icon = QIcon(str(RES_DIR / f"{APP_ID}.svg"))
    app.setWindowIcon(icon)
    controller = Controller()
    window = Window(controller)
    tray = Tray(icon, window)

    def greeted():
        socket = server.nextPendingConnection()

        def finished():
            message = bytes(socket.readAll())
            if message == b"missions":
                controller.missions_changed.emit()
            elif message == b"quit":
                QApplication.quit()
            else:
                tray.open()
            socket.deleteLater()

        socket.disconnected.connect(finished)
        if socket.state() == QLocalSocket.LocalSocketState.UnconnectedState:
            finished()

    server.newConnection.connect(greeted)
    window.hide_on_close = QSystemTrayIcon.isSystemTrayAvailable()
    if window.hide_on_close:
        tray.show()
    if not (args.hidden and window.hide_on_close):
        tray.open()
    controller.start()
    # Qt would otherwise sit on Ctrl+C until the next event.
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    code = app.exec()
    window.hide()
    controller.stop()
    if controller.updater.restart:
        server.close()  # the new version would take this one for a running copy
        system.restart()
    return code
