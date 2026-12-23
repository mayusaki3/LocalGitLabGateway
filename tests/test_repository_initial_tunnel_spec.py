"""Initial WSS lifecycle and unavailable/timeout contracts.

Exercise the actual service and worker with in-memory peers. Starting and
cancelling the worker coroutine represent operator process start and stop;
systemd, actual TLS and firewall configuration require integration tests.
"""

import asyncio
import json
from os import environ
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx

from local_gitlab_gateway.common.tunnel_relay import TunnelRelay
from local_gitlab_gateway.private_bridge import tunnel_worker
from local_gitlab_gateway.public_gateway import tunnel_api, tunnel_endpoint

import test_tunnel_lifecycle
from repository_api_support import INTERNAL_KEY, PUBLIC_KEY, build_app
from test_repository_tunnel_spec import ASGIPeer, response_frame

PUBLIC_PROJECTS = "/api/v1/projects"
WSS_URL = "wss://gateway.invalid/internal/tunnel/v1"


class WorkerConnection:
    """Observe entry, abrupt loss, and exit of a simulated worker connection."""

    def __init__(self):
        self.entered = asyncio.Event()
        self.lost = asyncio.Event()
        self.exited = asyncio.Event()

    async def __aenter__(self):
        self.entered.set()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self.exited.set()
        return False

    def __aiter__(self):
        return self

    async def __anext__(self):
        await self.lost.wait()
        raise OSError("synthetic connection loss")


