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

import asyncio
from functools import partial
import socket
import ssl
import threading
import time
from unittest.mock import MagicMock, patch

import pytest

from tests.log import get_log_error_messages
from tests.rpc import RPC_CLIENT_TIMEOUT, RpcClientFactory
from tests.utils.network.tls import over_plain_and_tls
from tests.utils.thread import create_thread_group
import xcp_storage.rpc.api as api
from xcp_storage.rpc.client import RpcApiClient
from xcp_storage.rpc.server import RpcApiServer
from xcp_storage.utils.json import JsonDict
from xcp_storage.utils.json.rpc import JsonRpcRequestError, JsonRpcResponseError
from xcp_storage.utils.network.protocol import Protocol, ProtocolError
from xcp_storage.utils.network.protocol.xcp import XcpProtocol
from xcp_storage.utils.network.socket import SocketDisconnectedError
from xcp_storage.utils.network.tcp_client import TcpClient, TcpClientError

from xcp_storage.typing import (
    Final,
    Iterator,
    List,
    Optional,
    Sequence,
    Tuple,
)

# ==============================================================================

@pytest.fixture
def mock_receive_packet_async() -> Iterator[MagicMock]:
    with patch.object(XcpProtocol, "receive_packet_async", autospec=True) as mock_receive_packet_async:
        yield mock_receive_packet_async

# ------------------------------------------------------------------------------

class TestRpcClient:
    def test_invalid_method(self, rpc_server: RpcApiServer) -> None:
        def non_rpc_function() -> None:
            pass

        rpc_client = RpcApiClient(rpc_server.address, rpc_server.port)
        with pytest.raises(JsonRpcRequestError, match="Method is not marked as RPC."):
            rpc_client.call_api(non_rpc_function)

    def test_connect_with_unreachable_server(self) -> None:
        rpc_client = RpcApiClient("10.255.255.1", 9999, client_timeout=RPC_CLIENT_TIMEOUT)
        with pytest.raises(TcpClientError, match="Unable to connect to server."):
            rpc_client.connect()

    @pytest.mark.parametrize("ssl_contexts", [True], indirect=True, ids=["tls"])
    def test_connect_with_untrusted_certificate(self, rpc_server: RpcApiServer) -> None:
        # The default context only trusts the system CAs: the server self-signed certificate must be rejected.
        rpc_client = RpcApiClient(
            rpc_server.address,
            rpc_server.port,
            ssl_context=ssl.create_default_context(),
            client_timeout=RPC_CLIENT_TIMEOUT
        )
        with pytest.raises(TcpClientError, match="Unable to connect to server."):
            rpc_client.connect()

        assert not rpc_client.connected

