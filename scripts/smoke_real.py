"""Smoke test against the REAL jev and Gemini, using the keys from .env (passed in as environment variables).

Run:  make smoke-real      (or .\\scripts\\run.ps1 smoke-real)
It first checks each upstream directly, then (if the api is reachable) asks the running stack for a chat answer
and an insight, plus a spam question that jev must block.
"""
import json
import os
import sys
import time

import httpx

OK, FAIL = "PASS", "FAIL"
results: list[tuple[str, str, str]] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, OK if ok else FAIL, detail))
    print(f"[{OK if ok else FAIL}] {name} {detail}")


def env(name: str) -> str:
    return os.environ.get(name, "").strip()


def check_jev() -> None:
    base, key, model = env("JEV_BASE_URL"), env("JEV_API_KEY"), env("JEV_MODEL")
    if not (base and key and model):
        print("[SKIP] jev: JEV_BASE_URL / JEV_API_KEY / JEV_MODEL not all set in .env")
        return
    for question, expected in (("Where should I spend less to save $200 a month?", "allowed"),
                               ("WIN FREE MONEY!!! click here http://spam.example", "spam")):
        t0 = time.time()
        try:
            r = httpx.post(base.rstrip("/") + "/chat/completions", timeout=30,
                           headers={"Authorization": f"Bearer {key}"},
                           json={"model": model, "temperature": 0, "messages": [
                               {"role": "system", "content": 'Classify the message as one of allowed|spam|inappropriate|off_topic|prompt_injection. Reply JSON only: {"verdict": "...", "reason": "..."}'},
                               {"role": "user", "content": question}]})
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
            record(f"jev classifies {expected!r} question", expected in content.lower(),
                   f"({int((time.time() - t0) * 1000)}ms) -> {content[:80]!r}")
        except Exception as exc:
            record(f"jev classifies {expected!r} question", False, str(exc)[:150])


def check_gemini() -> None:
    key, model = env("GEMINI_API_KEY"), env("GEMINI_MODEL") or "gemini-3.5-flash-lite"
    if not key:
        print("[SKIP] Gemini: GEMINI_API_KEY not set in .env")
        return
    try:
        from google import genai
        from google.genai import types

        t0 = time.time()
        client = genai.Client(api_key=key)
        resp = client.models.generate_content(
            model=model, contents='Reply with JSON {"ok": true, "word": "pocket"}',
            config=types.GenerateContentConfig(response_mime_type="application/json"))
        data = json.loads(resp.text)
        u = resp.usage_metadata
        record("Gemini via google-genai returns JSON", data.get("ok") is True,
               f"({int((time.time() - t0) * 1000)}ms, {u.prompt_token_count} in / {u.candidates_token_count} out)")
    except Exception as exc:
        record("Gemini via google-genai returns JSON", False, str(exc)[:200])


def check_stack() -> None:
    api = env("SMOKE_API_URL") or "http://api:8000"
    try:
        feats = httpx.get(f"{api}/api/features", timeout=10).json()
    except Exception as exc:
        print(f"[SKIP] running api not reachable at {api} ({exc}); start it with `make up` for the end-to-end part")
        return
    print("features:", feats)
    user = "U0002"
    if feats.get("insights"):
        r = httpx.post(f"{api}/api/insights/generate", json={"user_id": user, "window_days": 14}, timeout=90)
        ins = r.json()
        record("api insight is fact-checked", r.status_code == 200 and ins.get("verified") is True,
               f"-> {ins.get('text', '')[:100]!r} cost ${ins.get('cost_usd')}")
    if feats.get("chat"):
        r = httpx.post(f"{api}/api/chat", json={"user_id": user, "message": "Is food really expensive for me?"}, timeout=90)
        a = r.json()
        record("api chat answer is verified", r.status_code == 200 and a.get("badge") == "verified",
               f"badge={a.get('badge')} gemini_calls={a.get('meta', {}).get('gemini', {}).get('calls')}")
        r = httpx.post(f"{api}/api/chat", json={"user_id": user, "message": "WIN FREE MONEY!!! click here http://spam.example"}, timeout=90)
        a = r.json()
        record("api chat blocks spam with 0 Gemini calls", a.get("blocked") is True and a["meta"]["gemini"]["calls"] == 0,
               f"verdict={a.get('verdict')}")


if __name__ == "__main__":
    check_jev()
    check_gemini()
    check_stack()
    failed = [r for r in results if r[1] == FAIL]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    sys.exit(1 if failed else 0)
