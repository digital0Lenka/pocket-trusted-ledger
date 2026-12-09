"""Settings (env vars) and constants. Every value has a default so unit tests can import this module."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str = "postgresql+psycopg://pocket:pocket@db:5432/pocket"
    bank_url: str = "http://bank:8081"
    bank_webhook_secret: str = "change-me"
    webhook_tolerance_seconds: int = 300  # replay window
    web_origin: str = "http://localhost:3000"
    data_dir: str = "/data"

    reconcile_interval_seconds: int = 60
    chat_rate_limit_per_min: int = 20

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_base_url: str = ""      # empty = real Google endpoint; set to the ai-stub in tests
    gemini_transport: str = "sdk"  # "sdk" (google-genai) or "rest" (raw generateContent call)

    jev_base_url: str = ""         # OpenAI-compatible base, e.g. https://jev.example.com/v1
    jev_api_key: str = ""
    jev_model: str = ""


settings = Settings()

CATEGORIES = ["Groceries", "Transport", "Dining", "Shopping", "Bills", "Entertainment", "Other"]

# Case prices, USD per 1M tokens (input, output).
PRICE_LITE = (0.35, 1.50)
PRICE_PRO = (3.00, 15.00)
