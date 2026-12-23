"""Opt-in, read-only probes for the initial live integration specification.

Run one numbered case on the authorized host. No services are started, stopped,
or reconfigured, and no credentials, response bodies, or file contents are
printed. A successful probe is not a final integration verdict: complete the
matching manual observations in the adjacent procedure.
"""

import argparse
import os
import re
import ssl
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

PREFIX = "LGG_VERIFY_"
PUBLIC_PROJECTS = "/api/v1/projects"
PRIVATE_PROJECTS = "/internal/api/v1/projects"
REQUEST_ID = re.compile(r"req_[A-Za-z0-9_-]{1,124}\Z")


class CheckFailure(Exception):
    """A sanitized precondition or response assertion failure."""


class ProbeError(Exception):
    """A missing setting or execution error, distinct from an assertion failure."""


def require(condition, reason):
    """Fail without printing the inspected value, even for a malformed response."""
    if not condition:
        raise CheckFailure(reason)


def setting(name):
    """Return a required environment setting; display only its variable name."""
    value = os.environ.get(PREFIX + name, "")
    if not value:
        raise ProbeError(f"Missing {PREFIX}{name}")
    return value


def origin(name, *, local=False):
    """Validate a configured service base; private credentials stay on loopback."""
    value = setting(name)
    parts = urlsplit(value)
    require(
        parts.scheme in ("http", "https") and parts.hostname
        and not (parts.username or parts.password or parts.query or parts.fragment),
        f"Invalid {PREFIX}{name}",
    )
    if local:
        require(
            parts.hostname in ("localhost", "127.0.0.1", "::1")
            and parts.port is not None
            and parts.path in ("", "/"),
            f"{PREFIX}{name} must be a loopback origin with explicit port",
        )
    else:
        require(parts.scheme == "https", f"{PREFIX}{name} must use HTTPS")
    return value.rstrip("/")


def secrets():
    """Return known test credentials for non-disclosure checks, never logging them."""
    return [os.environ[PREFIX + name] for name in (
        "PUBLIC_KEY", "INTERNAL_KEY", "BAD_INTERNAL_KEY", "GITLAB_PAT", "BAD_PAT",
    ) if os.environ.get(PREFIX + name)]


def get(client, base, path, *, key=None, gitlab=False, params=None):
    """Perform a bounded GET without redirects and reject known credential leaks."""
    headers = {}
    if key:
        headers = {"PRIVATE-TOKEN": key} if gitlab else {"Authorization": f"Bearer {key}"}
    try:
        response = client.get(base + path, headers=headers, params=params)
    except (httpx.HTTPError, httpx.InvalidURL):
        raise ProbeError("HTTP or TLS transport failure") from None
    for secret in secrets():
        require(
            secret not in response.text
            and all(secret not in value for value in response.headers.values()),
            "Known test credential exposed in response",
        )
    return response


def body_object(response):
    """Read a JSON object without disclosing malformed or unexpected data."""
    try:
        body = response.json()
    except ValueError:
        raise CheckFailure("Response is not JSON") from None
    require(isinstance(body, dict), "Response is not a JSON object")
    return body


def correlated(response):
    """Return a canonical LGG response body and validated request identifier."""
    body = body_object(response)
    request_id = body.get("request_id")
    require(
        isinstance(request_id, str) and REQUEST_ID.fullmatch(request_id),
        "Missing or invalid request_id",
    )
    require(response.headers.get("X-Request-ID") == request_id, "Header/body ID mismatch")
    return body, request_id


def expect_status(response, status):
    """Check the HTTP status without including the response body in an error."""
    require(response.status_code == status, f"Expected HTTP {status}, got {response.status_code}")


def error_response(response, *, status=None, code=None):
    """Check the canonical error envelope; leave unspecified error codes open."""
    if status is not None:
        expect_status(response, status)
    require(400 <= response.status_code <= 599, "Error was treated as success")
    body, request_id = correlated(response)
    error = body.get("error")
    require(isinstance(error, dict), "Missing canonical error object")
    require(isinstance(error.get("code"), str) and bool(error["code"]), "Missing error code")
    require(
        isinstance(error.get("message"), str) and bool(error["message"]),
        "Missing error message",
    )
    if code is not None:
        require(error["code"] == code, "Unexpected error code")
    return request_id


