"""Remaining initial API routing, write mapping and response contract tests.

Use assembled ASGI applications with synthetic WSS responses and GitLab HTTP
transport. All identities, files, projects and URLs are synthetic.
"""

import json
import re
from base64 import b64decode, b64encode
from os import environ
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import quote, unquote

import httpx
from fastapi.testclient import TestClient

from local_gitlab_gateway.common.tunnel_protocol import TunnelRequest, TunnelResponse
from local_gitlab_gateway.public_gateway.tunnel_endpoint import session

from repository_api_support import BASE, INTERNAL_KEY, PROJECT, PUBLIC_KEY, S, build_app

PG = "/api/v1/projects/17"
PB = "/internal/api/v1/projects/17"
GITLAB_REPOSITORY = PROJECT + "/repository"
FILE_PATH = "docs/test.txt"
FILE_SUFFIX = "/repository/files/" + FILE_PATH
GITLAB_FILE = GITLAB_REPOSITORY + "/files/" + quote(FILE_PATH, safe="")
BRANCH = "feature/test"
REQUEST_ID = "req_api_mapping_spec"
CREATE = {"branch": BRANCH, "content": "new synthetic content", "commit_message": "add file"}
UPDATE = {"branch": BRANCH, "content": "updated synthetic content", "commit_message": "update file"}
MERGE = {"source_branch": BRANCH, "target_branch": "develop", "title": "Synthetic merge"}
ISSUE = {"title": "Synthetic issue", "description": "Synthetic issue body"}
MERGE_URL = BASE + "/example/sample/-/merge_requests/10"
ISSUE_URL = BASE + "/example/sample/-/issues/20"


def normalized_raw_path(request):
    """Normalize only percent-escape hex digits, preserving path letter case."""
    raw = request.url.raw_path.split(b"?", 1)[0].decode("ascii")
    return re.sub(r"%[0-9a-fA-F]{2}", lambda match: match.group().upper(), raw)


