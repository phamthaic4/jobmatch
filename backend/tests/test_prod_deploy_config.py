"""Production reverse-proxy (OCI + Caddy) contract; no cloud login or network."""

import re
from pathlib import Path

from app.main import app

ROOT = Path(__file__).resolve().parents[2]


def test_caddyfile_routes_every_api_endpoint_to_api_and_defaults_to_web():
    caddyfile = (ROOT / "infra" / "Caddyfile").read_text(encoding="utf-8")
    match = re.search(r"@api\s+path\s+(.+)", caddyfile)
    assert match is not None
    routed_paths = set(match.group(1).split())
    api_paths = set(app.openapi()["paths"])
    assert api_paths <= routed_paths
    assert "reverse_proxy api:8000" in caddyfile
    assert "reverse_proxy web:3000" in caddyfile
    assert "max_size 6MB" in caddyfile


def test_prod_compose_isolates_internal_ports_and_enables_production_env():
    compose = (ROOT / "infra" / "docker-compose.prod.yml").read_text(encoding="utf-8")
    assert "JOBMATCH_ENV: production" in compose
    assert "JOBMATCH_DOMAIN" in compose
    assert "NEXT_PUBLIC_API_URL: /" in compose
    assert 'NEXT_PUBLIC_MAX_DOCUMENT_BYTES: "5242880"' in compose
    assert '8000:8000' not in compose
    assert '3000:3000' not in compose
    assert '"80:80"' in compose
    assert '"443:443"' in compose


def test_frontend_dockerfile_defaults_to_same_origin_and_full_5mib_cap():
    dockerfile = (ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    # Next.js embeds NEXT_PUBLIC_* at build time, not container startup.
    builder = dockerfile.split("AS builder\n", 1)[1].split("FROM ", 1)[0]
    build_position = builder.index("RUN npm run build")
    for name, default in (
        ("NEXT_PUBLIC_API_URL", "/"),
        ("NEXT_PUBLIC_MAX_DOCUMENT_BYTES", "5242880"),
    ):
        arg_position = builder.index(f"ARG {name}={default}\n")
        env_position = builder.index(f"ENV {name}=${name}\n")
        assert arg_position < env_position < build_position
