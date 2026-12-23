"""Contract checks for the actual WSS ingress, relay and private worker.

The peer exchanges ASGI WebSocket events in memory. No listening sockets,
real credentials or external HTTP requests are used.
"""

import asyncio
import json
from os import environ
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx

from local_gitlab_gateway.common.tunnel_relay import (
    TunnelDisconnectedError,
    TunnelRelay,
    TunnelTimeoutError,
)
from local_gitlab_gateway.private_bridge import tunnel_worker
from local_gitlab_gateway.public_gateway import tunnel_api, tunnel_endpoint

from repository_api_support import INTERNAL_KEY, PUBLIC_KEY, build_app

WSS_PATH = "/internal/tunnel/v1"
SUBPROTOCOL = "lgg-tunnel.v1"
PROJECTS = "/internal/api/v1/projects"
WRITE_PATH = PROJECTS + "/17/repository/files/README.md"
WRITE_BODY = {"branch": "develop", "content": "synthetic write", "commit_message": "test"}


def request_frame(request_id, method="GET", path=PROJECTS, body=None):
    """Create a protocol example independently of the production schema."""
    return {
        "type": "request", "request_id": request_id, "method": method,
        "path": path, "query": {}, "body": body,
    }


def response_frame(request_id, value):
    """Create a response carrying a distinguishable value."""
    return {
        "type": "response", "request_id": request_id, "status_code": 200,
        "body": {"request_id": request_id, "projects": [{"name": value}]},
    }


class ASGIPeer:
    """Drive an ASGI WebSocket with bounded queues and explicit disconnect cleanup."""

    def __init__(self, app, token, *, path=WSS_PATH, protocol=SUBPROTOCOL):
        self.app = app
        self.incoming = asyncio.Queue()
        self.outgoing = asyncio.Queue()
        self.task = None
        self.scope = {
            "type": "websocket", "asgi": {"version": "3.0", "spec_version": "2.4"},
            "http_version": "1.1", "scheme": "wss", "path": path,
            "raw_path": path.encode(), "root_path": "", "query_string": b"",
            "headers": [(b"authorization", f"Bearer {token}".encode())],
            "client": ("127.0.0.1", 12345), "server": ("gateway.invalid", 443),
            "subprotocols": [protocol], "state": {},
        }

    async def __aenter__(self):
        await self.incoming.put({"type": "websocket.connect"})
        self.task = asyncio.create_task(
            self.app(self.scope, self.incoming.get, self.outgoing.put),
        )
        return self

    async def __aexit__(self, exc_type, exc, tb):
        """Close the peer and treat uncaught server exceptions as failed assertions."""
        if not self.task.done():
            await self.incoming.put({"type": "websocket.disconnect", "code": 1000})
        try:
            result = await asyncio.wait_for(
                asyncio.gather(self.task, return_exceptions=True), 2,
            )
        except TimeoutError as error:
            raise AssertionError("WebSocket ingress did not terminate") from error
        if exc_type is None and isinstance(result[0], BaseException):
            raise AssertionError("WebSocket ingress raised instead of rejecting") from result[0]

    async def receive(self):
        """Read one ASGI event without risking a hanging test."""
        try:
            return await asyncio.wait_for(self.outgoing.get(), 2)
        except TimeoutError as error:
            raise AssertionError("Expected WebSocket event was not emitted") from error

    async def send(self, raw):
        """Deliver one UTF-8 JSON text frame or malformed input."""
        await self.incoming.put({"type": "websocket.receive", "text": raw})

    async def accepted(self):
        """Assert the negotiated subprotocol was selected."""
        event = await self.receive()
        assert event["type"] == "websocket.accept", event
        assert event.get("subprotocol") == SUBPROTOCOL, event

    async def receive_request(self):
        """Read the actual WebSocket text frame from the relay."""
        event = await self.receive()
        assert event["type"] == "websocket.send", event
        return json.loads(event["text"])


class WorkerPeer:
    """Capture a private worker response or protocol rejection."""

    def __init__(self):
        self.sent = []
        self.closed = []

    async def send(self, raw):
        self.sent.append(raw)

    async def close(self, code):
        self.closed.append(code)


class RecordingSocket:
    """Record relay sends with a queue to synchronize on the actual request."""

    def __init__(self):
        self.messages = []
        self.sent = asyncio.Event()

    async def send_json(self, message):
        self.messages.append(message)
        self.sent.set()


