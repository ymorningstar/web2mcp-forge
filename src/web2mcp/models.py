from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any

VERIFICATION_WORDS = ("sign in", "log in", "captcha", "verify you are human", "two-factor", "2fa", "cloudflare")


@dataclass
class Parameter:
    name: str
    location: str = "query"
    required: bool = False
    schema: dict[str, Any] = field(default_factory=lambda: {"type": "string"})


@dataclass
class Endpoint:
    name: str
    method: str
    path: str
    description: str
    params: list[Parameter] = field(default_factory=list)
    response_schema: dict[str, Any] = field(default_factory=lambda: {"type": "object"})
    source: str = "html"
    sample: Any = None


@dataclass
class Discovery:
    url: str
    title: str
    mode: str
    endpoints: list[Endpoint]
    status: str = "ok"
    note: str = ""
    captured: int = 0
    verification: bool = False


def infer_schema(value: Any, depth: int = 0) -> dict[str, Any]:
    if depth > 6:
        return {"type": "object"}
    if isinstance(value, bool):
        return {"type": "boolean"}
    if isinstance(value, int):
        return {"type": "integer"}
    if isinstance(value, float):
        return {"type": "number"}
    if isinstance(value, str):
        return {"type": "string"}
    if value is None:
        return {"type": ["string", "null"]}
    if isinstance(value, list):
        merged = infer_schema(value[0], depth + 1) if value else {"type": "string"}
        return {"type": "array", "items": merged}
    if isinstance(value, dict):
        return {
            "type": "object",
            "properties": {str(k): infer_schema(v, depth + 1) for k, v in list(value.items())[:40]},
            "required": list(value.keys())[:40],
        }
    return {"type": "string"}


def is_verification_page(url: str, title: str, body: str) -> bool:
    haystack = f"{url} {title} {body[:4000]}".lower()
    return any(word in haystack for word in VERIFICATION_WORDS)