class InitialTunnelTests(IsolatedAsyncioTestCase):
    """Check opt-in execution and public failure handling without real traffic."""

    def setUp(self):
        """Set up synthetic configuration and prohibit direct external HTTP."""
        self.enterContext(patch.dict(environ, {"NO_PROXY": "*", "no_proxy": "*"}))
        self.relay = TunnelRelay()
        self.enterContext(patch.object(tunnel_endpoint, "session", self.relay))
        self.enterContext(patch.object(tunnel_api, "session", self.relay))
        self.http = self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request",
            side_effect=AssertionError("Unexpected external HTTP"),
        ))
        self.app = build_app("public_gateway")
        self.token = self.app.state.tunnel_token

    def start_worker(self):
        """Simulate the manual start boundary and guarantee task cleanup."""
        task = asyncio.create_task(tunnel_worker.run_worker(
            WSS_URL, self.token, "http://bridge.invalid", INTERNAL_KEY,
        ))

        async def cleanup():
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        self.addAsyncCleanup(cleanup)
        return task

    async def stop_worker(self, task):
        """Simulate stopping the running worker and observe cancellation."""
        self.assertFalse(task.done())
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, 2)

    def public_client(self):
        """Return a client which invokes the real public app in memory."""
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),
            base_url="http://gateway.invalid",
            headers={"Authorization": f"Bearer {PUBLIC_KEY}"},
        )

    def assert_unavailable(self, response):
        """Check the canonical error, correlation and absence of pending work."""
        self.assertEqual(response.status_code, 503, response.text)
        body = response.json()
        self.assertEqual(body["error"]["code"], "tunnel_unavailable")
        self.assertRegex(body["request_id"], r"^req_[A-Za-z0-9_-]+$")
        self.assertEqual(response.headers["X-Request-ID"], body["request_id"])
        self.assertFalse(self.relay.connected)
        self.assertEqual(self.relay.pending, {})
        self.http.assert_not_called()

    async def public_request_task(self, client):
        """Start an HTTP operation while allowing the peer to receive its WSS frame."""
        task = asyncio.create_task(client.get(PUBLIC_PROJECTS))

        async def cleanup():
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        self.addAsyncCleanup(cleanup)
        return task

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_f2992cb0034aef83c722c22881a31cee
    # @hldocs.label UT-TUN-001
    async def test_ut_tun_001_initially_stopped(self):
        """Initial lifecycle state and service startup do not start a WSS worker."""
        test_tunnel_lifecycle.test_initially_disabled()
        with (
            patch.object(tunnel_worker, "connect") as connect,
            patch.object(tunnel_worker, "run_worker") as run,
        ):
            public = build_app("public_gateway")
            private = build_app("private_bridge")
            async with public.router.lifespan_context(public):
                async with private.router.lifespan_context(private):
                    await asyncio.sleep(0)
                    self.assertFalse(self.relay.connected)
                    self.assertEqual(self.relay.pending, {})
            run.assert_not_called()
            connect.assert_not_called()
        self.http.assert_not_called()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_9dc8725ca093dffb10e06c4c6de8d267
    # @hldocs.label UT-TUN-002
    async def test_ut_tun_002_manual_enable(self):
        """Only explicit worker startup initiates the configured outbound WSS connection."""
        connection = WorkerConnection()
        with patch.object(tunnel_worker, "connect", return_value=connection) as connect:
            await asyncio.sleep(0)
            connect.assert_not_called()
            worker = self.start_worker()
            try:
                await asyncio.wait_for(connection.entered.wait(), 2)
                self.assertEqual(connect.call_count, 1)
                self.assertEqual(connect.call_args.args, (WSS_URL,))
                self.assertEqual(
                    connect.call_args.kwargs["additional_headers"],
                    {"Authorization": f"Bearer {self.token}"},
                )
                self.assertEqual(connect.call_args.kwargs["subprotocols"], ["lgg-tunnel.v1"])
            finally:
                await self.stop_worker(worker)
        self.http.assert_not_called()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_133fadafe8486bb7ad39269eb16f0e44
    # @hldocs.label UT-TUN-003
    async def test_ut_tun_003_manual_disable(self):
        """Cancelling the active worker exits its connection and prevents retry."""
        connection = WorkerConnection()
        with (
            patch.object(tunnel_worker, "connect", return_value=connection) as connect,
            patch.object(tunnel_worker, "reconnect_delay") as retry,
        ):
            worker = self.start_worker()
            try:
                await asyncio.wait_for(connection.entered.wait(), 2)
                self.assertFalse(connection.exited.is_set())
            finally:
                await self.stop_worker(worker)
            await asyncio.sleep(0)
            self.assertTrue(connection.exited.is_set())
            self.assertEqual(connect.call_count, 1)
            retry.assert_not_called()
        self.http.assert_not_called()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_539e1d09780a9173b00098291e9ced16
    # @hldocs.label UT-TUN-004
    async def test_ut_tun_004_reconnect_only_while_running(self):
        """Abnormal loss retries while running, but a stopped worker makes no new attempt."""
        first, second = WorkerConnection(), WorkerConnection()
        with (
            patch.object(tunnel_worker, "connect", side_effect=[first, second]) as connect,
            patch.object(tunnel_worker, "reconnect_delay", return_value=0) as retry,
        ):
            worker = self.start_worker()
            try:
                await asyncio.wait_for(first.entered.wait(), 2)
                first.lost.set()
                await asyncio.wait_for(second.entered.wait(), 2)
                self.assertTrue(first.exited.is_set())
                retry.assert_called_once_with(0)
                self.assertEqual(connect.call_count, 2)
            finally:
                await self.stop_worker(worker)
            await asyncio.sleep(0)
            self.assertTrue(second.exited.is_set())
            self.assertEqual(connect.call_count, 2)
            retry.assert_called_once_with(0)
        self.http.assert_not_called()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_5d0500d0bb0c85750778fbdf979731e7
    # @hldocs.label UT-TUN-005
    async def test_ut_tun_005_no_tunnel(self):
        """An authenticated operation without a peer cannot reach GitLab."""
        with patch.object(tunnel_worker, "connect") as connect:
            async with self.public_client() as client:
                self.assert_unavailable(await client.get(PUBLIC_PROJECTS))
            connect.assert_not_called()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_76e05344d92abb9dedcc713c638626f4
    # @hldocs.label UT-TUN-008
    async def test_ut_tun_008_timeout_and_late_response(self):
        """Verify default deadline, HTTP timeout, cleanup and late response isolation."""
        self.assertEqual(self.relay.timeout, 30.0)
        # Shorten only the wait, not the actual relay or error mapping.
        self.relay.timeout = 0.05
        async with self.public_client() as client, ASGIPeer(self.app, self.token) as peer:
            await peer.accepted()
            first = await self.public_request_task(client)
            frame = await peer.receive_request()
            timed_out_id = frame["request_id"]
            failure = await asyncio.wait_for(first, 2)
            self.assertEqual(failure.status_code, 504, failure.text)
            self.assertEqual(failure.json()["error"]["code"], "tunnel_timeout")
            self.assertEqual(failure.json()["request_id"], timed_out_id)
            self.assertEqual(failure.headers["X-Request-ID"], timed_out_id)
            self.assertEqual(self.relay.pending, {})

            self.relay.timeout = 2
            second = await self.public_request_task(client)
            frame = await peer.receive_request()
            next_id = frame["request_id"]
            self.assertNotEqual(timed_out_id, next_id)
            await peer.send(json.dumps(response_frame(timed_out_id, "late")))
            await peer.send(json.dumps(response_frame(next_id, "current")))
            success = await asyncio.wait_for(second, 2)
            self.assertEqual(success.status_code, 200, success.text)
            self.assertEqual(success.json(), response_frame(next_id, "current")["body"])
            self.assertEqual(success.headers["X-Request-ID"], next_id)
            self.assertEqual(self.relay.pending, {})
        self.http.assert_not_called()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_187f65a93ba2e455ffb590b06f15d3db
    # @hldocs.label UT-TUN-009
    async def test_ut_tun_009_no_operation_after_disable(self):
        """Completed tunnel shutdown rejects a new authenticated operation."""
        async with self.public_client() as client:
            async with ASGIPeer(self.app, self.token) as peer:
                await peer.accepted()
                self.assertTrue(self.relay.connected)
                # Positive control: the existing connection really can carry operations.
                task = await self.public_request_task(client)
                frame = await peer.receive_request()
                await peer.send(json.dumps(response_frame(frame["request_id"], "before stop")))
                result = await asyncio.wait_for(task, 2)
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json()["request_id"], frame["request_id"])
            self.assertFalse(self.relay.connected)
            with patch.object(tunnel_worker, "connect") as connect:
                self.assert_unavailable(await client.get(PUBLIC_PROJECTS))
                connect.assert_not_called()
