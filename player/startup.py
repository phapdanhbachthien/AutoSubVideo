"""Route concurrent file-open requests to one player window."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import time

from PySide6.QtCore import QIODevice, QLockFile, QObject, QStandardPaths, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from . import APP_NAME, VERSION
from .library import filename_sort_key


class OpenRequests(QObject):
    batch_ready = Signal(list)

    def __init__(self, directory):
        super().__init__()
        directory.mkdir(parents=True, exist_ok=True)
        identifier = sha256(os.fsencode(directory)).hexdigest()[:24]
        self.address = f'BachThienPlayer-{identifier}'
        self.lock = QLockFile(str(directory / 'player.lock'))
        self.lock.setStaleLockTime(0)
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self.accept)
        self.pending = []
        self.inbox_batches = []
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.flush)

    def claim_or_forward(self, paths):
        payload = json.dumps(paths).encode('ascii') + b'\n'
        client = QLocalSocket()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if self.lock.tryLock(0):
                QLocalServer.removeServer(self.address)
                if not self.server.listen(self.address):
                    self.lock.unlock()
                    raise RuntimeError(self.server.errorString())
                return True
            client.connectToServer(self.address, QIODevice.ReadWrite)
            if client.waitForConnected(200):
                if client.write(payload) != len(payload):
                    raise RuntimeError(client.errorString())
                while client.bytesToWrite():
                    if not client.waitForBytesWritten(5000):
                        raise RuntimeError(client.errorString())
                if not client.bytesAvailable() and not client.waitForReadyRead(15000):
                    raise RuntimeError('Cửa sổ trình phát chưa xác nhận đã nhận tệp.')
                if bytes(client.read(1)) != b'1':
                    raise RuntimeError('Cửa sổ trình phát không nhận được danh sách tệp.')
                return False
            client.abort()
            time.sleep(.05)
        raise RuntimeError('Không kết nối được với cửa sổ trình phát đang mở.')

    def accept(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.readyRead.connect(lambda socket=socket: self.read(socket))
            socket.disconnected.connect(lambda socket=socket: self.finish(socket))
            self.read(socket)
            if socket.state() == QLocalSocket.UnconnectedState:
                self.finish(socket)

    def finish(self, socket):
        self.read(socket)
        socket.deleteLater()

    def read(self, socket):
        while socket.canReadLine():
            try:
                paths = json.loads(bytes(socket.readLine()))
            except (ValueError, UnicodeError):
                socket.write(b'0')
                continue
            if isinstance(paths, list) and all(isinstance(path, str) for path in paths):
                self.submit(paths)
                socket.write(b'1')
            else:
                socket.write(b'0')

    def submit(self, paths):
        if paths:
            self.pending.extend(paths)
        if paths or not self.timer.isActive():
            self.timer.start()

    def collect_inbox(self, inbox):
        for request in inbox.glob('*.request'):
            try:
                paths = request.read_bytes().decode('utf-16-le').rstrip('\0').split('\0')
                request.unlink()
            except (OSError, UnicodeError):
                continue
            if paths and paths[0]:
                self.inbox_batches.append(paths)
                self.timer.start()

    def flush(self):
        paths, self.pending = self.pending, []
        batches, self.inbox_batches = self.inbox_batches, []
        if len(batches) > 1 and all(len(batch) == 1 for batch in batches):
            files = [Path(batch[0]) for batch in batches]
            if len({path.parent for path in files}) == 1:
                batches.sort(key=lambda batch: filename_sort_key(Path(batch[0]).name))
        paths.extend(path for batch in batches for path in batch)

        self.batch_ready.emit(paths)

    def close(self):
        self.server.close()
        self.lock.unlock()


def main():
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('BachThien.MediaPlayer.Cyber')
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(f'{APP_NAME} v{VERSION}')
    app.setApplicationVersion(VERSION)
    app.setOrganizationName('BachThien')
    paths = [arg for arg in sys.argv[1:] if not arg.startswith('-')]
    config = os.getenv('THIEN_PLAYER_CONFIG')
    directory = (Path(config).resolve().with_suffix('.instance') if config else
                 Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)))
    requests = OpenRequests(directory)
    if not requests.claim_or_forward(paths):
        return

    try:
        from PySide6.QtGui import QIcon
        from .app import ASSETS, MainWindow

        app.setWindowIcon(QIcon(str(ASSETS / 'app-icon.ico')))
        local_data = os.getenv('LOCALAPPDATA') if sys.platform == 'win32' else None
        inbox = Path(local_data) / 'BachThienPlayer-Inbox' if local_data else None
        inbox_timer = QTimer(requests)
        if inbox is not None:
            inbox_timer.timeout.connect(lambda: requests.collect_inbox(inbox))
            requests.collect_inbox(inbox)
            inbox_timer.start(100)
        window = MainWindow(restore_playback=not (paths or requests.inbox_batches))
        window.show()

        def open_batch(batch):
            if batch:
                first_path = Path(batch[0])
                if first_path.is_file():
                    window.remember_directory(first_path.resolve().parent)
                window.add_sources(batch, autoplay=True)
            if window.isMinimized():
                window.showNormal()
            window.raise_()
            window.activateWindow()

        requests.batch_ready.connect(open_batch)
        if paths:
            requests.submit(paths)
        exit_code = app.exec()
    finally:
        requests.close()
    sys.exit(exit_code)
