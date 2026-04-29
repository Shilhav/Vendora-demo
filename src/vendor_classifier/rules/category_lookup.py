"""Canonical category dictionary and free-text -> category mapping.

The dictionary itself is loaded from the `Unique Categories Tiering` sheet
in the Vendor Inventory file. We add a small alias map (case-insensitive
substring -> canonical category) for the most common Coupa `Item` / `Desc.`
patterns, seeded from observation of the 18 Tier 1 ICT vendors.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd
from rapidfuzz import fuzz, process

from ..types import Tier


_TIER_TEXT_TO_INT = {"tier 1": 1, "tier 2": 2, "tier 3": 3, "tier 4": 4}


@dataclass
class CategoryLookup:
    canonical: list[str]
    tier_for_category: dict[str, Tier]


def build_lookup(categories_df: pd.DataFrame) -> CategoryLookup:
    canonical: list[str] = []
    tier_map: dict[str, Tier] = {}
    for _, row in categories_df.iterrows():
        cat = str(row.get("Unique Category", "")).strip()
        tier_text = str(row.get("Tier", "")).strip().lower()
        if not cat or cat == "nan":
            continue
        canonical.append(cat)
        t = _TIER_TEXT_TO_INT.get(tier_text)
        if t is not None:
            tier_map[cat] = t  # type: ignore[assignment]
    return CategoryLookup(canonical=canonical, tier_for_category=tier_map)


# --- Alias map for free-text resolution ------------------------------------
# Keys are lowercase substrings; values are the canonical category name they
# should map to. Order matters (first match wins).
_ALIASES: list[tuple[str, str]] = [
    ("aws", "Software"),
    ("amazon web services", "Software"),
    ("microsoft azure", "Software"),
    ("azure", "Software"),
    ("google cloud", "Software"),
    ("gcp", "Software"),
    ("oracle", "Software"),
    ("akeyless", "IT Security"),
    ("reblaze", "IT Security"),
    ("waf", "IT Security"),
    ("ddos", "IT Security"),
    ("kyriba", "Finance Services"),
    ("treasury", "Finance Services"),
    ("fides", "Finance Services"),
    ("checkalt", "Finance Services"),
    ("processout", "Finance Services"),
    ("lexisnexis", "IT Security"),
    ("ns1", "IT Security"),
    ("ibm", "IT Security"),
    ("edgeconnex", "Outsourcing"),
    ("qts", "Outsourcing"),
    ("data center", "Outsourcing"),
    ("aryaka", "IT Security"),
    ("zenwork", "Finance Services"),
    ("xglobe", "IT Security"),
    ("i2c", "Finance Services"),
    ("software", "Software"),
    ("license", "Software"),
    ("subscription", "Software"),
    ("saas", "Software"),
    ("training", "Training"),
    ("consult", "Other Consultants"),
    ("marketing", "In-Country Marketing"),
    ("advertis", "Advertising"),
    ("legal", "Legal Services"),
    ("rent", "Rent expenses"),
    ("office", "Office Maintenance"),
    ("food", "Cafeteria Expense Food"),
    ("benefits", "Benefits"),
    ("recruit", "Labor/Recruiting Fees"),
    ("payroll", "Payroll Services"),
]


def alias_match(free_text: str, canonical: list[str]) -> Optional[str]:
    """First-pass: cheap substring matching against the alias table."""
    if not isinstance(free_text, str):
        return None
    lo = free_text.lower()
    for needle, canonical_cat in _ALIASES:
        if needle in lo and canonical_cat in canonical:
            return canonical_cat
    return None


def fuzzy_match(
    free_text: str,
    canonical: list[str],
    *,
    min_score: int = 80,
) -> tuple[Optional[str], float]:
    """Second-pass: rapidfuzz against the canonical category list."""
    if not isinstance(free_text, str) or not free_text.strip():
        return None, 0.0
    canonical_lc = [c.lower() for c in canonical]
    match = process.extractOne(free_text.lower(), canonical_lc, scorer=fuzz.token_set_ratio)
    if match is None:
        return None, 0.0
    _, score, idx = match
    if score >= min_score:
        return canonical[idx], float(score) / 100.0
    return None, float(score) / 100.0


__all__ = ["CategoryLookup", "build_lookup", "alias_match", "fuzzy_match"]
