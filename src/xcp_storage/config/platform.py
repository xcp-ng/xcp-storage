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

from enum import Enum
from functools import lru_cache
from pathlib import Path
import re

from xcp_storage.config.build_config import (
    FIREWALL_BACKEND,
    FIREWALL_INPUT_CHAIN,
    POOL_BACKEND,
)
from xcp_storage.utils.version import (
    is_matching_version,
    parse_version,
    Version,
    VersionOperator,
)

from xcp_storage.typing import (
    Dict,
    Final,
    Mapping,
    NamedTuple,
    Optional,
    Tuple,
)

# ==============================================================================
# Attributes that depend on the execution environment.
# Its primary purpose is to decouple the storage logic from the underlying
# host's specificities (OS, firewall rules, ...).
# ==============================================================================

class FirewallBackendType(Enum):
    """
    Backend managing the firewall of a host.
    """

    IPTABLES = "iptables"

class PoolBackendType(Enum):
    """
    Backend managing the hosts of the pool.
    """

    XAPI = "xapi"

# ------------------------------------------------------------------------------

FIREWALL_BACKEND_TYPE: Final = FirewallBackendType(FIREWALL_BACKEND)

DEFAULT_FIREWALL_INPUT_CHAIN: Final = FIREWALL_INPUT_CHAIN

POOL_BACKEND_TYPE: Final = PoolBackendType(POOL_BACKEND)

# ------------------------------------------------------------------------------
# Default system paths.
# ------------------------------------------------------------------------------

CONFIG_DIR_PATH: Final = Path("/etc")
PROC_DIR_PATH: Final = Path("/proc")
RUNTIME_DIR_PATH: Final = Path("/run")
STATE_DIR_PATH: Final = Path("/var/lib")

# ------------------------------------------------------------------------------
# XCP paths.
# ------------------------------------------------------------------------------

_XCP_STORAGE_DIR_NAME: Final = "xcp-storage"

# Configuration files of xcp-storage.
XCP_STORAGE_CONFIG_DIR_PATH: Final = CONFIG_DIR_PATH / _XCP_STORAGE_DIR_NAME

# Runtime files of xcp-storage (locks, sockets, datapath states...).
XCP_STORAGE_RUNTIME_DIR_PATH: Final = RUNTIME_DIR_PATH / _XCP_STORAGE_DIR_NAME

# Persistent files of xcp-storage local to the host (host list, backups...).
XCP_STORAGE_STATE_DIR_PATH: Final = STATE_DIR_PATH / _XCP_STORAGE_DIR_NAME

# ------------------------------------------------------------------------------
# OS helpers.
# ------------------------------------------------------------------------------

_OS_RELEASE_PATH: Final = CONFIG_DIR_PATH / "os-release"

_OS_RELEASE_VERSION_OPERATORS_REGEX: Final = "|".join(
    re.escape(operator.value) for operator in sorted(VersionOperator, key=lambda operator: -len(operator.value))
)
_OS_RELEASE_ID_KEY_REGEX: Final = re.compile(
    rf"^(?P<os_id>[^<>=]+)(?:(?P<operator>{_OS_RELEASE_VERSION_OPERATORS_REGEX})(?P<version>[^<>=]+))?$"
)

# ------------------------------------------------------------------------------

class _OsIdKey(NamedTuple):
    os_id: str
    operator: Optional[VersionOperator]
    version: Version

@lru_cache(maxsize=None)
def _get_os_release() -> Dict[str, str]:
    """
    Get the key/value pairs of `/etc/os-release`. The result is cached. An empty
    dict is returned if the file can't be read.
    """

    try:
        lines = _OS_RELEASE_PATH.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}

    values = {}
    for line in lines:
        key, _separator, value = line.partition("=")
        values[key.strip()] = value.strip().strip("\"'")
    return values

def _parse_os_id_key(os_id_key: str) -> _OsIdKey:
    match = _OS_RELEASE_ID_KEY_REGEX.match(os_id_key)
    if match is None:
        raise ValueError(f"Invalid OS ID key: `{os_id_key}`.")

    operator_text = match.group("operator")
    operator = VersionOperator(operator_text) if operator_text else None
    version = parse_version(match.group("version")) if operator else ()
    if operator and not version:
        raise ValueError(f"Invalid version in OS ID key: `{os_id_key}`.")

    return _OsIdKey(match.group("os_id"), operator, version)

# ------------------------------------------------------------------------------

def get_os_ids() -> Tuple[str, ...]:
    """
    Get the IDs of the current distribution, most specific first: `ID` followed
    by the values of `ID_LIKE` (e.g. `("ubuntu", "debian")`). An empty tuple is
    returned if `/etc/os-release` can't be read.
    """

    os_release = _get_os_release()
    return tuple(os_release.get("ID", "").split() + os_release.get("ID_LIKE", "").split())

def get_os_version() -> Version:
    """
    Get the `VERSION_ID` of the current distribution as a comparable tuple of its
    leading numeric components (e.g. `"8.99.0"` -> `(8, 99, 0)`). An empty tuple
    is returned if it is unknown.
    """

    return parse_version(_get_os_release().get("VERSION_ID", ""))

def get_exec_path(default: str, by_os_id: Mapping[str, str]) -> str:
    """
    Get the path of an executable: the one registered for the first matching OS
    ID, otherwise `default`.

    An OS can be restricted to a version range of the distribution with `>=`, `>`,
    `<=` or `<`. Such a restriction only applies to `ID`, not to the `ID_LIKE` values,
    never matches an unknown version, and wins over the plain `ID` key.
    Furthermore, if multiple ranges match, the first one declared takes precedence.

    `ValueError` is raised for a malformed key.
    """

    os_ids = get_os_ids()
    os_version = get_os_version()

    # Only `ID` has a version (`VERSION_ID`), not the `ID_LIKE` values.
    versioned_os_id = os_ids[0] if os_ids else None

    plain_paths = {}
    restricted_path = None
    for os_id_key, exec_path in by_os_id.items():
        os_id, operator, version = _parse_os_id_key(os_id_key)
        if operator is None:
            plain_paths[os_id] = exec_path
        elif (
            restricted_path is None and os_id == versioned_os_id
            and is_matching_version(os_version, operator, version)
        ):
            restricted_path = exec_path

    if restricted_path is not None:
        return restricted_path

    for os_id in os_ids:
        path = plain_paths.get(os_id)
        if path is not None:
            return path

    return default
