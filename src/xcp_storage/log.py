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
import logging.handlers
import sys
from types import TracebackType

from xcp_storage.typing import (
    Final,
    Iterator,
    List,
    Optional,
    override,
    Type,
)

# ==============================================================================

# Log levels, re-exported so that the other modules don't have to import `logging`.
DEBUG: Final = logging.DEBUG
INFO: Final = logging.INFO
WARNING: Final = logging.WARNING
ERROR: Final = logging.ERROR
CRITICAL: Final = logging.CRITICAL

# ------------------------------------------------------------------------------

_LOG_LEVEL: Final = DEBUG

_LOG_TO_STDERR: Final = True
_LOG_TO_JOURNAL: Final = False

# `LOG_LOCAL2` is mapped to "/var/log/SMlog".
_LOG_SYSLOG_FACILITY: Final = logging.handlers.SysLogHandler.LOG_LOCAL2

_DEFAULT_LOGGER_NAME: Final = "core"

# ------------------------------------------------------------------------------
# Helpers to deal with multi-lines.
# ------------------------------------------------------------------------------

def _split_log_record_lines(
    record: logging.LogRecord,
    formatter: logging.Formatter
) -> Iterator[logging.LogRecord]:
    if record.exc_info and not record.exc_text:
        record.exc_text = formatter.formatException(record.exc_info)

    lines = record.getMessage().splitlines() or [""]
    if record.exc_text:
        lines += record.exc_text.splitlines()
    if record.stack_info:
        lines += formatter.formatStack(record.stack_info).splitlines()

    for line in lines:
        line_record = logging.makeLogRecord(record.__dict__)
        line_record.msg = line
        line_record.args = None
        line_record.exc_info = None
        line_record.exc_text = None
        line_record.stack_info = None
        yield line_record

class _LineHandler(logging.Handler):
    @override
    def emit(self, record: logging.LogRecord) -> None:
        try:
            assert self.formatter
            line_records = list(_split_log_record_lines(record, self.formatter))
        except Exception:
            self.handleError(record)
            return

        for line_record in line_records:
            super().emit(line_record)

class _SyslogLineHandler(_LineHandler, logging.handlers.SysLogHandler):
    pass

class _StreamLineHandler(_LineHandler, logging.StreamHandler):
    pass

# ------------------------------------------------------------------------------

def _configure_logger() -> None:
    _LOGGER.setLevel(_LOG_LEVEL)

    handlers: List[logging.Handler] = []

    if _LOG_TO_JOURNAL:
        handlers.append(_SyslogLineHandler(
            address="/dev/log",
            facility=_LOG_SYSLOG_FACILITY
        ))

    if _LOG_TO_STDERR:
        handlers.append(_StreamLineHandler(sys.stderr))

    formatter = logging.Formatter("XCP-storage: [%(process)d] - %(name)s - %(levelname)s - %(message)s")
    for handler in handlers:
        handler.setLevel(_LOG_LEVEL)
        handler.setFormatter(formatter)
        _LOGGER.addHandler(handler)

    def _excepthook(
        exception_type: Type[BaseException],
        exception: BaseException,
        exception_traceback: Optional[TracebackType]
    ) -> None:
        if not issubclass(exception_type, KeyboardInterrupt):
            _LOGGER.error("Unhandled exception.", exc_info=(exception_type, exception, exception_traceback))
        sys.__excepthook__(exception_type, exception, exception_traceback)
    sys.excepthook = _excepthook

# ------------------------------------------------------------------------------

_LOGGER: Final = logging.getLogger()
_configure_logger()

# ------------------------------------------------------------------------------

def get_logger(name: Optional[str] = None) -> logging.Logger:
    return logging.getLogger(name or _DEFAULT_LOGGER_NAME)