def project_id():
    """Require the ID of the isolated and authorized test project."""
    value = setting("PROJECT_ID")
    require(bool(re.fullmatch(r"[1-9][0-9]*", value)), "Invalid test project ID")
    return int(value)


def projects(client, *, public):
    """Get a page of projects and require the prepared test project to be present."""
    expected = project_id()
    page = os.environ.get(PREFIX + "PROJECT_PAGE", "1")
    require(bool(re.fullmatch(r"[1-9][0-9]*", page)), "Invalid test project page")
    base = origin("PUBLIC_URL") if public else origin("PRIVATE_URL", local=True)
    path = PUBLIC_PROJECTS if public else PRIVATE_PROJECTS
    key = setting("PUBLIC_KEY" if public else "INTERNAL_KEY")
    response = get(client, base, path, key=key, params={"page": page, "per_page": 100})
    expect_status(response, 200)
    body, request_id = correlated(response)
    items = body.get("projects")
    require(isinstance(items, list), "Missing projects array")
    require(
        any(isinstance(item, dict) and item.get("id") == expected for item in items),
        "Prepared project was not returned on the selected page",
    )
    return request_id


def health(client, *, public):
    """Check a service's independent, unauthenticated Health API."""
    base = origin("PUBLIC_URL") if public else origin("PRIVATE_URL", local=True)
    path = "/health" if public else "/internal/health"
    response = get(client, base, path)
    expect_status(response, 200)
    body, request_id = correlated(response)
    require(body.get("status") == "ok", "Health status is not ok")
    return request_id


