"""Feature flags derived from configuration (pure)."""


def jev_configured(jev_base_url: str, jev_api_key: str, jev_model: str) -> bool:
    return bool(jev_base_url.strip() and jev_api_key.strip() and jev_model.strip())


def compute_features(gemini_api_key: str, gemini_model: str, jev_base_url: str, jev_api_key: str, jev_model: str) -> dict:
    """Both AI features need Gemini. The chat guard is jev when it is configured, otherwise a Gemini classifier call."""
    gemini_ok = bool(gemini_api_key.strip())
    jev_ok = jev_configured(jev_base_url, jev_api_key, jev_model)
    reasons = {}
    if not gemini_ok:
        reasons["insights"] = "GEMINI_API_KEY is not set"
        reasons["chat"] = "GEMINI_API_KEY is not set"
    guard = ("jev" if jev_ok else "gemini") if gemini_ok else None
    return {"insights": gemini_ok, "chat": gemini_ok, "gemini_model": gemini_model if gemini_ok else None,
            "guard": guard, "reasons": reasons}
