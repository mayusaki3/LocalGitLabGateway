"""File and Branch contract tests for the actual assembled ASGI applications.

External GitLab HTTP and the public WSS relay are the only mocked boundaries.
Credentials, repositories, references and file contents are synthetic.
"""

from base64 import b64encode
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import quote, unquote

import httpx
from fastapi.testclient import TestClient

from local_gitlab_gateway.common.tunnel_protocol import TunnelRequest, TunnelResponse
from local_gitlab_gateway.public_gateway.tunnel_endpoint import session

from repository_api_support import BASE, INTERNAL_KEY, PAT, PROJECT, PUBLIC_KEY, S, T, build_app

PB_REPOSITORY = "/internal/api/v1/projects/17/repository"
PG_REPOSITORY = "/api/v1/projects/17/repository"
GITLAB_REPOSITORY = PROJECT + "/repository"
GITLAB_BRANCHES = GITLAB_REPOSITORY + "/branches"
GITLAB_COMMITS = GITLAB_REPOSITORY + "/commits/"
GITLAB_FILES = GITLAB_REPOSITORY + "/files/"
REQUEST_ID = "req_file_branch_spec"
FILE = "README.md"
NESTED_FILE = "フォルダ/日本語.md"
CONTENT_S = "Content at S\n日本語\n"
CONTENT_T = "Changed content at T\n"
NESTED_CONTENT = "サブディレクトリの内容\n"


class GitLabFileBranchFixture:
    """Simulate GitLab metadata, commit resolution, file retrieval and branch listing."""

    def __init__(self):
        self.refs = {"develop": S, "branch": S, "release": T, "same": S, S: S, T: T}
        self.empty = False
        self.advance_branch = False
        self.calls = []
        self.resolutions = []
        self.file_calls = []

    def __call__(self, request):
        """Respond to GitLab API requests without opening any network connection."""
        assert request.method == "GET"
        assert str(request.url).startswith(BASE + "/")
        path = request.url.path
        self.calls.append(path)
        if path == PROJECT:
            return httpx.Response(200, json={
                "id": 17,
                "default_branch": None if self.empty else "develop",
                "empty_repo": self.empty,
            })
        if path == GITLAB_BRANCHES:
            branches = [] if self.empty else [{"name": "develop", "commit": {"id": S}}]
            return httpx.Response(200, json=branches, headers={"X-Next-Page": ""})
        if path.startswith(GITLAB_COMMITS):
            ref = path.removeprefix(GITLAB_COMMITS)
            sha = None if self.empty else self.refs.get(ref)
            self.resolutions.append((ref, sha))
            if sha is None:
                return httpx.Response(404, json={"message": "Commit Not Found"})
            # Simulate a concurrent update after resolving the branch tip.
            if self.advance_branch and ref == "branch":
                self.refs["branch"] = T
            return httpx.Response(200, json={"id": sha})
        if path.startswith(GITLAB_FILES):
            return self.file_response(request, path.removeprefix(GITLAB_FILES))
        raise AssertionError(f"Unexpected GitLab API call: {path}")

    def file_response(self, request, file_path):
        """Return content selected by ref and record the exact encoded path."""
        ref = request.url.params.get("ref")
        raw_path = request.url.raw_path.split(b"?", 1)[0]
        raw_file_path = raw_path.removeprefix(GITLAB_FILES.encode())
        self.file_calls.append((file_path, raw_file_path, ref))
        sha = None if self.empty else self.refs.get(ref)
        contents = {
            (S, FILE): CONTENT_S,
            (T, FILE): CONTENT_T,
            (S, NESTED_FILE): NESTED_CONTENT,
        }
        content = contents.get((sha, file_path))
        if content is None:
            return httpx.Response(404, json={"message": "File Not Found"})
        data = content.encode("utf-8")
        return httpx.Response(200, json={
            "file_name": file_path.rsplit("/", 1)[-1],
            "file_path": file_path,
            "size": len(data),
            "encoding": "base64",
            "content": b64encode(data).decode("ascii"),
            "ref": ref,
            "commit_id": sha,
            "last_commit_id": "c" * 40,
            "blob_id": "d" * 40,
        })


def file_body(request_id, file_path, ref, sha, content):
    """Construct the expected LGG File Get response, not the GitLab response."""
    return {
        "request_id": request_id,
        "file_path": file_path,
        "ref": ref,
        "commit_sha": sha,
        "content": content,
    }


