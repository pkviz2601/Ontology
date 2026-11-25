"""Azure OpenAI (GPT-4o) client with safe fallbacks.

Credentials are read from environment variables, a .env file in the project root, or
Streamlit secrets (copied into the environment by app.py). Keys are never logged or shown.

    AZURE_OPENAI_API_KEY, AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_DEPLOYMENT, AZURE_OPENAI_API_VERSION

If the provider is "none" or credentials are missing, `configured` is False and every AI
feature falls back to deterministic text, so the solution always runs.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from typing import Any

from .config import PROJECT_ROOT, Config

try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env", override=False)
except ImportError:  # python-dotenv is optional
    pass

ENV_KEYS = ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_DEPLOYMENT", "AZURE_OPENAI_API_VERSION")


class LLM:
    """Thin wrapper around AzureOpenAI chat completions."""

    def __init__(self, cfg: Config, client: Any | None = None):
        self.cfg = cfg
        llm = cfg.llm
        self.provider = (llm.get("provider") or "none").lower()
        self.temperature = float(llm.get("temperature", 0.2))
        self.max_tokens = int(llm.get("max_tokens", 700))
        self.deployment = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4o")
        self._client = client
        self.error: str | None = None
        self.usage_sink = None  # callable(dict) -> None; set by the app to record tokens, latency and cost inputs
        if client is None and self.provider == "azure_openai":
            self._client = self._build_client()

    def _build_client(self):
        missing = [k for k in ENV_KEYS[:2] if not os.environ.get(k)]
        if missing:
            self.error = "Missing " + ", ".join(missing)
            return None
        try:
            from openai import AzureOpenAI
        except ImportError:
            self.error = "openai package not installed (pip install openai)"
            return None
        return AzureOpenAI(api_key=os.environ["AZURE_OPENAI_API_KEY"],
                           azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
                           api_version=os.environ.get("AZURE_OPENAI_API_VERSION", "2024-10-21"))

    # ------------------------------------------------------------------ status
    @property
    def configured(self) -> bool:
        return self._client is not None

    @property
    def status(self) -> str:
        if self.provider == "none":
            return "AI off (provider: none)"
        if not self.configured:
            return f"AI not configured: {self.error}"
        endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "")
        host = re.sub(r"^https?://", "", endpoint).split("/")[0]
        return f"Azure OpenAI · deployment '{self.deployment}' · {host}"

    def test_connection(self) -> tuple[bool, str]:
        if not self.configured:
            return False, self.status
        try:
            out = self.complete("Reply with the single word OK.", "Connection test", max_tokens=5, feature="connection_test")
            return True, f"Connected ({out.strip()[:20]})"
        except Exception as exc:  # report the class of error, never the key
            return False, f"{type(exc).__name__}: {str(exc)[:200]}"

    # ------------------------------------------------------------------ calls
    def _log(self, feature: str, t0: float, usage: Any, ok: bool, error: str = "") -> None:
        if not self.usage_sink:
            return
        try:
            self.usage_sink({"ts": datetime.now().isoformat(timespec="seconds"), "feature": feature, "model": self.deployment,
                             "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                             "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
                             "latency_ms": int((time.perf_counter() - t0) * 1000), "ok": int(ok), "error": error})
        except Exception:  # monitoring must never break a user action
            pass

    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             json_mode: bool = False, max_tokens: int | None = None, feature: str = "other"):
        if not self.configured:
            raise RuntimeError(self.status)
        kwargs: dict[str, Any] = dict(model=self.deployment, messages=messages,
                                      temperature=self.temperature,
                                      max_tokens=max_tokens or self.max_tokens)
        if tools:
            kwargs.update(tools=tools, tool_choice="auto")
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        t0 = time.perf_counter()
        try:
            resp = self._client.chat.completions.create(**kwargs)
        except Exception as exc:
            self._log(feature, t0, None, ok=False, error=type(exc).__name__)
            raise
        self._log(feature, t0, getattr(resp, "usage", None), ok=True)
        return resp.choices[0].message

    def complete(self, system: str, user: str, json_mode: bool = False, max_tokens: int | None = None,
                 feature: str = "other") -> str:
        msg = self.chat([{"role": "system", "content": system}, {"role": "user", "content": user}],
                        json_mode=json_mode, max_tokens=max_tokens, feature=feature)
        return msg.content or ""

    def complete_json(self, system: str, user: str, feature: str = "other") -> dict:
        """Always a dict, whatever the model returns.

        `[1, 2]`, `"send"`, `42` and `null` are all valid JSON, and json_mode does not rule them
        out. Every caller then does `.get(...)` on the result, so a non-object answer used to
        crash the critic and the judge panel one line later. A model that did not answer in the
        shape it was asked for has failed; that is reported, not raised.
        """
        text = self.complete(system, user, json_mode=True, feature=feature)
        data = _json_or_none(text)
        if not isinstance(data, dict):
            match = re.search(r"\{.*\}", text, re.S)
            data = _json_or_none(match.group(0)) if match else None
        return data if isinstance(data, dict) else {"error": "model did not return a JSON object",
                                                    "raw": text[:300]}


def _json_or_none(text: str):
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None


RECORD_ID = re.compile(r"\b(?:AST|CUS|DLR|TE|RO|IN|Q|EN|CTR|OFF|BR)\d+[A-Z]?\b")


def ids_preserved(original: str, rewritten: str) -> list[str]:
    """Return record IDs present in the original but missing from the rewrite (empty = OK)."""
    return sorted(set(RECORD_ID.findall(original)) - set(RECORD_ID.findall(rewritten)))


def polish(text: str, cfg: Config, llm: LLM | None = None) -> str:
    """Used by the batch run only when llm.polish_on_run is true."""
    if not cfg.llm.get("polish_on_run"):
        return text
    from .ai import rewrite_explanation
    return rewrite_explanation(text, llm or LLM(cfg))["text"]
