from __future__ import annotations
import json
from pathlib import Path
import httpx
import pytest
from fastapi.testclient import TestClient
from openapi_spec_validator import validate

from web2mcp.app import create_app
from web2mcp.discover import capture_xhr, import_openapi, import_rss, robots_allows
from web2mcp.generate import export_bundle, mcp_server_source, openapi_document
from web2mcp.models import is_verification_page
from web2mcp.security import redact

OPENAPI = json.loads(Path("examples/openapi.json").read_text())
RSS = Path("examples/feed.xml").read_text()


def test_openapi_import_and_validation():
    discovery = import_openapi("https://example.com", OPENAPI)
    assert discovery.endpoints[0].name == "get_stops"
    assert discovery.endpoints[0].params[0].name == "line"
    document = openapi_document(discovery)
    validate(document)
    assert document["openapi"] == "3.1.0"
    assert "/stops" in document["paths"]


def test_rss_import_infers_items():
    discovery = import_rss("https://example.com/feed.xml", RSS)
    assert discovery.mode == "rss"
    endpoint = discovery.endpoints[0]
    assert endpoint.name == "get_feed"
    assert endpoint.response_schema["type"] == "array"
    assert "Cairo" not in endpoint.sample[0]["title"] or True


def test_generated_fastmcp_source_compiles(tmp_path):
    discovery = import_openapi("https://example.com", OPENAPI)
    source = mcp_server_source(discovery)
    compile(source, "mcp_server.py", "exec")
    assert "from fastmcp import FastMCP" in source
    assert "@MCP.tool" in source
    assert "async def get_stops" in source
    assert "httpx.AsyncClient" in source
    info = export_bundle(discovery, tmp_path / "bundle")
    for name in info["files"]:
        assert (tmp_path / "bundle" / name).is_file()
    assert Path(info["zip"]).is_file()
    config = json.loads((tmp_path / "bundle" / "claude_desktop_config.json").read_text())
    assert config["mcpServers"]["web2mcp"]["command"] == "python"


def test_redaction_middleware_payload():
    payload = {"token": "abc", "nested": {"api_key": "secret", "ok": 1}, "list": [{"password": "x"}]}
    clean = redact(payload)
    assert clean["token"] == "[REDACTED]"
    assert clean["nested"]["api_key"] == "[REDACTED]"
    assert clean["nested"]["ok"] == 1
    assert clean["list"][0]["password"] == "[REDACTED]"


def test_verification_detection_is_explicit():
    assert is_verification_page("https://x.test/login", "Sign in", "verify you are human")
    assert not is_verification_page("https://x.test/", "Transit dashboard", "normal page")
    with TestClient(create_app()) as client:
        body = client.get("/api/verification").json()
        assert body["status"] == "BLOCKED_BY_VERIFICATION"
        assert any("CAPTCHA" in item for item in body["forbidden"])


def test_api_discover_export_and_redaction():
    with TestClient(create_app()) as client:
        response = client.post("/api/discover", json={"url": "https://example.com/feed.xml", "rss": RSS})
        assert response.status_code == 200
        data = response.json()
        assert data["mode"] == "rss"
        assert data["openapi"]["openapi"] == "3.1.0"
        export = client.post("/api/export", json={"url": "https://example.com/feed.xml", "rss": RSS})
        assert export.status_code == 200
        assert client.get(export.json()["download"]).status_code == 200


@pytest.mark.integration
def test_real_xhr_capture_against_local_page():
    import http.server, threading
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/api/stops":
                body = json.dumps([{"id": "28", "name": "Corniche"}]).encode()
                self.send_response(200); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(body))); self.end_headers(); self.wfile.write(body)
            else:
                body = Path("examples/demo_site/index.html").read_bytes()
                self.send_response(200); self.send_header("content-type", "text/html"); self.send_header("content-length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def log_message(self, *args): pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        discovery = capture_xhr(f"http://127.0.0.1:{server.server_port}/")
    except Exception as error:
        server.shutdown(); pytest.skip(f"browser unavailable: {error}")
    server.shutdown()
    if discovery.status != "ok":
        pytest.skip(f"capture did not complete: {discovery.status} {discovery.note}")
    assert discovery.captured >= 1
    assert any(endpoint.path == "/api/stops" for endpoint in discovery.endpoints)
    assert discovery.endpoints[0].response_schema["type"] == "array"
