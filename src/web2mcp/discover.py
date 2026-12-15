"""Discovery: XHR capture, RSS/OpenAPI import, HTML schema inference, robots check."""

from __future__ import annotations

import json
import re
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from .models import Discovery, Endpoint, Parameter, infer_schema, is_verification_page

USER_AGENT = "web2mcp-forge/0.1 (+local discovery; human-authorized sessions only)"


def robots_allows(url: str) -> bool:
    parsed = urlparse(url)
    robots = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    parser = RobotFileParser()
    try:
        response = httpx.get(robots, timeout=8, headers={"user-agent": USER_AGENT})
        if response.status_code >= 400:
            return True
        parser.parse(response.text.splitlines())
        return parser.can_fetch(USER_AGENT, url)
    except httpx.HTTPError:
        return True


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.title = ""
        self._in_title = False
        self.headings: list[str] = []
        self.links: list[dict[str, str]] = []
        self._href = ""
        self._text = ""
        self._in_heading = False
        self.tables = 0

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag in {"h1", "h2"}:
            self._in_heading = True
        if tag == "a":
            self._href = dict(attrs).get("href", "")
            self._text = ""
        if tag == "table":
            self.tables += 1

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in {"h1", "h2"}:
            self._in_heading = False
        if tag == "a" and self._href and self._text.strip():
            self.links.append({"text": self._text.strip()[:120], "href": self._href})

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_heading and data.strip():
            self.headings.append(data.strip()[:160])
        if self._href:
            self._text += data


def _endpoint_name(method: str, path: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", path).strip("_")
    return f"{method.lower()}_{cleaned or 'root'}"[:64]


def infer_html(base_url: str, html: str) -> Discovery:
    parser = _Page()
    parser.feed(html)
    schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "headings": {"type": "array", "items": {"type": "string"}},
            "links": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"text": {"type": "string"}, "href": {"type": "string"}},
                },
            },
        },
    }
    endpoint = Endpoint(
        name="get_page",
        method="GET",
        path=urlparse(base_url).path or "/",
        description=f"Extract title, headings, and links from {base_url}",
        response_schema=schema,
        source="html",
        sample={"title": parser.title.strip(), "headings": parser.headings[:5], "links": parser.links[:5]},
    )
    if parser.tables:
        endpoint.description += f" (page contains {parser.tables} table(s))"
    return Discovery(base_url, parser.title.strip() or base_url, "html", [endpoint])


def import_openapi(url: str, document: dict) -> Discovery:
    endpoints: list[Endpoint] = []
    for path, methods in (document.get("paths") or {}).items():
        for method, operation in methods.items():
            if method.lower() not in {"get", "post"} or not isinstance(operation, dict):
                continue
            params = []
            for parameter in operation.get("parameters", []) or []:
                params.append(
                    Parameter(
                        name=parameter.get("name", "param"),
                        location=parameter.get("in", "query"),
                        required=bool(parameter.get("required")),
                        schema=parameter.get("schema", {"type": "string"}),
                    )
                )
            schema = (
                operation.get("responses", {})
                .get("200", {})
                .get("content", {})
                .get("application/json", {})
                .get("schema", {"type": "object"})
            )
            endpoints.append(
                Endpoint(_endpoint_name(method, path), method.upper(), path, operation.get("summary", f"{method} {path}"), params, schema, "openapi")
            )
    return Discovery(url, document.get("info", {}).get("title", url), "openapi", endpoints)


def import_rss(url: str, text: str) -> Discovery:
    from xml.etree import ElementTree

    root = ElementTree.fromstring(text)
    items = []
    for item in root.iter():
        if item.tag.split("}")[-1] not in {"item", "entry"}:
            continue
        fields = {}
        for child in item:
            key = child.tag.split("}")[-1]
            if key in {"title", "link", "pubDate", "published", "description", "summary"} and child.text:
                fields[key] = child.text.strip()[:500]
            if key == "link" and child.attrib.get("href"):
                fields["link"] = child.attrib["href"]
        if fields:
            items.append(fields)
    schema = infer_schema(items)
    endpoint = Endpoint("get_feed", "GET", urlparse(url).path or "/", f"Read the RSS/Atom feed at {url}", [], schema, "rss", items[:3])
    return Discovery(url, "RSS feed", "rss", [endpoint])


