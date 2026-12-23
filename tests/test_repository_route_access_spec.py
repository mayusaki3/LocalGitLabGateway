"""Legacy route retirement and access boundary contract tests.

All requests terminate in in-process ASGI apps or synthetic HTTP transports.
Only the service entrypoints under test perform routing and authorization.
"""

from os import environ
from unittest import TestCase
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from local_gitlab_gateway.common.tunnel_protocol import TunnelRequest, TunnelResponse
from local_gitlab_gateway.public_gateway.tunnel_endpoint import session

from repository_api_support import BASE, INTERNAL_KEY, PAT, PROJECT, PUBLIC_KEY, S, build_app

PUBLIC_PROJECTS = "/api/v1/projects"
PRIVATE_PROJECTS = "/internal/api/v1/projects"
GITLAB_PROJECTS = "/api/v4/projects"
PUBLIC_PROJECT = PUBLIC_PROJECTS + "/17"
WSS_PATH = "/internal/tunnel/v1"
WSS_PROTOCOL = "lgg-tunnel.v1"
REQUEST_ID = "req_route_access_spec"
WRITE_BODY = {"branch": "main", "content": "test only", "commit_message": "test update"}


def legacy_cases(canonical_projects, old_projects):
    """Enumerate retired project-operation paths and methods, not diagnostic routes."""
    canonical_project = canonical_projects + "/17"
    old_project = old_projects + "/17"
    yield "GET", canonical_project + "/branches"
    for method in ("GET", "POST", "PUT"):
        yield method, canonical_project + "/files/README.md"
        yield method, canonical_project + "/files"
    yield "GET", old_projects
    for suffix in ("/branches", "/repository/branches", "/repository/tree"):
        yield "GET", old_project + suffix
    for suffix in ("/files/README.md", "/repository/files/README.md"):
        for method in ("GET", "POST", "PUT"):
            yield method, old_project + suffix


class TransportRecorder:
    """Capture outbound HTTP calls without contacting GitLab or an actual bridge."""

    def __init__(self):
        self.calls = []

    def response(self, request):
        """Return benign synthetic data even for unintended calls so assertions detect them."""
        self.calls.append(request)
        path = request.url.path
        if path == GITLAB_PROJECTS:
            return httpx.Response(200, json=[{"id": 17, "name": "sample", "path": "sample"}])
        if path.startswith(PROJECT + "/repository/") and path.endswith("/raw"):
            return httpx.Response(200, text="not a real file")
        if path.endswith("/repository/tree"):
            return httpx.Response(200, json=[])
        if path.startswith("/internal/gitlab/"):
            return httpx.Response(200, json={"request_id": REQUEST_ID, "projects": []})
        return httpx.Response(200, json={})


