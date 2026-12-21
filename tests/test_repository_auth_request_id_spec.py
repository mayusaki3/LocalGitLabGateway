"""Authentication and request ID contract tests for the initial API specification.

Run the actual Public Gateway, tunnel forwarding client and Private Bridge ASGI
apps. Replace the WSS transport and GitLab HTTP boundary; no external network
or actual credentials are used.
"""

from os import environ
from unittest import TestCase
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from local_gitlab_gateway.common.request_id import generate_request_id
from local_gitlab_gateway.common.tunnel_protocol import TunnelRequest, TunnelResponse
from local_gitlab_gateway.private_bridge.tunnel_client import forward_request
from local_gitlab_gateway.public_gateway.tunnel_endpoint import session

from repository_api_support import BASE, INTERNAL_KEY, PUBLIC_KEY, build_app

PUBLIC_PROJECTS = "/api/v1/projects"
PRIVATE_PROJECTS = "/internal/api/v1/projects"
GITLAB_PROJECTS = "/api/v4/projects"
REQUEST_ID = "req_auth_request_id_spec"


class AuthRequestIdTests(TestCase):
    """Verify authentication gates and ID propagation on the canonical API path."""

    def setUp(self):
        """Inject synthetic configuration and record every outbound boundary."""
        self.enterContext(patch.dict(environ, {"NO_PROXY": "*", "no_proxy": "*"}))
        self.public_app = build_app("public_gateway")
        self.private_app = build_app("private_bridge")
        self.public = self.enterContext(TestClient(self.public_app))
        self.private = self.enterContext(TestClient(self.private_app))
        self.relay_calls = []
        self.internal_requests = []
        self.internal_responses = []
        self.gitlab_calls = []
        self.gitlab_status = 200
        self.enterContext(patch.object(session, "request", side_effect=self.relay))
        transport = httpx.MockTransport(self.gitlab_response)
        self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request",
            side_effect=transport.handle_async_request,
        ))
        self.enterContext(patch.object(
            httpx.HTTPTransport, "handle_request", side_effect=self.gitlab_response,
        ))

    def gitlab_response(self, request):
        """Record the HTTP call and return the selected synthetic GitLab result."""
        self.gitlab_calls.append(request)
        if self.gitlab_status == 200:
            return httpx.Response(200, json=[{"id": 17, "name": "sample", "path": "sample"}])
        return httpx.Response(self.gitlab_status, json={"message": "Synthetic GitLab failure"})

    async def record_internal_request(self, request):
        """Capture the HTTP request actually emitted by the tunnel client."""
        self.internal_requests.append(request)

    async def record_internal_response(self, response):
        """Capture the real private API response without modifying its payload."""
        await response.aread()
        self.internal_responses.append(response)

    async def relay(self, request_id, method, path, query=None, body=None):
        """Replace only WSS delivery and invoke the production forwarding client."""
        message = TunnelRequest(
            request_id=request_id, method=method, path=path, query=query or {}, body=body,
        )
        self.relay_calls.append(message)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.private_app),
            base_url="http://bridge.invalid",
            event_hooks={
                "request": [self.record_internal_request],
                "response": [self.record_internal_response],
            },
        ) as client:
            result = await forward_request(message.model_dump(), client, INTERNAL_KEY)
        return TunnelResponse.model_validate(result)

    @staticmethod
    def bearer(key):
        """Construct the documented Bearer authentication header."""
        return {"Authorization": f"Bearer {key}"}

    def assert_project_success(self, response):
        """Check the normalized project-list response and its assigned ID."""
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertIsInstance(body["projects"], list)
        self.assertEqual([project["id"] for project in body["projects"]], [17])
        self.assertIsInstance(body["request_id"], str)
        self.assertTrue(body["request_id"].startswith("req_"))
        self.assertEqual(response.headers["X-Request-ID"], body["request_id"])

    def assert_gitlab_project_call(self):
        """Require an actual synthetic GitLab project-list call."""
        self.assertEqual(len(self.gitlab_calls), 1)
        request = self.gitlab_calls[0]
        self.assertEqual(request.method, "GET")
        self.assertEqual(str(request.url).split("?", 1)[0], BASE + GITLAB_PROJECTS)

    def assert_public_success(self, headers):
        """Validate public authentication and successful downstream delivery."""
        response = self.public.get(PUBLIC_PROJECTS, headers=headers)
        self.assert_project_success(response)
        self.assertEqual(len(self.relay_calls), 1)
        self.assertEqual(self.relay_calls[0].path, PRIVATE_PROJECTS)
        self.assertEqual(len(self.internal_requests), 1)
        self.assert_gitlab_project_call()
        return response

    def assert_private_success(self, headers):
        """Validate internal authentication and the GitLab operation."""
        response = self.private.get(PRIVATE_PROJECTS, headers=headers)
        self.assert_project_success(response)
        self.assertEqual(self.relay_calls, [])
        self.assert_gitlab_project_call()
        return response

    def assert_denied(self, client, path, headers):
        """Require rejection before any downstream request is attempted."""
        response = client.get(path, headers=headers)
        self.assertEqual(response.status_code, 401, response.text)
        self.assertEqual(self.relay_calls, [])
        self.assertEqual(self.internal_requests, [])
        self.assertEqual(self.gitlab_calls, [])

    def assert_public_id_chain(self, response):
        """Compare observed IDs, not IDs synthesized by a test response."""
        request_id = response.json()["request_id"]
        self.assertTrue(request_id.startswith("req_"))
        self.assertEqual(len(self.relay_calls), 1)
        self.assertEqual(len(self.internal_requests), 1)
        self.assertEqual(len(self.internal_responses), 1)
        self.assertEqual(self.relay_calls[0].request_id, request_id)
        self.assertEqual(self.internal_requests[0].headers["X-Request-ID"], request_id)
        private_response = self.internal_responses[0]
        self.assertEqual(private_response.json()["request_id"], request_id)
        self.assertEqual(private_response.headers["X-Request-ID"], request_id)
        self.assertEqual(response.headers["X-Request-ID"], request_id)
        self.assertEqual(private_response.status_code, response.status_code)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_ed7dded193bc5eb10e007197e179efd2
    # @hldocs.label UT-PG-AUTH-001
    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_06e0b6204e144bc356c4ea26e9246d28
    # @hldocs.label UT-PG-API-002
    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_0fca13384a21e4d6e68a31d1defcf4e8
    # @hldocs.label UT-PG-RESP-001
    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_cd855d56731e458cd08ce930a3a34d12
    # @hldocs.label UT-PG-RESP-002
    def test_ut_pg_auth_001_public_key_present(self):
        """Accept a configured public API Key."""
        response = self.assert_public_success(self.bearer(PUBLIC_KEY))
        self.assertNotIn("private_bridge", response.json())

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_06d45ffd2bd835a9268fc9960d208c50
    # @hldocs.label UT-PG-AUTH-002
    def test_ut_pg_auth_002_public_key_missing(self):
        """Reject a request without Authorization."""
        self.assert_denied(self.public, PUBLIC_PROJECTS, {})

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_2155ddb82c6bd1906ba1dc2b0dbc4782
    # @hldocs.label UT-PG-AUTH-003
    def test_ut_pg_auth_003_public_key_wrong(self):
        """Reject an unrelated Bearer credential."""
        self.assert_denied(self.public, PUBLIC_PROJECTS, self.bearer("test-wrong-key"))

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_77f3ab04a8a56da1b211f81919e8d8b4
    # @hldocs.label UT-PG-AUTH-004
    def test_ut_pg_auth_004_public_scheme_wrong(self):
        """Reject an Authorization scheme other than Bearer."""
        self.assert_denied(self.public, PUBLIC_PROJECTS, {"Authorization": f"Basic {PUBLIC_KEY}"})

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_d1d1450613af8243e761a7c77451bacc
    # @hldocs.label UT-PG-AUTH-005
    def test_ut_pg_auth_005_public_bearer_success(self):
        """Accept the documented Bearer header (same contract as 001)."""
        self.assert_public_success({"Authorization": f"Bearer {PUBLIC_KEY}"})

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_91c95391a3ca6053585d6613f62365ca
    # @hldocs.label UT-PG-AUTH-006
    def test_ut_pg_auth_006_public_legacy_header(self):
        """Reject a legacy public key header without Bearer."""
        self.assert_denied(self.public, PUBLIC_PROJECTS, {"X-API-Key": PUBLIC_KEY})

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_065fd354a0f67166b498cc92e6d17126
    # @hldocs.label UT-PB-AUTH-001
    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_cd373fcd0c4cb3583620cc8acda081e2
    # @hldocs.label UT-PB-MAP-001
    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_571751ea562dfba1f869a480d2bf9ec4
    # @hldocs.label UT-PB-RESP-001
    def test_ut_pb_auth_001_private_key_present(self):
        """Accept a configured internal API Key."""
        self.assert_private_success(self.bearer(INTERNAL_KEY))

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_f7014bdf7adca875943e96a8d624f7f9
    # @hldocs.label UT-PB-AUTH-002
    def test_ut_pb_auth_002_private_key_missing(self):
        """Reject an internal request without Authorization."""
        self.assert_denied(self.private, PRIVATE_PROJECTS, {})

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_957103babbd965b1419a49169e1907bd
    # @hldocs.label UT-PB-AUTH-003
    def test_ut_pb_auth_003_private_key_wrong(self):
        """Reject an unrelated internal Bearer credential."""
        self.assert_denied(self.private, PRIVATE_PROJECTS, self.bearer("test-wrong-key"))

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_83c89060afe18435db64215b88610563
    # @hldocs.label UT-PB-AUTH-004
    def test_ut_pb_auth_004_private_bearer_success(self):
        """Accept the documented internal Bearer header (same contract as 001)."""
        self.assert_private_success({"Authorization": f"Bearer {INTERNAL_KEY}"})

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_ff01f568c6e7ae7173b01d5c63985cf7
    # @hldocs.label UT-PB-AUTH-005
    def test_ut_pb_auth_005_private_legacy_header(self):
        """Reject a legacy internal key header without Bearer."""
        self.assert_denied(self.private, PRIVATE_PROJECTS, {"X-Internal-API-Key": INTERNAL_KEY})

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_59f01b9672e3f04ee451bdc49a161c97
    # @hldocs.label UT-PB-AUTH-006
    def test_ut_pb_auth_006_private_scheme_wrong(self):
        """Reject a non-Bearer internal Authorization scheme."""
        self.assert_denied(
            self.private, PRIVATE_PROJECTS, {"Authorization": f"Basic {INTERNAL_KEY}"},
        )

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_6ad88c458938e86a0179a96743b68423
    # @hldocs.label UT-PG-REQ-001
    def test_ut_pg_req_001_public_id_generation(self):
        """Generate an ID and never adopt the public caller's supplied ID."""
        first = self.assert_public_success(self.bearer(PUBLIC_KEY))
        headers = {**self.bearer(PUBLIC_KEY), "X-Request-ID": REQUEST_ID}
        second = self.public.get(PUBLIC_PROJECTS, headers=headers)
        self.assert_project_success(second)
        self.assertNotEqual(first.json()["request_id"], second.json()["request_id"])
        self.assertNotEqual(second.json()["request_id"], REQUEST_ID)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_7693dec469307625500ff1dbf4b56599
    # @hldocs.label UT-PG-REQ-003
    def test_ut_pg_req_003_id_forwarded(self):
        """Forward the publicly assigned ID into the private HTTP request."""
        response = self.assert_public_success(self.bearer(PUBLIC_KEY))
        request_id = response.json()["request_id"]
        self.assertEqual(self.relay_calls[0].request_id, request_id)
        self.assertEqual(self.internal_requests[0].headers["X-Request-ID"], request_id)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_1a1e7a3bf16cd99cf9950de03a2bc6bc
    # @hldocs.label UT-PG-REQ-004
    def test_ut_pg_req_004_success_id_chain(self):
        """Preserve the ID through every successful response boundary."""
        response = self.assert_public_success(self.bearer(PUBLIC_KEY))
        self.assert_public_id_chain(response)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_50525f2c1c916026821eaa8a56446f7c
    # @hldocs.label UT-PG-REQ-005
    def test_ut_pg_req_005_error_id_chain(self):
        """Preserve the assigned ID after a real private API processing error."""
        self.gitlab_status = 500
        response = self.public.get(PUBLIC_PROJECTS, headers=self.bearer(PUBLIC_KEY))
        self.assertEqual(response.status_code, 502, response.text)
        self.assertEqual(response.json()["error"]["code"], "gitlab_unavailable")
        self.assert_gitlab_project_call()
        self.assert_public_id_chain(response)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_0729f053f318bdccb98d37a6cc141cbe
    # @hldocs.label UT-PB-REQ-001
    def test_ut_pb_req_001_private_id_preserved(self):
        """Preserve the supplied internal ID on both success and failure."""
        headers = {**self.bearer(INTERNAL_KEY), "X-Request-ID": REQUEST_ID}
        for gitlab_status, expected_status in ((200, 200), (500, 502)):
            with self.subTest(gitlab_status=gitlab_status):
                self.gitlab_status = gitlab_status
                self.gitlab_calls.clear()
                response = self.private.get(PRIVATE_PROJECTS, headers=headers)
                self.assertEqual(response.status_code, expected_status, response.text)
                self.assertEqual(response.json()["request_id"], REQUEST_ID)
                self.assertEqual(response.headers["X-Request-ID"], REQUEST_ID)
                self.assert_gitlab_project_call()

class CommonRequestIdTests(TestCase):
    """Verify the shared request ID utility without constructing service apps."""

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_751172f700b271cd135592ef0802d370
    # @hldocs.label UT-COM-REQ-001
    def test_ut_com_req_001_generate(self):
        """Generate nonempty IDs with the documented prefix."""
        first = generate_request_id()
        second = generate_request_id()
        for request_id in (first, second):
            self.assertTrue(request_id.startswith("req_"))
            self.assertGreater(len(request_id), len("req_"))
        self.assertNotEqual(first, second)
