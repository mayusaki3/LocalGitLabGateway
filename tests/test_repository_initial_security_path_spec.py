"""Initial API policy, private response security and registered-route tests.

All requests use the assembled ASGI apps, with WSS relay and external HTTP
boundaries replaced by synthetic test doubles. No real GitLab is contacted.
Forbidden operation paths are negative probes, not supported API definitions.
"""

from os import environ
from unittest import TestCase
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from local_gitlab_gateway.common.tunnel_protocol import TunnelResponse
from local_gitlab_gateway.public_gateway.tunnel_endpoint import session

from repository_api_support import BASE, INTERNAL_KEY, PAT, PUBLIC_KEY, build_app

PG_PROJECTS = "/api/v1/projects"
PB_PROJECTS = "/internal/api/v1/projects"
PG = PG_PROJECTS + "/17"
GITLAB_PROJECTS = "/api/v4/projects"
REQUEST_ID = "req_initial_security_spec"
ERROR_DETAIL = "synthetic-upstream-internal-detail-3a91"
SECRET_VALUE = "synthetic-private-field-cc1e"


class PublicDenyTests(TestCase):
    """Prove that prohibited operations cannot leave the public gateway."""

    def setUp(self):
        """Configure a working authorized read and record every outbound attempt."""
        self.enterContext(patch.dict(environ, {"NO_PROXY": "*", "no_proxy": "*"}))
        self.relays = []
        self.http_calls = []
        app = build_app("public_gateway")
        self.client = self.enterContext(TestClient(app, headers={
            "Authorization": f"Bearer {PUBLIC_KEY}",
        }))
        self.enterContext(patch.object(session, "request", side_effect=self.relay))
        transport = httpx.MockTransport(self.direct_http)
        self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request",
            side_effect=transport.handle_async_request,
        ))
        self.enterContext(patch.object(
            httpx.HTTPTransport, "handle_request", side_effect=self.direct_http,
        ))

    async def relay(self, request_id, method, path, query=None, body=None):
        """Record even unintended relay attempts; return only synthetic data."""
        self.relays.append((request_id, method, path, query, body))
        return TunnelResponse(
            request_id=request_id, status_code=200,
            body={"request_id": request_id, "projects": [{"id": 17}]},
        )

    def direct_http(self, request):
        """Record direct HTTP attempts without using the network."""
        self.http_calls.append(request)
        return httpx.Response(200, json={"request_id": REQUEST_ID, "projects": []})

    def assert_denied(self, method, path, body=None):
        """Establish an allowed control, then reject before any outbound attempt."""
        control = self.client.get(PG_PROJECTS)
        self.assertEqual(control.status_code, 200, control.text)
        self.assertEqual(control.json()["projects"], [{"id": 17}])
        self.assertEqual(len(self.relays), 1)
        self.assertEqual(self.relays[0][1:3], ("GET", PB_PROJECTS))
        self.assertEqual(self.http_calls, [])
        self.relays.clear()
        self.http_calls.clear()

        kwargs = {"json": body} if body is not None else {}
        response = self.client.request(method, path, follow_redirects=False, **kwargs)
        self.assertEqual(self.relays, [], "Prohibited request reached the WSS boundary")
        self.assertEqual(self.http_calls, [], "Prohibited request reached the HTTP boundary")
        self.assertEqual(response.status_code, 403, response.text)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_5baee229ebee0d7b3352be4608ee8240
    # @hldocs.label UT-PG-DENY-001
    def test_ut_pg_deny_001_branch_delete(self):
        """Reject a representative branch deletion request."""
        self.assert_denied("DELETE", PG + "/repository/branches/test-branch")

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_b23273c0887812f0b501e143a647b29f
    # @hldocs.label UT-PG-DENY-002
    def test_ut_pg_deny_002_project_delete(self):
        """Reject deletion of a synthetic project."""
        self.assert_denied("DELETE", PG)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_1afd35fa632e55f25398702fd5cdc329
    # @hldocs.label UT-PG-DENY-003
    def test_ut_pg_deny_003_force_push(self):
        """Reject a representative force-push operation; no such API is permitted."""
        self.assert_denied("POST", PG + "/repository/force-push", {"branch": "test-branch"})

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_ba0f03bd4b3413272fa06ce77105f7f2
    # @hldocs.label UT-PG-DENY-004
    def test_ut_pg_deny_004_ci_variables(self):
        """Reject reading a project's CI/CD variables."""
        self.assert_denied("GET", PG + "/variables")

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_ad8c00a645ef6f07ad16d47cfacb7d2f
    # @hldocs.label UT-PG-DENY-005
    def test_ut_pg_deny_005_secret_read(self):
        """Reject a representative secret-management read operation."""
        self.assert_denied("GET", PG + "/secrets")

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_0b62a32359f2868bf8f9675349159627
    # @hldocs.label UT-PG-DENY-006
    def test_ut_pg_deny_006_admin_api(self):
        """Reject a representative GitLab administrative API request."""
        self.assert_denied("GET", "/api/v1/admin/users")


