"""Gemini adapter. Real HTTP calls via the google-genai SDK, or a raw generateContent REST call.

GEMINI_TRANSPORT=sdk  (default) uses google-genai; GEMINI_BASE_URL, when set, points the SDK at another host
GEMINI_TRANSPORT=rest posts {GEMINI_BASE_URL or Google}/v1beta/models/{model}:generateContent directly
The e2e stack uses `rest` against the ai-stub (certain to work); real runs use the SDK.
"""
import json
import re
import time
from dataclasses import dataclass
from functools import lru_cache

import httpx

from .config import settings
from .events import bus
from .models import LlmCall
from .pricing import cost_usd
from .db import SessionLocal


class LlmError(Exception):
    pass


@dataclass
class LlmResult:
    text: str
    data: dict
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: int
    model: str


def parse_json_text(text: str) -> dict:
    """Parse a model reply that should be a JSON object (tolerates ``` fences)."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip(), flags=re.I)
    try:
        data = json.loads(cleaned)
    except ValueError as exc:
        raise LlmError(f"model did not return valid JSON: {cleaned[:100]!r}") from exc
    if not isinstance(data, dict):
        raise LlmError("model JSON is not an object")
    return data


@lru_cache(maxsize=1)
def _sdk_client():
    from google import genai
    from google.genai import types

    http_options = types.HttpOptions(base_url=settings.gemini_base_url) if settings.gemini_base_url else None
    return genai.Client(api_key=settings.gemini_api_key, http_options=http_options)


def _sdk_call(system: str, prompt: str) -> tuple[str, int, int]:
    from google.genai import types

    cfg = {"system_instruction": system, "response_mime_type": "application/json", "temperature": 0.2}
    if "flash" in settings.gemini_model and "lite" not in settings.gemini_model:
        cfg["thinking_config"] = types.ThinkingConfig(thinking_budget=0)  # keep answers fast and cheap
    resp = _sdk_client().models.generate_content(
        model=settings.gemini_model, contents=prompt, config=types.GenerateContentConfig(**cfg))
    usage = resp.usage_metadata
    tin = (getattr(usage, "prompt_token_count", 0) or 0) if usage else 0
    tout = ((getattr(usage, "candidates_token_count", 0) or 0) + (getattr(usage, "thoughts_token_count", 0) or 0)) if usage else 0
    return resp.text or "", tin, tout


def _rest_call(system: str, prompt: str) -> tuple[str, int, int]:
    base = (settings.gemini_base_url or "https://generativelanguage.googleapis.com").rstrip("/")
    url = f"{base}/v1beta/models/{settings.gemini_model}:generateContent"
    gen_cfg = {"temperature": 0.2, "responseMimeType": "application/json"}
    if "flash" in settings.gemini_model and "lite" not in settings.gemini_model:
        gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": gen_cfg}
    r = httpx.post(url, json=body, headers={"x-goog-api-key": settings.gemini_api_key}, timeout=60)
    r.raise_for_status()
    data = r.json()
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    usage = data.get("usageMetadata", {})
    return text, usage.get("promptTokenCount", 0), usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)


def generate_json(*, kind: str, system: str, prompt: str, user_id: str | None = None,
                  trace=None) -> LlmResult:
    """Call Gemini, log tokens/cost/latency (DB + event), return the parsed JSON object."""
    t0 = time.perf_counter()
    ok = True
    try:
        if settings.gemini_transport == "rest":
            text, tin, tout = _rest_call(system, prompt)
        else:
            text, tin, tout = _sdk_call(system, prompt)
        data = parse_json_text(text)
    except LlmError:
        ok = False
        raise
    except Exception as exc:  # SDK / network errors of any kind
        ok = False
        raise LlmError(f"Gemini call failed: {exc}") from exc
    finally:
        latency = int((time.perf_counter() - t0) * 1000)
        if not ok:
            with SessionLocal() as s:
                s.add(LlmCall(user_id=user_id, kind=kind, model=settings.gemini_model, latency_ms=latency, ok=False))
                s.commit()
    cost = cost_usd(settings.gemini_model, tin, tout)
    with SessionLocal() as s:
        s.add(LlmCall(user_id=user_id, kind=kind, model=settings.gemini_model, tokens_in=tin, tokens_out=tout,
                      cost_usd=cost, latency_ms=latency, ok=True))
        s.commit()
    msg = f"{tin} in/{tout} out ${cost:.4f}"
    if trace is not None:
        trace.step("GEMINI_CALL", msg, ms=latency, data={"tokens_in": tin, "tokens_out": tout, "cost_usd": cost, "kind": kind})
    else:
        bus.emit("GEMINI_CALL", msg, user_id, {"tokens_in": tin, "tokens_out": tout, "cost_usd": cost, "kind": kind})
    return LlmResult(text, data, tin, tout, cost, latency, settings.gemini_model)