class PublicApiTests(TestCase):
    """Verify the public API against a synthetic, canonical internal reply."""

    def setUp(self):
        """Load the actual gateway and guard the outbound network boundary."""
        self.enterContext(patch.dict(environ, {"NO_PROXY": "*", "no_proxy": "*"}))
        self.calls = []
        self.reply_status = 200
        self.reply = {}
        self.app = build_app("public_gateway")
        self.client = self.enterContext(TestClient(self.app))
        self.enterContext(patch.object(session, "request", side_effect=self.relay))
        self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request", side_effect=self.reject_http,
        ))
        self.enterContext(patch.object(
            httpx.HTTPTransport, "handle_request", side_effect=self.reject_http,
        ))

    @staticmethod
    def reject_http(*args, **kwargs):
        """Disallow direct HTTP access from the gateway."""
        raise AssertionError("Public operations must use the tunnel")

    async def relay(self, request_id, method, path, query=None, body=None):
        """Capture the real outgoing WSS request and simulate the internal reply."""
        self.calls.append(TunnelRequest(
            request_id=request_id, method=method, path=path, query=query or {}, body=body,
        ))
        return TunnelResponse(
            request_id=request_id, status_code=self.reply_status,
            body={"request_id": request_id, **self.reply},
        )

    def write(self, method, suffix, body, reply):
        """Verify method, canonical internal path, input fields and normalized reply."""
        self.reply = reply
        response = self.client.request(
            method, PG + suffix, json=body,
            headers={"Authorization": f"Bearer {PUBLIC_KEY}"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(self.calls), 1)
        message = self.calls[0]
        self.assertEqual(message.method, method)
        self.assertEqual(unquote(message.path), PB + suffix)
        self.assertIsInstance(message.body, dict)
        self.assertEqual({key: message.body.get(key) for key in body}, body)
        if "request_id" in message.body:
            self.assertEqual(message.body["request_id"], message.request_id)
        self.assertTrue(message.request_id.startswith("req_"))
        self.assertEqual(response.json(), {"request_id": message.request_id, **reply})
        self.assertEqual(response.headers["X-Request-ID"], message.request_id)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_ca3f9a79913e2f06aae3903a94fad4c8
    # @hldocs.label UT-PG-API-001
    def test_ut_pg_api_001_health(self):
        """Health responds while no tunnel request is possible."""
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "ok")
        request_id = response.json()["request_id"]
        self.assertTrue(request_id.startswith("req_"))
        self.assertEqual(response.headers["X-Request-ID"], request_id)
        self.assertEqual(self.calls, [])

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_f620a3f29d77c5d7b10a590307bf6517
    # @hldocs.label UT-PG-API-005
    def test_ut_pg_api_005_file_create(self):
        """Relay the file creation request and return the created result."""
        self.write("POST", FILE_SUFFIX, CREATE, {"result": "created"})

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_d61f4982626a262bbdb1f40e41f7459a
    # @hldocs.label UT-PG-API-006
    def test_ut_pg_api_006_file_update(self):
        """Relay the file update request and return the updated result."""
        self.write("PUT", FILE_SUFFIX, UPDATE, {"result": "updated"})

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_6d0c625873d58995d2f136ce4c62dabb
    # @hldocs.label UT-PG-API-007
    def test_ut_pg_api_007_merge_request(self):
        """Relay MR creation and return the normalized identifier and URL."""
        self.write("POST", "/merge-requests", MERGE, {
            "merge_request_id": 10, "url": MERGE_URL,
        })

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_10207ba68993cc01c9b4c8353ec28c62
    # @hldocs.label UT-PG-API-008
    def test_ut_pg_api_008_issue(self):
        """Relay issue creation and return the normalized identifier and URL."""
        self.write("POST", "/issues", ISSUE, {"issue_id": 20, "url": ISSUE_URL})

    def assert_error(self, response):
        """Check the common error envelope independently of the error code value."""
        self.assertGreaterEqual(response.status_code, 400)
        body = response.json()
        self.assertIsInstance(body.get("request_id"), str)
        self.assertTrue(body["request_id"].startswith("req_"))
        self.assertEqual(body["request_id"], response.headers["X-Request-ID"])
        self.assertIsInstance(body.get("error"), dict)
        self.assertIsInstance(body["error"].get("code"), str)
        self.assertIsInstance(body["error"].get("message"), str)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_4ac16817287cbd27e13f70252d38fba2
    # @hldocs.label UT-PG-RESP-003
    def test_ut_pg_resp_003_error_envelope(self):
        """Check the error shape for both malformed input and a downstream failure."""
        headers = {"Authorization": f"Bearer {PUBLIC_KEY}"}
        with self.subTest(source="input"):
            response = self.client.get("/api/v1/projects", params={"page": "bad"}, headers=headers)
            self.assertEqual(self.calls, [], "Invalid input must not be forwarded")
            self.assert_error(response)
        with self.subTest(source="downstream"):
            self.calls.clear()
            self.reply_status = 502
            self.reply = {"error": {"code": "GITLAB_API_ERROR", "message": "Synthetic failure"}}
            response = self.client.get("/api/v1/projects", headers=headers)
            self.assertEqual(response.status_code, 502, response.text)
            self.assertEqual(len(self.calls), 1)
            self.assert_error(response)
            self.assertEqual(response.json()["request_id"], self.calls[0].request_id)


