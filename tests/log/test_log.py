# Copyright (C) 2026  Vates SAS
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

import logging
from pathlib import Path
import socket
import sys
from unittest.mock import MagicMock, patch

import pytest

import xcp_storage.log as log
from xcp_storage.utils.file import create_temporary_directory

from xcp_storage.typing import Final, Iterator, List

# ==============================================================================

@pytest.fixture
def mock_logger() -> Iterator[MagicMock]:
    with patch.object(log, "_LOGGER", autospec=True) as mock_logger:
        yield mock_logger

@pytest.fixture
def mock_default_excepthook() -> Iterator[MagicMock]:
    with patch.object(sys, "__excepthook__", autospec=True) as mock_default_excepthook:
        yield mock_default_excepthook

@pytest.fixture
def log_path(tmp_path: Path) -> Path:
    # Not created.
    return tmp_path / "log"

# ------------------------------------------------------------------------------

class TestLog:
    def test_get_logger(self) -> None:
        assert log.get_logger().name == log._DEFAULT_LOGGER_NAME # noqa: SLF001
        assert log.get_logger("child").name == "child"

    def test_log_levels(self) -> None:
        assert [log.DEBUG, log.INFO, log.WARNING, log.ERROR, log.CRITICAL] == [10, 20, 30, 40, 50]

# ------------------------------------------------------------------------------

@pytest.mark.usefixtures("mock_default_excepthook")
class TestExcepthook:
    def test_excepthook_logs_unhandled_exception(self, mock_logger: MagicMock) -> None:
        sys.excepthook(RuntimeError, RuntimeError("Boom."), None)
        mock_logger.error.assert_called_once()

    def test_excepthook_ignores_keyboard_interrupt(self, mock_logger: MagicMock) -> None:
        sys.excepthook(KeyboardInterrupt, KeyboardInterrupt(), None)
        mock_logger.error.assert_not_called()

# ------------------------------------------------------------------------------

class TestLineHandlers:
    FORMAT: Final = "[%(levelname)s] %(message)s"
    HEADER: Final = "[WARNING] "
    MESSAGE: Final = "Unable to read `x`.\n  Caused by: boom"

    # Delay given to the handler to send a record to the socket of a test.
    RECEIVE_TIMEOUT: Final = 5.0

    @classmethod
    def emit(cls, handler: logging.Handler, message: str, *, with_traceback: bool = False) -> None:
        handler.setFormatter(logging.Formatter(cls.FORMAT))
        exc_info = None
        if with_traceback:
            try:
                raise ValueError("boom")
            except ValueError:
                exc_info = sys.exc_info()
        handler.emit(logging.LogRecord("core", logging.WARNING, __file__, 1, message, (), exc_info))

    @classmethod
    def read_stream_lines(cls, log_path: Path, message: str, *, with_traceback: bool = False) -> List[str]:
        with log_path.open("w") as file:
            handler = log._StreamLineHandler(file) # noqa: SLF001
            cls.emit(handler, message, with_traceback=with_traceback)
            handler.flush()
        return log_path.read_text().splitlines()

    def test_stream_lines(self, log_path: Path) -> None:
        assert self.read_stream_lines(log_path, self.MESSAGE) == [
            f"{self.HEADER}Unable to read `x`.",
            f"{self.HEADER}  Caused by: boom"
        ]

    def test_stream_traceback(self, log_path: Path) -> None:
        lines = self.read_stream_lines(log_path, self.MESSAGE, with_traceback=True)
        assert lines[:3] == [
            f"{self.HEADER}Unable to read `x`.",
            f"{self.HEADER}  Caused by: boom",
            f"{self.HEADER}Traceback (most recent call last):"
        ]
        assert lines[-1] == f"{self.HEADER}ValueError: boom"
        assert all(line.startswith(self.HEADER) for line in lines)

    def test_stream_empty_message(self, log_path: Path) -> None:
        assert self.read_stream_lines(log_path, "") == [self.HEADER]

    def test_syslog_records(self) -> None:
        with create_temporary_directory() as tmp_dir_path, socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            log_path_str = str(tmp_dir_path / "log")
            sock.bind(log_path_str)
            sock.settimeout(self.RECEIVE_TIMEOUT)

            handler = log._SyslogLineHandler(address=log_path_str, facility=log._LOG_SYSLOG_FACILITY) # noqa: SLF001
            try:
                self.emit(handler, self.MESSAGE)
                records = [sock.recv(4096) for _ in range(2)]
            finally:
                handler.close()

        priority = f"<{handler.encodePriority(handler.facility, handler.mapPriority('WARNING'))}>"
        assert records == [
            f"{priority}{self.HEADER}Unable to read `x`.\x00".encode(),
            f"{priority}{self.HEADER}  Caused by: boom\x00".encode()
        ]
