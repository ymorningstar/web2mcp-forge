"""BYOK provider catalog, encrypted key lookup, fallback chains, and circuit breaker."""

from __future__ import annotations

import asyncio
import json
import random
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from .vault import Vault


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    category: str
    kind: str
    base_url: str
    env: str
    free: bool = False
    price_in: float = 0.0
    price_out: float = 0.0


CLOUD_FREE = [
    ("nvidia", "NVIDIA NIM", "https://integrate.api.nvidia.com/v1", True),
    ("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", True),
    ("groq", "Groq", "https://api.groq.com/openai/v1", True),
    ("cerebras", "Cerebras", "https://api.cerebras.ai/v1", True),
    ("sambanova", "SambaNova", "https://api.sambanova.ai/v1", True),
    ("gemini", "Google Gemini (AI Studio)", "https://generativelanguage.googleapis.com/v1beta/openai", True),
    ("huggingface", "Hugging Face Router", "https://router.huggingface.co/v1", True),
    ("cloudflare", "Cloudflare Workers AI", "https://api.cloudflare.com/client/v4/accounts", True),
    ("github", "GitHub Copilot / Models", "https://models.github.ai/inference", True),
    ("pollinations", "Pollinations Free", "https://text.pollinations.ai/openai", True),
    ("clinepass", "ClinePass", "https://api.cline.bot/api/v1", True),
    ("kilo", "Kilo.ai", "https://api.kilocode.ai/api/openrouter", True),
    ("opencode-zen", "OpenCode Zen", "https://opencode.ai/zen/v1", True),
    ("opencode-go", "OpenCode Go", "https://opencode.ai/go/v1", True),
    ("vercel", "Vercel AI Gateway", "https://ai-gateway.vercel.sh/v1", True),
]
FLAGSHIP = [
    ("anthropic", "Anthropic", "https://api.anthropic.com", False),
    ("openai", "OpenAI API", "https://api.openai.com/v1", False),
    ("chatgpt", "OpenAI / ChatGPT", "https://api.openai.com/v1", False),
    ("vertex", "Google Vertex AI", "https://aiplatform.googleapis.com", False),
    ("bedrock", "Amazon Bedrock", "https://bedrock-runtime.us-east-1.amazonaws.com", False),
    ("azure", "Azure OpenAI", "https://YOUR.openai.azure.com/openai", False),
    ("xai", "xAI Grok", "https://api.x.ai/v1", False),
    ("deepseek", "DeepSeek", "https://api.deepseek.com/v1", False),
    ("mistral", "Mistral", "https://api.mistral.ai/v1", False),
    ("codestral", "Codestral", "https://codestral.mistral.ai/v1", False),
    ("cohere", "Cohere", "https://api.cohere.com/v2", False),
]
GLOBAL = [
    ("together", "Together AI"), ("deepinfra", "DeepInfra"), ("fireworks", "Fireworks AI"),
    ("nebius", "Nebius Token Factory"), ("novita", "Novita AI"), ("dashscope", "Alibaba Cloud DashScope"),
    ("qwen-token", "QwenCloud Token"), ("qwen-coding", "QwenCloud Coding"), ("kimi", "Kimi"),
    ("kimi-code", "Kimi Code"), ("minimax", "MiniMax"), ("siliconflow", "SiliconFlow"),
    ("zai", "Z.ai"), ("zai-api", "Z.ai API"), ("chutes", "Chutes"), ("featherless", "Featherless AI"),
    ("scaleway", "Scaleway"), ("wandb", "W&B Inference"), ("lightning", "Lightning AI"),
    ("poolside", "Poolside AI"), ("zenmux", "ZenMux"), ("opper", "Opper"), ("tokenrouter", "TokenRouter"),
    ("nararoute", "NaraRoute"), ("orcarouter", "OrcaRouter"), ("atlas", "Atlas Cloud"), ("wafer", "Wafer"),
    ("agnes", "Agnes AI"), ("llm7", "LLM7.io"), ("experiential", "Experiential Labs"),
    ("cheaper", "Cheaper Inference"), ("xkiro", "xKiro"), ("ollama-cloud", "Ollama Cloud"),
]
LOCAL = [
    ("ollama", "Ollama", "http://127.0.0.1:11434/v1"),
    ("lmstudio", "LM Studio", "http://127.0.0.1:1234/v1"),
    ("llamacpp", "LLaMA.cpp", "http://127.0.0.1:8080/v1"),
]
CUSTOM = [
    ("custom-openai-chat", "Custom OpenAI Chat", "https://example.com/v1"),
    ("custom-openai-responses", "Custom OpenAI Responses", "https://example.com/v1"),
    ("custom-anthropic", "Custom Anthropic Messages", "https://example.com"),
]


def _slug(name: str) -> str:
    return "".join(character if character.isalnum() else "-" for character in name.lower()).strip("-")