class PrivateResponseSecurityTests(TestCase):
    """Exercise response filtering against deliberately sensitive upstream data."""

    def setUp(self):
        """Load the real bridge and inject an isolated synthetic GitLab response."""
        self.enterContext(patch.dict(environ, {"NO_PROXY": "*", "no_proxy": "*"}))
        self.calls = []
        self.gitlab_status = 200
        self.gitlab_body = [{
            "id": 17, "name": "sample", "path": "sample",
            "access_token": PAT, "internal_detail": SECRET_VALUE,
        }]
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
            "Authorization": f"Bearer {INTERNAL_KEY}", "X-Request-ID": REQUEST_ID,
        }))

    def gitlab(self, request):
        """Record the request and return the selected synthetic upstream payload."""
        self.calls.append(request)
        if (request.method, request.url.path) == ("GET", GITLAB_PROJECTS):
            return httpx.Response(self.gitlab_status, json=self.gitlab_body)
        return httpx.Response(404, json={"message": "Unexpected synthetic call"})

    def request_projects(self):
        """Ensure that the real private API reached the intended upstream operation."""
        response = self.client.get(PB_PROJECTS)
        self.assertEqual(len(self.calls), 1)
        request = self.calls[0]
        self.assertEqual(request.method, "GET")
        self.assertEqual(str(request.url).split("?", 1)[0], BASE + GITLAB_PROJECTS)
        self.assertEqual(response.headers["X-Request-ID"], REQUEST_ID)
        return response

    def assert_no_sensitive_response(self, response, *markers):
        """Require synthetic sensitive values to be absent from body and headers."""
        output = response.text + "\n" + str(dict(response.headers))
        for marker in (PAT, *markers):
            self.assertNotIn(marker, output)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_7aaa03d812b8c71983fd2640dc48ad75
    # @hldocs.label UT-PB-SEC-001
    def test_ut_pb_sec_001_token_not_exposed(self):
        """A successful upstream response containing the PAT must not disclose it."""
        response = self.request_projects()
        self.assertEqual(response.status_code, 200, response.text)
        self.assert_no_sensitive_response(response, SECRET_VALUE)
        self.assertEqual(response.json()["request_id"], REQUEST_ID)
        projects = response.json()["projects"]
        self.assertIsInstance(projects, list)
        self.assertEqual(
            [{key: project[key] for key in ("id", "name", "path")} for project in projects],
            [{"id": 17, "name": "sample", "path": "sample"}],
        )

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_806e9a71c49a3f8d8b002bdc11cf52b5
    # @hldocs.label UT-PB-SEC-004
    def test_ut_pb_sec_004_minimized_error(self):
        """An upstream failure must expose only the normalized, safe error envelope."""
        self.gitlab_status = 500
        self.gitlab_body = {
            "message": f"{PAT} {ERROR_DETAIL}",
            "debug": {"secret": SECRET_VALUE, "trace": ERROR_DETAIL},
        }
        response = self.request_projects()
        self.assertEqual(response.status_code, 502, response.text)
        self.assert_no_sensitive_response(response, SECRET_VALUE, ERROR_DETAIL)
        body = response.json()
        self.assertEqual(set(body), {"request_id", "error"})
        self.assertEqual(body["request_id"], REQUEST_ID)
        self.assertIsInstance(body["error"], dict)
        self.assertEqual(set(body["error"]), {"code", "message"})
        for field in ("code", "message"):
            self.assertIsInstance(body["error"][field], str)
            self.assertTrue(body["error"][field])


