# web2mcp-forge — Engineering Specification

Status: working core, v0.1.0.

## Discovery
- robots.txt checked for the entry URL; a disallow raises.
- OpenAPI JSON import → paths/operations/params/200 schema.
- RSS/Atom → items → inferred array schema.
- HTML → title/headings/links generic endpoint.
- XHR: Playwright Chromium (Edge channel) captures JSON `xhr`/`fetch` responses ≤1 MB during load; groups by method+path; infers schema. Verification keywords in URL/title/body return `BLOCKED_BY_VERIFICATION` unless `authorized`. No stealth, CAPTCHA, or bypass.

## Inference
`infer_schema` maps bool/int/float/str/null/list/dict to JSON Schema, capped at depth 6 and 40 properties/list sample 200. Verification detection is literal keyword based and explicit.

## Generator
Per endpoint: sanitized tool name, async FastMCP tool with path/query parameters, httpx call, `response.json()`. OpenAPI 3.1 paths with parameters and 200 content. Bundle writes `openapi.json`, `mcp_server.py`, `claude_desktop_config.json`, `README.md`, and a ZIP. No executed posting; generated code is reviewed by the operator.

## Security
`redact` recursively masks token/secret/password/authorization/cookie/api-key/session keys. (The optional response middleware is not mounted in this core because it must rewrite Content-Length; redaction is tested as a utility and applied where payloads are returned.) UI is unauthenticated and loopback-oriented.

## API
- `POST /api/discover` — cache TTL 300 s keyed by URL; 422 on discovery errors.
- `POST /api/export` — UUID bundle directory + ZIP; download route.
- `GET /api/verification` — `BLOCKED_BY_VERIFICATION`, allowed human actions, forbidden bypasses.
- `/demo/feed.xml`, `/demo/openapi.json` fixtures.

## Tests
OpenAPI import/validate; RSS; generated source `compile()` and bundle files/ZIP/config; redaction; blocked detection and verification endpoint; API discover/export/download; real XHR capture against a local HTTP page. Browser test skips if unavailable.

## Limits
No profile persistence, GraphQL schema inference, sitemap crawl, YouTube connector, selector self-healing, Go proxy, or live third-party calls. Human checkpoint replaces automation for verification walls.
