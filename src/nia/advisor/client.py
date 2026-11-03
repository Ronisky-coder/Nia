"""Advisor client: the only place the advisory plane talks to a model.

Provider by environment variable (never logged):
  NIA_PROVIDER=baseten (default): BASETEN_API_KEY; Muse Spark Open, model meta-models/muse-spark-open-1026
  NIA_PROVIDER=meta: MODEL_API_KEY, MODEL_BASE_URL, MODEL_NAME (Meta Model API, OpenAI-compatible)
NIA_DISABLE_MODELS=1 makes every call raise ModelsDisabled, so the edge core and the tests run
with no model at all. A model is never in the real-time path.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal


class ModelsDisabled(RuntimeError):
    pass


ReasoningEffort = Literal["none", "minimal", "low", "medium", "high", "xhigh"]
"""Reasoning levels accepted by the OpenAI-compatible chat endpoint (mirrors its API)."""


@dataclass(frozen=True)
class AdvisorConfig:
    provider: str
    api_key: str = field(repr=False)
    base_url: str | None
    model: str
    timeout_s: float = 60.0
    max_retries: int = 2
    reasoning_effort: ReasoningEffort = "medium"


@dataclass(frozen=True)
class ChatResult:
    text: str
    tool_calls: tuple[dict[str, Any], ...] = ()


def config_from_env(env: Mapping[str, str] | None = None) -> AdvisorConfig:
    env = os.environ if env is None else env
    provider = env.get("NIA_PROVIDER", "baseten").lower()
    if provider == "baseten":
        return AdvisorConfig("baseten", env["BASETEN_API_KEY"], "https://inference.baseten.co/v1",
                             "meta-models/muse-spark-open-1026")
    if provider == "meta":
        return AdvisorConfig("meta", env["MODEL_API_KEY"], env.get("MODEL_BASE_URL") or None,
                             env["MODEL_NAME"])
    raise ValueError(f"unknown NIA_PROVIDER: {provider}")


Transport = Callable[[list[dict[str, Any]], Any], ChatResult]


class AdvisorClient:
    """``transport`` is injectable so tests never touch the network."""

    def __init__(self, config: AdvisorConfig | None = None, *, transport: Transport | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._config = config
        self._transport = transport
        self._sleep = sleep

    def chat(self, messages: list[dict[str, Any]], tools: Any = None) -> ChatResult:
        if os.environ.get("NIA_DISABLE_MODELS") == "1":
            raise ModelsDisabled("NIA_DISABLE_MODELS=1: model calls are switched off")
        send = self._transport or self._openai_transport
        retries = self._config.max_retries if self._config else 0
        last: Exception | None = None
        for attempt in range(retries + 1):
            try:
                return send(messages, tools)
            except Exception as exc:  # noqa: BLE001 - bounded retries, then surface the error
                last = exc
                self._sleep(min(8.0, 0.5 * 2**attempt))
        raise RuntimeError(f"model call failed after {retries + 1} attempts") from last

    def _openai_transport(self, messages: list[dict[str, Any]], tools: Any) -> ChatResult:
        from openai import OpenAI

        cfg = self._config
        if cfg is None:
            raise RuntimeError("no AdvisorConfig: call config_from_env() or pass a transport")
        client = OpenAI(api_key=cfg.api_key, base_url=cfg.base_url, timeout=cfg.timeout_s)
        kwargs: dict[str, Any] = {"model": cfg.model, "messages": messages, "temperature": 1.0,
                                  "top_p": 1.0}
        if tools:
            kwargs["tools"] = tools
        try:
            resp = client.chat.completions.create(reasoning_effort=cfg.reasoning_effort, **kwargs)
        except Exception as exc:  # noqa: BLE001
            if "reasoning" not in str(exc).lower():
                raise
            resp = client.chat.completions.create(**kwargs)
        msg = resp.choices[0].message
        calls = tuple(c.model_dump() for c in (msg.tool_calls or []))
        return ChatResult(msg.content or "", calls)
