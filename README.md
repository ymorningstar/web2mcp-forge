# web2mcp-forge

**Turn an authorized website, RSS feed, or OpenAPI document into a typed FastMCP server and an OpenAPI 3.1 bundle.** Discover JSON XHR calls in a real browser, infer schemas, review every endpoint in Schema Studio, and export a runnable MCP server plus client config.

![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)
[![CI](https://github.com/ymorningstar/web2mcp-forge/actions/workflows/ci.yml/badge.svg)](https://github.com/ymorningstar/web2mcp-forge/actions/workflows/ci.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)
![FastMCP](https://img.shields.io/badge/MCP-FastMCP-success.svg)
![OpenAPI 3.1](https://img.shields.io/badge/contract-OpenAPI%203.1-brightgreen.svg)
![Playwright](https://img.shields.io/badge/capture-Playwright%20Edge-2EAD33.svg)
![No bypass](https://img.shields.io/badge/verification-human%20checkpoint-critical.svg)

![Live Demo](docs/demo.gif)

*Real capture: load the local RSS feed, discover the endpoint, inspect the generated OpenAPI 3.1 contract and FastMCP source, and read the human-verification boundary.*

---

## What is real here

- **XHR/GraphQL capture** with a real Playwright Chromium page. JSON `xhr`/`fetch` responses are captured during load and synthesized into direct endpoints. No stealth plugin, no CAPTCHA handling.
- **Schema inference** from captured JSON, OpenAPI imports, RSS/Atom items, and a generic HTML extractor.
- **FastMCP code generation**: one typed async tool per endpoint, plus a server entrypoint.
- **OpenAPI 3.1** export, validated by `openapi-spec-validator` in the test suite.
- **Export bundle**: `openapi.json`, `mcp_server.py`, `claude_desktop_config.json`, README, and a ZIP.
- **Human checkpoint**: a login, 2FA, CAPTCHA, or anti-bot wall returns `BLOCKED_BY_VERIFICATION`. The operator completes it personally in a visible authorized session. CAPTCHA solving, stealth, and evasion are not implemented.
- **Compliance**: robots.txt is checked before public discovery; only feed/OpenAPI/public page discovery is automated. Logged-in sessions require explicit authorization.

```mermaid
flowchart LR
    url["URL / RSS / OpenAPI"] --> robots["robots.txt gate"]
    robots --> discover["discovery"]
    discover --> xhr["Playwright XHR capture"]
    discover --> rss["RSS / Atom"]
    discover --> oas["OpenAPI import"]
    discover --> html["DOM extractor"]
    xhr --> infer["JSON schema inference"]
    rss --> infer
    oas --> infer
    html --> infer
    infer --> ui["Schema Studio (React)"]
    infer --> bundle["bundle export"]
    bundle --> mcp["FastMCP stdio server"]
    bundle --> spec["OpenAPI 3.1"]
    bundle --> config["claude_desktop_config.json"]
    wall["login / 2FA / CAPTCHA"] --> blocked["BLOCKED_BY_VERIFICATION<br/>human completes it"]
```

## Windows download

**[Download web2mcp-forge v0.2.0](https://github.com/ymorningstar/web2mcp-forge/releases/latest)** — `Web2MCPForge-windows-x64.zip` is a PyInstaller desktop launcher: Schema Studio opens locally with no terminal. Human-verification boundaries remain unchanged.

## Quickstart

```bash
git clone https://github.com/ymorningstar/web2mcp-forge.git
cd web2mcp-forge
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cd ui && npm ci && npm run build && cd ..

web2mcp serve --port 8090
# http://127.0.0.1:8090
```

Try the local demo feed (`http://127.0.0.1:8090/demo/feed.xml`) or OpenAPI (`/demo/openapi.json`). For an authorized page with XHR, call the API with `authorized: true`; the browser uses the installed Edge/Chromium channel.

### CLI and API

```bash
web2mcp discover https://docs.example.com/openapi.json
web2mcp export https://example.com/feed.xml --out bundle
```

| Endpoint | Purpose |
|---|---|
| `POST /api/discover` | `{url, rss?, openapi?, html?, authorized}` → endpoints + OpenAPI + MCP preview |
| `POST /api/export` | Write the four-file bundle and return a ZIP download |
| `GET /api/verification` | Explicit blocked-state contract |
| `GET /api/health` | Version and browser mode |

The generated server:

```python
from fastmcp import FastMCP
import httpx
MCP = FastMCP("Transit feed")
BASE = "https://example.com"

@MCP.tool
async def get_feed() -> dict:
    """Read the RSS feed ..."""
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(BASE + "/feed.xml")
        response.raise_for_status()
        return response.json()

if __name__ == "__main__":
    MCP.run()
```

## Testing

```bash
pytest -q   # 7 tests
```

Covers OpenAPI import and 3.1 validation, RSS schema inference, generated FastMCP source compilation and bundle files, secret redaction, blocked-verification detection, API discover/export/download, and a **real Playwright XHR capture** against a local page with a JSON fetch. The browser test skips with an explicit reason when Edge/Chromium is unavailable.

## Limits, honestly

- **No CAPTCHA/2FA automation.** A blocked page is a human checkpoint, not a puzzle to defeat. The API returns `BLOCKED_BY_VERIFICATION`; it does not open a hidden stealth browser.
- **XHR capture uses a fresh non-authenticated context.** Authorized cookie/profile persistence is not yet wired; pass `authorized: true` only after you have verified the page access path yourself. The compliance boundary is implemented; profile management is roadmap.
- **GraphQL capture is generic.** It captures JSON responses but does not infer GraphQL argument schemas or variables.
- **Generated tools are drafts.** Review paths, methods, auth, rate limits, and terms before exposing a bundle to an agent. FastMCP source compiles; live upstream calls are not tested against third-party sites.
- **robots.txt is checked for the entry URL**, not every sitemap crawl. There is no sitemap crawler yet.
- **YouTube connector, self-healing selector monitor, and Go edge proxy are not implemented** in this working core.
- **Local UI has no authentication.** Bind loopback; it is a developer tool, not a public service.
- **No live provider calls.** This project does not use the shared BYOK router; it forges connectors, not commentary.

## License

MIT © 2026 Youssif Abdelfattah.
