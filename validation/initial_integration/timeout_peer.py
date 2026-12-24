"""One-shot, no-response WSS peer for isolated REPO-IT-SPEC-008 only.

This fixture never forwards to GitLab and never sends a response frame. It
accepts exactly one authorized Tree GET frame, prints its request ID, waits
35 seconds, then closes. It is not a production Worker or a reconnect loop.
"""

import argparse
import asyncio
import json
import os
import ssl
import sys
from urllib.parse import urlsplit

from websockets.asyncio.client import connect

from check_readonly import (
    PREFIX, REQUEST_ID, CheckFailure, ProbeError, project_id, require, secrets, setting,
)


# @hldocs.ref doc-20261013-110000Z-LGG-API-TEST#sec_92f0cc3778944c85c8fa6de99bbdcb05
async def hold_one_request():
    """Use the real WSS transport with a bounded, deliberately withheld response."""
    url = setting("WSS_URL")
    parsed = urlsplit(url)
    require(parsed.scheme == "wss" and parsed.hostname
            and parsed.path.endswith("/internal/tunnel/v1")
            and not (parsed.username or parsed.password or parsed.query or parsed.fragment),
            "Invalid isolated WSS endpoint")
    token = setting("TUNNEL_TOKEN")
    ca = os.environ.get(PREFIX + "CA_FILE")
    context = ssl.create_default_context(cafile=ca) if ca else ssl.create_default_context()
    expected = f"/internal/api/v1/projects/{project_id()}/repository/tree"
    async with connect(
        url, additional_headers={"Authorization": "Bearer " + token},
        subprotocols=["lgg-tunnel.v1"], ssl=context, open_timeout=10, close_timeout=2,
        max_size=1024 * 1024,
    ) as socket:
        require(socket.subprotocol == "lgg-tunnel.v1", "WSS subprotocol mismatch")
        print("READY: isolated timeout peer, one Tree GET only", flush=True)
        frame = json.loads(await asyncio.wait_for(socket.recv(), 60))
        require(isinstance(frame, dict) and frame.get("type") == "request"
                and frame.get("method") == "GET" and frame.get("path") == expected,
                "Unexpected WSS request; stopping without forwarding")
        rid = frame.get("request_id")
        require(isinstance(rid, str) and REQUEST_ID.fullmatch(rid) and token not in rid
                and all(secret not in rid for secret in secrets()),
                "Invalid correlation ID")
        print("held_request_id=" + rid, flush=True)
        # Wait beyond the normal 30-second relay deadline; no send or retry.
        await asyncio.sleep(35)
    print("Timeout peer closed.", flush=True)


def main():
    """Require explicit authorization; sanitize all failures."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-authorized", action="store_true")
    args = parser.parse_args()
    if not args.confirm_authorized:
        parser.error("Use only with the isolated REPO-IT-SPEC-008 procedure")
    try:
        asyncio.run(hold_one_request())
        return 0
    except (CheckFailure, ProbeError, ValueError, OSError, TimeoutError, KeyboardInterrupt):
        print("Timeout peer stopped: check authorized fixture and connection.", file=sys.stderr)
        return 2
    except Exception:
        # The WebSocket library may include connection or handshake details.
        # Do not echo them or any credentials.
        print("Timeout peer stopped: WSS failure.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
