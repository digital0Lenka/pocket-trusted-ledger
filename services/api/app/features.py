"""Feature flags derived from configuration (pure)."""


def compute_features(gemini_api_key: str, gemini_model: str, jev_base_url: str, jev_api_key: str, jev_model: str) -> dict:
    gemini_ok = bool(gemini_api_key.strip())
    jev_ok = bool(jev_base_url.strip() and jev_api_key.strip() and jev_model.strip())
    insights = gemini_ok
    chat = gemini_ok and jev_ok
    reasons = {}
    if not insights:
        reasons["insights"] = "GEMINI_API_KEY is not set"
    if not chat:
        missing = []
        if not gemini_ok:
            missing.append("GEMINI_API_KEY")
        if not jev_ok:
            missing.append("JEV_BASE_URL/JEV_API_KEY/JEV_MODEL")
        reasons["chat"] = "missing " + ", ".join(missing) + " (chat is never shipped without the jev guard)"
    return {"insights": insights, "chat": chat, "gemini_model": gemini_model if gemini_ok else None,
            "guard": "jev" if jev_ok else None, "reasons": reasons}