PROVIDERS: tuple[Provider, ...] = (
    tuple(
        Provider(pid, name, "cloud/free", "openai", url, f"{pid.upper().replace('-', '_')}_API_KEY", free)
        for pid, name, url, free in CLOUD_FREE
    )
    + tuple(
        Provider(pid, name, "flagship", "anthropic" if pid == "anthropic" else "cohere" if pid == "cohere" else "openai", url, f"{pid.upper()}_API_KEY")
        for pid, name, url, _ in FLAGSHIP
    )
    + tuple(
        Provider(pid, name, "global", "openai", f"https://api.{pid}.example/v1", f"{pid.upper().replace('-', '_')}_API_KEY")
        for pid, name in GLOBAL
    )
    + tuple(Provider(pid, name, "local", "openai", url, "", True) for pid, name, url in LOCAL)
    + tuple(Provider(pid, name, "custom", "anthropic" if "anthropic" in pid else "openai", url, "", False) for pid, name, url in CUSTOM)
)
PROVIDER_BY_ID = {provider.id: provider for provider in PROVIDERS}


def catalog_payload() -> list[dict[str, Any]]:
    return [
        {
            "id": provider.id,
            "name": provider.name,
            "category": provider.category,
            "kind": provider.kind,
            "base_url": provider.base_url,
            "env": provider.env,
            "free": provider.free,
        }
        for provider in PROVIDERS
    ]


@dataclass
class Breaker:
    state: str = "closed"
    failures: int = 0
    opened_at: float = 0.0

    def allow(self, now: float, cooldown: float = 30.0) -> bool:
        if self.state == "closed":
            return True
        if self.state == "open" and now - self.opened_at >= cooldown:
            self.state = "half-open"
            return True
        return False

    def success(self) -> None:
        self.state = "closed"
        self.failures = 0

    def failure(self, now: float, threshold: int = 3) -> None:
        self.failures += 1
        if self.failures >= threshold:
            self.state = "open"
            self.opened_at = now

    def snapshot(self) -> dict[str, Any]:
        return {"state": self.state, "failures": self.failures}