class PrivateMappingTests(TestCase):
    """Verify actual outbound GitLab HTTP requests from the private API."""

    def setUp(self):
        """Load the actual bridge and replace all external HTTP transport."""
        self.enterContext(patch.dict(environ, {"NO_PROXY": "*", "no_proxy": "*"}))
        self.calls = []
        self.expected_method = ""
        self.expected_path = ""
        self.gitlab_reply = {}
        self.gitlab_status = 200
        app = build_app("private_bridge")
        transport = httpx.MockTransport(self.gitlab)
        self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request",
            side_effect=transport.handle_async_request,
        ))
        self.enterContext(patch.object(
            httpx.HTTPTransport, "handle_request", side_effect=self.gitlab,
        ))
        self.client = self.enterContext(TestClient(app, headers={
            "Authorization": f"Bearer {INTERNAL_KEY}",
            "X-Request-ID": REQUEST_ID,
        }))

    def gitlab(self, request):
        """Provide synthetic success and optional read-only branch metadata."""
        self.calls.append(request)
        raw_path = normalized_raw_path(request)
        if str(request.url).startswith(BASE + "/"):
            if request.method == self.expected_method and (
                raw_path == self.expected_path
            ):
                return httpx.Response(self.gitlab_status, json=self.gitlab_reply)
            if request.method == "GET":
                branch = {"name": BRANCH, "protected": False, "commit": {"id": S}}
                develop = {"name": "develop", "protected": False, "commit": {"id": S}}
                if request.url.path == PROJECT:
                    return httpx.Response(200, json={
                        "id": 17, "default_branch": "develop", "empty_repo": False,
                    })
                if request.url.path == GITLAB_REPOSITORY + "/branches":
                    return httpx.Response(200, json=[branch, develop])
                if request.url.path == GITLAB_REPOSITORY + "/branches/" + BRANCH:
                    return httpx.Response(200, json=branch)
                if request.url.path == GITLAB_REPOSITORY + "/branches/develop":
                    return httpx.Response(200, json=develop)
                if raw_path == GITLAB_FILE and self.expected_method == "PUT":
                    return httpx.Response(200, json={
                        "file_path": FILE_PATH, "ref": BRANCH, "commit_id": S,
                        "encoding": "base64", "content": b64encode(b"old text").decode("ascii"),
                    })
                if request.url.path == PROJECT + "/protected_branches":
                    return httpx.Response(200, json=[])
        # Record unexpected operations, then return a synthetic rejection.
        return httpx.Response(404, json={"message": "Unexpected synthetic GitLab request"})

    def mapped_request(self, method, path):
        """Require exactly one expected mapping and no additional writes."""
        matching = [
            request for request in self.calls
            if request.method == method
            and str(request.url).startswith(BASE + "/")
            and normalized_raw_path(request) == path
        ]
        self.assertEqual(len(matching), 1, [(r.method, str(r.url)) for r in self.calls])
        writes = [r for r in self.calls if r.method not in ("GET", "HEAD")]
        self.assertEqual(writes, matching if method != "GET" else [])
        return matching[0]

    def write(self, method, suffix, body, gitlab_path, gitlab_status, gitlab_reply):
        """Observe the actual GitLab route and preserved user-supplied fields."""
        self.expected_method = method
        self.expected_path = gitlab_path
        self.gitlab_status = gitlab_status
        self.gitlab_reply = gitlab_reply
        response = self.client.request(
            method, PB + suffix, json={"request_id": REQUEST_ID, **body},
        )
        self.assertEqual(response.status_code, 200, response.text)
        request = self.mapped_request(method, gitlab_path)
        actual = json.loads(request.content)
        self.assertIsInstance(actual, dict)
        # GitLab permits base64 file content; compare content after decoding if used.
        if "content" in body and actual.get("encoding") == "base64":
            actual["content"] = b64decode(actual["content"], validate=True).decode("utf-8")
        self.assertEqual({key: actual.get(key) for key in body}, body)
        self.assertEqual(response.json()["request_id"], REQUEST_ID)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_58b4880b5ae54ddae83dec5ebfea14e8
    # @hldocs.label UT-PB-MAP-002
    def test_ut_pb_map_002_branch_list(self):
        """Map the nonempty branch list to GitLab's repository/branches API."""
        path = GITLAB_REPOSITORY + "/branches"
        self.expected_method = "GET"
        self.expected_path = path
        self.gitlab_reply = [{"name": BRANCH, "protected": False, "commit": {"id": S}}]
        response = self.client.get(PB + "/repository/branches")
        self.assertEqual(response.status_code, 200, response.text)
        self.mapped_request("GET", path)
        self.assertEqual(response.json()["request_id"], REQUEST_ID)
        self.assertEqual([b["name"] for b in response.json()["branches"]], [BRANCH])

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_c0335e4d4441c4cecd5639c700977fa9
    # @hldocs.label UT-PB-MAP-004
    def test_ut_pb_map_004_file_create(self):
        """Map file creation to POST with the unchanged write fields."""
        self.write("POST", FILE_SUFFIX, CREATE, GITLAB_FILE, 201, {
            "file_path": FILE_PATH, "branch": BRANCH,
        })

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_4ec50ca99bb830bd80afd5f285027798
    # @hldocs.label UT-PB-MAP-005
    def test_ut_pb_map_005_file_update(self):
        """Map file update to PUT with the unchanged write fields."""
        self.write("PUT", FILE_SUFFIX, UPDATE, GITLAB_FILE, 200, {
            "file_path": FILE_PATH, "branch": BRANCH,
        })

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_feff4e26abde2f5bbfffba46e642ecd7
    # @hldocs.label UT-PB-MAP-006
    def test_ut_pb_map_006_merge_request(self):
        """Map MR creation to GitLab's underscore-separated endpoint."""
        self.write("POST", "/merge-requests", MERGE, PROJECT + "/merge_requests", 201, {
            "id": 110, "iid": 10, "web_url": MERGE_URL,
        })

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_497989f50699250fb3ea143615b9e693
    # @hldocs.label UT-PB-MAP-007
    def test_ut_pb_map_007_issue(self):
        """Map issue creation to POST issues with the unchanged input fields."""
        self.write("POST", "/issues", ISSUE, PROJECT + "/issues", 201, {
            "id": 120, "iid": 20, "web_url": ISSUE_URL,
        })
