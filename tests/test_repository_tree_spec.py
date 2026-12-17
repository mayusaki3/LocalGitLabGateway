"""Repository Tree contract tests against the assembled ASGI applications.

Only the external GitLab HTTP transport and public WSS relay are replaced.
The fixtures use synthetic credentials and never connect to a live GitLab.
"""

from importlib.util import find_spec, module_from_spec
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import unquote

import httpx
from fastapi.testclient import TestClient

from local_gitlab_gateway.common import config
from local_gitlab_gateway.common.tunnel_protocol import TunnelResponse
from local_gitlab_gateway.public_gateway.tunnel_endpoint import session

S = "a" * 40
T = "b" * 40
PROJECT = "/api/v4/projects/17"
GITLAB_TREE = PROJECT + "/repository/tree"
PB_TREE = "/internal/api/v1/projects/17/repository/tree"
PG_TREE = "/api/v1/projects/17/repository/tree"
REQUEST_ID = "req_tree_spec"
INTERNAL_KEY = "test-internal-key"
PUBLIC_KEY = "test-public-key"
PAT = "test-gitlab-pat"
BASE = "https://gitlab.invalid"
ENTRY_KEYS = {"id", "name", "path", "type", "mode"}


def entry(name, directory="", kind="blob", mode="100644"):
    """Build a GitLab tree entry with its unmodified values."""
    return {
        "id": name.encode().hex().ljust(40, "0")[:40],
        "name": name,
        "path": f"{directory}/{name}" if directory else name,
        "type": kind,
        "mode": mode,
    }


def tree_body(request_id, entries, *, sha=S, path="", page=1, per_page=20, next_page=None):
    """Expected normalized response, independent of the implementation."""
    return {
        "request_id": request_id,
        "project_id": 17,
        "commit_sha": sha,
        "path": path,
        "page": page,
        "per_page": per_page,
        "has_next": next_page is not None,
        "next_page": next_page,
        "entries": entries,
    }


def build_app(component):
    """Load the actual service entrypoint with isolated synthetic configuration."""
    if component == "private_bridge":
        loader = "load_private_bridge_config"
        settings = {
            "security": {"internal_api_key": INTERNAL_KEY},
            "gitlab": {"base_url": BASE, "personal_access_token": PAT, "verify_tls": True},
        }
    else:
        loader = "load_public_gateway_config"
        settings = {
            "security": {"api_key": PUBLIC_KEY},
            "private_bridge": {
                "base_url": "http://bridge.invalid",
                "internal_api_key": INTERNAL_KEY,
            },
            "tunnel": {"token": "test-tunnel-token"},
        }
    spec = find_spec(f"local_gitlab_gateway.{component}.main")
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    with patch.object(config, loader, return_value=settings):
        spec.loader.exec_module(module)
    return module.app


class GitLabFixture:
    """Model GitLab metadata, ref resolution and individual tree page responses."""

    def __init__(self):
        self.refs = {"develop": S, "branch": S, "release": S, "same": T, S: S, T: T}
        self.empty = False
        self.calls = []
        self.trees = []
        self.pages = {1: ([entry("README.md")], {"X-Next-Page": ""})}
        self.missing_paths = {"missing", "README.md"}

    def __call__(self, request):
        """Record each request; unexpected API calls fail instead of using the network."""
        assert request.method == "GET"
        assert str(request.url).startswith(BASE + "/")
        path = unquote(request.url.path)
        self.calls.append(path)
        if path == PROJECT:
            return httpx.Response(200, json={
                "id": 17, "default_branch": None if self.empty else "develop",
                "empty_repo": self.empty,
            })
        if path == PROJECT + "/repository/branches" and self.empty:
            return httpx.Response(200, json=[])
        commit_prefix = PROJECT + "/repository/commits/"
        if path.startswith(commit_prefix):
            ref = path.removeprefix(commit_prefix)
            sha = None if self.empty else self.refs.get(ref)
            if sha is None:
                return httpx.Response(404, json={"message": "Commit Not Found"})
            return httpx.Response(200, json={"id": sha})
        if path == GITLAB_TREE:
            query = dict(request.url.params)
            self.trees.append(query)
            if self.empty or query.get("path", "") in self.missing_paths:
                return httpx.Response(404, json={"message": "Tree Not Found"})
            number = int(query.get("page", "1"))
            result = self.pages.get(number, ([], {"X-Next-Page": ""}))
            if isinstance(result, Exception):
                raise result
            if isinstance(result, int):
                return httpx.Response(result, json={"message": "GitLab error"})
            entries, headers = result
            if query.get("recursive") == "true":
                entries = entries + [entry("nested.md", "docs/child")]
            return httpx.Response(200, json=entries, headers=headers)
        raise AssertionError(f"Unexpected GitLab API call: {path}")


