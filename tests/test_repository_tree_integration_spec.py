"""Supplement REPO-IT-SPEC-003 with missing-header mock integration.

Drive the real Public ASGI, WebSocket ingress/relay, worker frame handler,
Private ASGI, and mocked GitLab HTTP boundary. Real GitLab versions may not
naturally produce missing pagination metadata.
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

from repository_api_support import INTERNAL_KEY, PUBLIC_KEY, S, build_app
from test_repository_tree_spec import GITLAB_TREE, PG_TREE, GitLabFixture, entry, tree_body
from test_repository_tunnel_spec import ASGIPeer, WorkerPeer


class TreePaginationIntegrationTests(IsolatedAsyncioTestCase):
    """Exercise the full in-memory path with no external network or real credentials."""

    def setUp(self):
        self.enterContext(patch.dict(environ, {"NO_PROXY": "*", "no_proxy": "*"}))
        self.public = build_app("public_gateway")
        self.private = build_app("private_bridge")
        self.relay = TunnelRelay(timeout=2)
        self.enterContext(patch.object(tunnel_api, "session", self.relay))
        self.enterContext(patch.object(tunnel_endpoint, "session", self.relay))
        self.gitlab = GitLabFixture()
        transport = httpx.MockTransport(self.gitlab)
        self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request",
            side_effect=transport.handle_async_request,
        ))
        self.enterContext(patch.object(
            httpx.HTTPTransport, "handle_request", side_effect=self.gitlab,
        ))

    async def roundtrip(self):
        """Exchange one real WSS frame and fail promptly if the API is missing."""
        async with (
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.public),
                base_url="https://gateway.invalid",
            ) as public,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.private),
                base_url="http://bridge.invalid",
            ) as private,
            ASGIPeer(self.public, self.public.state.tunnel_token) as peer,
        ):
            await peer.accepted()
            request_task = asyncio.create_task(public.get(
                PG_TREE, params={"ref": S, "path": "docs", "page": 1, "per_page": 2},
                headers={"Authorization": f"Bearer {PUBLIC_KEY}"},
            ))
            frame_task = asyncio.create_task(peer.receive_request())
            try:
                done, _ = await asyncio.wait(
                    (request_task, frame_task), timeout=2, return_when=asyncio.FIRST_COMPLETED,
                )
                if request_task in done and frame_task not in done:
                    response = request_task.result()
                    self.fail(f"Public Tree did not reach WSS: HTTP {response.status_code}")
                self.assertIn(frame_task, done, "No WSS request received")
                frame = frame_task.result()
                self.assertEqual(frame["path"], PG_TREE.replace("/api/", "/internal/api/", 1))
                worker = WorkerPeer()
                await tunnel_worker.process_message(
                    worker, json.dumps(frame), private, INTERNAL_KEY,
                )
                self.assertEqual(worker.closed, [])
                self.assertEqual(len(worker.sent), 1)
                await peer.send(worker.sent[0])
                response = await asyncio.wait_for(request_task, 2)
                self.assertEqual(response.headers.get("X-Request-ID"), frame["request_id"])
                self.assertEqual(response.json().get("request_id"), frame["request_id"])
                return response, frame["request_id"]
            finally:
                for task in (request_task, frame_task):
                    if not task.done():
                        task.cancel()
                await asyncio.gather(request_task, frame_task, return_exceptions=True)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_190b517f957289bb3c0ae09348f1e226
    # Supplemental REPO-IT-SPEC-003-MOCK; the live label is in check_repository.py.
    async def test_repo_it_spec_003_mock_missing_pagination(self):
        """Short, full-final, full-next and failed-probe cases cross both services."""
        first = [entry("one", "docs"), entry("two", "docs")]
        for label, entries, probe, next_page, status, calls in (
            ("short", first[:1], [], None, 200, 1),
            ("full_final", first, [], None, 200, 2),
            ("full_next", first, [entry("later", "docs")], 2, 200, 2),
            ("probe_failed", first, 500, None, 502, 2),
        ):
            with self.subTest(case=label):
                self.gitlab.trees.clear()
                self.gitlab.calls.clear()
                self.gitlab.pages = {1: (entries, {}), 2: probe if isinstance(
                    probe, int) else (probe, {})}
                response, rid = await self.roundtrip()
                self.assertEqual(response.status_code, status, response.text)
                if status == 200:
                    self.assertEqual(response.json(), tree_body(
                        rid, entries, sha=S, path="docs", page=1, per_page=2,
                        next_page=next_page,
                    ))
                else:
                    self.assertIsInstance(response.json().get("error"), dict)
                self.assertEqual(self.gitlab.calls.count(GITLAB_TREE), calls)
                for page, query in enumerate(self.gitlab.trees, start=1):
                    self.assertEqual(query.get("ref"), S)
                    self.assertEqual(query.get("path"), "docs")
                    self.assertEqual(query.get("page"), str(page))
                    self.assertEqual(query.get("per_page"), "2")
                    self.assertIn(query.get("recursive"), (None, "false", "0"))