class TunnelContractTests(IsolatedAsyncioTestCase):
    """Exercises wire-format validity, correlation, and interrupted writes."""

    def setUp(self):
        """Load real apps and an isolated instance of the production relay."""
        self.enterContext(patch.dict(environ, {"NO_PROXY": "*", "no_proxy": "*"}))
        self.relay = TunnelRelay(timeout=2)
        self.enterContext(patch.object(tunnel_endpoint, "session", self.relay))
        self.enterContext(patch.object(tunnel_api, "session", self.relay))
        self.app = build_app("public_gateway")
        self.token = self.app.state.tunnel_token

    async def request_task(self, request_id, *, method="GET", path=PROJECTS, body=None):
        """Start a request and ensure cancellation/cleanup even on assertion failure."""
        task = asyncio.create_task(self.relay.request(request_id, method, path, body=body))

        async def cleanup():
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        self.addAsyncCleanup(cleanup)
        return task

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_38707b57e19e5e693cea73e990679aa4
    # @hldocs.label TUNNEL-UT-SPEC-001
    async def test_tunnel_001_protocol(self):
        """Accept the prescribed handshake and JSON only; never forward bad frames."""
        calls = []

        def private_response(request):
            calls.append(request)
            return httpx.Response(200, json={
                "request_id": request.headers["X-Request-ID"],
                "projects": [{"name": "日本語プロジェクト"}],
            })

        for options in (
            {"path": "/internal/tunnel/invalid"},
            {"token": PUBLIC_KEY},
            {"protocol": "lgg-tunnel.invalid"},
        ):
            with self.subTest(handshake=options):
                settings = {"token": self.token, **options}
                async with ASGIPeer(self.app, **settings) as peer:
                    event = await peer.receive()
                    self.assertIn(
                        event["type"], ("websocket.close", "websocket.http.response.start"),
                    )
                self.assertFalse(self.relay.connected)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(private_response), base_url="http://bridge.invalid",
        ) as client:
            with self.subTest(frame="valid UTF-8 roundtrip"):
                async with ASGIPeer(self.app, self.token) as peer:
                    await peer.accepted()
                    pending = await self.request_task("req_unicode")
                    frame = await peer.receive_request()
                    self.assertEqual(frame, request_frame("req_unicode"))
                    worker = WorkerPeer()
                    await tunnel_worker.process_message(
                        worker, json.dumps(frame, ensure_ascii=False), client, INTERNAL_KEY,
                    )
                    self.assertEqual(worker.closed, [])
                    self.assertEqual(len(worker.sent), 1)
                    self.assertEqual(
                        json.loads(worker.sent[0].encode("utf-8"))["body"]["projects"],
                        [{"name": "日本語プロジェクト"}],
                    )
                    await peer.send(worker.sent[0])
                    response = await asyncio.wait_for(pending, 2)
                    self.assertEqual(response.body, response_frame(
                        "req_unicode", "日本語プロジェクト",
                    )["body"])
                    self.assertEqual(len(calls), 1)
                    self.assertEqual(calls[0].url.path, PROJECTS)
                    self.assertEqual(calls[0].headers["Authorization"], f"Bearer {INTERNAL_KEY}")

            for raw in (
                "{",
                json.dumps({**request_frame("req_bad"), "type": "unknown"}),
                json.dumps({**request_frame("req_bad"), "query": []}),
                json.dumps(request_frame("req_bad", path="https://outside.invalid/")),
                json.dumps(request_frame("req_bad", path=PROJECTS + "/17/secret")),
            ):
                with self.subTest(worker_frame=raw):
                    calls.clear()
                    worker = WorkerPeer()
                    await tunnel_worker.process_message(worker, raw, client, INTERNAL_KEY)
                    self.assertEqual(calls, [])
                    self.assertTrue(
                        worker.closed or (
                            worker.sent and json.loads(worker.sent[0])["status_code"] >= 400
                        ),
                        "Invalid request was not rejected",
                    )

            # The gateway may reject a malformed response by closing or discarding it.
            for invalid in (
                "{",
                json.dumps({**response_frame("req_invalid", "wrong"), "type": "unknown"}),
                json.dumps({**response_frame("req_invalid", "wrong"), "status_code": "200"}),
            ):
                with self.subTest(gateway_frame=invalid):
                    calls.clear()
                    async with ASGIPeer(self.app, self.token) as peer:
                        await peer.accepted()
                        pending = await self.request_task("req_invalid")
                        await peer.receive_request()
                        await peer.send(invalid)
                        await peer.send(json.dumps(response_frame("req_invalid", "correct")))
                        try:
                            result = await asyncio.wait_for(pending, 2)
                        except TunnelDisconnectedError:
                            pass
                        else:
                            self.assertEqual(result.body["projects"], [{"name": "correct"}])
                    self.assertEqual(calls, [])

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_5e5df4d48087eb4cb8ec5b8ca267a3d5
    # @hldocs.label TUNNEL-UT-SPEC-002
    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_d4cafa75711eb50761163f566bacfa44
    # @hldocs.label UT-TUN-007
    async def test_tunnel_002_exclusive_connection_and_correlation(self):
        """Reject a second connection, duplicate IDs and mismatches; correlate out of order."""
        from pydantic import ValidationError

        async with ASGIPeer(self.app, self.token) as first:
            await first.accepted()
            async with ASGIPeer(self.app, self.token) as second:
                denied = await second.receive()
                self.assertIn(denied["type"], ("websocket.close", "websocket.http.response.start"))
            self.assertTrue(self.relay.connected)
            a = await self.request_task("req_a")
            b = await self.request_task("req_b")
            frames = [await first.receive_request(), await first.receive_request()]
            self.assertEqual({frame["request_id"] for frame in frames}, {"req_a", "req_b"})
            with self.assertRaises(ValueError):
                await self.relay.request("req_a", "GET", PROJECTS)
            self.assertFalse(self.relay.resolve(response_frame("req_unknown", "wrong")))
            try:
                matched = self.relay.resolve({
                    **response_frame("req_a", "wrong"),
                    "body": {"request_id": "req_b", "projects": [{"name": "wrong"}]},
                })
            except ValidationError:
                pass
            else:
                self.assertFalse(matched)
            self.assertFalse(a.done())
            self.assertFalse(b.done())
            await first.send(json.dumps(response_frame("req_b", "B")))
            response_b = await asyncio.wait_for(b, 2)
            self.assertEqual(response_b.request_id, "req_b")
            self.assertEqual(response_b.body["request_id"], "req_b")
            self.assertEqual(response_b.body["projects"], [{"name": "B"}])
            self.assertFalse(a.done())
            await first.send(json.dumps(response_frame("req_a", "A")))
            response_a = await asyncio.wait_for(a, 2)
            self.assertEqual(response_a.request_id, "req_a")
            self.assertEqual(response_a.body["request_id"], "req_a")
            self.assertEqual(response_a.body["projects"], [{"name": "A"}])
            self.assertFalse(self.relay.resolve(response_frame("req_a", "late")))
            self.assertEqual(self.relay.pending, {})
        self.assertFalse(self.relay.connected)

    async def interrupted_relay(self, mode):
        """Assert an interrupted write ends in failure and is absent after reconnect."""
        relay = TunnelRelay(timeout=0.1 if mode == "timeout" else 2)
        first, second = RecordingSocket(), RecordingSocket()
        self.assertTrue(relay.attach(first))
        task = asyncio.create_task(relay.request(
            "req_write", "PUT", WRITE_PATH, body=WRITE_BODY,
        ))
        try:
            await asyncio.wait_for(first.sent.wait(), 2)
            self.assertEqual(first.messages, [
                request_frame("req_write", "PUT", WRITE_PATH, WRITE_BODY),
            ])
            if mode == "disconnect":
                relay.detach(first)
                error = TunnelDisconnectedError
            else:
                error = TunnelTimeoutError
            with self.assertRaises(error):
                await asyncio.wait_for(task, 2)
            self.assertEqual(relay.pending, {})
            relay.detach(first)
            self.assertTrue(relay.attach(second))
            await asyncio.sleep(0)
            self.assertEqual(second.messages, [])
            self.assertFalse(relay.resolve(response_frame("req_write", "late")))
        finally:
            relay.detach(first)
            relay.detach(second)
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def interrupted_public_write(self, mode):
        """Observe the real public write response and ensure the request is not replayed."""
        first, second = RecordingSocket(), RecordingSocket()
        self.relay.timeout = 0.1 if mode == "timeout" else 2
        self.assertTrue(self.relay.attach(first))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url="http://gateway.invalid",
        ) as client:
            def reject_http(request):
                raise AssertionError("Public write must not use direct outbound HTTP")

            transport = httpx.MockTransport(reject_http)
            with patch.object(
                httpx.AsyncHTTPTransport, "handle_async_request",
                side_effect=transport.handle_async_request,
            ):
                task = asyncio.create_task(client.put(
                    WRITE_PATH.removeprefix("/internal"), json=WRITE_BODY,
                    headers={"Authorization": f"Bearer {PUBLIC_KEY}"},
                ))
                sent = asyncio.create_task(first.sent.wait())
                try:
                    await asyncio.wait(
                        {task, sent}, timeout=2, return_when=asyncio.FIRST_COMPLETED,
                    )
                    if task.done() and not first.messages:
                        response = await task
                        self.fail(f"Canonical write did not reach WSS: {response.status_code}")
                    self.assertTrue(first.messages, "No WSS frame emitted")
                    self.assertEqual(len(first.messages), 1)
                    request_id = first.messages[0]["request_id"]
                    if mode == "disconnect":
                        self.relay.detach(first)
                        status = 503
                    else:
                        status = 504
                    response = await asyncio.wait_for(task, 2)
                    self.assertEqual(response.status_code, status, response.text)
                    self.assertEqual(response.json()["request_id"], request_id)
                    self.assertIn("error", response.json())
                    self.assertEqual(self.relay.pending, {})
                    self.relay.detach(first)
                    self.assertTrue(self.relay.attach(second))
                    await asyncio.sleep(0)
                    self.assertEqual(second.messages, [])
                finally:
                    self.relay.detach(first)
                    self.relay.detach(second)
                    for pending in (task, sent):
                        if not pending.done():
                            pending.cancel()
                    await asyncio.gather(task, sent, return_exceptions=True)

    async def interrupted_worker(self):
        """Close an in-flight canonical write and observe the actual worker reconnect."""
        calls = []
        accepted = asyncio.Event()
        finished_or_rejected = asyncio.Event()
        cancelled = asyncio.Event()
        reconnected = asyncio.Event()
        replies = []

        async def private_handler(request):
            calls.append(request)
            accepted.set()
            finished_or_rejected.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        class Connection:
            """First socket loses a response; second has no new request frames."""

            def __init__(self, first):
                self.first = first

            async def __aenter__(self):
                if not self.first:
                    reconnected.set()
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def frames(self):
                if self.first:
                    yield json.dumps(request_frame("req_write", "PUT", WRITE_PATH, WRITE_BODY))
                    await asyncio.wait_for(finished_or_rejected.wait(), 2)
                else:
                    await asyncio.Event().wait()

            def __aiter__(self):
                return self.frames()

            async def send(self, raw):
                replies.append(json.loads(raw))
                finished_or_rejected.set()

        connections = []

        def connect(*args, **kwargs):
            connection = Connection(not connections)
            connections.append(connection)
            return connection

        transport = httpx.MockTransport(private_handler)
        with (
            patch.object(tunnel_worker, "connect", side_effect=connect),
            patch.object(tunnel_worker, "reconnect_delay", return_value=0),
            patch.object(
                httpx.AsyncHTTPTransport, "handle_async_request",
                side_effect=transport.handle_async_request,
            ),
        ):
            worker = asyncio.create_task(tunnel_worker.run_worker(
                "wss://gateway.invalid/internal/tunnel/v1", self.token,
                "http://bridge.invalid", INTERNAL_KEY,
            ))
            try:
                await asyncio.wait_for(reconnected.wait(), 3)
                await asyncio.sleep(0)
                self.assertTrue(accepted.is_set(), f"Canonical write not forwarded: {replies}")
                self.assertTrue(cancelled.is_set())
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0].method, "PUT")
                self.assertEqual(calls[0].url.path, WRITE_PATH)
                self.assertEqual(replies, [])
                self.assertGreaterEqual(len(connections), 2)
            finally:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_9fbc5bfed27b3ca80dcabc2c87982c6c
    # @hldocs.label TUNNEL-UT-SPEC-003
    async def test_tunnel_003_no_automatic_write_retry(self):
        """A disconnected or timed-out write is never replayed after reconnection."""
        for mode in ("disconnect", "timeout"):
            with self.subTest(relay=mode):
                await self.interrupted_relay(mode)
            with self.subTest(public_write=mode):
                await self.interrupted_public_write(mode)
        with self.subTest(worker="disconnect and reconnect"):
            await self.interrupted_worker()