class PrivateFileBranchTests(TestCase):
    """Verify the internal File Get and Branch List API contracts."""

    def setUp(self):
        """Load a fresh app and replace only the external HTTP transport."""
        self.gitlab = GitLabFileBranchFixture()
        app = build_app("private_bridge")
        transport = httpx.MockTransport(self.gitlab)
        self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request",
            side_effect=transport.handle_async_request,
        ))
        self.client = self.enterContext(TestClient(app, headers={
            "Authorization": f"Bearer {INTERNAL_KEY}",
            "X-Request-ID": REQUEST_ID,
        }))

    def file(self, file_path=FILE, **query):
        """Send a canonical internal file request with path segments preserved."""
        return self.client.get(
            f"{PB_REPOSITORY}/files/{quote(file_path, safe='/')}", params=query,
        )

    def file_success(self, response, file_path, ref, sha, content):
        """Check exact public-facing fields and the SHA used at the GitLab boundary."""
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), file_body(REQUEST_ID, file_path, ref, sha, content))
        self.assertEqual(response.headers["X-Request-ID"], REQUEST_ID)
        self.assertEqual(len(self.gitlab.file_calls), 1)
        actual_path, raw_path, actual_ref = self.gitlab.file_calls[0]
        self.assertEqual(actual_path, file_path)
        self.assertEqual(actual_ref, sha)
        # Percent-escape hex letter case is immaterial; decoded file_path must match exactly.
        self.assertEqual(raw_path.lower(), quote(file_path, safe="").encode().lower())
        self.assertNotIn(PAT, response.text)

    def not_found(self, response):
        """A missing object is a canonical 404 error, never an empty success."""
        self.assertEqual(response.status_code, 404, response.text)
        body = response.json()
        self.assertEqual(set(body), {"request_id", "error"})
        self.assertEqual(body["request_id"], REQUEST_ID)
        self.assertEqual(response.headers["X-Request-ID"], REQUEST_ID)
        self.assertIsInstance(body["error"]["code"], str)
        self.assertIsInstance(body["error"]["message"], str)
        self.assertNotIn(PAT, response.text)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_4d91cec3c04dee24146afac2fe7cc045
    # @hldocs.label FILE-PB-UT-SPEC-001
    def test_file_001_default_branch(self):
        """Omitted ref uses the actual default branch and returns its resolved commit."""
        response = self.file()
        self.file_success(response, FILE, "develop", S, CONTENT_S)
        self.assertIn(PROJECT, self.gitlab.calls)
        self.assertIn(("develop", S), self.gitlab.resolutions)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_8738119c663a84a5a461076af14272b7
    # @hldocs.label FILE-PB-UT-SPEC-002
    def test_file_002_branch_tag_commit_refs(self):
        """Branch, tag and SHA references all pin retrieval to the corresponding commit."""
        for ref, sha, content in (
            ("branch", S, CONTENT_S),
            ("release", T, CONTENT_T),
            (T, T, CONTENT_T),
        ):
            with self.subTest(ref=ref):
                self.gitlab.file_calls.clear()
                self.gitlab.resolutions.clear()
                self.file_success(self.file(ref=ref), FILE, ref, sha, content)
                if ref != sha:
                    self.assertIn((ref, sha), self.gitlab.resolutions)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_94157fa6ff535ff1957950169981ff84
    # @hldocs.label FILE-PB-UT-SPEC-003
    def test_file_003_same_name_branch_and_tag(self):
        """Trust the GitLab-selected commit; do not compare branch and tag independently."""
        self.file_success(self.file(ref="same"), FILE, "same", S, CONTENT_S)
        self.assertIn(("same", S), self.gitlab.resolutions)
        self.assertFalse(any(
            "/branches" in path or "/tags" in path for path in self.gitlab.calls
        ))

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_30faf0e0d555280754629338847de1b0
    # @hldocs.label FILE-PB-UT-SPEC-004
    def test_file_004_branch_advances_after_resolution(self):
        """A concurrent tip update must not change the commit whose content is returned."""
        self.gitlab.advance_branch = True
        response = self.file(ref="branch")
        self.file_success(response, FILE, "branch", S, CONTENT_S)
        self.assertIn(("branch", S), self.gitlab.resolutions)
        self.assertEqual(self.gitlab.refs["branch"], T)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_8ca67129f047d32caeaffa190d1014df
    # @hldocs.label FILE-PB-UT-SPEC-005
    def test_file_005_missing_ref_file_and_empty_repository(self):
        """Missing refs, missing files and empty repositories are all canonical 404s."""
        cases = (
            (False, FILE, {"ref": "missing"}),
            (False, "missing.md", {"ref": S}),
            (True, FILE, {}),
        )
        for empty, file_path, query in cases:
            with self.subTest(empty=empty, file_path=file_path, query=query):
                self.gitlab.empty = empty
                self.gitlab.calls.clear()
                self.gitlab.file_calls.clear()
                self.gitlab.resolutions.clear()
                self.not_found(self.file(file_path, **query))
                self.assertTrue(self.gitlab.calls, "The missing object must be checked in GitLab")

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_7b8005c9ddacaced4a019433055af27a
    # @hldocs.label FILE-PB-UT-SPEC-006
    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_a8d49ead352d2ac5df9ae6aa0d1de0dc
    # @hldocs.label UT-PB-MAP-003
    def test_file_006_encoded_nested_unicode_path(self):
        """Slashes and non-ASCII characters are percent-encoded as one GitLab path segment."""
        response = self.file(NESTED_FILE, ref="branch")
        self.file_success(response, NESTED_FILE, "branch", S, NESTED_CONTENT)
        self.assertIn(("branch", S), self.gitlab.resolutions)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_0aedf2c9fcac78a0d6b158573762a7e8
    # @hldocs.label BRANCH-PB-UT-SPEC-001
    def test_branch_001_empty_repository(self):
        """A repository with no commits has a successful, empty branch list."""
        self.gitlab.empty = True
        response = self.client.get(PB_REPOSITORY + "/branches")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"request_id": REQUEST_ID, "branches": []})
        self.assertEqual(response.headers["X-Request-ID"], REQUEST_ID)
        # A metadata-based short circuit and an explicit empty GitLab list are both valid.
        self.assertTrue(PROJECT in self.gitlab.calls or GITLAB_BRANCHES in self.gitlab.calls)