def unavailable(client):
    """Check that a stopped tunnel rejects a new authorized operation."""
    response = get(client, origin("PUBLIC_URL"), PUBLIC_PROJECTS, key=setting("PUBLIC_KEY"))
    return error_response(response, status=503, code="tunnel_unavailable")


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_71bd15755b9a69279eb7bc2feec9aac8
# @hldocs.label IT-PB-GL-001
def gitlab_connection(client):
    """On the private host, query only the permitted GitLab test project."""
    expected = project_id()
    response = get(
        client, origin("GITLAB_URL"), f"/api/v4/projects/{expected}",
        key=setting("GITLAB_PAT"), gitlab=True,
    )
    expect_status(response, 200)
    require(body_object(response).get("id") == expected, "Unexpected GitLab project")
    return {}


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_7808c478e4e1ecfec865b753770ccf9d
# @hldocs.label IT-PB-GL-002
def private_projects(client):
    """Query the actual Private Bridge, not the direct GitLab API."""
    return {"private_request_id": projects(client, public=False)}


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_56db190dad091e98ecfa37d093855471
# @hldocs.label IT-PB-GL-003
def private_file(client):
    """Compare the private API response against an independent pinned UTF-8 fixture."""
    expected = project_id()
    file_path = setting("FILE_PATH")
    ref = setting("FILE_REF")
    sha = setting("FILE_SHA")
    require(bool(re.fullmatch(r"[0-9a-f]{40}", sha)), "Invalid expected commit SHA")
    require(
        all(part not in ("", ".", "..") for part in file_path.split("/"))
        and "\\" not in file_path,
        "Invalid fixture repository path",
    )
    try:
        expected_text = Path(setting("FIXTURE_FILE")).read_bytes().decode("utf-8")
    except (OSError, UnicodeError):
        raise ProbeError("Cannot read the independent UTF-8 fixture") from None
    path = f"{PRIVATE_PROJECTS}/{expected}/repository/files/{quote(file_path, safe='/')}"
    response = get(
        client, origin("PRIVATE_URL", local=True), path,
        key=setting("INTERNAL_KEY"), params={"ref": ref},
    )
    expect_status(response, 200)
    body, request_id = correlated(response)
    require(body.get("file_path") == file_path, "File path mismatch")
    require(body.get("ref") == ref, "Returned ref mismatch")
    require(body.get("commit_sha") == sha, "Commit SHA mismatch")
    require(body.get("content") == expected_text, "File content mismatch")
    return {"private_request_id": request_id}


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_be2a37dd83821ac4d4617f45f655a034
# @hldocs.label IT-PB-GL-004
def rejected_gitlab_pat(client):
    """Use an independently configured bad-PAT Bridge, never the normal service."""
    bad_url = origin("BAD_PAT_PRIVATE_URL", local=True)
    require(urlsplit(bad_url).port != urlsplit(origin("PRIVATE_URL", local=True)).port,
            "Bad-PAT Bridge must use a separate port")
    bad_pat = setting("BAD_PAT")
    require(bad_pat != setting("GITLAB_PAT"), "Invalid and valid PAT must differ")
    denied = get(
        client, origin("GITLAB_URL"), f"/api/v4/projects/{project_id()}",
        key=bad_pat, gitlab=True,
    )
    require(denied.status_code in (401, 403), "Test PAT was not rejected by GitLab")
    response = get(client, bad_url, PRIVATE_PROJECTS, key=setting("INTERNAL_KEY"))
    return {"private_request_id": error_response(response)}


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_7af093fb83088e9e13d6e7a1616e88d4
# @hldocs.label IT-PG-PB-001
def independent_health(client):
    """With WSS stopped, distinguish service readiness from GitLab availability."""
    return {
        "public_health_id": health(client, public=True),
        "private_health_id": health(client, public=False),
        "unavailable_request_id": unavailable(client),
    }


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_f9d1ba902a4b4b4b78b0f2fab43d26ed
# @hldocs.label IT-PG-PB-002
# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_a4a5db3b770f4b4435f030d720673534
# @hldocs.label IT-PG-PB-003
# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_e8cd0d658c9a500ad8525c5746a93e65
# @hldocs.label IT-TUN-001
# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_9223eb565d121c8a5d4d4ac73be2f943
# @hldocs.label IT-TUN-002
def public_projects(client):
    """Shared public read probe; the case procedure establishes topology and logs."""
    return {"public_request_id": projects(client, public=True)}


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_3e0194c0832b73d5a4eb502207a1ebe3
# @hldocs.label IT-PG-PB-004
def rejected_internal_key(client):
    """With the test Worker using the wrong internal key, inspect both API boundaries."""
    bad_key = setting("BAD_INTERNAL_KEY")
    require(bad_key != setting("INTERNAL_KEY"), "Bad and valid internal keys must differ")
    direct = get(client, origin("PRIVATE_URL", local=True), PRIVATE_PROJECTS, key=bad_key)
    expect_status(direct, 401)
    _, direct_id = correlated(direct)
    public = get(client, origin("PUBLIC_URL"), PUBLIC_PROJECTS, key=setting("PUBLIC_KEY"))
    return {
        "direct_private_request_id": direct_id,
        "public_request_id": error_response(public),
    }


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_0be4cac830f023c1c0d85305b14e7284
# @hldocs.label IT-TUN-004
def stopped_tunnel(client):
    """With the production-equivalent Worker stopped, check public-only behavior."""
    return {
        "public_health_id": health(client, public=True),
        "unavailable_request_id": unavailable(client),
    }


CASES = {
    "IT-PB-GL-001": gitlab_connection,
    "IT-PB-GL-002": private_projects,
    "IT-PB-GL-003": private_file,
    "IT-PB-GL-004": rejected_gitlab_pat,
    "IT-PG-PB-001": independent_health,
    "IT-PG-PB-002": public_projects,
    "IT-PG-PB-003": public_projects,
    "IT-PG-PB-004": rejected_internal_key,
    "IT-TUN-001": public_projects,
    "IT-TUN-002": public_projects,
    "IT-TUN-004": stopped_tunnel,
}


def main():
    """Run one explicit probe and print only a sanitized result and request IDs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=sorted(CASES))
    parser.add_argument("--confirm-authorized", action="store_true",
                        help="Confirm the matching live procedure and authorization")
    args = parser.parse_args()
    if not args.confirm_authorized:
        parser.error("Review the matching procedure before confirming authorization")
    try:
        ca_file = os.environ.get(PREFIX + "CA_FILE")
        verify = ssl.create_default_context(cafile=ca_file) if ca_file else True
        with httpx.Client(verify=verify, trust_env=False, follow_redirects=False,
                          timeout=40.0) as client:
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
    except (OSError, ValueError, httpx.HTTPError, httpx.InvalidURL):
        print(f"{args.case}: PROBE ERROR (configuration or transport)", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