@over_plain_and_tls
class TestRpcClientServer:
    @pytest.mark.parametrize(
        "exception",
        [SocketDisconnectedError("Forced."), KeyboardInterrupt(), SystemExit()],
        ids=["socket-disconnected", "keyboard-interrupt", "system-exit"]
    )
    def test_client_disconnected_on_send_failure(
        self,
        rpc_client_factory: RpcClientFactory,
        exception: BaseException,
        caplog: pytest.LogCaptureFixture
    ) -> None:
        rpc_client = rpc_client_factory()
        with patch.object(
            rpc_client._protocol, # noqa: SLF001
            "send_packet",
            side_effect=exception,
            autospec=True
        ), pytest.raises(type(exception)):
            rpc_client.connect()

        assert not rpc_client.connected
        assert get_log_error_messages(caplog) == []

    @pytest.mark.parametrize(
        "exception", [KeyboardInterrupt(), SystemExit()], ids=["keyboard-interrupt", "system-exit"]
    )
    def test_client_disconnected_on_interrupted_call(
        self,
        rpc_client_factory: RpcClientFactory,
        exception: BaseException,
        caplog: pytest.LogCaptureFixture
    ) -> None:
        rpc_client = rpc_client_factory()
        rpc_client.connect()

        # The request is sent, the response is still to be read: the connection can't be reused.
        with patch.object(
            rpc_client._protocol, # noqa: SLF001
            "receive_packet",
            side_effect=exception,
            autospec=True
        ), pytest.raises(type(exception)):
            rpc_client.call("echo.echo", params={"message": "interrupted"})

        assert not rpc_client.connected
        assert get_log_error_messages(caplog) == []

    def test_connection_kept_on_error_response(
        self, rpc_client_factory: RpcClientFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        rpc_client = rpc_client_factory()
        rpc_client.connect()

        with pytest.raises(JsonRpcResponseError, match="Method not found"):
            rpc_client.call("echo.unknown_method")

        assert rpc_client.connected
        assert rpc_client.call("echo.echo", params={"message": "ok"}) == "ok"
        assert get_log_error_messages(caplog) == []

    @pytest.mark.parametrize("retry_on_disconnect", [True, False])
    def test_retry_call_on_socket_disconnect(
        self,
        rpc_client_factory: RpcClientFactory,
        caplog: pytest.LogCaptureFixture,
        *,
        retry_on_disconnect: bool
    ) -> None:
        rpc_client = rpc_client_factory()

        rpc_client.connect()
        assert rpc_client.connected

        tpc_socket = rpc_client._tcp_client.socket # noqa: SLF001
        assert tpc_socket
        tpc_socket.close()

        message = "Bonjour !"
        params: JsonDict = {"message": message}
        with patch.object(rpc_client, "_call", wraps=rpc_client._call) as spy_call: # noqa: SLF001
            if retry_on_disconnect:
                assert rpc_client.call("echo.echo", params=params) == message
            else:
                with pytest.raises(SocketDisconnectedError):
                    rpc_client.call("echo.echo", params=params, retry_on_disconnect=False)

        assert spy_call.call_count == (2 if retry_on_disconnect else 1)
        assert rpc_client.connected == retry_on_disconnect

        assert rpc_client.call("echo.echo", params=params) == message
        assert rpc_client.connected
        assert get_log_error_messages(caplog) == []

    def test_rpc_packet_last_sequences(
        self, rpc_client_factory: RpcClientFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        rpc_client = rpc_client_factory()

        protocol = rpc_client._protocol # noqa: SLF001
        send_packet = protocol.send_packet
        receive_packet = protocol.receive_packet
        request_info: List[Tuple[Protocol.MessageType, int]] = []
        response_info: List[Tuple[Protocol.MessageType, int]] = []

        def track_and_send(sock: socket.socket, packet: Protocol.Packet) -> None:
            request_info.append((packet.message_type, packet.seq))
            send_packet(sock, packet)

        def track_and_receive(sock: socket.socket, message_types: Sequence[Protocol.MessageType]) -> Protocol.Packet:
            packet = receive_packet(sock, message_types)
            response_info.append((packet.message_type, packet.seq))
            return packet

        rpc_client._seq = XcpProtocol.MAX_SEQ - 2 # noqa: SLF001

        with patch.object(
            protocol, "send_packet", side_effect=track_and_send, autospec=True
        ), patch.object(
            protocol, "receive_packet", side_effect=track_and_receive, autospec=True
        ):
            for i in range(5):
                message = f"message-{i}"
                assert rpc_client.call("echo.echo", params={"message": message}) == message

        assert rpc_client.connected
        assert request_info == [
            (Protocol.MessageType.CONNECT, XcpProtocol.MAX_SEQ - 1),
            (Protocol.MessageType.REQUEST, XcpProtocol.MAX_SEQ),
            (Protocol.MessageType.REQUEST, 1),
            (Protocol.MessageType.REQUEST, 2),
            (Protocol.MessageType.REQUEST, 3),
            (Protocol.MessageType.REQUEST, 4)
        ]
        assert response_info == [
            (Protocol.MessageType.RESPONSE, XcpProtocol.MAX_SEQ),
            (Protocol.MessageType.RESPONSE, 1),
            (Protocol.MessageType.RESPONSE, 2),
            (Protocol.MessageType.RESPONSE, 3),
            (Protocol.MessageType.RESPONSE, 4)
        ]
        assert rpc_client._seq == 4 # noqa: SLF001
        assert get_log_error_messages(caplog) == []

    def test_corrupted_client_packet(
        self, rpc_client_factory: RpcClientFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        rpc_client = rpc_client_factory()
        client_peername = ""

        def side_effect_send(sock: socket.socket, _packet: Protocol.Packet) -> None:
            nonlocal client_peername
            client_peername = sock.getsockname()
            sock.sendall(b"BBBBBBBBBBBBB")

        # The server answers the corrupted CONNECT with a parse error, whose sequence the client cannot match.
        error_message = "Invalid sequence detected. Current=16962, expected=2."
        with patch.object(rpc_client._protocol, "send_packet", side_effect=side_effect_send, autospec=True), \
            pytest.raises(ProtocolError, match=error_message): # noqa: SLF001
            rpc_client.call("echo.echo", params={"message": "ignored"})

        assert not rpc_client.connected
        assert get_log_error_messages(caplog) == [
            f"Error on client {client_peername} before request processing: "
            f"Invalid magic value! Packet=b'BBBB'. Expected={XcpProtocol.HEADER_MAGIC!r}",
            f"Internal exception for JSON-RPC client: {error_message}"
        ]

    def test_packet_unknown_seq_is_answered_with_zero(
        self,
        rpc_server: RpcApiServer,
        client_ssl_context: Optional[ssl.SSLContext],
        mock_receive_packet_async: MagicMock,
        caplog: pytest.LogCaptureFixture
    ) -> None:
        # An unexpected error (not a protocol one) leaves the sequence number of the request unknown.
        error_message = "boom"
        mock_receive_packet_async.side_effect = RuntimeError(error_message)
        tcp_client = TcpClient(
            rpc_server.address, rpc_server.port, client_timeout=RPC_CLIENT_TIMEOUT, ssl_context=client_ssl_context
        )
        with tcp_client:
            assert tcp_client.socket
            client_peername = tcp_client.socket.sock.getsockname()
            packet = XcpProtocol().receive_packet(tcp_client.socket.sock, (Protocol.MessageType.RESPONSE, ))

        assert packet.seq == 0
        assert get_log_error_messages(caplog) == [
            f"Error on client {client_peername} before request processing: {error_message}"
        ]

    def test_server_closes_connection_on_protocol_error(
        self, rpc_client_factory: RpcClientFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        rpc_client = rpc_client_factory()
        rpc_client.connect()

        tcp_socket = rpc_client._tcp_client.socket # noqa: SLF001
        assert tcp_socket

        sock = tcp_socket.sock
        client_peername = sock.getsockname()
        protocol = rpc_client._protocol # noqa: SLF001
        message_types = (Protocol.MessageType.RESPONSE, )

        # CONNECT is not expected once connected. The server rejects the packet without reading its payload:
        # it cannot keep reading from this stream.
        seq = 1
        protocol.send_packet(sock, protocol.create_packet(Protocol.MessageType.CONNECT, seq, b"unread payload"))
        assert protocol.receive_packet(sock, message_types).seq == seq

        with pytest.raises(SocketDisconnectedError):
            protocol.receive_packet(sock, message_types)
        assert get_log_error_messages(caplog) == [
            f"Error on client {client_peername} during request processing: "
            "Unexpected message type: CONNECT. Expected: ['REQUEST']."
        ]

    def test_server_survives_client_closed_before_connect(
        self, rpc_server: RpcApiServer, rpc_client_factory: RpcClientFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        # Connect and close without sending anything.
        with TcpClient(rpc_server.address, rpc_server.port, client_timeout=RPC_CLIENT_TIMEOUT):
            pass

        assert rpc_client_factory().call("echo.echo", params={"message": "alive"}) == "alive"
        assert get_log_error_messages(caplog) == []

    def test_server_stops_before_connect(
        self,
        rpc_server: RpcApiServer,
        client_ssl_context: Optional[ssl.SSLContext],
        mock_receive_packet_async: MagicMock,
        caplog: pytest.LogCaptureFixture
    ) -> None:
        # The server stops while waiting for `CONNECT`: the wait only ends when it is cancelled.
        receiving_event = threading.Event()

        async def receive_nothing(*_: object) -> None:
            receiving_event.set()
            await asyncio.Event().wait()

        mock_receive_packet_async.side_effect = receive_nothing
        tcp_client = TcpClient(
            rpc_server.address,
            rpc_server.port,
            client_timeout=RPC_CLIENT_TIMEOUT,
            ssl_context=client_ssl_context
        )
        with tcp_client:
            assert receiving_event.wait(RPC_CLIENT_TIMEOUT)
            rpc_server.stop()

        assert get_log_error_messages(caplog) == []

    def test_server_stops_with_idle_client(
        self, rpc_server: RpcApiServer, rpc_client_factory: RpcClientFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        message = "idle"
        assert rpc_client_factory().call("echo.echo", params={"message": message}) == message

        rpc_server.stop()

        assert get_log_error_messages(caplog) == []

    def test_server_stops_during_call(
        self, rpc_server: RpcApiServer, rpc_client_factory: RpcClientFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        rpc_client = rpc_client_factory()
        rpc_client.connect()
        assert rpc_client.connected

        send_packet = rpc_client._protocol.send_packet # noqa: SLF001

        def send_packet_and_stop(sock: socket.socket, packet: Protocol.Packet) -> None:
            send_packet(sock, packet)
            rpc_server.stop()

        with patch.object(rpc_client._protocol, "send_packet", side_effect=send_packet_and_stop, autospec=True), \
            pytest.raises(TcpClientError, match="Unable to connect to server."): # noqa: SLF001
            rpc_client.call("echo.defer_echo", params={"message": "bonjour", "delay": 2.0})

        assert not rpc_client.connected
        assert get_log_error_messages(caplog) == []

# ------------------------------------------------------------------------------

class TestRpcServerClientLimits:
    LONG_CLIENT_TIMEOUT: Final = 3.0

    @pytest.mark.parametrize("rpc_server", [partial(RpcApiServer, client_connect_timeout=0.3)], indirect=True)
    def test_connect_timeout(self, rpc_server: RpcApiServer, caplog: pytest.LogCaptureFixture) -> None:
        tcp_client = TcpClient(rpc_server.address, rpc_server.port, client_timeout=self.LONG_CLIENT_TIMEOUT)
        with tcp_client, pytest.raises(SocketDisconnectedError):
            tcp_client.receive(bytearray(1))
        assert get_log_error_messages(caplog) == []

    @pytest.mark.parametrize("rpc_server", [partial(RpcApiServer, client_idle_timeout=0.3)], indirect=True)
    def test_idle_client_is_disconnected(
        self, rpc_client_factory: RpcClientFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        rpc_client = rpc_client_factory(client_timeout=self.LONG_CLIENT_TIMEOUT)
        rpc_client.connect()
        time.sleep(1.0)

        with pytest.raises(SocketDisconnectedError):
            rpc_client.call("echo.echo", params={"message": "late"}, retry_on_disconnect=False)

        # The default behavior reconnects.
        assert rpc_client.call("echo.echo", params={"message": "again"}) == "again"
        assert get_log_error_messages(caplog) == []

    @pytest.mark.parametrize("rpc_server", [partial(RpcApiServer, client_idle_timeout=0.3)], indirect=True)
    def test_busy_client_is_not_closed_by_short_idle_timeout(
        self, rpc_client_factory: RpcClientFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        rpc_client = rpc_client_factory(client_timeout=self.LONG_CLIENT_TIMEOUT)
        assert rpc_client.call_api(api.echo.defer_echo, message="slow", delay=0.8) == "slow"
        assert rpc_client.connected
        assert get_log_error_messages(caplog) == []

    @pytest.mark.parametrize("rpc_server", [partial(RpcApiServer, max_clients=2)], indirect=True)
    def test_max_clients_evicts_idle_client_not_busy_one(
        self, rpc_client_factory: RpcClientFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        busy_rpc_client = rpc_client_factory(client_timeout=self.LONG_CLIENT_TIMEOUT)
        with create_thread_group(join_timeout=self.LONG_CLIENT_TIMEOUT) as thread_group:
            busy_call_future = thread_group.start(
                busy_rpc_client.call_api, api.echo.defer_echo, message="slow", delay=1.5
            )
            # The slow request must have reached the server: this client is the oldest one, and it's busy.
            time.sleep(0.5)

            idle_rpc_client = rpc_client_factory()
            assert idle_rpc_client.call("echo.echo", params={"message": "idle"}) == "idle"

            new_rpc_client = rpc_client_factory()
            assert new_rpc_client.call("echo.echo", params={"message": "new"}) == "new"

            with pytest.raises(SocketDisconnectedError):
                # Must be evicted.
                idle_rpc_client.call("echo.echo", params={"message": "late"}, retry_on_disconnect=False)
        assert busy_call_future.value == "slow"
        assert get_log_error_messages(caplog) == []
