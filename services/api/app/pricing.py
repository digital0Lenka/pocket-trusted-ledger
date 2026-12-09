"""LLM cost estimation with the case prices (pure)."""
from .config import PRICE_LITE, PRICE_PRO


def price_for(model: str) -> tuple[float, float]:
    """(input, output) USD per 1M tokens. 'pro' models use the Pro price, everything else the Lite price."""
    return PRICE_PRO if "pro" in (model or "").lower() else PRICE_LITE


def cost_usd(model: str, tokens_in: int, tokens_out: int) -> float:
    p_in, p_out = price_for(model)
    return round((tokens_in * p_in + tokens_out * p_out) / 1_000_000, 6)
