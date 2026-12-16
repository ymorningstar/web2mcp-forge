from __future__ import annotations
import json, os, shutil, time, uuid
from pathlib import Path
from typing import Any
from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .discover import discover
from .providers import PROVIDERS, Router, catalog_payload
from .vault import Vault
from .generate import export_bundle, openapi_document, mcp_server_source
from .models import Discovery

class DiscoverRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)
    mode: str = "auto"
    html: str | None = None
    openapi: dict | None = None
    rss: str | None = None
    authorized: bool = False
    headed: bool = False

class ExportRequest(BaseModel):
    url: str
    mode: str = "auto"
    html: str | None = None
    openapi: dict | None = None
    rss: str | None = None

def discovery_payload(discovery: Discovery) -> dict:
    return {
        "url": discovery.url, "title": discovery.title, "mode": discovery.mode,
        "status": discovery.status, "note": discovery.note, "captured": discovery.captured,
        "verification": discovery.verification,
        "endpoints": [
            {"name": e.name, "method": e.method, "path": e.path, "description": e.description,
             "source": e.source, "params": [p.__dict__ for p in e.params], "response_schema": e.response_schema}
            for e in discovery.endpoints
        ],
        "openapi": openapi_document(discovery),
        "mcp_preview": mcp_server_source(discovery)[:3000],
    }

def create_app(ui_dir: str | None = None) -> FastAPI:
    app = FastAPI(title="web2mcp-forge", version="0.1.0")
    bundles = Path(os.environ.get("WEB2MCP_EXPORTS", "exports")); bundles.mkdir(parents=True, exist_ok=True)
    pass_path = bundles / ".vault-passphrase"
    passphrase = os.environ.get("WEB2MCP_VAULT_PASSPHRASE")
    if not passphrase:
        if pass_path.exists():
            passphrase = pass_path.read_text(encoding="utf-8").strip()
        else:
            import secrets
            passphrase = secrets.token_urlsafe(32)
            pass_path.parent.mkdir(parents=True, exist_ok=True)
            pass_path.write_text(passphrase, encoding="utf-8")
            try: pass_path.chmod(0o600)
            except OSError: pass
    vault = Vault(str(bundles / "providers.vault.db"), passphrase)
    provider_router = Router(vault, str(bundles / "usage.db"))
    cache: dict[str, tuple[float, Discovery]] = {}
    ui = Path(ui_dir or "ui/dist")

    @app.get("/demo/feed.xml")
    async def demo_feed():
        return FileResponse("examples/feed.xml", media_type="application/rss+xml")

    @app.get("/demo/openapi.json")
    async def demo_openapi():
        return FileResponse("examples/openapi.json", media_type="application/json")

    @app.get("/api/health")
    async def health():
        return JSONResponse({"status": "ok", "version": "0.1.0", "browser": "chromium/edge channel"})

    @app.post("/api/discover")
    async def discover_endpoint(body: DiscoverRequest):
        if body.url in cache and time.time() - cache[body.url][0] < 300 and body.html is None:
            return JSONResponse({"cached": True, **discovery_payload(cache[body.url][1])})
        try:
            result = await run_in_threadpool(
                discover, body.url, html=body.html, openapi=body.openapi, rss=body.rss,
                headed=body.headed, authorized=body.authorized,
            )
        except Exception as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        cache[body.url] = (time.time(), result)
        return JSONResponse({"cached": False, **discovery_payload(result)})

    @app.post("/api/export")
    async def export(body: ExportRequest):
        try:
            result = await run_in_threadpool(discover, body.url, html=body.html, openapi=body.openapi, rss=body.rss)
        except Exception as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        bundle_id = uuid.uuid4().hex[:12]
        destination = bundles / bundle_id
        info = await run_in_threadpool(export_bundle, result, destination)
        return JSONResponse({"id": bundle_id, **info, "download": f"/api/bundles/{bundle_id}/download"})

    @app.get("/api/bundles/{bundle_id}/download")
    async def download(bundle_id: str):
        path = bundles / f"{bundle_id}.zip"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="bundle not found")
        return FileResponse(path, filename=f"web2mcp-{bundle_id}.zip", media_type="application/zip")

    @app.get("/api/providers")
    async def providers():
        configured = set(vault.provider_ids())
        return JSONResponse({"providers": [{**p, "configured": p["id"] in configured} for p in catalog_payload()], "usage": provider_router.usage()})

    @app.post("/api/providers/{provider_id}/key")
    async def provider_key(provider_id: str, body: dict):
        key = str(body.get("api_key", ""))
        if not key or provider_id not in {p.id for p in PROVIDERS}:
            raise HTTPException(status_code=422, detail="unknown provider or empty key")
        vault.set_key(provider_id, key)
        return JSONResponse({"ok": True, "redacted": Vault.redact(key)})

    @app.get("/api/providers/{provider_id}/discover")
    async def provider_discover(provider_id: str, base_url: str | None = None):
        try:
            return JSONResponse(await provider_router.discover_models(provider_id, base_url=base_url))
        except Exception as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.get("/api/verification")
    async def verification():
        return JSONResponse({"status": "BLOCKED_BY_VERIFICATION", "allowed": ["complete the sign-in or verification yourself in a visible browser session", "use an official OpenAPI/RSS feed instead"], "forbidden": ["CAPTCHA solving", "stealth plugins", "anti-bot evasion"]})

    if (ui / "index.html").exists():
        assets = ui / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")
        @app.get("/")
        async def index():
            return FileResponse(ui / "index.html")
        @app.get("/{path:path}")
        async def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(status_code=404, detail="not found")
            return FileResponse(ui / "index.html")
    return app
