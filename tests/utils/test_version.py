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

import pytest

from xcp_storage.utils.version import (
    is_matching_version,
    parse_version,
    Version,
    VersionOperator,
)

from xcp_storage.typing import Final, Set

# ==============================================================================

class TestParseVersion:
    @pytest.mark.parametrize(("text", "expected"), [
        ("8.99.0", (8, 99, 0)),
        ("9", (9, )),
        ("12.04", (12, 4)),
        # Parsing stops at the first non-numeric component.
        ("8.99.0-beta1", (8, 99)),
        ("8.99.0a", (8, 99)),
        ("8..0", (8, )),
        ("rolling", ()),
        (".1", ()),
        ("", ()),
    ])
    def test_parsing(self, text: str, expected: Version) -> None:
        assert parse_version(text) == expected

# ------------------------------------------------------------------------------

class TestIsMatchingVersion:
    REFERENCE: Final = (8, 99)

    @pytest.mark.parametrize(("version", "expected_operators"), [
        # Compared on the components of the reference: `8.99` is a series.
        pytest.param((8, 99, 0), {VersionOperator.GREATER_OR_EQUAL, VersionOperator.LESS_OR_EQUAL}, id="in-series"),
        pytest.param((8, 99), {VersionOperator.GREATER_OR_EQUAL, VersionOperator.LESS_OR_EQUAL}, id="equal"),
        pytest.param((9, 0, 0), {VersionOperator.GREATER_OR_EQUAL, VersionOperator.GREATER}, id="newer"),
        pytest.param((8, 100), {VersionOperator.GREATER_OR_EQUAL, VersionOperator.GREATER}, id="newer-minor"),
        pytest.param((8, 3, 0), {VersionOperator.LESS_OR_EQUAL, VersionOperator.LESS}, id="older"),
        # A version shorter than the reference.
        pytest.param((9, ), {VersionOperator.GREATER_OR_EQUAL, VersionOperator.GREATER}, id="short-newer"),
        pytest.param((8, ), {VersionOperator.LESS_OR_EQUAL, VersionOperator.LESS}, id="short-older"),
        # An unknown version matches nothing.
        pytest.param((), set(), id="unknown"),
    ])
    def test_operators(self, version: Version, expected_operators: Set[VersionOperator]) -> None:
        matching_operators = {
            operator for operator in VersionOperator
            if is_matching_version(version, operator, self.REFERENCE)
        }
        assert matching_operators == expected_operators
