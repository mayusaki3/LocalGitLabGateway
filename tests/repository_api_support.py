"""Shared synthetic configuration for Repository API contract tests."""

from importlib.util import find_spec, module_from_spec
from unittest.mock import patch

from local_gitlab_gateway.common import config

S = "a" * 40
T = "b" * 40
PROJECT = "/api/v4/projects/17"
INTERNAL_KEY = "test-internal-key"
PUBLIC_KEY = "test-public-key"
PAT = "test-gitlab-pat"
BASE = "https://gitlab.invalid"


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
