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

import errno
import os
from pathlib import PurePath

from tests.utils.exception import create_os_error
from xcp_storage.utils.exception import _MAX_EXCEPTION_CHAIN_LENGTH, format_exception_traceback, stringify_exception

from xcp_storage.typing import Final, override

# ==============================================================================

MESSAGE: Final = "Something failed."
CAUSE_MESSAGE: Final = "Something else failed before."

class UnprintableError(Exception):
    @override
    def __str__(self) -> str:
        raise RuntimeError("Unprintable.")

# ------------------------------------------------------------------------------

class TestFormatExceptionTraceback:
    def test_raised(self) -> None:
        # The traceback as printed by the interpreter: the frames, then the type and the message.
        try:
            raise ValueError(MESSAGE)
        except ValueError as e:
            message = format_exception_traceback(e)
        assert message.startswith("Traceback (most recent call last):\n")
        assert "    raise ValueError(MESSAGE)\n" in message
        assert message.endswith(f"ValueError: {MESSAGE}\n")

    def test_chained(self) -> None:
        # The exception it was raised from comes first.
        try:
            try:
                raise ValueError(CAUSE_MESSAGE)
            except ValueError as e:
                raise RuntimeError(MESSAGE) from e
        except RuntimeError as e:
            message = format_exception_traceback(e)
        cause_end = message.index(f"ValueError: {CAUSE_MESSAGE}\n")
        assert "The above exception was the direct cause of the following exception:" in message[cause_end:]
        assert message.endswith(f"RuntimeError: {MESSAGE}\n")

    def test_not_raised(self) -> None:
        # No frame: the type and the message only.
        assert format_exception_traceback(ValueError(MESSAGE)) == f"ValueError: {MESSAGE}\n"

class TestStringifyException:
    def test_message(self) -> None:
        assert stringify_exception(ValueError(MESSAGE)) == MESSAGE

    def test_unprintable(self) -> None:
        assert stringify_exception(UnprintableError()) == "Exception of type `UnprintableError`."

    def test_no_message(self) -> None:
        assert stringify_exception(ValueError()) == "Exception of type `ValueError`."

    def test_os_error(self) -> None:
        # As `str` gives it: the errno and the path.
        os_error = create_os_error(errno.ENOENT, "/x")
        assert stringify_exception(os_error) == str(os_error)
        assert str(os_error) == f"[Errno {errno.ENOENT}] {os.strerror(errno.ENOENT)}: '/x'"

    def test_chained(self) -> None:
        path = PurePath("/srv/x")
        try:
            try:
                try:
                    raise create_os_error(errno.EEXIST, path)
                except OSError as e:
                    raise RuntimeError(f"Unable to create `{path}`.") from e
            except RuntimeError as e:
                raise ValueError(MESSAGE) from e
        except ValueError as e:
            assert stringify_exception(e) == (
                f"{MESSAGE}\n"
                f"  Caused by: Unable to create `{path}`.\n"
                f"  Caused by: [Errno {errno.EEXIST}] {os.strerror(errno.EEXIST)}: '{path}'"
            )

    def test_suppressed_context(self) -> None:
        try:
            try:
                raise RuntimeError(CAUSE_MESSAGE)
            except RuntimeError:
                raise ValueError(MESSAGE) from None
        except ValueError as e:
            assert stringify_exception(e) == MESSAGE

    def test_unprintable_cause(self) -> None:
        error = RuntimeError(MESSAGE)
        error.__cause__ = UnprintableError()
        assert stringify_exception(error) == f"{MESSAGE}\n  Caused by: Exception of type `UnprintableError`."

    def test_bounded(self) -> None:
        error = RuntimeError(MESSAGE)
        cause_error = ValueError(CAUSE_MESSAGE)
        error.__cause__ = cause_error
        cause_error.__cause__ = error
        messages = [MESSAGE, CAUSE_MESSAGE] * (_MAX_EXCEPTION_CHAIN_LENGTH // 2)
        assert stringify_exception(error) == "\n  Caused by: ".join(messages)