class PublicFileBranchTests(TestCase):
    """Verify that the public API relays file and branch responses over the tunnel."""

    def setUp(self):
        """Stub WSS replies and block direct HTTP calls from the public service."""
        self.calls = []
        self.reply_status = 200
        self.reply = {}

        async def relay(request_id, method, path, query=None, body=None):
            message = TunnelRequest(
                request_id=request_id, method=method, path=path, query=query or {}, body=body,
            )
            self.calls.append(message)
            return TunnelResponse(
                request_id=request_id, status_code=self.reply_status,
                body={"request_id": request_id, **self.reply},
            )

        def reject_direct_http(*args, **kwargs):
            raise AssertionError("Public API must relay via WSS, not direct HTTP")

        app = build_app("public_gateway")
        self.enterContext(patch.object(session, "request", side_effect=relay))
        self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request", side_effect=reject_direct_http,
        ))
        self.client = self.enterContext(TestClient(app, headers={
            "Authorization": f"Bearer {PUBLIC_KEY}",
        }))

    def forwarded(self, response, path, query):
        """Check status, exact body, request ID and one correct canonical relay request."""
        self.assertEqual(response.status_code, self.reply_status, response.text)
        self.assertEqual(len(self.calls), 1)
        message = self.calls[0]
        self.assertEqual(message.method, "GET")
        self.assertEqual(unquote(message.path), path)
        self.assertIsNone(message.body)
        self.assertEqual(message.request_id, response.headers["X-Request-ID"])
        self.assertEqual(response.json(), {"request_id": message.request_id, **self.reply})
        if "ref" in query:
            self.assertEqual(message.query.get("ref"), query["ref"])
        else:
            self.assertIsNone(message.query.get("ref"))
        for secret in (PAT, INTERNAL_KEY, PUBLIC_KEY):
            self.assertNotIn(secret, response.text)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_b9317928a911eb185c1852cf2f3213b9
    # @hldocs.label FILE-PG-UT-SPEC-001
    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_4e9036beeeb2760701cdadae0f0a246a
    # @hldocs.label UT-PG-API-004
    def test_file_001_relay_success_and_not_found(self):
        """Omitted/explicit ref results and a canonical 404 are relayed unchanged."""
        file_path = "docs/README.md"
        for query, ref, sha, content in (
            ({}, "develop", S, CONTENT_S),
            ({"ref": "release"}, "release", T, CONTENT_T),
        ):
            with self.subTest(query=query):
                self.calls.clear()
                self.reply_status = 200
                self.reply = file_body(REQUEST_ID, file_path, ref, sha, content)
                del self.reply["request_id"]
                response = self.client.get(f"{PG_REPOSITORY}/files/{file_path}", params=query)
                self.forwarded(response, f"{PB_REPOSITORY}/files/{file_path}", query)
        with self.subTest(ref="missing"):
            self.calls.clear()
            self.reply_status = 404
            self.reply = {"error": {"code": "NOT_FOUND", "message": "File or ref not found"}}
            query = {"ref": "missing"}
            response = self.client.get(f"{PG_REPOSITORY}/files/{file_path}", params=query)
            self.forwarded(response, f"{PB_REPOSITORY}/files/{file_path}", query)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_14bb125de18caa529c002efad1558d10
    # @hldocs.label BRANCH-PG-UT-SPEC-001
    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_7b8587f004d52dbc81ac716a9b22c3c1
    # @hldocs.label UT-PG-API-003
    def test_branch_001_relay_empty_list(self):
        """Forward both populated and successful empty branch lists."""
        for branches in ([{"name": "develop"}], []):
            with self.subTest(branches=branches):
                self.calls.clear()
                self.reply = {"branches": branches}
                response = self.client.get(PG_REPOSITORY + "/branches")
                self.forwarded(response, PB_REPOSITORY + "/branches", {})
