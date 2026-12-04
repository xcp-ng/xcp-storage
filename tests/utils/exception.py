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

import contextlib
import os

import pytest

from xcp_storage.typing import Iterator, Optional, StrPath, Type, TypeVar

ExceptionT = TypeVar("ExceptionT", bound=BaseException)

# ==============================================================================

@contextlib.contextmanager
def raises_exactly(exception_class: Type[ExceptionT], message: str) -> Iterator[pytest.ExceptionInfo[ExceptionT]]:
    """
    Test for an exact exception message.
    """

    with pytest.raises(exception_class) as exc_info:
        yield exc_info
    assert str(exc_info.value) == message, f"Message {str(exc_info.value)!r} is not {message!r}."

def create_os_error(code: int, path: Optional[StrPath] = None) -> OSError:
    """
    Return the `OSError` of errno `code` as the OS raises it: the message of `os.strerror`, the builtin subclass of
    the errno (`FileNotFoundError` for `ENOENT`...), `path` as its `filename` if given, as text.
    """

    return OSError(code, os.strerror(code), None if path is None else os.fspath(path))
