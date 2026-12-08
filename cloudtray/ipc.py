"""Single-instance support: a second `cloudtray` asks the running one to show its window."""
import os

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

NAME = f"cloudtray-{os.getuid()}"


def send(message, timeout=800):
    """Deliver a message to the running instance. Returns False if none is running."""
    sock = QLocalSocket()
    sock.connectToServer(NAME)
    if not sock.waitForConnected(timeout):
        return False
    sock.write(message.encode())
    sock.flush()
    sock.waitForBytesWritten(timeout)
    sock.disconnectFromServer()
    return True


class Listener(QObject):
    received = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        QLocalServer.removeServer(NAME)
        self.server = QLocalServer(self)
        self.server.listen(NAME)
        self.server.newConnection.connect(self._accept)

    def _accept(self):
        conn = self.server.nextPendingConnection()
        if conn is None:
            return
        conn.readyRead.connect(lambda c=conn: self.received.emit(bytes(c.readAll()).decode("utf-8", "replace")))
        conn.disconnected.connect(conn.deleteLater)
