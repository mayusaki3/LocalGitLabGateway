"""Diagnostic log and Operation Profile contracts.

Diagnostic output is observed at the logging/stdio boundary of the actual
applications. The deferred SQLite audit-store schema is deliberately not mocked.
"""

import io
import json
import logging
from base64 import b64encode
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from os import environ
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

import httpx

from local_gitlab_gateway.common.tunnel_protocol import TunnelRequest, TunnelResponse
from local_gitlab_gateway.public_gateway.tunnel_endpoint import session

from repository_api_support import BASE, INTERNAL_KEY, PAT, PROJECT, PUBLIC_KEY, S, build_app

PUBLIC_FILES = "/api/v1/projects/17/repository/files/"
GITLAB_FILES = PROJECT + "/repository/files/"
REQUEST_BODY_MARKER = "synthetic-request-body-71c1"
RESPONSE_BODY_MARKER = "synthetic-response-body-923c"
ERROR_BODY_MARKER = "synthetic-upstream-error-47a9"
WRITE = {"branch": "develop", "content": REQUEST_BODY_MARKER, "commit_message": "test write"}


class DiagnosticOutput(logging.Handler):
    """Capture Python logging and stdout/stderr separately for each service."""

    def __init__(self):
        super().__init__()
        self.phase = "public"
        self.lines = {"public": [], "private": []}

    def emit(self, record):
        """Record emitted message and configured formatter output, if present."""
        outputs = []
        logger = logging.getLogger(record.name)
        while logger is not None:
            for handler in logger.handlers:
                if handler is not self and record.levelno >= handler.level:
                    outputs.append(handler.format(record))
            if not logger.propagate:
                break
            logger = logger.parent
        self.lines[self.phase].extend(outputs or [record.getMessage()])

    @contextmanager
    def service(self, name):
        """Attribute sequential in-process service output to its actual source."""
        previous = self.phase
        self.phase = name
        stdout, stderr = io.StringIO(), io.StringIO()
        try:
            with redirect_stdout(stdout), redirect_stderr(stderr):
                yield
        finally:
            self.lines[name].extend(stdout.getvalue().splitlines())
            self.lines[name].extend(stderr.getvalue().splitlines())
            self.phase = previous

    def records(self, service, request_id):
        """Return structured JSON objects emitted for the specific request."""
        records = []
        for line in self.lines[service]:
            for part in line.splitlines():
                try:
                    value = json.loads(part)
                except (ValueError, TypeError) as error:
                    if request_id in part:
                        raise AssertionError("Request diagnostic is not JSON") from error
                    continue
                if isinstance(value, dict) and value.get("request_id") == request_id:
                    records.append(value)
        return records


