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

import traceback

from xcp_storage.typing import Final, List, Optional

# ==============================================================================

_MAX_EXCEPTION_CHAIN_LENGTH: Final = 16

_EXCEPTION_CAUSE_PREFIX: Final = "\n  Caused by: "

# ------------------------------------------------------------------------------

def _get_exception_message(exception: BaseException) -> str:
    try:
        message = str(exception)
    except Exception:
        message = ""

    if not message:
        try:
            message = f"Exception of type `{exception.__class__.__name__}`."
        except Exception:
            message = "Unknown Exception."

    return message

def _get_exception_chain(exception: BaseException) -> List[BaseException]:
    chain: List[BaseException] = []
    current_exception: Optional[BaseException] = exception
    while current_exception is not None and len(chain) < _MAX_EXCEPTION_CHAIN_LENGTH:
        chain.append(current_exception)
        try:
            current_exception = current_exception.__cause__
        except Exception:
            break
    return chain

# ------------------------------------------------------------------------------

def format_exception_traceback(exception: BaseException) -> str:
    """
    Return the traceback of `exception` as printed by the interpreter.
    """

    # TODO(XCPNG-3032): Pass only `exception` in python 3.10.
    return "".join(traceback.format_exception(type(exception), exception, exception.__traceback__))

def stringify_exception(exception: BaseException) -> str:
    """
    Return the message of `exception`, then the one of each of its causes on its own line.
    Exception type is written when it has none or cannot be printed.
    """

    return _EXCEPTION_CAUSE_PREFIX.join(_get_exception_message(e) for e in _get_exception_chain(exception))
