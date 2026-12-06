"""Minimal model client. Two providers over plain HTTPS (no SDK pin), keys only from environment variables.
  FACTORY_PROVIDER = anthropic (default) | openai      FACTORY_MODEL (default claude-sonnet-5-5)
  ANTHROPIC_API_KEY / OPENAI_API_KEY                   FACTORY_BASE_URL (optional, OpenAI-compatible servers)
Every call is appended to a JSONL ledger so the technical write-up can declare exactly which model did what."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Protocol

import httpx


class LLM(Protocol):
    def complete(self, system: str, user: str, *, purpose: str, max_tokens: int = 8000) -> str: ...


class LLMError(RuntimeError):
    pass


def extract_json(text: str):
    """Pull the first JSON object or array out of a reply, tolerating code fences and chatter around it."""
    t = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if fence:
        t = fence.group(1).strip()
    # try whichever bracket opens first, so an array of objects is not mistaken for its first object
    pairs = sorted((("{", "}"), ("[", "]")), key=lambda p: (t.find(p[0]) == -1, t.find(p[0])))
    for opener, closer in pairs:
        a, b = t.find(opener), t.rfind(closer)
        if a != -1 and b > a:
            try:
                return json.loads(t[a:b + 1])
            except json.JSONDecodeError:
                continue
    raise LLMError("reply did not contain valid JSON")


class HttpLLM:
    def __init__(self, ledger: Path | None = None):
        self.provider = os.environ.get("FACTORY_PROVIDER", "anthropic").lower()
        self.model = os.environ.get("FACTORY_MODEL", "claude-sonnet-5-5")
        self.ledger = ledger
        key_var = "ANTHROPIC_API_KEY" if self.provider == "anthropic" else "OPENAI_API_KEY"
        self.key = os.environ.get(key_var, "")
        if not self.key:
            raise LLMError(f"{key_var} is not set. Export it in your shell; never write keys into files.")
        self.base = os.environ.get("FACTORY_BASE_URL") or ("https://api.anthropic.com" if self.provider == "anthropic" else "https://api.openai.com")

    def complete(self, system: str, user: str, *, purpose: str, max_tokens: int = 8000) -> str:
        last: Exception | None = None
        for attempt in range(4):
            try:
                text = self._call(system, user, max_tokens)
                self._log(purpose, len(system) + len(user), len(text))
                return text
            except (httpx.HTTPError, LLMError) as e:
                last = e
                time.sleep(2 ** attempt)
        raise LLMError(f"model call failed after retries: {last}")

    def _call(self, system: str, user: str, max_tokens: int) -> str:
        if self.provider == "anthropic":
            r = httpx.post(f"{self.base}/v1/messages", timeout=300,
                           headers={"x-api-key": self.key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                           json={"model": self.model, "max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": user}]})
            r.raise_for_status()
            return "".join(b.get("text", "") for b in r.json().get("content", []))
        r = httpx.post(f"{self.base}/v1/chat/completions", timeout=300, headers={"authorization": f"Bearer {self.key}"},
                       json={"model": self.model, "max_tokens": max_tokens, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]

    def _log(self, purpose: str, n_in: int, n_out: int) -> None:
        if self.ledger:
            self.ledger.parent.mkdir(parents=True, exist_ok=True)
            with self.ledger.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.time(), "provider": self.provider, "model": self.model, "purpose": purpose, "chars_in": n_in, "chars_out": n_out}) + "\n")


class ScriptedLLM:
    """Test double: returns canned replies in order. Lets the whole pipeline run in unit tests with no network."""
    def __init__(self, replies: list[str]):
        self.replies = list(replies)
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str, *, purpose: str, max_tokens: int = 8000) -> str:
        self.calls.append((purpose, user))
        if not self.replies:
            raise LLMError("ScriptedLLM ran out of replies")
        return self.replies.pop(0)
