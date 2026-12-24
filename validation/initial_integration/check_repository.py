"""Opt-in repository integration probes against an isolated GitLab project.

Direct GitLab GET requests supply the independent oracle for public Gateway
responses. Only REPO-IT-SPEC-007 performs writes, with two additional explicit
guards. Operators prepare and change fixtures; no cleanup or retry is automatic.
"""

import argparse
import base64
import os
import re
import ssl
import sys
import time
from urllib.parse import quote

import httpx

from check_readonly import (
    PREFIX,
    PUBLIC_PROJECTS,
    CheckFailure,
    ProbeError,
    body_object,
    correlated,
    error_response,
    expect_status,
    get,
    health,
    origin,
    project_id,
    require,
    secrets,
    setting,
)

ENTRY_KEYS = ("id", "name", "path", "type", "mode")
PER_PAGE = 2
MAX_PAGES = 20
MISSING = "lgg-verify-nonexistent"
TREE = "/repository/tree"
FILE = "/repository/files/"


def gl_get(client, suffix="", *, params=None):
    """Read only the configured project from the actual GitLab REST API."""
    return get(
        client, origin("GITLAB_URL"), f"/api/v4/projects/{project_id()}{suffix}",
        key=setting("GITLAB_PAT"), gitlab=True, params=params,
    )


def public_get(client, suffix, *, params=None):
    """Invoke the authenticated canonical Gateway route."""
    return get(
        client, origin("PUBLIC_URL"), f"{PUBLIC_PROJECTS}/{project_id()}{suffix}",
        key=setting("PUBLIC_KEY"), params=params,
    )


def success(response):
    """Check success and return the normalized body plus correlation ID."""
    expect_status(response, 200)
    return correlated(response)


def metadata(client):
    """Confirm the project selected by ID is the declared isolated fixture."""
    response = gl_get(client)
    expect_status(response, 200)
    body = body_object(response)
    require(body.get("id") == project_id(), "GitLab project ID mismatch")
    require(body.get("path_with_namespace") == setting("PROJECT_PATH"),
            "GitLab fixture namespace mismatch")
    return body


def sha_value(value):
    """Require an actual full Git commit identifier."""
    require(isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{40}", value)),
            "Invalid commit SHA")
    return value


def resolve(client, ref):
    """Use GitLab's own ref resolver rather than a branch/tag priority rule."""
    response = gl_get(client, "/repository/commits/" + quote(ref, safe=""))
    expect_status(response, 200)
    return sha_value(body_object(response).get("id"))


def relative_path(value):
    """Validate a repository-relative file or directory path."""
    require(all(part not in ("", ".", "..") for part in value.split("/"))
            and not any(char in value for char in ("\\", "\x00", "?", "#")),
            "Invalid repository fixture path")
    return value


def list_body(response):
    """Check a direct GitLab list response without printing its data."""
    expect_status(response, 200)
    try:
        result = response.json()
    except ValueError:
        raise CheckFailure("GitLab response is not JSON") from None
    require(isinstance(result, list), "GitLab response is not a list")
    return result


def direct_tree(client, sha, path, page, per_page=PER_PAGE):
    """Get one immutable, nonrecursive GitLab page and preserve its order."""
    response = gl_get(client, TREE, params={
        "ref": sha, "path": path, "page": page, "per_page": per_page,
        "recursive": "false",
    })
    raw = list_body(response)
    entries = []
    for entry in raw:
        require(isinstance(entry, dict) and all(
            isinstance(entry.get(key), str) for key in ENTRY_KEYS),
            "Missing GitLab tree entry field")
        projected = {key: entry[key] for key in ENTRY_KEYS}
        prefix = path + "/" if path else ""
        require(projected["path"] == prefix + projected["name"]
                and "/" not in projected["name"], "GitLab returned a non-direct child")
        entries.append(projected)
    require(len(entries) <= per_page, "GitLab exceeded requested page size")
    return entries, response.headers


def gateway_tree(client, ref, path, page=1, per_page=PER_PAGE):
    """Read a Gateway tree; None means the ref parameter is omitted."""
    params = {"path": path, "page": page, "per_page": per_page}
    if ref is not None:
        params["ref"] = ref
    return public_get(client, TREE, params=params)


