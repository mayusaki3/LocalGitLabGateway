"""Initial common error, diagnostic logging and Operation Profile contracts.

Exercise the actual common model and real APIs with mocked external transport.
Profile checks use the checked-in Markdown template rendered with synthetic public
connection data; they do not claim to validate an undisclosed profile generator.
"""

import json
import logging
import re
from os import environ
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx

from local_gitlab_gateway.common.errors.api_error import ErrorDetail, ErrorResponse
from local_gitlab_gateway.common.tunnel_protocol import TunnelRequest, TunnelResponse
from local_gitlab_gateway.private_bridge.tunnel_client import forward_request
from local_gitlab_gateway.public_gateway.tunnel_endpoint import session

from repository_api_support import BASE, INTERNAL_KEY, PAT, PUBLIC_KEY, build_app
from test_repository_audit_profile_spec import DiagnosticOutput

PG_PROJECTS = "/api/v1/projects"
PB_PROJECTS = "/internal/api/v1/projects"
GITLAB_PROJECTS = "/api/v4/projects"
REQUEST_ID = "req_common_profile_spec"
PROFILE_ENDPOINT = "https://gateway.invalid"
# Entirely synthetic marker, not a real WireGuard secret.
VPN_MARKER = "synthetic-vpn-private-key-91c3"


class CommonErrorTests(TestCase):
    """Check serialization at the shared error model boundary."""

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_6caff375acf7531801a45ad0c112bf6c
    # @hldocs.label UT-COM-ERR-001
    def test_ut_com_err_001_common_error_json(self):
        """The common error model emits the canonical JSON envelope without a wrapper."""
        detail = ErrorDetail(code="INVALID_REQUEST", message="入力値が不正です")
        response = ErrorResponse(request_id=REQUEST_ID, error=detail)
        result = json.loads(response.model_dump_json())
        self.assertEqual(result, {
            "request_id": REQUEST_ID,
            "error": {"code": "INVALID_REQUEST", "message": "入力値が不正です"},
        })


class CommonDiagnosticTests(IsolatedAsyncioTestCase):
    """Use an implemented read operation to isolate JSON diagnostic logging."""

    def setUp(self):
        """Capture real public/private output and replace network I/O only."""
        self.enterContext(patch.dict(environ, {"NO_PROXY": "*", "no_proxy": "*"}))
        self.public_app = build_app("public_gateway")
        self.private_app = build_app("private_bridge")
        self.relays = []
        self.gitlab_calls = []
        self.output = DiagnosticOutput()
        root = logging.getLogger()
        old_level = root.level
        root.setLevel(logging.INFO)
        root.addHandler(self.output)
        self.addCleanup(root.setLevel, old_level)
        self.addCleanup(root.removeHandler, self.output)

        self.enterContext(patch.object(session, "request", side_effect=self.relay))
        transport = httpx.MockTransport(self.gitlab)
        self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request",
            side_effect=transport.handle_async_request,
        ))
        self.enterContext(patch.object(
            httpx.HTTPTransport, "handle_request", side_effect=self.gitlab,
        ))

    def gitlab(self, request):
        """Record the real private HTTP request and return synthetic project data."""
        self.gitlab_calls.append(request)
        if (request.method, request.url.path) == ("GET", GITLAB_PROJECTS):
            return httpx.Response(200, json=[{"id": 17, "name": "sample", "path": "sample"}])
        return httpx.Response(404, json={"message": "Unexpected synthetic request"})

    async def relay(self, request_id, method, path, query=None, body=None):
        """Deliver a WSS request via the actual forwarding client to the private app."""
        message = TunnelRequest(
            request_id=request_id, method=method, path=path, query=query or {}, body=body,
        )
        self.relays.append(message)
        with self.output.service("private"):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.private_app),
                base_url="http://bridge.invalid",
            ) as client:
                response = await forward_request(message.model_dump(), client, INTERNAL_KEY)
        return TunnelResponse.model_validate(response)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_579eaa1b4cda838e088bf303057e061c
    # @hldocs.label UT-COM-LOG-001
    async def test_ut_com_log_001_json_diagnostics(self):
        """Require JSON diagnostic records for an actual successful API request."""
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.public_app),
            base_url="http://gateway.invalid",
        ) as client:
            with self.output.service("public"):
                response = await client.get(
                    PG_PROJECTS, headers={"Authorization": f"Bearer {PUBLIC_KEY}"},
                )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["projects"][0]["id"], 17)
        request_id = response.json()["request_id"]
        self.assertEqual(response.headers["X-Request-ID"], request_id)
        self.assertEqual(len(self.relays), 1)
        self.assertEqual(self.relays[0].path, PB_PROJECTS)
        self.assertEqual(self.relays[0].request_id, request_id)
        self.assertEqual(len(self.gitlab_calls), 1)
        self.assertEqual(
            str(self.gitlab_calls[0].url).split("?", 1)[0], BASE + GITLAB_PROJECTS,
        )
        for service in ("public", "private"):
            with self.subTest(service=service):
                records = self.output.records(service, request_id)
                self.assertTrue(records, "No JSON diagnostic for the completed request")


