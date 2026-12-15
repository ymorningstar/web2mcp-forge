from __future__ import annotations
import json, re
from typing import Any

SECRET_KEYS = re.compile(r"token|secret|password|authorization|cookie|api[_-]?key|session", re.I)

def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if SECRET_KEYS.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value[:200]]
    return value

class RedactionMiddleware:
    def __init__(self, app):
        self.app = app
    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        async def wrapped(message):
            if message.get("type") == "http.response.body":
                try:
                    payload = json.loads(message["body"])
                    payload = redact(payload)
                    body = json.dumps(payload).encode()
                    headers = [(k, v) for k, v in scope.get("headers", [])]
                    message = {**message, "body": body, "headers": headers}
                except Exception:
                    pass
            await send(message)
        await self.app(scope, receive, wrapped)