def check_tree_body(response, *, sha, path, page, per_page, entries, has_next):
    """Compare every normalized field, preserving entry order and JSON types."""
    body, request_id = success(response)
    expected = {
        "request_id": request_id, "project_id": project_id(), "commit_sha": sha,
        "path": path, "page": page, "per_page": per_page, "has_next": has_next,
        "next_page": page + 1 if has_next else None, "entries": entries,
    }
    require(body == expected, "Tree response differs from direct GitLab expectation")
    require(all(type(body[key]) is int for key in ("project_id", "page", "per_page"))
            and type(body["has_next"]) is bool
            and (body["next_page"] is None or type(body["next_page"]) is int),
            "Tree response JSON type mismatch")
    return body, request_id


def compare_page(client, sha, path, page=1, per_page=PER_PAGE, *, ref=None):
    """Use independent page content, not a reimplementation of Gateway paging.

    Query the next GitLab page on a full current page to establish whether it
    exists. The production Gateway's required probe count is checked separately
    by its existing mock contract tests and by the real request observations.
    """
    entries, headers = direct_tree(client, sha, path, page, per_page)
    has_next = False
    if len(entries) == per_page:
        following, _ = direct_tree(client, sha, path, page + 1, per_page)
        has_next = bool(following)
    # Report which pagination metadata this GitLab actually returned. Never
    # print Link URLs or other raw response headers.
    flags = ",".join(key + ("=empty" if not headers[key] else "=present")
                     for key in ("x-next-page", "x-total-pages", "link")
                     if key in headers) or "none"
    # Explicit usable next-page information must agree with the direct oracle.
    next_header = headers.get("x-next-page")
    if next_header in ("", str(page + 1)):
        require(bool(next_header) == has_next, "GitLab next-page metadata contradicts data")
    total = headers.get("x-total-pages")
    if total is not None and total.isdecimal():
        require((page < int(total)) == has_next, "GitLab total-page metadata contradicts data")
    result, request_id = check_tree_body(
        gateway_tree(client, sha if ref is None else ref, path, page, per_page),
        sha=sha, path=path, page=page, per_page=per_page, entries=entries, has_next=has_next,
    )
    return result, request_id, flags


def direct_file(client, sha, path):
    """Fetch independent GitLab base64 content at a pinned commit."""
    response = gl_get(client, FILE + quote(relative_path(path), safe=""), params={"ref": sha})
    expect_status(response, 200)
    body = body_object(response)
    require(body.get("file_path") == path and body.get("commit_id") == sha
            and body.get("encoding") == "base64" and isinstance(body.get("content"), str),
            "GitLab file metadata mismatch")
    try:
        encoded = "".join(body["content"].split())
        return base64.b64decode(encoded, validate=True).decode("utf-8")
    except (ValueError, UnicodeError):
        raise CheckFailure("Fixture content is not valid base64 UTF-8") from None


def compare_file(client, sha, path, ref):
    """Compare the actual public file response with the exact direct GitLab bytes."""
    content = direct_file(client, sha, path)
    body, request_id = success(public_get(
        client, FILE + quote(relative_path(path), safe="/"), params={"ref": ref},
    ))
    require(body == {"request_id": request_id, "file_path": path, "ref": ref,
                     "commit_sha": sha, "content": content},
            "File response differs from direct GitLab expectation")
    return request_id


