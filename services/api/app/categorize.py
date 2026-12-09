"""Categorization: learned user rules > static merchant map > bank hint > Gemini batch > Other.

Ambiguous marketplaces (Allegro, Amazon, Zalando, IKEA, Mall Shop) are deliberately NOT in the static map:
the bank hint is used for them, which is where wrong categories come from and where learned rules shine.
"""
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import CATEGORIES, settings
from .dedup import merchant_key
from .events import bus
from .features import compute_features
from .models import Rule, Transaction

STATIC_MAP = {
    "Groceries": ["Lidl", "Biedronka", "Rewe", "Auchan", "Tesco", "Carrefour"],
    "Transport": ["Metro ticket", "Uber", "Orlen", "Shell", "Bolt"],
    "Dining": ["Cafe Luna", "Pizza Corner", "Bistro Olive", "Starbucks", "Uber Eats"],
    "Entertainment": ["Spotify", "Netflix", "Cinema City", "Steam"],
    "Bills": ["Internet Plan", "Energy Co", "Mobile Plan", "Water Utility"],
}
_STATIC = {merchant_key(m): cat for cat, ms in STATIC_MAP.items() for m in ms}


def static_category(merchant: str) -> str | None:
    return _STATIC.get(merchant_key(merchant))


def valid_category(cat: str | None) -> bool:
    return cat in CATEGORIES and cat != "Other"


def _gemini_enabled() -> bool:
    return compute_features(settings.gemini_api_key, settings.gemini_model, settings.jev_base_url,
                            settings.jev_api_key, settings.jev_model)["insights"]


def gemini_categorize(merchants: list[str], user_id: str | None = None) -> dict[str, str]:
    """Batch-categorize unknown merchants with Gemini (JSON output). Returns {} on any failure."""
    from .llm import LlmError, generate_json

    system = (f"You categorize merchants for a personal finance app. Allowed categories: {', '.join(CATEGORIES)}. "
              'Reply with JSON only: {"categories": {"<merchant>": "<category>"}}.')
    prompt = "TASK: categorize\n<FACTS>" + json.dumps({"merchants": merchants}) + "</FACTS>"
    try:
        data = generate_json(kind="categorize", system=system, prompt=prompt, user_id=user_id).data
    except LlmError as exc:
        bus.emit("GEMINI_ERROR", f"categorize failed: {exc}", user_id, level="error")
        return {}
    cats = data.get("categories", {})
    return {m: c for m, c in cats.items() if c in CATEGORIES}


def resolve_category(db: Session, user_id: str, merchant: str, hint: str | None) -> tuple[str, str]:
    """Return (category, source) where source is rule|static|bank|gemini|default."""
    key = merchant_key(merchant)
    rule = db.scalar(select(Rule).where(Rule.user_id == user_id, Rule.merchant_key == key))
    if rule:
        rule.hits += 1
        return rule.category, "rule"
    cat = static_category(merchant)
    if cat:
        return cat, "static"
    if valid_category(hint):
        return hint, "bank"
    if _gemini_enabled():
        guess = gemini_categorize([merchant], user_id).get(merchant)
        if guess and guess != "Other":
            return guess, "gemini"
    return "Other", "default"


def learn_rule(db: Session, txn: Transaction, new_category: str) -> tuple[Rule, bool, list[Transaction]]:
    """User corrected `txn`: store the merchant rule and re-categorize the user's other txns of that merchant.

    Returns (rule, rule_is_new, other_recategorized_transactions)."""
    key = merchant_key(txn.merchant)
    rule = db.scalar(select(Rule).where(Rule.user_id == txn.user_id, Rule.merchant_key == key))
    is_new = rule is None
    if rule is None:
        rule = Rule(user_id=txn.user_id, merchant_key=key, merchant=txn.merchant, category=new_category,
                    origin="user_correction", learned_from_txn=txn.bank_txn_id or str(txn.id), hits=0)
        db.add(rule)
    else:
        rule.category = new_category
    changed = []
    same_merchant = db.scalars(select(Transaction).where(Transaction.user_id == txn.user_id)).all()
    for t in same_merchant:
        if t.id != txn.id and merchant_key(t.merchant) == key and t.category != new_category:
            t.original_category = t.original_category or t.category
            t.category, t.category_source = new_category, "rule"
            changed.append(t)
    return rule, is_new, changed
