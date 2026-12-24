"""Start-up: command line, single instance, tray."""

import argparse
import signal
import sys

from PyQt6.QtGui import QIcon
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import APP_ID, APP_NAME, __version__
from .paths import RES_DIR


def already_running():
    """Ask a running copy to show its window."""
    socket = QLocalSocket()
    socket.connectToServer(APP_ID)
    if not socket.waitForConnected(300):
        return False
    socket.write(b"show")
    socket.waitForBytesWritten(300)
    socket.disconnectFromServer()
    return True


def import_logs(paths):
    from .core.history import History
    from .game.log import LogParser, LogTail, Mission
    history, added = History(), 0
    for path in paths:
        parser = LogParser()
        found = [e for line in LogTail(path).lines() for e in parser.feed(line) if isinstance(e, Mission)]
        added += history.add(found)
    history.close()
    print(f"{added} new mission{'' if added == 1 else 's'} added to the history.")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="ducat", description="A lightweight Warframe companion.")
    parser.add_argument("--hidden", action="store_true", help="start in the system tray")
    parser.add_argument("--import-logs", nargs="+", metavar="EE.log", help="add missions from saved logs and exit")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    args = parser.parse_args(argv)
    if args.import_logs:
        import_logs(args.import_logs)
        return 0

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    if already_running():
        return 0
    QLocalServer.removeServer(APP_ID)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(APP_ID)

    from .controller import Controller
    from .ui.theme import STYLE
    from .ui.window import Window
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    icon = QIcon(str(RES_DIR / f"{APP_ID}.svg"))
    app.setWindowIcon(icon)
    controller = Controller()
    window = Window(controller)

    def show():
        window.show()
        window.raise_()
        window.activateWindow()

    def greeted():
        server.nextPendingConnection().disconnected.connect(lambda: None)
        show()

    server.newConnection.connect(greeted)
    tray = None
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = QSystemTrayIcon(icon)
        tray.setToolTip(APP_NAME)
        menu = QMenu()
        menu.addAction("Open Ducat", show)
        menu.addAction("Quit", app.quit)
        tray.setContextMenu(menu)
        tray.activated.connect(lambda why: show() if why == QSystemTrayIcon.ActivationReason.Trigger else None)
        tray.show()
        window.hide_on_close = True
    if not (args.hidden and tray):
        show()
    controller.start()
    # Qt would otherwise sit on Ctrl+C until the next event.
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    code = app.exec()
    controller.stop()
    return code
