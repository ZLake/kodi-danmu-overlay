"""A cancellation signal can interrupt its own active HTTP socket.

Only bounded direct client sockets are registered. shutdown(SHUT_RDWR) is a
local syscall, not a network wait. This prevents long-lived embedded Python
worker threads from holding up Kodi service shutdown during a slow response.
"""
import socket
import threading


class CancelSignal(threading.Event):
    def __init__(self):
        super().__init__()
        self._lock=threading.Lock()
        self._sockets=set()

    @staticmethod
    def _abort(sock):
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except (OSError,ValueError):
            # The socket may already have closed on the worker.
            pass

    def attach_socket(self,sock):
        if sock is None:
            return
        with self._lock:
            if self.is_set():
                abort=True
            else:
                self._sockets.add(sock)
                abort=False
        if abort:
            self._abort(sock)

    def detach_socket(self,sock):
        with self._lock:
            self._sockets.discard(sock)

    def set(self):
        super().set()
        with self._lock:
            sockets=tuple(self._sockets)
            self._sockets.clear()
        for sock in sockets:
            self._abort(sock)