class RouteAccessTests(TestCase):
    """Test retired routes, credential separation and forbidden operations."""

    def setUp(self):
        """Construct real apps, injecting independent synthetic credentials."""
        # Suppress host proxy selection; all network transports are mocked below.
        self.enterContext(patch.dict(environ, {"NO_PROXY": "*", "no_proxy": "*"}))
        self.public_app = build_app("public_gateway")
        self.private_app = build_app("private_bridge")
        self.tunnel_token = self.public_app.state.tunnel_token
        self.assertEqual(len({PUBLIC_KEY, INTERNAL_KEY, self.tunnel_token, PAT}), 4)
        self.public = self.enterContext(TestClient(self.public_app))
        self.private = self.enterContext(TestClient(self.private_app))
        self.transport = TransportRecorder()
        self.relay_calls = []

        async def relay(request_id, method, path, query=None, body=None):
            """Record WSS requests without opening a remote socket."""
            self.relay_calls.append(TunnelRequest(
                request_id=request_id, method=method, path=path, query=query or {}, body=body,
            ))
            return TunnelResponse(
                request_id=request_id,
                status_code=200,
                body={"request_id": request_id, "projects": [{"id": 17}]},
            )

        self.enterContext(patch.object(session, "request", side_effect=relay))
        self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request",
            side_effect=httpx.MockTransport(self.transport.response).handle_async_request,
        ))
        # TestClient has its own ASGI transport; ordinary synchronous network access is mocked too.
        self.enterContext(patch.object(
            httpx.HTTPTransport, "handle_request", side_effect=self.transport.response,
        ))

    @staticmethod
    def headers(key):
        """Construct a synthetic Bearer credential."""
        return {"Authorization": f"Bearer {key}"}

    def reset_observations(self):
        """Clear request observations before each independent subcase."""
        self.transport.calls.clear()
        self.relay_calls.clear()

    def assert_no_forwarding(self):
        """Require no relay or HTTP requests, including failed attempts."""
        self.assertEqual(
            (len(self.relay_calls), len(self.transport.calls)), (0, 0),
            "The request reached an outbound boundary",
        )

    def check_retired_routes(self, client, key, canonical_projects, old_projects):
        """A removed route must neither provide a compatibility API nor forward requests."""
        for method, path in legacy_cases(canonical_projects, old_projects):
            with self.subTest(method=method, path=path):
                self.reset_observations()
                options = {"json": WRITE_BODY} if method in ("POST", "PUT") else {}
                response = client.request(
                    method, path, headers=self.headers(key), follow_redirects=False, **options,
                )
                self.assert_no_forwarding()
                # The specification does not prescribe a unique retirement error code.
                self.assertIn(response.status_code, (403, 404, 405, 410), response.text)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_b39978de47227b320463a5d4243b0872
    # @hldocs.label ROUTE-UT-SPEC-001
    def test_route_001_retired_public_paths(self):
        """Reject former public routes without legacy HTTP or WSS forwarding."""
        self.check_retired_routes(
            self.public, PUBLIC_KEY, PUBLIC_PROJECTS, "/v1/gitlab/projects",
        )

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_f63ee1cbad397e1bd90a70f02e1596ae
    # @hldocs.label ROUTE-UT-SPEC-002
    def test_route_002_retired_internal_paths(self):
        """Reject former internal routes without invoking GitLab."""
        self.check_retired_routes(
            self.private, INTERNAL_KEY, PRIVATE_PROJECTS, "/internal/gitlab/projects",
        )

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_dcbffda495eb3c0dc2c958013279a8cc
    # @hldocs.label ACCESS-UT-SPEC-001
    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_8f835edd0b5897a61250e8593458bb99
    # @hldocs.label UT-TUN-006
    def test_access_001_credential_separation(self):
        """Only the credential for each of the three authenticated entrances is accepted."""
        entrances = (
            (self.public, PUBLIC_PROJECTS, PUBLIC_KEY, (INTERNAL_KEY, self.tunnel_token, PAT)),
            (self.private, PRIVATE_PROJECTS, INTERNAL_KEY, (PUBLIC_KEY, self.tunnel_token, PAT)),
        )
        for client, path, correct, wrong in entrances:
            for key in wrong:
                with self.subTest(entrance=path, key=key):
                    self.reset_observations()
                    response = client.get(path, headers=self.headers(key))
                    self.assertEqual(response.status_code, 401, response.text)
                    self.assert_no_forwarding()
            with self.subTest(entrance=path, credential="correct"):
                self.reset_observations()
                response = client.get(path, headers=self.headers(correct))
                self.assertEqual(response.status_code, 200, response.text)
                if path == PUBLIC_PROJECTS:
                    self.assertEqual(len(self.relay_calls), 1)
                    self.assertEqual(self.relay_calls[0].path, PRIVATE_PROJECTS)
                    self.assertEqual(self.transport.calls, [])
                else:
                    self.assertEqual(self.relay_calls, [])
                    self.assertEqual(len(self.transport.calls), 1)
                    self.assertEqual(self.transport.calls[0].url.path, GITLAB_PROJECTS)
                for secret in (PUBLIC_KEY, INTERNAL_KEY, self.tunnel_token, PAT):
                    self.assertNotIn(secret, response.text)

        for key in (PUBLIC_KEY, INTERNAL_KEY, PAT):
            with self.subTest(entrance=WSS_PATH, key=key):
                self.reset_observations()
                self.assertFalse(session.connected)
                with self.assertRaises(WebSocketDisconnect), self.public.websocket_connect(
                    WSS_PATH, headers=self.headers(key), subprotocols=[WSS_PROTOCOL],
                ):
                    pass
                self.assertFalse(session.connected)
                self.assert_no_forwarding()
        with self.subTest(entrance=WSS_PATH, credential="correct"):
            self.reset_observations()
            self.assertFalse(session.connected)
            with self.public.websocket_connect(
                WSS_PATH, headers=self.headers(self.tunnel_token), subprotocols=[WSS_PROTOCOL],
            ) as socket:
                self.assertEqual(socket.accepted_subprotocol, WSS_PROTOCOL)
                self.assertTrue(session.connected)
            self.assertFalse(session.connected)
            self.assert_no_forwarding()

    def protected_metadata(self, request):
        """Simulate a protected main branch and record every GitLab operation."""
        self.transport.calls.append(request)
        path = request.url.path
        if request.method == "GET" and str(request.url).startswith(BASE + "/"):
            branch = {"name": "main", "protected": True, "commit": {"id": S}}
            if path == PROJECT:
                return httpx.Response(200, json={
                    "id": 17, "default_branch": "main", "empty_repo": False,
                })
            if path == PROJECT + "/repository/branches":
                return httpx.Response(200, json=[branch])
            if path == PROJECT + "/repository/branches/main":
                return httpx.Response(200, json=branch)
            if path == PROJECT + "/protected_branches":
                return httpx.Response(200, json=[{"name": "main"}])
            if path == PROJECT + "/protected_branches/main":
                return httpx.Response(200, json={"name": "main"})
            if path == GITLAB_PROJECTS:
                return httpx.Response(200, json=[{"id": 17, "name": "sample", "path": "sample"}])
            return httpx.Response(404, json={"message": "Not Found"})
        # Never delegate a mutation. The test must detect the attempt, not rely on GitLab refusing.
        return httpx.Response(200, json={"result": "synthetic only"})

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_796a43285d5f8b38903e814ed76fab79
    # @hldocs.label ACCESS-UT-SPEC-004
    def test_access_004_additional_forbidden_operations(self):
        """Protected-branch writes and runner operations return 403 with no prohibited call."""
        async def relay_to_private(request_id, method, path, query=None, body=None):
            """Deliver a synthetic WSS request to the actual private ASGI app."""
            message = TunnelRequest(
                request_id=request_id, method=method, path=path, query=query or {}, body=body,
            )
            self.relay_calls.append(message)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.private_app),
                base_url="http://bridge.invalid",
            ) as client:
                response = await client.request(
                    message.method, message.path, params=message.query, json=message.body,
                    headers={
                        "Authorization": f"Bearer {INTERNAL_KEY}",
                        "X-Request-ID": request_id,
                    },
                )
            return TunnelResponse(
                request_id=request_id, status_code=response.status_code, body=response.json(),
            )

        # The runner path is a negative probe, not a declaration of a supported public API.
        cases = (
            ("protected branch update", "PUT", PUBLIC_PROJECT + "/repository/files/README.md",
             WRITE_BODY),
            ("runner operation", "POST", PUBLIC_PROJECT + "/runners", {"runner_id": 1}),
        )
        transport = httpx.MockTransport(self.protected_metadata)
        with (
            patch.object(session, "request", side_effect=relay_to_private),
            patch.object(
                httpx.AsyncHTTPTransport, "handle_async_request",
                side_effect=transport.handle_async_request,
            ),
            patch.object(
                httpx.HTTPTransport, "handle_request", side_effect=self.protected_metadata,
            ),
        ):
            # Establish the authenticated path to the synthetic GitLab before testing denial.
            # This prevents an unreachable service or blanket connection rejection from passing.
            self.reset_observations()
            control = self.public.get(PUBLIC_PROJECTS, headers=self.headers(PUBLIC_KEY))
            self.assertEqual(control.status_code, 200, control.text)
            self.assertTrue(any(project["id"] == 17 for project in control.json()["projects"]))
            self.assertEqual(len(self.relay_calls), 1)
            self.assertTrue(any(
                request.url.path == GITLAB_PROJECTS for request in self.transport.calls
            ))
            for operation, method, path, body in cases:
                with self.subTest(operation=operation):
                    self.reset_observations()
                    response = self.public.request(
                        method, path, headers=self.headers(PUBLIC_KEY), json=body,
                        follow_redirects=False,
                    )
                    # Read-only branch metadata acquisition is permitted for policy evaluation.
                    # No GitLab mutation or runner operation of any method may be attempted.
                    forbidden = [
                        (request.method, request.url.path)
                        for request in self.transport.calls
                        if request.method not in ("GET", "HEAD")
                        or "/runners" in request.url.path
                        or not str(request.url).startswith(BASE + "/")
                    ]
                    self.assertEqual(forbidden, [])
                    self.assertEqual(response.status_code, 403, response.text)