def registered_http_routes(app):
    """Read canonical parameter templates from the assembled app's route schema.

    FastAPI may retain included routers as wrappers instead of flattening them
    into app.routes. OpenAPI resolves the included routes and path converters.
    """
    methods = {"get", "post", "put", "delete", "patch", "head", "options", "trace"}
    return {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
        if method in methods
    }


class ApiPathTests(TestCase):
    """Check positive route registration, independently of handler behavior."""

    def setUp(self):
        """Load actual apps; route-table inspection does not execute handlers."""
        self.public_routes = registered_http_routes(build_app("public_gateway"))
        self.private_routes = registered_http_routes(build_app("private_bridge"))

    def assert_registered(self, routes, expected):
        """Report each missing method/path pair as its own subcase."""
        for method, path in expected:
            with self.subTest(method=method, path=path):
                self.assertIn((method, path), routes)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_e17aefea31f22599474da88c61eab86f
    # @hldocs.label UT-PG-PATH-001
    def test_ut_pg_path_001_projects(self):
        """The public project-list GET route is registered."""
        self.assert_registered(self.public_routes, [("GET", PG_PROJECTS)])

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_d3def17299d7dbcd1cf6ce03ea56958f
    # @hldocs.label UT-PG-PATH-002
    def test_ut_pg_path_002_branches(self):
        """The public branch-list GET route is registered at the repository path."""
        self.assert_registered(self.public_routes, [
            ("GET", PG_PROJECTS + "/{project_id}/repository/branches"),
        ])

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_cf282336ad11feb25d17372488935af9
    # @hldocs.label UT-PG-PATH-003
    def test_ut_pg_path_003_file_get(self):
        """The public file GET route is registered."""
        self.assert_registered(self.public_routes, [
            ("GET", PG_PROJECTS + "/{project_id}/repository/files/{file_path}"),
        ])

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_9921117a9f6d911049402fe81105d730
    # @hldocs.label UT-PG-PATH-004
    def test_ut_pg_path_004_file_write(self):
        """Both POST and PUT are registered at the canonical file path."""
        path = PG_PROJECTS + "/{project_id}/repository/files/{file_path}"
        self.assert_registered(self.public_routes, [("POST", path), ("PUT", path)])

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_d3b95e54eaa976e1a475bfb70a053016
    # @hldocs.label UT-PG-PATH-005
    def test_ut_pg_path_005_merge_issue(self):
        """Both MR and issue POST paths are registered."""
        self.assert_registered(self.public_routes, [
            ("POST", PG_PROJECTS + "/{project_id}/merge-requests"),
            ("POST", PG_PROJECTS + "/{project_id}/issues"),
        ])

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_499b7d0bd29ae254fef82e2503d6154c
    # @hldocs.label UT-PB-PATH-001
    def test_ut_pb_path_001_internal_routes(self):
        """Every canonical internal HTTP method/path pair is registered."""
        project = PB_PROJECTS + "/{project_id}"
        file = project + "/repository/files/{file_path}"
        self.assert_registered(self.private_routes, [
            ("GET", "/internal/health"),
            ("GET", PB_PROJECTS),
            ("GET", project + "/repository/branches"),
            ("GET", project + "/repository/tree"),
            ("GET", file),
            ("POST", file),
            ("PUT", file),
            ("POST", project + "/merge-requests"),
            ("POST", project + "/issues"),
        ])
