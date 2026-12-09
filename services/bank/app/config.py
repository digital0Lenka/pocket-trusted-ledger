"""Bank settings, read once from environment variables."""
import os

DATA_DIR = os.environ.get("DATA_DIR", "/data")
WEBHOOK_SECRET = os.environ.get("BANK_WEBHOOK_SECRET", "change-me")
API_WEBHOOK_URL = os.environ.get("API_WEBHOOK_URL", "http://api:8000/webhooks/bank")
WEBHOOK_TIMEOUT_S = float(os.environ.get("WEBHOOK_TIMEOUT_S", "5"))