def profile_sections(markdown):
    """Extract second-level Markdown sections, retaining the actual section contents."""
    sections = {}
    parts = re.split(r"(?m)^##[ \t]+(.+?)[ \t]*$", markdown)
    for name, content in zip(parts[1::2], parts[2::2], strict=True):
        if name in sections:
            raise AssertionError("Duplicate Operation Profile section")
        sections[name] = content.strip()
    return sections


class InitialOperationProfileTests(TestCase):
    """Validate content of one synthetic instance of the versioned Markdown template."""

    def setUp(self):
        """Read the actual template, substituting only its public endpoint and API key."""
        root = Path(__file__).resolve().parents[1]
        template = (root / "profiles/chatgpt/operation_profile.template.md").read_text(
            encoding="utf-8",
        )
        self.assertEqual(template.count("<API_KEY>"), 1, "Public key placeholder is missing")
        # The template uses the documented example HTTPS endpoint.
        self.assertEqual(template.count("https://gateway.example.com"), 1)
        self.profile = template.replace("https://gateway.example.com", PROFILE_ENDPOINT, 1)
        self.profile = self.profile.replace("<API_KEY>", PUBLIC_KEY, 1)
        self.sections = profile_sections(self.profile)

    def items(self, name):
        """Extract nonempty bullet-list entries from a required Markdown section."""
        self.assertIn(name, self.sections)
        return [
            match.group(1).strip()
            for match in re.finditer(r"(?m)^[ \t]*-[ \t]+(.+)$", self.sections[name])
            if match.group(1).strip()
        ]

    def assert_no_secret_field(self, pattern, explanation):
        """Detect a secret field declaration without echoing its possible value."""
        self.assertFalse(bool(re.search(pattern, self.profile)), explanation)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_bfa07f862b791f172f90218677608ddf
    # @hldocs.label UT-PROFILE-001
    def test_ut_profile_001_required_fields(self):
        """The Markdown endpoint, public Bearer key and allowed operations are present."""
        self.assertIn("Endpoint", self.sections)
        url = self.sections["Endpoint"]
        parsed = urlsplit(url)
        self.assertEqual(url, PROFILE_ENDPOINT)
        self.assertEqual(parsed.scheme, "https")
        self.assertTrue(parsed.hostname)
        self.assertIn("Authentication", self.sections)
        self.assertEqual(self.sections["Authentication"], f"Authorization: Bearer {PUBLIC_KEY}")
        allowed = self.items("Allowed Operations")
        self.assertTrue(allowed, "allowed_operations is empty")

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_82c3fd48fb58ccb0ccf13d561907ebff
    # @hldocs.label UT-PROFILE-002
    def test_ut_profile_002_no_gitlab_pat(self):
        """Neither the known synthetic PAT nor a GitLab credential field is exported."""
        self.assertFalse(PAT in self.profile, "Synthetic GitLab PAT is present")
        self.assert_no_secret_field(
            r"(?im)^[ \t]*(?:#{1,6}[ \t]+|[-*][ \t]+)?"
            r"(?:gitlab[ _-]*(?:personal[ _-]*access[ _-]*token|pat|token)"
            r"|private[ _-]*token)[ \t]*(?:[:=]|$)",
            "Operation Profile declares a GitLab credential",
        )
        self.assertFalse(bool(re.search(
            r"(?i)<(?:gitlab[ _-]*(?:pat|token|personal[ _-]*access[ _-]*token)"
            r"|private[ _-]*token)>", self.profile,
        )), "Operation Profile contains a GitLab credential placeholder")

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_ef18ea54d69f24f3518128c800fa2f83
    # @hldocs.label UT-PROFILE-003
    def test_ut_profile_003_no_vpn_private_key(self):
        """No known synthetic VPN secret or private-key field is included."""
        self.assertFalse(VPN_MARKER in self.profile, "Synthetic VPN private key is present")
        self.assert_no_secret_field(
            r"(?im)^[ \t]*(?:#{1,6}[ \t]+|[-*][ \t]+)?"
            r"(?:(?:vpn|wireguard|wg)[ _-]*)?private[ _-]*key[ \t]*(?:[:=]|$)",
            "Operation Profile declares a private key",
        )
        self.assertFalse(bool(re.search(
            r"(?i)-----BEGIN [A-Z ]*PRIVATE KEY-----|"
            r"<(?:(?:vpn|wireguard|wg)[ _-]*)?private[ _-]*key>", self.profile,
        )), "Operation Profile contains private-key data or placeholder")

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_4d2a591372b2c543b72b8ef932f68f99
    # @hldocs.label UT-PROFILE-004
    def test_ut_profile_004_forbidden_operations(self):
        """All currently specified prohibited operations must be explicit."""
        forbidden = set(self.items("Forbidden Operations"))
        required = {
            "branch delete", "protected branch update", "force push", "secret read",
            "CI/CD variable read", "runner operation", "project delete", "GitLab admin API",
        }
        self.assertEqual(required - forbidden, set(), "Forbidden operation list is incomplete")

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_fce82acfd73fdf7fc2d34ff1ab4359f2
    # @hldocs.label UT-PROFILE-005
    def test_ut_profile_005_allowlist_fields(self):
        """The project and file-path allowlists are represented by nonempty lists."""
        self.assertTrue(self.items("Allowed Projects"), "allowed_projects is empty")
        self.assertTrue(self.items("Allowed Paths"), "allowed_paths is empty")