@dataclass
class Router:
    vault: Vault
    ledger_path: str | Path = "usage.db"
    stage_order: dict[str, list[str]] = field(
        default_factory=lambda: {
            "synthesis": ["anthropic", "openai", "gemini", "groq", "ollama"],
            "tagging": ["groq", "gemini", "ollama", "openai"],
            "embedding": ["gemini", "openai", "ollama"],
        }
    )
    breakers: dict[str, Breaker] = field(default_factory=dict)
    clock: Callable[[], float] = time.time
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep

    def __post_init__(self) -> None:
        Path(self.ledger_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.ledger_path), check_same_thread=False)
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS usage (
                ts REAL NOT NULL, provider TEXT NOT NULL, stage TEXT NOT NULL,
                prompt_tokens INTEGER NOT NULL, completion_tokens INTEGER NOT NULL,
                cost_usd REAL NOT NULL, ok INTEGER NOT NULL, error TEXT
            );
            """
        )

    def breaker(self, provider_id: str) -> Breaker:
        return self.breakers.setdefault(provider_id, Breaker())

    def candidates(self, stage: str) -> list[Provider]:
        order = self.stage_order.get(stage, self.stage_order["synthesis"])
        ordered = [PROVIDER_BY_ID[pid] for pid in order if pid in PROVIDER_BY_ID]
        for provider in PROVIDERS:
            if provider not in ordered and (provider.category == "local" or provider.id in self.vault.provider_ids()):
                ordered.append(provider)
        return ordered

    def _key(self, provider: Provider) -> str | None:
        if provider.category == "local":
            return "local"
        return self.vault.get_key(provider.id)

    async def discover_models(
        self,
        provider_id: str,
        *,
        base_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> dict[str, Any]:
        provider = PROVIDER_BY_ID.get(provider_id)
        if provider is None:
            raise ProviderError(f"unknown provider {provider_id}")
        key = self._key(provider) or ""
        base = (base_url or provider.base_url).rstrip("/")
        headers: dict[str, str] = {}
        if provider.kind == "anthropic":
            url = base + "/v1/models"
            headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
        elif provider_id == "gemini":
            url = "https://generativelanguage.googleapis.com/v1beta/models"
            headers = {"x-goog-api-key": key}
        elif provider.category == "local":
            url = base + "/api/tags" if "11434" in base else base + "/models"
            headers = {"authorization": f"Bearer {key or 'local'}"}
        elif provider_id == "pollinations":
            url = "https://text.pollinations.ai/models"
        else:
            url = base + "/models"
            headers = {"authorization": f"Bearer {key}"}
        try:
            async with httpx.AsyncClient(timeout=20, transport=transport) as client:
                response = await client.get(url, headers=headers)
            if response.status_code >= 400:
                raise ProviderError(f"HTTP {response.status_code}")
            payload = response.json()
            models: list[str] = []
            if isinstance(payload, dict):
                rows = payload.get("data") or payload.get("models") or payload.get("tags") or []
                for row in rows:
                    if isinstance(row, str):
                        models.append(row)
                    elif isinstance(row, dict):
                        name = row.get("id") or row.get("name") or row.get("model")
                        if name:
                            models.append(str(name).split("/")[-1] if provider_id == "gemini" else str(name))
            elif isinstance(payload, list):
                models = [str(item.get("id") if isinstance(item, dict) else item) for item in payload]
            return {"provider": provider_id, "models": sorted(set(models)), "source": "live", "endpoint": url}
        except Exception as error:
            curated = {
                "anthropic": ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"],
                "openai": ["gpt-4o-mini", "gpt-4o", "o1-mini"],
                "gemini": ["gemini-2.0-flash", "gemini-1.5-pro"],
                "ollama": ["llama3.2", "qwen2.5", "mistral"],
            }.get(provider_id, [])
            return {
                "provider": provider_id,
                "models": curated,
                "source": "curated",
                "endpoint": url,
                "error": str(error)[:200],
                "manual_entry": True,
            }

    async def complete(
        self,
        stage: str,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        max_attempts: int = 4,
    ) -> dict[str, Any]:
        candidates = [provider for provider in self.candidates(stage) if self._key(provider) and self.breaker(provider.id).allow(self.clock())]
        if not candidates:
            raise ProviderError("no provider with a key is available; add one to the encrypted vault")
        errors: list[str] = []
        attempts = 0
        for provider in candidates:
            if attempts >= max_attempts:
                break
            attempts += 1
            try:
                response = await self._call(provider, messages, model, transport)
                self.breaker(provider.id).success()
                self._record(provider, stage, response, ok=True)
                return {
                    "provider": provider.id,
                    "provider_name": provider.name,
                    "content": response["content"],
                    "usage": response.get("usage", {}),
                    "attempts": attempts,
                }
            except Exception as error:
                self.breaker(provider.id).failure(self.clock())
                errors.append(f"{provider.id}: {error}")
                self._record(provider, stage, {"usage": {}}, ok=False, error=str(error)[:300])
                delay = min(8.0, 0.5 * (2 ** (attempts - 1))) * (0.5 + random.random() / 2)
                await self.sleep(delay)
        raise ProviderError("all providers failed: " + " | ".join(errors))

    async def _call(
        self,
        provider: Provider,
        messages: list[dict[str, str]],
        model: str | None,
        transport: httpx.AsyncBaseTransport | None,
    ) -> dict[str, Any]:
        key = self._key(provider)
        headers = {"content-type": "application/json"}
        if provider.kind == "anthropic":
            url = provider.base_url.rstrip("/") + "/v1/messages"
            headers.update({"x-api-key": key or "", "anthropic-version": "2023-06-01"})
            body = {
                "model": model or "claude-sonnet-5-5",
                "max_tokens": 1024,
                "messages": messages,
            }
        elif provider.kind == "cohere":
            raise ProviderError("Cohere v2 is catalogued but not wired into this router yet")
        else:
            url = provider.base_url.rstrip("/") + "/chat/completions"
            headers["authorization"] = f"Bearer {key or 'local'}"
            body = {"model": model or "default", "messages": messages, "temperature": 0}
        async with httpx.AsyncClient(timeout=60, transport=transport) as client:
            response = await client.post(url, headers=headers, json=body)
        if response.status_code in {429, 500, 502, 503, 504}:
            raise ProviderError(f"HTTP {response.status_code}")
        if response.status_code >= 400:
            raise ProviderError(f"HTTP {response.status_code}: {response.text[:160]}")
        data = response.json()
        if provider.kind == "anthropic":
            content = "".join(block.get("text", "") for block in data.get("content", []) if isinstance(block, dict))
            usage = {
                "prompt_tokens": data.get("usage", {}).get("input_tokens", 0),
                "completion_tokens": data.get("usage", {}).get("output_tokens", 0),
            }
        else:
            choices = data.get("choices") or []
            content = choices[0].get("message", {}).get("content", "") if choices else ""
            usage = data.get("usage", {})
        return {"content": content, "usage": usage}

    def _record(
        self,
        provider: Provider,
        stage: str,
        response: dict[str, Any],
        *,
        ok: bool,
        error: str | None = None,
    ) -> None:
        usage = response.get("usage", {}) if isinstance(response, dict) else {}
        prompt = int(usage.get("prompt_tokens") or 0)
        completion = int(usage.get("completion_tokens") or 0)
        cost = (prompt * provider.price_in + completion * provider.price_out) / 1_000_000
        self._conn.execute(
            "INSERT INTO usage(ts, provider, stage, prompt_tokens, completion_tokens, cost_usd, ok, error)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (self.clock(), provider.id, stage, prompt, completion, cost, 1 if ok else 0, error),
        )
        self._conn.commit()

    def usage(self) -> dict[str, Any]:
        row = self._conn.execute(
            "SELECT COUNT(*), SUM(prompt_tokens), SUM(completion_tokens), SUM(cost_usd),"
            " SUM(CASE WHEN ok=1 THEN 1 ELSE 0 END) FROM usage"
        ).fetchone()
        return {
            "requests": int(row[0] or 0),
            "prompt_tokens": int(row[1] or 0),
            "completion_tokens": int(row[2] or 0),
            "cost_usd": round(float(row[3] or 0), 6),
            "successful": int(row[4] or 0),
            "providers": {pid: breaker.snapshot() for pid, breaker in self.breakers.items()},
        }

    def close(self) -> None:
        self._conn.close()