class PrivateTreeTests(TestCase):
    """Private Bridge contract; ref resolution and page selection are observable."""

    def setUp(self):
        self.gitlab = GitLabFixture()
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

    def get(self, **params):
        """Call the canonical private route using the existing authentication middleware."""
        return self.client.get(PB_TREE, params=params)

    def success(self, response, entries, **expected):
        """Verify every normalized response field and its required JSON type."""
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body, tree_body(REQUEST_ID, entries, **expected))
        self.assertEqual(response.headers["X-Request-ID"], REQUEST_ID)
        self.assertIs(type(body["project_id"]), int)
        self.assertIs(type(body["page"]), int)
        self.assertIs(type(body["per_page"]), int)
        self.assertIs(type(body["has_next"]), bool)
        self.assertIs(type(body["entries"]), list)
        if body["next_page"] is not None:
            self.assertIs(type(body["next_page"]), int)
        return body

    def error(self, response, status):
        """Verify canonical errors are not disguised as successful empty results."""
        self.assertEqual(response.status_code, status, response.text)
        body = response.json()
        self.assertEqual(set(body), {"request_id", "error"})
        self.assertEqual(body["request_id"], REQUEST_ID)
        self.assertIsInstance(body["error"]["code"], str)
        self.assertIsInstance(body["error"]["message"], str)
        self.assertNotIn(PAT, response.text)

    def tree_call(self, *, sha=S, path="", page=1, per_page=20, index=0):
        """Check the effective GitLab query, including the resolved immutable SHA."""
        query = self.gitlab.trees[index]
        self.assertEqual(query.get("ref"), sha)
        self.assertEqual(query.get("path", ""), path)
        self.assertEqual(query.get("page"), str(page))
        self.assertEqual(query.get("per_page"), str(per_page))
        self.assertIn(query.get("recursive"), (None, "false", "0"))

    def no_extra_tree_calls(self, count=1):
        """Check that no additional page or directory was fetched."""
        self.assertEqual(len(self.gitlab.trees), count)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_05e0adbf9719f9f163a64b63c45dd954
    # @hldocs.label TREE-PB-UT-SPEC-001
    def test_001_default_values(self):
        """Omitted ref resolves develop, not a hard-coded main."""
        self.success(self.get(), [entry("README.md")])
        self.tree_call()
        self.no_extra_tree_calls()
        self.assertIn(PROJECT, self.gitlab.calls)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_964a1c575b6556c053ed1d6958e3e022
    # @hldocs.label TREE-PB-UT-SPEC-002
    def test_002_empty_path(self):
        """Explicit empty path is the root."""
        self.success(self.get(path=""), [entry("README.md")])
        self.tree_call()
        self.no_extra_tree_calls()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_2d7b8c8ea6414782c3fd312ddc75cee2
    # @hldocs.label TREE-PB-UT-SPEC-003
    def test_003_nonrecursive(self):
        """Only direct children are returned; no recursive or child requests."""
        entries = [entry("child", "docs", "tree", "040000"), entry("z.md", "docs")]
        self.gitlab.pages[1] = entries, {"X-Next-Page": ""}
        self.success(self.get(path="docs"), entries, path="docs")
        self.tree_call(path="docs")
        self.no_extra_tree_calls()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_710ab8e81f1f890e3796f1959fc6c837
    # @hldocs.label TREE-PB-UT-SPEC-004
    def test_004_branch_ref(self):
        """A branch reference is resolved and the tree uses its SHA."""
        self.success(self.get(ref="branch"), [entry("README.md")])
        self.tree_call()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_9b2efe0f17bc58a6a62d81015f5deda2
    # @hldocs.label TREE-PB-UT-SPEC-005
    def test_005_tag_ref(self):
        """A tag reference is resolved and the tree uses its SHA."""
        self.success(self.get(ref="release"), [entry("README.md")])
        self.tree_call()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_3a2d6318a993dd9cf4017e8c1c3c9c93
    # @hldocs.label TREE-PB-UT-SPEC-006
    def test_006_commit_ref(self):
        """An existing SHA can be requested directly."""
        self.success(self.get(ref=S), [entry("README.md")])
        self.tree_call()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_a17cc17cf8ba8fb999630b87c4ff8459
    # @hldocs.label TREE-PB-UT-SPEC-007
    def test_007_same_name_ref(self):
        """Accept GitLab's selected SHA without independently ranking branch and tag."""
        self.success(self.get(ref="same"), [entry("README.md")], sha=T)
        self.tree_call(sha=T)
        self.assertFalse(any("/branches" in path or "/tags" in path for path in self.gitlab.calls))

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_dfb3b18eee1f793b47688a91b7287ca0
    # @hldocs.label TREE-PB-UT-SPEC-008
    def test_008_missing_ref(self):
        """An unresolved reference is not a successful empty tree."""
        self.error(self.get(ref="missing"), 404)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_989eaf6151b45bf76ba614d5161c1fac
    # @hldocs.label TREE-PB-UT-SPEC-009
    def test_009_removed_commit(self):
        """A vanished SHA on a subsequent page is not replaced with the branch tip."""
        del self.gitlab.refs[S]
        self.gitlab.pages[2] = 404
        self.error(self.get(ref=S, page=2), 404)
        self.assertTrue(all(query.get("ref") == S for query in self.gitlab.trees))
        self.assertNotIn(PROJECT + "/repository/commits/develop", self.gitlab.calls)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_a3ca3d55f7e98279090a0ecad5b00832
    # @hldocs.label TREE-PB-UT-SPEC-010
    def test_010_missing_directory(self):
        """A nonexistent directory returns 404."""
        self.error(self.get(ref=S, path="missing"), 404)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_c2c02fc1d531f9aeb539dbdfb74dc118
    # @hldocs.label TREE-PB-UT-SPEC-011
    def test_011_file_as_directory(self):
        """A regular file is not a valid directory path."""
        self.error(self.get(ref=S, path="README.md"), 404)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_f205f035c6594447b4c2be9d3aa78d67
    # @hldocs.label TREE-PB-UT-SPEC-012
    def test_012_page_out_of_range(self):
        """Zero and negative pages are rejected before GitLab tree acquisition."""
        for value in (0, -1):
            with self.subTest(page=value):
                self.error(self.get(page=value), 400)
                self.no_extra_tree_calls(0)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_349155962df1204f625f5c698bc69fd4
    # @hldocs.label TREE-PB-UT-SPEC-013
    def test_013_per_page_out_of_range(self):
        """Both lower and upper per_page limits are enforced."""
        for value in (0, -1, 101):
            with self.subTest(per_page=value):
                self.error(self.get(per_page=value), 400)
                self.no_extra_tree_calls(0)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_f5188805d701e811e33b774015246e4b
    # @hldocs.label TREE-PB-UT-SPEC-014
    def test_014_non_integer(self):
        """Neither a string nor a fraction is a valid pagination integer."""
        for field in ("page", "per_page"):
            for value in ("abc", "1.5"):
                with self.subTest(field=field, value=value):
                    self.error(self.get(**{field: value}), 400)
                    self.no_extra_tree_calls(0)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_d14a5356f1d70d825d547cf6a9392bab
    # @hldocs.label TREE-PB-UT-SPEC-015
    def test_015_valid_boundaries(self):
        """The per_page limits 1 and 100 are valid and forwarded."""
        for limit in (1, 100):
            with self.subTest(per_page=limit):
                self.gitlab.trees.clear()
                body = self.success(self.get(page=1, per_page=limit), [entry("README.md")],
                                    per_page=limit)
                self.assertLessEqual(len(body["entries"]), limit)
                self.tree_call(per_page=limit)
                self.no_extra_tree_calls()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_cffc0dead0e4b9adad5c17c8b29dcabd
    # @hldocs.label TREE-PB-UT-SPEC-016
    def test_016_order_and_fields(self):
        """Preserve GitLab order and the five fields, stripping extra metadata."""
        raw = [{**entry("z.md"), "size": 7}, {**entry("a.md"), "content": "not returned"}]
        self.gitlab.pages[1] = raw, {"X-Next-Page": ""}
        expected = [{key: item[key] for key in ENTRY_KEYS} for item in raw]
        self.success(self.get(), expected)
        self.no_extra_tree_calls()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_e0a1741d90890009c2a665462eba561b
    # @hldocs.label TREE-PB-UT-SPEC-017
    def test_017_special_and_unknown_entries(self):
        """Special and unknown types are preserved with no dereference calls."""
        entries = [
            entry("file"), entry("dir", kind="tree", mode="040000"),
            entry("link", mode="120000"), entry("submodule", kind="commit", mode="160000"),
            entry("unknown", kind="future", mode="999999"),
        ]
        self.gitlab.pages[1] = entries, {"X-Next-Page": ""}
        self.success(self.get(), entries)
        self.no_extra_tree_calls()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_901bbe7373087409a0b88d59224465f6
    # @hldocs.label TREE-PB-UT-SPEC-018
    def test_018_explicit_next(self):
        """Use trusted next-page metadata without a probe."""
        entries = [entry("first")]
        self.gitlab.pages[1] = entries, {"X-Next-Page": "2"}
        self.success(self.get(per_page=1), entries, per_page=1, next_page=2)
        self.no_extra_tree_calls()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_f23ce533cb7413239e51a632047c306e
    # @hldocs.label TREE-PB-UT-SPEC-019
    def test_019_explicit_last(self):
        """A full final page with explicit metadata does not trigger a probe."""
        entries = [entry("last")]
        self.gitlab.pages[1] = entries, {"X-Next-Page": ""}
        self.success(self.get(per_page=1), entries, per_page=1)
        self.no_extra_tree_calls()

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_4f1c0784812be33170a2005a98f5dfcd
    # @hldocs.label TREE-PB-UT-SPEC-020
    def test_020_short_page_without_metadata(self):
        """A short page without metadata is final; test zero and nonzero length."""
        for entries in ([], [entry("one")]):
            with self.subTest(entries=entries):
                self.gitlab.trees.clear()
                self.gitlab.pages[1] = entries, {}
                self.success(self.get(per_page=2), entries, per_page=2)
                self.no_extra_tree_calls()

    def probe(self, next_result, next_page):
        """Check one probe with immutable SHA, path, page size and next offset."""
        entries = [entry("current", "docs")]
        self.gitlab.pages = {2: (entries, {}), 3: next_result}
        self.success(self.get(ref="branch", path="docs", page=2, per_page=1), entries,
                     path="docs", page=2, per_page=1, next_page=next_page)
        self.no_extra_tree_calls(2)
        self.tree_call(path="docs", page=2, per_page=1)
        self.tree_call(path="docs", page=3, per_page=1, index=1)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_0d1cf22caf25438ec97d5333c52bffb2
    # @hldocs.label TREE-PB-UT-SPEC-021
    def test_021_probe_empty(self):
        """An empty probe means there is no next page."""
        self.probe(([], {}), None)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_652286d30923d2f62d789ef3ab128516
    # @hldocs.label TREE-PB-UT-SPEC-022
    def test_022_probe_nonempty(self):
        """A nonempty probe determines next_page but contributes no entries."""
        self.probe(([entry("later", "docs")], {}), 3)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_07724cdec1efdb2f4b1ce9fbe15e59e8
    # @hldocs.label TREE-PB-UT-SPEC-023
    def test_023_probe_failure(self):
        """A transport or GitLab server error on a probe is a canonical error."""
        for result in (httpx.ConnectError("synthetic connection failure"), 500):
            with self.subTest(result=type(result).__name__):
                self.gitlab.trees.clear()
                self.gitlab.pages = {1: ([entry("one")], {}), 2: result}
                self.error(self.get(ref=S, per_page=1), 502)
                self.no_extra_tree_calls(2)
                self.tree_call(per_page=1)
                self.tree_call(page=2, per_page=1, index=1)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_98169717b2bcd794672a7c0ac6e509c6
    # @hldocs.label TREE-PB-UT-SPEC-024
    def test_024_beyond_final_page(self):
        """An existing directory beyond its final page is a successful empty result."""
        self.success(self.get(ref=S, path="docs", page=9), [], path="docs", page=9)
        self.tree_call(path="docs", page=9)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_68505ab684f188957f2a0039acdcdf01
    # @hldocs.label TREE-PB-UT-SPEC-025
    def test_025_empty_repository_root(self):
        """The empty repository root has a null SHA for either root spelling."""
        self.gitlab.empty = True
        for query in ({}, {"path": ""}):
            with self.subTest(query=query):
                self.success(self.get(**query), [], sha=None)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_4b4fcd052361eedb5e921f9ba681babd
    # @hldocs.label TREE-PB-UT-SPEC-026
    def test_026_empty_repository_explicit_ref(self):
        """The empty-root exception must not cover an explicit nonexistent ref."""
        self.gitlab.empty = True
        self.error(self.get(ref="missing"), 404)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_8603360180959a61facfeb7a4a0f2053
    # @hldocs.label TREE-PB-UT-SPEC-027
    def test_027_empty_repository_nonroot(self):
        """The empty-root exception must not cover nonexistent child directories."""
        self.gitlab.empty = True
        self.error(self.get(path="missing"), 404)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_0db382e595b7eb5b10be8284487c30e2
    # @hldocs.label TREE-PB-UT-SPEC-028
    def test_028_empty_repository_invalid_input(self):
        """Pagination validation precedes the empty-repository exception."""
        self.gitlab.empty = True
        for query in ({"page": 0}, {"per_page": 101}):
            with self.subTest(query=query):
                self.error(self.get(**query), 400)
                self.no_extra_tree_calls(0)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_6a5426e58f065afad212213dbe29ca03
    # @hldocs.label TREE-PB-UT-SPEC-029
    def test_029_pinned_next_page_not_cached(self):
        """Moving branch tips do not change the requested SHA; probes are not cached."""
        first = [entry("first", "docs")]
        probe = [entry("probe", "docs")]
        self.gitlab.pages = {1: (first, {}), 2: (probe, {})}
        body = self.success(self.get(ref="branch", path="docs", per_page=1), first,
                            path="docs", per_page=1, next_page=2)
        self.no_extra_tree_calls(2)
        self.tree_call(path="docs", per_page=1)
        self.tree_call(path="docs", page=2, per_page=1, index=1)
        self.gitlab.refs["branch"] = T
        self.gitlab.pages[2] = probe, {"X-Next-Page": ""}
        self.gitlab.trees.clear()
        self.success(self.get(ref=body["commit_sha"], path="docs", page=body["next_page"],
                              per_page=1), probe, path="docs", page=2, per_page=1)
        self.no_extra_tree_calls()
        self.tree_call(path="docs", page=2, per_page=1)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_49178ec38d0c97599e525324a4dd097c
    # @hldocs.label TREE-PB-UT-SPEC-030
    def test_030_normalized_response(self):
        """All nine top-level fields carry correct values and JSON types."""
        entries = [entry("one", "docs")]
        self.gitlab.pages[3] = entries, {"X-Next-Page": "4"}
        self.success(self.get(ref=S, path="docs", page=3, per_page=5), entries,
                     path="docs", page=3, per_page=5, next_page=4)
        self.tree_call(path="docs", page=3, per_page=5)


