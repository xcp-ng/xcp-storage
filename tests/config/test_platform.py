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

from pathlib import Path
from unittest.mock import patch

import pytest

from xcp_storage.config.platform import (
    _get_os_release,
    get_exec_path,
    get_os_ids,
    get_os_version,
)

from xcp_storage.typing import Final, Iterator, Tuple

# ==============================================================================

_PLATFORM_MODULE: Final = get_os_ids.__module__

# ------------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def clear_os_release_cache() -> Iterator[None]:
    _get_os_release.cache_clear()
    yield
    _get_os_release.cache_clear()

@pytest.fixture
def os_release_path(tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "os-release"
    with patch(f"{_PLATFORM_MODULE}._OS_RELEASE_PATH", path):
        yield path

# ------------------------------------------------------------------------------

class TestGetOsIds:
    @pytest.mark.parametrize(("content", "expected"), [
        ("ID=alpine\n", ("alpine",)),
        ('NAME="Ubuntu"\nID=ubuntu\nID_LIKE=debian\n', ("ubuntu", "debian")),
        ('ID="rhel"\nID_LIKE="fedora centos"\n', ("rhel", "fedora", "centos")),
        ("NAME=Foo\n", ()),
    ])
    def test_parsing(self, os_release_path: Path, content: str, expected: Tuple[str, ...]) -> None:
        os_release_path.write_text(content)
        assert get_os_ids() == expected

    def test_without_os_release_file(self, os_release_path: Path) -> None:
        assert not os_release_path.exists()
        assert get_os_ids() == ()

    def test_os_release_file_is_cached(self, os_release_path: Path) -> None:
        os_release_path.write_text("ID=alpine\n")
        expected = get_os_ids()
        os_release_path.write_text("ID=ubuntu\n")
        assert get_os_ids() == expected

# ------------------------------------------------------------------------------

class TestGetOsVersion:
    @pytest.mark.parametrize(("content", "expected"), [
        ('ID=xenenterprise\nVERSION_ID="8.99.0"\n', (8, 99, 0)),
        ("VERSION_ID=9.0\n", (9, 0)),
        # Parsing stops at the first non-numeric component.
        ("VERSION_ID=8.99.0-beta1\n", (8, 99)),
        ("VERSION_ID=rolling\n", ()),
        ("ID=alpine\n", ()),
    ])
    def test_parsing(self, os_release_path: Path, content: str, expected: Tuple[int, ...]) -> None:
        os_release_path.write_text(content)
        assert get_os_version() == expected

    def test_without_os_release_file(self, os_release_path: Path) -> None:
        assert not os_release_path.exists()
        assert get_os_version() == ()

# ------------------------------------------------------------------------------

class TestGetExecPath:
    EXEC_PATH_DEFAULT: Final = "/opt/default/tool"
    EXEC_PATH_ALT: Final = "/opt/alt/tool"
    BY_OS_ID: Final = {"debian": EXEC_PATH_ALT}

    def test_with_mapping_id_match(self, os_release_path: Path) -> None:
        os_release_path.write_text("ID=debian\nID_LIKE=unknown\n")
        assert get_exec_path(self.EXEC_PATH_DEFAULT, self.BY_OS_ID) == self.EXEC_PATH_ALT

    def test_with_mapping_id_like_match(self, os_release_path: Path) -> None:
        os_release_path.write_text("ID=ubuntu\nID_LIKE=debian\n")
        assert get_exec_path(self.EXEC_PATH_DEFAULT, self.BY_OS_ID) == self.EXEC_PATH_ALT

    def test_without_mapping_match(self, os_release_path: Path) -> None:
        os_release_path.write_text("ID=alpine\n")
        assert get_exec_path(self.EXEC_PATH_DEFAULT, self.BY_OS_ID) == self.EXEC_PATH_DEFAULT

    def test_without_os_release_file(self, os_release_path: Path) -> None:
        assert not os_release_path.exists()
        assert get_exec_path(self.EXEC_PATH_DEFAULT, self.BY_OS_ID) == self.EXEC_PATH_DEFAULT

# ------------------------------------------------------------------------------

class TestGetExecPathWithVersionRange:
    EXEC_PATH_DEFAULT: Final = "/opt/default/tool"
    EXEC_PATH_PLAIN: Final = "/opt/plain/tool"
    EXEC_PATH_RANGE: Final = "/opt/range/tool"
    EXEC_PATH_OTHER_RANGE: Final = "/opt/other-range/tool"

    @pytest.mark.parametrize(("key", "version_id", "expected"), [
        # Compared on the components of the range: `8.99` is a series.
        pytest.param("xenenterprise>=8.99", "8.99.0", EXEC_PATH_RANGE, id="ge-equal"),
        pytest.param("xenenterprise>=8.99", "9.0.0", EXEC_PATH_RANGE, id="ge-newer"),
        pytest.param("xenenterprise>=8.99", "8.3.0", EXEC_PATH_PLAIN, id="ge-older"),
        pytest.param("xenenterprise>8.99", "8.99.0", EXEC_PATH_PLAIN, id="gt-equal"),
        pytest.param("xenenterprise>8.99", "8.100.0", EXEC_PATH_RANGE, id="gt-newer"),
        pytest.param("xenenterprise<=8.99", "8.99.0", EXEC_PATH_RANGE, id="le-equal"),
        pytest.param("xenenterprise<=8.99", "9.0.0", EXEC_PATH_PLAIN, id="le-newer"),
        pytest.param("xenenterprise<8.99", "8.99.0", EXEC_PATH_PLAIN, id="lt-equal"),
        pytest.param("xenenterprise<8.99", "8.3.0", EXEC_PATH_RANGE, id="lt-older"),
        # A version shorter than the range.
        pytest.param("xenenterprise>=8.99", "9", EXEC_PATH_RANGE, id="short-version"),
        # An unknown version is in no range.
        pytest.param("xenenterprise>=8.99", "", EXEC_PATH_PLAIN, id="no-version"),
        pytest.param("xenenterprise>=8.99", "rolling", EXEC_PATH_PLAIN, id="non-numeric-version"),
    ])
    def test_range(self, os_release_path: Path, key: str, version_id: str, expected: str) -> None:
        os_release_path.write_text(f"ID=xenenterprise\nVERSION_ID={version_id}\n")
        by_os_id = {"xenenterprise": self.EXEC_PATH_PLAIN, key: self.EXEC_PATH_RANGE}
        assert get_exec_path(self.EXEC_PATH_DEFAULT, by_os_id) == expected

    def test_range_without_plain_key(self, os_release_path: Path) -> None:
        os_release_path.write_text("ID=xenenterprise\nVERSION_ID=8.3.0\n")
        by_os_id = {"xenenterprise>=8.99": self.EXEC_PATH_RANGE}
        assert get_exec_path(self.EXEC_PATH_DEFAULT, by_os_id) == self.EXEC_PATH_DEFAULT

    def test_range_wins_over_plain_key_declared_first(self, os_release_path: Path) -> None:
        os_release_path.write_text("ID=xenenterprise\nVERSION_ID=8.99.0\n")
        by_os_id = {"xenenterprise>=8.99": self.EXEC_PATH_RANGE, "xenenterprise": self.EXEC_PATH_PLAIN}
        assert get_exec_path(self.EXEC_PATH_DEFAULT, by_os_id) == self.EXEC_PATH_RANGE

    def test_first_matching_range_wins(self, os_release_path: Path) -> None:
        os_release_path.write_text("ID=xenenterprise\nVERSION_ID=9.0.0\n")
        by_os_id = {"xenenterprise>=8.99": self.EXEC_PATH_RANGE, "xenenterprise>=9": self.EXEC_PATH_OTHER_RANGE}
        assert get_exec_path(self.EXEC_PATH_DEFAULT, by_os_id) == self.EXEC_PATH_RANGE

    def test_range_ignored_for_id_like(self, os_release_path: Path) -> None:
        os_release_path.write_text("ID=ubuntu\nID_LIKE=debian\nVERSION_ID=24.04\n")
        by_os_id = {"debian>=12": self.EXEC_PATH_RANGE, "debian": self.EXEC_PATH_PLAIN}
        assert get_exec_path(self.EXEC_PATH_DEFAULT, by_os_id) == self.EXEC_PATH_PLAIN

    def test_range_ignored_for_other_distribution(self, os_release_path: Path) -> None:
        os_release_path.write_text("ID=debian\nVERSION_ID=12\n")
        by_os_id = {"xenenterprise>=8.99": self.EXEC_PATH_RANGE}
        assert get_exec_path(self.EXEC_PATH_DEFAULT, by_os_id) == self.EXEC_PATH_DEFAULT

    @pytest.mark.parametrize("key", ["xenenterprise>=", ">=8.99", "xenenterprise==8.99", "xenenterprise>=8.99>=9"])
    def test_invalid_key(self, os_release_path: Path, key: str) -> None:
        os_release_path.write_text("ID=xenenterprise\nVERSION_ID=8.99.0\n")
        with pytest.raises(ValueError) as exc_info:
            get_exec_path(self.EXEC_PATH_DEFAULT, {key: self.EXEC_PATH_RANGE})
        assert str(exc_info.value) == f"Invalid OS ID key: `{key}`."

    @pytest.mark.parametrize("key", ["xenenterprise>=rolling", "xenenterprise>=.1"])
    def test_invalid_version_in_key(self, os_release_path: Path, key: str) -> None:
        os_release_path.write_text("ID=xenenterprise\nVERSION_ID=8.99.0\n")
        with pytest.raises(ValueError) as exc_info:
            get_exec_path(self.EXEC_PATH_DEFAULT, {key: self.EXEC_PATH_RANGE})
        assert str(exc_info.value) == f"Invalid version in OS ID key: `{key}`."
