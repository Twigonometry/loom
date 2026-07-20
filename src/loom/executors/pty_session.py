"""Cross-platform PTY process wrapper. Picks pywinpty on Windows and
ptyprocess everywhere else — the same split terminado/Jupyter uses, since
both expose a near-identical spawn/read/write/isalive/close API.

Both underlying libraries' `read()` blocks until data arrives (or raises
EOFError on close). InteractiveSession needs to notice *idle gaps* to detect
a prompt, which a blocking read can't give it — so this wrapper runs the
blocking read in a background thread feeding a queue, and exposes a
non-blocking `read()` that returns "" immediately when nothing is available
yet, closer to a real terminal multiplexer's poll loop.

The POSIX (ptyprocess) branch is implemented against its documented bytes
API but not empirically exercised — this sandbox is Windows-only. The
Windows (pywinpty) branch's str-based read/write/isalive/exitstatus
contract was verified directly against the installed package.
"""

from __future__ import annotations

import queue
import sys
import threading
from pathlib import Path

if sys.platform == "win32":
    import winpty as _pty_lib

    def _spawn(argv: list[str], cwd: Path, env: dict[str, str] | None):
        return _pty_lib.PtyProcess.spawn(argv, cwd=str(cwd), env=env)

    def _decode(chunk) -> str:
        return chunk

    def _encode(data: str):
        return data
else:
    import ptyprocess as _pty_lib

    def _spawn(argv: list[str], cwd: Path, env: dict[str, str] | None):
        return _pty_lib.PtyProcess.spawn(argv, cwd=str(cwd), env=env)

    def _decode(chunk) -> str:
        return chunk.decode("utf-8", errors="replace") if isinstance(chunk, bytes) else chunk

    def _encode(data: str):
        return data.encode("utf-8")


class PtySession:
    def __init__(self, argv: list[str], cwd: Path, env: dict[str, str] | None = None):
        self._proc = _spawn(argv, cwd, env)
        self._queue: queue.Queue = queue.Queue()
        self._eof = False
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def _read_loop(self) -> None:
        while True:
            try:
                chunk = self._proc.read(4096)
            except EOFError:
                self._queue.put(None)
                return
            self._queue.put(_decode(chunk))

    def read(self, size: int = 4096) -> str:
        """Non-blocking: returns "" if nothing is available right now."""
        parts = []
        try:
            while True:
                item = self._queue.get_nowait()
                if item is None:
                    self._eof = True
                    break
                parts.append(item)
        except queue.Empty:
            pass
        return "".join(parts)

    def write(self, data: str) -> None:
        self._proc.write(_encode(data))

    def is_alive(self) -> bool:
        return not self._eof and self._proc.isalive()

    def close(self) -> None:
        self._proc.close()

    @property
    def exit_code(self) -> int | None:
        return self._proc.exitstatus