class PublicTreeTests(TestCase):
    """Public Gateway contract; the WSS request and response boundaries are visible."""

    def setUp(self):
        self.calls = []
        self.reply_status = 200
        self.reply = {}
        self.client = self.enterContext(TestClient(build_app("public_gateway"), headers={
            "Authorization": f"Bearer {PUBLIC_KEY}",
        }))

        async def relay(request_id, method, path, query=None, **kwargs):
            self.calls.append((request_id, method, path, query or {}))
            return TunnelResponse(
                request_id=request_id, status_code=self.reply_status,
                body={"request_id": request_id, **self.reply},
            )

        def reject_direct_http(*args, **kwargs):
            raise AssertionError("Public API must relay via WSS, not direct HTTP")

        self.enterContext(patch.object(session, "request", side_effect=relay))
        self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request", side_effect=reject_direct_http,
        ))

    def get(self, **params):
        """Invoke the canonical authenticated public request."""
        return self.client.get(PG_TREE, params=params)

    def set_reply(self, entries, **kwargs):
        """Set a synthetic private response according to the contract."""
        self.reply = tree_body(REQUEST_ID, entries, **kwargs)
        del self.reply["request_id"]
        self.reply_status = 200

    def forwarded(self, response, **expected_query):
        """Assert exactly one WSS request, matching target, ID and explicit inputs."""
        self.assertEqual(len(self.calls), 1)
        request_id, method, path, query = self.calls[0]
        self.assertEqual(method, "GET")
        self.assertEqual(path, PB_TREE)
        self.assertEqual(response.headers["X-Request-ID"], request_id)
        self.assertEqual(response.json()["request_id"], request_id)
        for key, value in expected_query.items():
            if key == "path" and value == "":
                self.assertIn(query.get(key), (None, ""))
            else:
                self.assertEqual(str(query.get(key)), str(value))
        return query

    def success(self, response):
        """Require the normalized private success response without extra wrappers."""
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {
            "request_id": response.headers["X-Request-ID"], **self.reply,
        })
        for secret in (PAT, INTERNAL_KEY, PUBLIC_KEY):
            self.assertNotIn(secret, response.text)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_94a3427eaa6ec73155bbbf5f3dd39906
    # @hldocs.label TREE-PG-UT-SPEC-001
    def test_001_canonical_route(self):
        """Explicit query values and project ID are forwarded to the internal route."""
        self.set_reply([entry("x", "docs")], path="docs", page=2, per_page=3)
        query = {"ref": "branch", "path": "docs", "page": 2, "per_page": 3}
        response = self.get(**query)
        self.success(response)
        self.forwarded(response, **query)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_b7a586ed054da993d6caadf08b517339
    # @hldocs.label TREE-PG-UT-SPEC-002
    def test_002_success_relay(self):
        """Next-page and final-page responses preserve every field and entry order."""
        for next_page in (None, 2):
            with self.subTest(next_page=next_page):
                self.calls.clear()
                self.set_reply([entry("z"), entry("a")], per_page=2, next_page=next_page)
                response = self.get(ref=S, page=1, per_page=2)
                self.success(response)
                self.forwarded(response, ref=S, page=1, per_page=2)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_ecedc283eed71bfec3be4f47d470abd2
    # @hldocs.label TREE-PG-UT-SPEC-003
    def test_003_defaults_and_boundaries(self):
        """Omitted parameters, empty path and valid page-size limits are accepted."""
        for query in ({}, {"path": ""}, {"per_page": 1}, {"per_page": 100}):
            with self.subTest(query=query):
                self.calls.clear()
                self.set_reply([entry("one")], per_page=query.get("per_page", 20))
                response = self.get(**query)
                self.success(response)
                forwarded = self.forwarded(response, **query)
                self.assertIsNone(forwarded.get("ref"))
                self.assertIn(forwarded.get("path"), (None, ""))
                self.assertEqual(str(forwarded.get("page", 1)), "1")
                self.assertEqual(str(forwarded.get("per_page", 20)),
                                 str(query.get("per_page", 20)))

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_b5034ad5d98dfe1396c79574d3ebbc09
    # @hldocs.label TREE-PG-UT-SPEC-004
    def test_004_invalid_input(self):
        """Reject invalid pagination locally or by forwarding it to the private validator."""
        self.reply_status = 400
        self.reply = {"error": {"code": "INVALID_REQUEST", "message": "invalid parameter"}}
        cases = {"page": (0, -1, "abc", "1.5"), "per_page": (0, -1, 101, "abc", "1.5")}
        for field, values in cases.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    self.calls.clear()
                    response = self.get(**{field: value})
                    self.assertEqual(response.status_code, 400, response.text)
                    body = response.json()
                    self.assertEqual(set(body), {"request_id", "error"})
                    self.assertEqual(body["request_id"], response.headers["X-Request-ID"])
                    self.assertIsInstance(body["error"]["code"], str)
                    self.assertIsInstance(body["error"]["message"], str)
                    if self.calls:
                        self.forwarded(response, **{field: value})

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_7b3fcfc2ac0ed3dd1790b1b49ee2c49b
    # @hldocs.label TREE-PG-UT-SPEC-005
    def test_005_error_relay(self):
        """Missing objects and a failed probe retain the private error and request ID."""
        cases = [
            (404, {"ref": "missing"}, "ref missing"),
            (404, {"path": "missing"}, "path missing"),
            (404, {"ref": S, "page": 2}, "commit missing"),
            (502, {"ref": S, "per_page": 1}, "probe failed"),
        ]
        for status, query, message in cases:
            with self.subTest(message=message):
                self.calls.clear()
                self.reply_status = status
                self.reply = {"error": {"code": "SYNTHETIC_ERROR", "message": message}}
                response = self.get(**query)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json(), {
                    "request_id": response.headers["X-Request-ID"], **self.reply,
                })
                self.forwarded(response, **query)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_a16838c27473a6bf74e8e4939af4dc10
    # @hldocs.label TREE-PG-UT-SPEC-006
    def test_006_empty_results(self):
        """Distinguish a nonempty repository's final page from no commits."""
        for sha, query in ((S, {"ref": S, "page": 9}), (None, {})):
            with self.subTest(sha=sha):
                self.calls.clear()
                self.set_reply([], sha=sha, page=query.get("page", 1))
                response = self.get(**query)
                self.success(response)
                self.forwarded(response, **query)

    # @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_de270a9c3b205cc10d552bec74bce76e
    # @hldocs.label TREE-PG-UT-SPEC-007
    def test_007_client_selected_next_page(self):
        """Forward a follow-up using its explicit SHA, path and page, without a cache."""
        self.set_reply([entry("first", "docs")], path="docs", per_page=1, next_page=2)
        response = self.get(ref="branch", path="docs", per_page=1)
        self.success(response)
        self.forwarded(response, ref="branch", path="docs", per_page=1)
        body = response.json()
        self.calls.clear()
        self.set_reply([entry("second", "docs")], path="docs", page=2, per_page=1)
        query = {"ref": body["commit_sha"], "path": body["path"],
                 "page": body["next_page"], "per_page": body["per_page"]}
        response = self.get(**query)
        self.success(response)
        self.forwarded(response, **query)
