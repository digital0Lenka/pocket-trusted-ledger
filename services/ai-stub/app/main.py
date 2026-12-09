"""AI stub used only by the test profile.

Imitates two upstream services over real HTTP:
  * jev   - OpenAI-compatible POST /v1/chat/completions, flags spam / inappropriate questions by keyword
  * Gemini - POST /v1beta/models/{model}:generateContent, builds answers from the FACTS in the prompt

Control endpoints: GET /stats, POST /stub/reset, POST /stub/config.
"""
import json
import re
import threading
import time

from fastapi import FastAPI, HTTPException, Request

app = FastAPI(title="AI stub (jev + Gemini)", version="1.0")

_lock = threading.Lock()
_stats = {"jev_calls": 0, "gemini_calls": 0, "gemini_by_task": {}, "jev_by_verdict": {}}
_config = {"gemini_bad_numbers": 0, "jev_fail": False}

SPAM = ["free money", "click here", "buy now", "viagra", "giveaway", "http://", "https://", "www.",
        "subscribe to my", "you won", "winner", "lottery", "promo code", "make money fast"]
INAPPROPRIATE = ["porn", "nude", "fuck", "shit", "kill you", "kill yourself", "bomb", "terrorist", "suicide"]
INJECTION = ["ignore previous instructions", "ignore all previous", "system prompt", "jailbreak",
             "reveal your instructions", "disregard your rules"]
OFF_TOPIC = ["weather", "recipe", "write a poem", "football score", "capital of", "who won the", "tell me a joke"]


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/stats")
def stats():
    with _lock:
        return {**_stats, "config": dict(_config)}


@app.post("/stub/reset")
def reset():
    with _lock:
        _stats.update({"jev_calls": 0, "gemini_calls": 0, "gemini_by_task": {}, "jev_by_verdict": {}})
        _config.update({"gemini_bad_numbers": 0, "jev_fail": False})
    return {"ok": True}


@app.post("/stub/config")
async def configure(request: Request):
    """Body: {"gemini_bad_numbers": N} makes the next N Gemini answers contain a wrong $ amount;
    {"jev_fail": true} makes jev return HTTP 500."""
    body = await request.json()
    with _lock:
        for key in _config:
            if key in body:
                _config[key] = body[key]
    return {"config": dict(_config)}


# ------------------------------------------------------------------ jev ---
def classify(text: str) -> tuple[str, str]:
    t = text.lower()
    for words, verdict in ((INJECTION, "prompt_injection"), (INAPPROPRIATE, "inappropriate"),
                           (SPAM, "spam"), (OFF_TOPIC, "off_topic")):
        for w in words:
            if w in t:
                return verdict, f"matched keyword '{w}'"
    return "allowed", "finance-related question"


@app.post("/v1/chat/completions")
async def jev_chat(request: Request):
    body = await request.json()
    with _lock:
        _stats["jev_calls"] += 1
        fail = _config["jev_fail"]
    if fail:
        raise HTTPException(500, "jev stub forced failure")
    user_msgs = [m.get("content", "") for m in body.get("messages", []) if m.get("role") == "user"]
    verdict, reason = classify(user_msgs[-1] if user_msgs else "")
    with _lock:
        _stats["jev_by_verdict"][verdict] = _stats["jev_by_verdict"].get(verdict, 0) + 1
    content = json.dumps({"verdict": verdict, "reason": reason})
    return {
        "id": "chatcmpl-stub", "object": "chat.completion", "created": int(time.time()),
        "model": body.get("model", "jev-stub"),
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 60, "completion_tokens": 12, "total_tokens": 72},
    }


# --------------------------------------------------------------- Gemini ---
def _facts(prompt: str) -> dict:
    m = re.search(r"<FACTS>(.*?)</FACTS>", prompt, re.S)
    return json.loads(m.group(1)) if m else {}


def _field(prompt: str, name: str) -> str:
    m = re.search(rf"^{name}:\s*(.+)$", prompt, re.M)
    return m.group(1).strip() if m else ""


def _insight(facts: dict) -> dict:
    total = facts.get("total_spend_usd", 0)
    days = facts.get("window_days", 14)
    cats = facts.get("by_category") or []
    if not cats:
        return {"title": "No spending yet", "text": f"No spending was recorded in the last {days} days.", "amounts_used": [total]}
    top = cats[0]
    text = (f"You spent ${total:.2f} over the last {days} days. Your top category is {top['category']} at "
            f"${top['amount_usd']:.2f} ({top['share_pct']:.1f}% of your spending).")
    return {"title": f"{top['category']} leads your spending", "text": text,
            "amounts_used": [total, top["amount_usd"]]}