def capture_xhr(url: str, *, headed: bool = False, authorized: bool = False, timeout_ms: int = 30_000) -> Discovery:
    """Capture JSON XHR/fetch calls during a real page load. No stealth or CAPTCHA handling."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RuntimeError("playwright is required for XHR capture") from error
    captured: list[dict] = []
    blocked = False
    body_text = ""
    title = ""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=not headed)
        context = browser.new_context(user_agent=USER_AGENT)
        page = context.new_page()

        def on_response(response):
            nonlocal blocked, body_text, title
            try:
                content_type = response.headers.get("content-type", "")
                if "json" not in content_type or response.request.resource_type not in {"xhr", "fetch"}:
                    return
                if int(response.headers.get("content-length") or 0) > 1_000_000:
                    return
                payload = response.json()
                captured.append(
                    {
                        "url": response.url,
                        "method": response.request.method,
                        "status": response.status,
                        "body": payload,
                    }
                )
            except Exception:
                return

        page.on("response", on_response)
        page.goto(url, wait_until="networkidle", timeout=timeout_ms)
        page.wait_for_timeout(600)
        title = page.title()
        body_text = page.locator("body").inner_text(timeout=5_000)[:8000]
        if is_verification_page(page.url, title, body_text) and not authorized:
            blocked = True
        browser.close()
    if blocked:
        return Discovery(
            url, title or url, "verification", [], status="BLOCKED_BY_VERIFICATION",
            note="A login, 2FA, CAPTCHA, or anti-bot wall was detected. Open a visible authorized session, complete it yourself, then resume. No bypass is attempted.",
            captured=len(captured), verification=True,
        )
    endpoints = []
    seen = set()
    for item in captured:
        parsed = urlparse(item["url"])
        key = (item["method"], parsed.path)
        if key in seen:
            continue
        seen.add(key)
        endpoints.append(
            Endpoint(
                _endpoint_name(item["method"], parsed.path),
                item["method"],
                parsed.path,
                f"Captured XHR {item['method']} {parsed.path}",
                response_schema=infer_schema(item["body"]),
                source="xhr",
                sample=item["body"],
            )
        )
    if not endpoints:
        return Discovery(url, title or url, "xhr", [], status="NO_JSON_XHR", note="No JSON XHR/fetch calls were captured; the page may be server-rendered.", captured=0)
    return Discovery(url, title or url, "xhr", endpoints, captured=len(captured))


def discover(url: str, *, html: str | None = None, openapi: dict | None = None, rss: str | None = None, headed: bool = False, authorized: bool = False) -> Discovery:
    if not url.startswith(("http://", "https://")):
        raise ValueError("URL must be absolute http(s)")
    if not robots_allows(url):
        raise ValueError("robots.txt disallows automated access to this URL")
    if openapi is not None:
        return import_openapi(url, openapi)
    if rss is not None:
        return import_rss(url, rss)
    if html is None:
        response = httpx.get(url, timeout=20, follow_redirects=True, headers={"user-agent": USER_AGENT})
        response.raise_for_status()
        html = response.text
        if "openapi" in response.headers.get("content-type", "") or url.endswith((".json", ".yaml")):
            try:
                return import_openapi(url, json.loads(html))
            except json.JSONDecodeError:
                pass
        if html.lstrip().startswith("<?xml") or "<rss" in html[:500] or "<feed" in html[:500]:
            return import_rss(url, html)
    discovery = infer_html(url, html)
    if headed or authorized:
        try:
            captured = capture_xhr(url, headed=headed, authorized=authorized)
            if captured.endpoints:
                captured.endpoints.extend(discovery.endpoints)
                captured.captured = max(captured.captured, discovery.captured)
                return captured
            if captured.status == "BLOCKED_BY_VERIFICATION":
                return captured
        except Exception as error:
            discovery.note = f"XHR capture skipped: {error}"
    return discovery