class AuditDiagnosticTests(IsolatedAsyncioTestCase):
    """Exercise normal and failed API requests without storing real secrets."""

    def setUp(self):
        self.enterContext(patch.dict(environ, {"NO_PROXY": "*", "no_proxy": "*"}))
        self.public_app = build_app("public_gateway")
        self.private_app = build_app("private_bridge")
        self.gitlab_calls = []
        self.relays = []
        self.output = DiagnosticOutput()
        root = logging.getLogger()
        old_level = root.level
        root.setLevel(logging.INFO)
        root.addHandler(self.output)
        self.addCleanup(root.setLevel, old_level)
        self.addCleanup(root.removeHandler, self.output)

        async def relay(request_id, method, path, query=None, body=None):
            """Use the actual private ASGI app; attribute its real diagnostic output."""
            message = TunnelRequest(
                request_id=request_id, method=method, path=path, query=query or {}, body=body,
            )
            self.relays.append(message)
            with self.output.service("private"):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=self.private_app),
                    base_url="http://bridge.invalid",
                ) as client:
                    response = await client.request(
                        method, path, params=message.query, json=message.body,
                        headers={
                            "Authorization": f"Bearer {INTERNAL_KEY}",
                            "X-Request-ID": request_id,
                        },
                    )
            return TunnelResponse(
                request_id=request_id, status_code=response.status_code, body=response.json(),
            )

        self.enterContext(patch.object(session, "request", side_effect=relay))
        transport = httpx.MockTransport(self.gitlab_response)
        self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request",
            side_effect=transport.handle_async_request,
        ))
        self.enterContext(patch.object(
            httpx.HTTPTransport, "handle_request", side_effect=self.gitlab_response,
        ))

    def gitlab_response(self, request):
        """Provide synthetic content and an error containing a mock sensitive value."""
        self.gitlab_calls.append(request)
        self.assertTrue(str(request.url).startswith(BASE + "/"), "Unexpected HTTP destination")
        path = request.url.path
        if request.method == "GET" and path == PROJECT:
            return httpx.Response(200, json={
                "id": 17, "default_branch": "develop", "empty_repo": False,
            })
        if request.method == "GET" and path.startswith(PROJECT + "/repository/commits/"):
            return httpx.Response(200, json={"id": S})
        if request.method == "GET" and path.startswith(PROJECT + "/repository/branches"):
            branch = {"name": "develop", "protected": False, "commit": {"id": S}}
            return httpx.Response(200, json=branch if path.endswith("/develop") else [branch])
        if path.startswith(GITLAB_FILES):
            if request.method == "PUT":
                return httpx.Response(200, json={"file_path": "README.md", "branch": "develop"})
            if path == GITLAB_FILES + "README.md":
                data = RESPONSE_BODY_MARKER.encode()
                return httpx.Response(200, json={
                    "file_name": "README.md", "file_path": "README.md",
                    "size": len(data), "encoding": "base64",
                    "content": b64encode(data).decode(),
                    "ref": S, "commit_id": S, "last_commit_id": "c" * 40,
                    "blob_id": "d" * 40,
                })
        return httpx.Response(404, json={"message": f"{ERROR_BODY_MARKER} {PAT}"})

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_c2319974f27b401e751a9664931327d2
    # @hldocs.label AUDIT-UT-SPEC-002
    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_77bdaa61f23e243ba9aa8774d56baed8
    # @hldocs.label UT-PB-SEC-002
    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_ee0805808c32d30b5d646db53746810a
    # @hldocs.label UT-PB-SEC-003
    async def test_audit_002_diagnostic_json_without_bodies(self):
        """Verify actual normal/error traffic, JSON diagnostics, ID correlation and no leaks."""
        secrets = (PUBLIC_KEY, INTERNAL_KEY, PAT, self.public_app.state.tunnel_token)
        cases = (
            ("file read", "GET", "README.md", {"ref": S}, None, 200),
            ("file write", "PUT", "README.md", {}, WRITE, 200),
            ("upstream error", "GET", "missing.md", {"ref": S}, None, 404),
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.public_app), base_url="http://gateway.invalid",
        ) as client:
            for label, method, file_path, query, body, expected_status in cases:
                with self.subTest(operation=label):
                    self.output.lines = {"public": [], "private": []}
                    self.gitlab_calls.clear()
                    self.relays.clear()
                    with self.output.service("public"):
                        response = await client.request(
                            method, PUBLIC_FILES + file_path, params=query, json=body,
                            headers={"Authorization": f"Bearer {PUBLIC_KEY}"},
                        )
                    diagnostic_text = "\n".join(
                        self.output.lines["public"] + self.output.lines["private"],
                    )
                    for marker in (*secrets, REQUEST_BODY_MARKER, RESPONSE_BODY_MARKER,
                                   ERROR_BODY_MARKER,
                                   b64encode(RESPONSE_BODY_MARKER.encode()).decode(),
                                   b64encode(REQUEST_BODY_MARKER.encode()).decode()):
                        self.assertNotIn(marker, diagnostic_text)
                    for secret in secrets:
                        self.assertNotIn(secret, response.text)
                    self.assertEqual(response.status_code, expected_status, response.text)
                    self.assertEqual(len(self.relays), 1)
                    self.assertTrue(any(
                        request.method == method and request.url.path == GITLAB_FILES + file_path
                        for request in self.gitlab_calls
                    ), "The target GitLab file operation was not exercised")
                    request_id = response.json()["request_id"]
                    self.assertEqual(request_id, self.relays[0].request_id)
                    self.assertEqual(request_id, response.headers["X-Request-ID"])
                    if label == "file read":
                        self.assertEqual(response.json()["content"], RESPONSE_BODY_MARKER)
                        self.assertEqual(response.json()["commit_sha"], S)
                    public_records = self.output.records("public", request_id)
                    private_records = self.output.records("private", request_id)
                    self.assertTrue(public_records, "Missing public JSON diagnostic record")
                    self.assertTrue(private_records, "Missing private JSON diagnostic record")
                    if label == "file read":
                        self.assertTrue(any(
                            S in json.dumps(record, ensure_ascii=False)
                            for record in private_records
                        ), "Private diagnostic lacks the resolved SHA")
                    # SQLite audit record correlation remains deferred to AUDIT-UT-SPEC-001.


class OperationProfileTests(TestCase):
    """Check the versioned template and its associated client usage specification."""

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_765bd9d0165c1a9ad86f551115cdd86f
    # @hldocs.label PROFILE-UT-SPEC-001
    def test_profile_001_tree_and_next_page(self):
        """Tree is allowed and next-page requests pin commit SHA, path and page size."""
        root = Path(__file__).resolve().parents[1]
        template = (root / "profiles/chatgpt/operation_profile.template.md").read_text(
            encoding="utf-8",
        )
        spec = (root / "docs/ja-JP/01_仕様/06_ChatGPT_Operation_Profile仕様.md").read_text(
            encoding="utf-8",
        )
        self.assertIn("## Allowed Operations\n", template)
        self.assertIn("### 5.3 利用可能 API", spec)
        self.assertIn("## 9. ChatGPT 側利用方針", spec)
        allowed = template.split("## Allowed Operations\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("- Repository Tree", allowed.splitlines())
        apis = spec.split("### 5.3 利用可能 API", 1)[1].split("\n### ", 1)[0]
        self.assertIn("| Repository Tree API |", apis)
        usage = spec.split("## 9. ChatGPT 側利用方針", 1)[1].split("\n## ", 1)[0]
        tree_rules = [line for line in usage.splitlines() if "Repository Tree" in line]
        self.assertTrue(any(
            "後続ページ" in line and "commit_shaをrefに指定" in line
            and "同じpathとper_pageを維持" in line
            for line in tree_rules
        ), "Repository Tree follow-up page usage has changed or is missing")