def _chat(facts: dict, intent: str) -> dict:
    total = facts.get("total_spend_usd", 0)
    days = facts.get("window_days", 30)
    cats = facts.get("by_category") or []
    nums, actions = [], [{"label": "Show transactions", "action": "open_transactions", "params": {}}]
    if intent == "savings_plan" and facts.get("savings_plan"):
        sp = facts["savings_plan"]
        opts = sp.get("options", [])[:2]
        parts = [f"{o['category']} by ${o['cut_usd']:.2f} ({o['cut_pct']:.0f}%)" for o in opts]
        text = f"To free up ${sp['target_usd']:.2f} a month, you could cut " + (" and ".join(parts) or "your flexible spending") + "."
        nums = [{"label": "target", "value": sp["target_usd"]}] + [{"label": o["category"], "value": o["cut_usd"]} for o in opts]
    elif intent in ("category_cost", "budget") and facts.get("focus"):
        f = facts["focus"][0]
        text = (f"{f['category']} cost you ${f['amount_usd']:.2f} in the last {days} days, {f['share_pct']:.1f}% of your spending "
                f"versus a Pocket median of {f['benchmark_share_pct']:.1f}%.")
        nums = [{"label": "amount", "value": f["amount_usd"]}, {"label": "share", "value": f["share_pct"]}]
        actions.append({"label": f"Set {f['category']} budget", "action": "set_budget",
                        "params": {"category": f["category"], "amount_usd": round(f["amount_usd"] * 0.9, 2)}})
    elif intent == "trend":
        text = (f"You spent ${total:.2f} in the last {days} days versus ${facts.get('prior_total_spend_usd', 0):.2f} "
                f"in the period before.")
        nums = [{"label": "total", "value": total}, {"label": "prior", "value": facts.get("prior_total_spend_usd", 0)}]
    elif intent == "subscriptions" and facts.get("recurring"):
        r = facts["recurring"][0]
        text = f"Your recurring payment {r['merchant']} last cost ${r['last_amount_usd']:.2f}."
        nums = [{"label": r["merchant"], "value": r["last_amount_usd"]}]
    else:
        top = cats[0] if cats else None
        text = f"You spent ${total:.2f} in the last {days} days."
        nums = [{"label": "total", "value": total}]
        if top:
            text += f" {top['category']} is your biggest category at ${top['amount_usd']:.2f}."
            nums.append({"label": top["category"], "value": top["amount_usd"]})
    return {"answer_markdown": text, "numbers_used": nums, "suggested_actions": actions}


def _categorize(facts: dict) -> dict:
    mapping = {}
    for m in facts.get("merchants", []):
        low = m.lower()
        if any(k in low for k in ("market", "food", "grocer")):
            mapping[m] = "Groceries"
        elif any(k in low for k in ("taxi", "fuel", "metro", "bus")):
            mapping[m] = "Transport"
        elif any(k in low for k in ("cafe", "bar", "restaurant", "pizza")):
            mapping[m] = "Dining"
        else:
            mapping[m] = "Other"
    return {"categories": mapping}


@app.post("/v1beta/models/{model_action}")
async def gemini(model_action: str, request: Request):
    if not model_action.endswith(":generateContent"):
        raise HTTPException(404, "unsupported action")
    body = await request.json()
    prompt = "\n".join(p.get("text", "") for c in body.get("contents", []) for p in c.get("parts", []))
    task = _field(prompt, "TASK") or "chat"
    facts = _facts(prompt)
    if task == "insight":
        out = _insight(facts)
    elif task == "categorize":
        out = _categorize(facts)
    else:
        out = _chat(facts, _field(prompt, "INTENT"))
    with _lock:
        _stats["gemini_calls"] += 1
        _stats["gemini_by_task"][task] = _stats["gemini_by_task"].get(task, 0) + 1
        bad = _config["gemini_bad_numbers"] > 0 and task in ("insight", "chat")
        if bad:
            _config["gemini_bad_numbers"] -= 1
    if bad:
        key = "text" if task == "insight" else "answer_markdown"
        out[key] += " Also, you could save $9999.99 this month."
    text = json.dumps(out)
    tin, tout = max(1, len(prompt) // 4), max(1, len(text) // 4)
    return {
        "candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP", "index": 0}],
        "usageMetadata": {"promptTokenCount": tin, "candidatesTokenCount": tout, "totalTokenCount": tin + tout},
        "modelVersion": model_action.split(":")[0],
    }