def pause(message):
    """Require the operator to finish an isolated fixture transition explicitly."""
    try:
        answer = input(message + " Enter CONTINUE to proceed: ")
    except EOFError:
        raise ProbeError("Operator confirmation unavailable") from None
    require(answer == "CONTINUE", "Operator did not confirm fixture transition")


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_c5dabe2908272a513df5b12de174ac78
# @hldocs.label REPO-IT-SPEC-001
def normal_tree(client):
    """Compare the complete bounded root/docs fixture against immutable GitLab pages."""
    metadata(client)
    sha = resolve(client, setting("FILE_REF"))
    observations = {}
    roots = {}
    for directory, label in (("", "root"), ("docs", "docs")):
        collected = []
        for page in range(1, MAX_PAGES + 1):
            body, rid, flags = compare_page(client, sha, directory, page)
            observations[f"{label}_{page}_request_id"] = rid
            observations[f"{label}_{page}_pagination_headers"] = flags
            collected.extend(body["entries"])
            if not body["has_next"]:
                break
        else:
            raise CheckFailure("Fixture exceeds the bounded page limit")
        roots[label] = collected
    require(any(e["path"] == "docs" and e["type"] == "tree" for e in roots["root"]),
            "Root fixture must include docs")
    nested = next((e["path"] for e in roots["docs"] if e["type"] == "tree"), None)
    require(nested is not None and bool(direct_tree(client, sha, nested, 1)[0]),
            "docs fixture must contain a populated nested directory")
    return observations


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_4a19e5f1b48d888b63a8294860a563a9
# @hldocs.label REPO-IT-SPEC-002
def moving_branch(client):
    """Fetch page one, let the operator commit, then verify page two at the old SHA."""
    metadata(client)
    branch = setting("FILE_REF")
    path = relative_path(setting("TREE_PATH"))
    old_sha = read_branch(client, branch)
    require(resolve(client, branch) == old_sha, "Fixture ref does not resolve to the branch")
    first, first_id, _ = compare_page(client, old_sha, path, ref=branch)
    require(first["has_next"], "Fixture must contain multiple pages")
    old_page, _ = direct_tree(client, old_sha, path, 2)
    print("first_request_id=" + first_id, flush=True)
    pause("Initial page verified. Commit an isolated fixture change that alters page 2.")
    new_sha = read_branch(client, branch)
    require(resolve(client, branch) == new_sha, "Updated ref does not resolve to the branch")
    require(new_sha != old_sha, "Test branch did not advance")
    require(bool(old_page) and direct_tree(client, new_sha, path, 2)[0] != old_page,
            "Updated branch does not distinguish the old and new second page")
    second, second_id, _ = compare_page(client, first["commit_sha"], path, first["next_page"])
    require(second["entries"] == old_page, "Pinned page changed after branch update")
    return {"first_request_id": first_id, "pinned_next_request_id": second_id}


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_190b517f957289bb3c0ae09348f1e226
# @hldocs.label REPO-IT-SPEC-003
def page_boundaries(client):
    """Exercise actual one-, two-, and three-entry directories with per_page=2."""
    metadata(client)
    sha = resolve(client, setting("FILE_REF"))
    observations = {}
    for label, count in (("less", 1), ("equal", 2), ("more", 3)):
        path = "lgg-verify-" + label
        first, rid, flags = compare_page(client, sha, path)
        require(len(first["entries"]) == min(count, PER_PAGE)
                and first["has_next"] == (count > PER_PAGE), "Page fixture count mismatch")
        observations[f"{label}_page1_request_id"] = rid
        observations[f"{label}_page1_pagination_headers"] = flags
        second, rid, flags = compare_page(client, sha, path, 2)
        require(len(second["entries"]) == max(0, count - PER_PAGE)
                and not second["has_next"], "Final or beyond-final page mismatch")
        observations[f"{label}_page2_request_id"] = rid
        observations[f"{label}_page2_pagination_headers"] = flags
        third, rid, flags = compare_page(client, sha, path, 3)
        require(not third["entries"] and not third["has_next"], "Beyond-final page mismatch")
        observations[f"{label}_page3_request_id"] = rid
        observations[f"{label}_page3_pagination_headers"] = flags
    return observations


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_1eba0878019db8669eec88aa6850ee60
# @hldocs.label REPO-IT-SPEC-004
def empty_repository(client):
    """Use a truly commitless GitLab fixture, not an empty directory."""
    project = metadata(client)
    require(project.get("empty_repo") is True and project.get("default_branch") is None,
            "Selected project is not a commitless repository")
    _, root_id = check_tree_body(
        public_get(client, TREE), sha=None, path="", page=1, per_page=20,
        entries=[], has_next=False,
    )
    branches, branches_id = success(public_get(client, "/repository/branches"))
    require(branches == {"request_id": branches_id, "branches": []}, "Branches are not empty")
    return {
        "root_request_id": root_id, "branches_request_id": branches_id,
        "missing_ref_request_id": error_response(
            gateway_tree(client, MISSING, ""), status=404),
        "missing_directory_request_id": error_response(
            gateway_tree(client, None, MISSING), status=404),
        "file_request_id": error_response(public_get(client, FILE + MISSING), status=404),
    }


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_22e48113ca6410d735c1442f070b0db2
# @hldocs.label REPO-IT-SPEC-005
def same_name_ref(client):
    """Verify distinct branch/tag tips but defer ambiguous ref resolution to GitLab."""
    metadata(client)
    ref = setting("FILE_REF")
    filename = relative_path(setting("FILE_PATH"))
    tips = []
    for kind in ("branches", "tags"):
        response = gl_get(client, f"/repository/{kind}/" + quote(ref, safe=""))
        expect_status(response, 200)
        tip = body_object(response)
        require(tip.get("name") == ref and isinstance(tip.get("commit"), dict),
                "Same-name branch/tag fixture missing")
        tips.append(sha_value(tip["commit"].get("id")))
    require(tips[0] != tips[1], "Branch/tag must resolve to distinct commits")
    chosen = resolve(client, ref)
    require(chosen in tips, "GitLab resolved neither prepared tip")
    require(direct_file(client, tips[0], filename) != direct_file(client, tips[1], filename),
            "Same-name file fixture must distinguish both commits")
    _, tree_id, _ = compare_page(client, chosen, "", ref=ref)
    return {
        "tree_request_id": tree_id,
        "file_request_id": compare_file(client, chosen, filename, ref),
    }


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_b940a7596b8163fe0e8e7ba7a434048f
# @hldocs.label REPO-IT-SPEC-006
def absent_targets(client):
    """Prove target absence and distinguish a regular file from a directory."""
    metadata(client)
    sha = resolve(client, setting("FILE_REF"))
    filename = relative_path(setting("FILE_PATH"))
    direct_file(client, sha, filename)
    for page in range(1, MAX_PAGES + 1):
        entries, _ = direct_tree(client, sha, "", page, 100)
        require(all(e["name"] != MISSING for e in entries), "Missing path fixture exists")
        if len(entries) < 100:
            break
    else:
        raise CheckFailure("Root fixture exceeds bounded page limit")
    expect_status(gl_get(client, "/repository/commits/" + MISSING), 404)
    return {
        "missing_directory_request_id": error_response(
            gateway_tree(client, sha, MISSING), status=404),
        "file_as_directory_request_id": error_response(
            gateway_tree(client, sha, filename), status=404),
        "missing_ref_request_id": error_response(
            gateway_tree(client, MISSING, ""), status=404),
    }


