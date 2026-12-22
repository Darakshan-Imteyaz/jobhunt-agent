"""Provider-independent AI access. AI is always optional.

Supported providers (all configured by the user, none required):
* ``none``               – deterministic algorithms only (default)
* ``ollama``             – local Ollama server (http://127.0.0.1:11434)
* ``openai_compatible``  – any OpenAI-compatible endpoint: LM Studio, llama.cpp server,
                           vLLM, or a cloud API with the user's own key. Non-local
                           endpoints require explicit consent because personal data
                           (resume text) would leave the machine.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

log = logging.getLogger(__name__)


class AIUnavailable(RuntimeError):
    pass


def is_local_url(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local")


@dataclass
class AIConfig:
    provider: str = "none"
    base_url: str = ""
    model: str = ""
    embed_model: str = ""
    api_key: str | None = None
    external_consent: bool = False
    timeout: float = 120.0
    use_for_resume: bool = True
    use_for_jobs: bool = True
    use_embeddings: bool = True

    @classmethod
    def from_settings(cls, s: dict | None, api_key: str | None = None) -> "AIConfig":
        s = s or {}
        return cls(provider=s.get("provider", "none"), base_url=(s.get("base_url") or "").rstrip("/"), model=s.get("model", ""),
                   embed_model=s.get("embed_model", ""), api_key=api_key, external_consent=bool(s.get("external_consent")),
                   timeout=float(s.get("timeout", 120)), use_for_resume=s.get("use_for_resume", True),
                   use_for_jobs=s.get("use_for_jobs", True), use_embeddings=s.get("use_embeddings", True))


class AIProvider:
    def __init__(self, cfg: AIConfig):
        self.cfg = cfg

    @property
    def enabled(self) -> bool:
        if self.cfg.provider == "none" or not self.cfg.model and not self.cfg.embed_model:
            return False
        if self.cfg.base_url and not is_local_url(self.cfg.base_url) and not self.cfg.external_consent:
            return False
        return True

    @property
    def label(self) -> str:
        return f"{self.cfg.provider}:{self.cfg.model}" if self.enabled else "none"

    def _base(self) -> str:
        if self.cfg.base_url:
            return self.cfg.base_url
        return "http://127.0.0.1:11434" if self.cfg.provider == "ollama" else ""

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.cfg.api_key:
            h["Authorization"] = f"Bearer {self.cfg.api_key}"
        return h

    async def status(self) -> dict:
        """Probe the provider without loading a model."""
        if self.cfg.provider == "none":
            return {"available": False, "reason": "AI disabled (algorithmic mode)", "models": []}
        if self.cfg.base_url and not is_local_url(self.cfg.base_url) and not self.cfg.external_consent:
            return {"available": False, "reason": "External endpoint configured but data-sharing consent not given", "models": []}
        try:
            async with httpx.AsyncClient(timeout=5) as c:
                if self.cfg.provider == "ollama":
                    r = await c.get(f"{self._base()}/api/tags")
                    r.raise_for_status()
                    models = [m.get("name") for m in r.json().get("models", [])]
                else:
                    r = await c.get(f"{self._base()}/models", headers=self._headers())
                    r.raise_for_status()
                    models = [m.get("id") for m in r.json().get("data", [])]
        except (httpx.HTTPError, ValueError) as e:
            return {"available": False, "reason": f"Cannot reach {self.cfg.provider} at {self._base()}: {e.__class__.__name__}", "models": []}
        missing = [m for m in (self.cfg.model, self.cfg.embed_model) if m and not any(x == m or x.split(":")[0] == m.split(":")[0] for x in models)]
        return {"available": not (self.cfg.model and self.cfg.model in missing), "models": models,
                "reason": f"Model(s) not installed: {', '.join(missing)}" if missing else "ready"}

    async def chat(self, system: str, user: str, json_mode: bool = True, max_tokens: int = 900) -> str:
        if not self.enabled or not self.cfg.model:
            raise AIUnavailable("no generative model configured")
        try:
            async with httpx.AsyncClient(timeout=self.cfg.timeout) as c:
                if self.cfg.provider == "ollama":
                    body = {"model": self.cfg.model, "stream": False,
                            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                            "options": {"temperature": 0.1, "num_predict": max_tokens, "num_ctx": 4096},
                            "keep_alive": "2m"}
                    if json_mode:
                        body["format"] = "json"
                    r = await c.post(f"{self._base()}/api/chat", json=body)
                    r.raise_for_status()
                    return r.json()["message"]["content"]
                body = {"model": self.cfg.model, "temperature": 0.1, "max_tokens": max_tokens,
                        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
                if json_mode:
                    body["response_format"] = {"type": "json_object"}
                r = await c.post(f"{self._base()}/chat/completions", json=body, headers=self._headers())
                if r.status_code == 400 and json_mode:  # some servers reject response_format
                    body.pop("response_format", None)
                    r = await c.post(f"{self._base()}/chat/completions", json=body, headers=self._headers())
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise AIUnavailable(f"{self.cfg.provider} request failed: {e.__class__.__name__}: {e}") from e

    async def chat_json(self, system: str, user: str, max_tokens: int = 900) -> dict:
        txt = await self.chat(system, user, json_mode=True, max_tokens=max_tokens)
        return parse_json_loose(txt)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.enabled or not self.cfg.embed_model or not self.cfg.use_embeddings:
            raise AIUnavailable("no embedding model configured")
        try:
            async with httpx.AsyncClient(timeout=self.cfg.timeout) as c:
                if self.cfg.provider == "ollama":
                    r = await c.post(f"{self._base()}/api/embed", json={"model": self.cfg.embed_model, "input": texts, "keep_alive": "2m"})
                    r.raise_for_status()
                    return r.json()["embeddings"]
                r = await c.post(f"{self._base()}/embeddings", json={"model": self.cfg.embed_model, "input": texts}, headers=self._headers())
                r.raise_for_status()
                return [d["embedding"] for d in r.json()["data"]]
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise AIUnavailable(f"embedding request failed: {e}") from e


def parse_json_loose(txt: str) -> dict:
    txt = txt.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", txt, re.S)
    if m:
        txt = m.group(1)
    start, end = txt.find("{"), txt.rfind("}")
    if start == -1 or end == -1:
        raise AIUnavailable("model did not return JSON")
    try:
        return json.loads(txt[start:end + 1])
    except ValueError as e:
        raise AIUnavailable("model returned invalid JSON") from e
