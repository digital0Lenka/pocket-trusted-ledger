"""Fact-checker: every $ amount and % in generated text must exist in the verified aggregates (pure)."""
import re
from dataclasses import dataclass, field

AMOUNT_RE = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?")
PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s?%")

USD_TOL = 0.01
PCT_TOL = 0.05


def extract_amounts(text: str) -> list[float]:
    out = []
    for whole, frac in AMOUNT_RE.findall(text or ""):
        out.append(float(whole.replace(",", "") + ("." + frac if frac else "")))
    return out


def extract_percents(text: str) -> list[float]:
    return [float(m) for m in PCT_RE.findall(text or "")]


def collect_allowed(facts, extra_usd: tuple = ()) -> tuple[list[float], list[float]]:
    """Walk the facts structure. Keys ending in `_usd` are allowed amounts, keys ending in `_pct` allowed percents."""
    usd: list[float] = [abs(float(x)) for x in extra_usd]
    pct: list[float] = []

    def walk(node, key=""):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, k)
        elif isinstance(node, (list, tuple)):
            for v in node:
                walk(v, key)
        elif isinstance(node, (int, float)) and not isinstance(node, bool):
            if key.endswith("_usd"):
                usd.append(abs(float(node)))
            elif key.endswith("_pct"):
                pct.append(abs(float(node)))

    walk(facts)
    return usd, pct


@dataclass
class FactCheckResult:
    passed: bool
    checked: list[dict] = field(default_factory=list)
    mismatches: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"passed": self.passed, "checked": self.checked, "mismatches": self.mismatches}


def _close(value: float, allowed: list[float], tol: float) -> bool:
    return any(abs(abs(value) - a) <= tol + 1e-9 for a in allowed)


def check_text(text: str, allowed_usd: list[float], allowed_pct: list[float],
               extra_values: list[float] | None = None) -> FactCheckResult:
    """Check every $ amount and % found in `text` (and optional bare numbers in `extra_values`, treated as $)."""
    checked, mismatches = [], []
    for v in extract_amounts(text):
        ok = _close(v, allowed_usd, USD_TOL)
        checked.append({"kind": "usd", "value": v, "ok": ok})
        if not ok:
            mismatches.append(f"${v:.2f}")
    for v in extract_percents(text):
        ok = _close(v, allowed_pct, PCT_TOL)
        checked.append({"kind": "pct", "value": v, "ok": ok})
        if not ok:
            mismatches.append(f"{v:g}%")
    for v in extra_values or []:
        ok = _close(float(v), allowed_usd, USD_TOL) or _close(float(v), allowed_pct, PCT_TOL)
        checked.append({"kind": "declared", "value": float(v), "ok": ok})
        if not ok:
            mismatches.append(f"{float(v):g}")
    return FactCheckResult(passed=not mismatches, checked=checked, mismatches=mismatches)