def write_once(client, method, suffix, payload):
    """Make exactly one authorized mutation; transport errors may be indeterminate."""
    require(method in ("POST", "PUT"), "Unexpected write method")
    try:
        response = client.request(
            method, f"{origin('PUBLIC_URL')}{PUBLIC_PROJECTS}/{project_id()}{suffix}",
            headers={"Authorization": f"Bearer {setting('PUBLIC_KEY')}"},
            json=payload,
        )
    except (httpx.HTTPError, httpx.InvalidURL):
        raise ProbeError("Write outcome unknown; inspect GitLab before any retry") from None
    require(all(secret not in response.text
                and all(secret not in value for value in response.headers.values())
                for secret in secrets()), "Known test credential exposed in write response")
    return success(response)


def read_branch(client, branch):
    """Read branch metadata for preflight and immutable post-write verification."""
    response = gl_get(client, "/repository/branches/" + quote(branch, safe=""))
    expect_status(response, 200)
    body = body_object(response)
    require(body.get("name") == branch and isinstance(body.get("commit"), dict),
            "Branch fixture missing")
    require(body.get("protected") is False, "Write fixture branch is protected or unknown")
    return sha_value(body["commit"].get("id"))


def verify_created_object(client, response, collection, id_key, title, *, extra=None):
    """Compare normalized ID and URL to the unique independently listed object.

    The current specification does not select GitLab id versus project-local iid.
    Require the response ID to identify the matching object by one of them,
    with the exact web_url. Do not follow a URL returned by the Gateway.
    """
    returned = response.get(id_key)
    require(type(returned) is int and returned > 0, "Missing normalized object ID")
    url = response.get("url")
    require(isinstance(url, str) and bool(url), "Missing normalized URL")
    candidates = list_body(gl_get(client, "/" + collection, params={
        "search": title, "per_page": 100,
    }))
    matching = [item for item in candidates if isinstance(item, dict)
                and item.get("title") == title]
    require(len(matching) == 1, "Created GitLab object is missing or not unique")
    item = matching[0]
    require(returned in (item.get("id"), item.get("iid")) and item.get("web_url") == url,
            "Created GitLab object ID or URL mismatch")
    require(all(item.get(key) == value for key, value in (extra or {}).items()),
            "Created GitLab object fields mismatch")


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_fa5cda749eafe0866e5d6adf90ad80c3
# @hldocs.label REPO-IT-SPEC-007
def write_regression(client, *, confirmed_project):
    """Create/update one new file, then create one MR and issue; never merge or delete."""
    require(confirmed_project == str(project_id()), "Explicit write project ID does not match")
    project = metadata(client)
    require(project.get("visibility") == "private", "Write test project must be private")
    require(str(project.get("path", "")).startswith("lgg-verify-"),
            "Write test project name must start with lgg-verify-")
    source = setting("WRITE_BRANCH")
    target = setting("WRITE_TARGET")
    require(all(value.startswith("lgg-verify/") and value != project.get("default_branch")
                for value in (source, target)) and source != target,
            "Both pre-created branches must be distinct, dedicated non-default test branches")
    run = setting("WRITE_RUN_ID")
    require(bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{7,47}", run)), "Invalid unique write run ID")
    filename = f"lgg-verify-{run}.txt"
    marker = relative_path(setting("FILE_PATH"))
    require(marker != filename, "Marker and new file must differ")
    original = read_branch(client, source)
    read_branch(client, target)
    # Positive control: verify the public route refers to the same unique project fixture.
    compare_file(client, original, marker, source)
    expect_status(gl_get(client, FILE + quote(filename, safe=""), params={"ref": original}), 404)
    title = "LGG verify " + run
    for collection in ("merge_requests", "issues"):
        require(not any(isinstance(item, dict) and item.get("title") == title for item in
                        list_body(gl_get(client, "/" + collection, params={
                            "search": title, "per_page": 100,
                        }))), "Write run ID already used")
    require(not list_body(gl_get(client, "/merge_requests", params={
        "state": "opened", "source_branch": source, "target_branch": target,
    })), "Fixture already has an open merge request")
    observations = {}
    suffix = FILE + quote(filename, safe="/")
    for method, result, content in (
        ("POST", "created", "LGG integration fixture created " + run + "\n"),
        ("PUT", "updated", "LGG integration fixture updated " + run + "\n"),
    ):
        body, rid = write_once(client, method, suffix, {
            "branch": source, "content": content, "commit_message": f"LGG verify {run} {result}",
        })
        print(f"{result}_request_id={rid}", flush=True)
        require(body == {"request_id": rid, "result": result}, "File write response mismatch")
        updated = read_branch(client, source)
        require(updated != original and direct_file(client, updated, filename) == content,
                "GitLab file write result mismatch")
        original = updated
        observations[result + "_request_id"] = rid
    body, rid = write_once(client, "POST", "/merge-requests", {
        "source_branch": source, "target_branch": target, "title": title,
    })
    print("mr_request_id=" + rid, flush=True)
    require(set(body) == {"request_id", "merge_request_id", "url"}, "MR response fields mismatch")
    verify_created_object(client, body, "merge_requests", "merge_request_id", title,
                          extra={"source_branch": source, "target_branch": target})
    observations["mr_request_id"] = rid
    description = "Isolated LGG repository integration fixture " + run
    body, rid = write_once(client, "POST", "/issues", {"title": title, "description": description})
    print("issue_request_id=" + rid, flush=True)
    require(set(body) == {"request_id", "issue_id", "url"}, "Issue response fields mismatch")
    verify_created_object(client, body, "issues", "issue_id", title,
                          extra={"description": description})
    observations["issue_request_id"] = rid
    return observations


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_92f0cc3778944c85c8fa6de99bbdcb05
# @hldocs.label REPO-IT-SPEC-008
def tunnel_errors(client):
    """Observe real normal WSS, stopped WSS, then a controlled no-response WSS peer."""
    metadata(client)
    sha = resolve(client, setting("FILE_REF"))
    filename = relative_path(setting("FILE_PATH"))
    _, tree_id, _ = compare_page(client, sha, "")
    file_id = compare_file(client, sha, filename, sha)
    print("normal_tree_request_id=" + tree_id, flush=True)
    print("normal_file_request_id=" + file_id, flush=True)
    pause("Normal Tree/File verified. Stop the isolated Worker, not the Gateway.")
    observations = {
        "normal_tree_request_id": tree_id, "normal_file_request_id": file_id,
        "health_request_id": health(client, public=True),
        "stopped_tree_request_id": error_response(
            gateway_tree(client, sha, ""), status=503, code="tunnel_unavailable"),
        "stopped_file_request_id": error_response(
            public_get(client, FILE + quote(filename, safe="/"), params={"ref": sha}),
            status=503, code="tunnel_unavailable"),
    }
    for label in ("health_request_id", "stopped_tree_request_id", "stopped_file_request_id"):
        print(f"{label}={observations[label]}", flush=True)
    pause("Start the isolated one-request timeout_peer.py and wait for its READY message.")
    started = time.monotonic()
    response = gateway_tree(client, sha, "")
    duration = time.monotonic() - started
    observations["timeout_request_id"] = error_response(
        response, status=504, code="tunnel_timeout",
    )
    require(duration >= 29.0, "Timeout did not wait for the initial 30-second deadline")
    observations["timeout_seconds"] = round(duration, 2)
    return observations


CASES = {
    "REPO-IT-SPEC-001": normal_tree,
    "REPO-IT-SPEC-002": moving_branch,
    "REPO-IT-SPEC-003": page_boundaries,
    "REPO-IT-SPEC-004": empty_repository,
    "REPO-IT-SPEC-005": same_name_ref,
    "REPO-IT-SPEC-006": absent_targets,
    "REPO-IT-SPEC-007": write_regression,
    "REPO-IT-SPEC-008": tunnel_errors,
}


def main():
    """Run only an explicitly selected case and require extra guards for mutations."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=sorted(CASES))
    parser.add_argument("--confirm-authorized", action="store_true")
    parser.add_argument("--confirm-write", action="store_true")
    parser.add_argument("--confirm-project", help="Explicit numeric isolated write project ID")
    args = parser.parse_args()
    if not args.confirm_authorized:
        parser.error("Review the matching procedure and authorize the live test")
    writing = args.case == "REPO-IT-SPEC-007"
    if writing and not (args.confirm_write and args.confirm_project):
        parser.error("Write test requires --confirm-write and --confirm-project")
    if not writing and (args.confirm_write or args.confirm_project):
        parser.error("Write confirmation is only valid for REPO-IT-SPEC-007")
    try:
        ca = os.environ.get(PREFIX + "CA_FILE")
        verify = ssl.create_default_context(cafile=ca) if ca else True
        with httpx.Client(verify=verify, trust_env=False, follow_redirects=False,
                          timeout=40.0) as client:
            if writing:
                observations = write_regression(client, confirmed_project=args.confirm_project)
            else:
                observations = CASES[args.case](client)
        print(f"{args.case}: PROBE PASS; complete manual observations")
        for name, value in observations.items():
            print(f"{name}={value}")
        return 0
    except CheckFailure as exc:
        print(f"{args.case}: PROBE FAIL ({exc})", file=sys.stderr)
        return 1
    except ProbeError as exc:
        print(f"{args.case}: PROBE ERROR ({exc})", file=sys.stderr)
        return 2
    except (OSError, ValueError, httpx.HTTPError, httpx.InvalidURL, KeyboardInterrupt):
        print(f"{args.case}: PROBE ERROR (configuration, transport or interruption)",
              file=sys.stderr)
        return 2
    finally:
        if writing:
            print("Inspect fixture state before any retry; no automatic rollback.", flush=True)


if __name__ == "__main__":
    sys.exit(main())
