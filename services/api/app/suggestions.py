"""Default chat questions, grouped by theme and personalized to the user's top categories."""
from sqlalchemy.orm import Session

from . import analytics
from .config import CATEGORIES

# suggestion id -> intent (also used by chat.py when the question came from a default)
INTENT_BY_ID = {
    "save_x": "savings_plan", "save_easy": "savings_plan",
    "cat_expensive": "category_cost", "cat_vs_others": "category_cost", "why_top": "category_cost",
    "why_more": "trend", "where_money": "overview",
    "cut_recurring": "subscriptions",
    "budget_cat": "budget",
}

_CATS = [c for c in CATEGORIES if c != "Other"]


def _category_param(default: str) -> dict:
    return {"name": "category", "type": "category", "label": "Category", "default": default, "options": _CATS}


def _amount_param(default: int) -> dict:
    return {"name": "amount", "type": "number", "label": "Amount per month ($)", "default": default, "min": 10, "max": 5000}


def build(db: Session, user_id: str) -> dict:
    as_of = analytics.user_as_of(db, user_id)
    cats = analytics.by_category(db, user_id, 30, as_of)
    top = [c["category"] for c in cats[:3]] or ["Groceries"]
    monthly = analytics.summary(db, user_id, 30, as_of)["total_spend_usd"]
    amount = max(20, int(round(monthly * 0.1 / 5.0) * 5))
    top1 = top[0]

    def q(qid, template, params=None, **kw):
        defaults = {p["name"]: p["default"] for p in (params or [])}
        text = template
        for k, v in defaults.items():
            text = text.replace("{" + k + "}", str(v))
        return {"id": qid, "intent": INTENT_BY_ID[qid], "template": template, "text": text, "params": params or [], **kw}

    themes = [
        {"id": "save_money", "title": "Save money", "questions": [
            q("save_x", "Where should I spend less to save ${amount}/month?", [_amount_param(amount)]),
            q("save_easy", "What is the easiest way for me to cut spending this month?"),
        ]},
        {"id": "check_category", "title": "Check a category", "questions": [
            q("cat_expensive", "Is {category} really expensive for me?", [_category_param(top1)]),
            q("cat_vs_others", "How does my {category} spending compare to other Pocket users?", [_category_param(top1)]),
            q("why_top", "Why is {category} my biggest expense?", [_category_param(top1)]),
        ]},
        {"id": "trends", "title": "Trends", "questions": [
            q("why_more", "Why did I spend more this month?"),
            q("where_money", "Where does most of my money go?"),
        ]},
        {"id": "subscriptions", "title": "Subscriptions", "questions": [
            q("cut_recurring", "Which recurring payments can I cut?"),
        ]},
        {"id": "budget", "title": "Budget", "questions": [
            q("budget_cat", "What budget should I set for {category}?", [_category_param(top1)]),
        ]},
    ]
    return {"user_id": user_id, "top_categories": top, "themes": themes}
