"""Stage 5 - Category normalization.

Resolution order per vendor:
1. Master Sheet `Category` if present and not "-" / blank.
2. ZIP `Category` (or `Categories`) if not `#N/A`.
3. Cheap alias-table substring match against the canonical category list.
4. Fuzzy rapidfuzz match against the canonical list.
5. LLM `normalize_category` as the last resort.

Anything below the LLM confidence threshold lands in the `Unmapped` sheet.
"""

from __future__ import annotations

import pandas as pd

from ..config import LLM_CONFIDENCE_THRESHOLD
from ..llm.client import LLMClient
from ..rules.category_lookup import alias_match, fuzzy_match
from ..types import CategoryContext
from .state import PipelineState


_BLANK_VALUES = {"", "-", "n/a", "#n/a", "nan", "none"}


def _is_blank(v) -> bool:
    if v is None or pd.isna(v):
        return True
    return str(v).strip().lower() in _BLANK_VALUES


def _coupa_blob_for(coupa: pd.DataFrame, master_id: str) -> str:
    if "Master_ID" not in coupa.columns:
        return ""
    df = coupa[coupa["Master_ID"].astype(str) == master_id]
    if df.empty:
        return ""
    parts: list[str] = []
    for col in ("Item", "Desc.", "Expense Type", "Top Expense", "Account Name"):
        if col in df.columns:
            vals = df[col].dropna().astype(str).head(5).tolist()
            parts.extend(vals)
    return " | ".join(parts)


def run(state: PipelineState, llm: LLMClient) -> None:
    canonical = state.category_lookup.canonical if state.category_lookup else []

    inv_master_indexed = state.bundle.master_sheet.set_index("Master_ID")

    zip_by_master: dict[str, dict] = {}
    if "Master_ID" in state.bundle.zip_intake.columns:
        for _, r in state.bundle.zip_intake.iterrows():
            mid = str(r.get("Master_ID", "")).strip()
            if mid and mid not in zip_by_master:
                zip_by_master[mid] = {
                    "Category": r.get("Category"),
                    "Categories": r.get("Categories"),
                }

    unmapped: list[dict] = []
    n_master = n_zip = n_alias = n_fuzz = n_llm = n_unmapped = 0

    for cand in state.candidates.values():
        mid = cand.master_id

        # 1) Master Sheet
        cat: str | None = None
        source: str | None = None
        confidence: float | None = None
        if mid in inv_master_indexed.index:
            ms_row = inv_master_indexed.loc[mid]
            if isinstance(ms_row, pd.DataFrame):
                ms_row = ms_row.iloc[0]
            ms_cat = ms_row.get("Category")
            if not _is_blank(ms_cat):
                cat = str(ms_cat).strip()
                source = "master_sheet"
                confidence = 1.0
                n_master += 1

        # 2) ZIP
        if cat is None:
            zr = zip_by_master.get(mid, {})
            for key in ("Category", "Categories"):
                v = zr.get(key)
                if not _is_blank(v):
                    cat = str(v).strip()
                    source = "zip"
                    confidence = 0.9
                    n_zip += 1
                    break

        # Build a free-text blob for fuzzy / LLM stages.
        blob = " | ".join(
            filter(
                None,
                [
                    cand.canonical_name,
                    _coupa_blob_for(state.bundle.coupa, mid),
                ],
            )
        )

        # 3) Alias substring
        if cat is None:
            cat = alias_match(blob, canonical)
            if cat:
                source = "alias"
                confidence = 0.85
                n_alias += 1

        # 4) Fuzzy
        if cat is None and canonical:
            fc, fconf = fuzzy_match(blob, canonical, min_score=85)
            if fc:
                cat = fc
                source = "fuzzy"
                confidence = fconf
                n_fuzz += 1

        # 5) LLM fallback
        if cat is None and canonical:
            verdict = llm.normalize_category(
                CategoryContext(free_text=blob, candidates=canonical)
            )
            if verdict.confidence >= LLM_CONFIDENCE_THRESHOLD:
                cat = verdict.category
                source = "llm"
                confidence = verdict.confidence
                n_llm += 1
            else:
                unmapped.append(
                    {
                        "Master_ID": mid,
                        "Canonical_Name": cand.canonical_name,
                        "Free_Text": blob[:200],
                        "Best_Guess": verdict.category,
                        "Confidence": round(verdict.confidence, 2),
                        "Rationale": verdict.rationale,
                    }
                )
                n_unmapped += 1

        cand.category = cat
        cand.category_source = source
        cand.category_confidence = confidence

    state.unmapped_df = pd.DataFrame(unmapped)
    state.stage_metrics["s5_normalize"] = {
        "from_master_sheet": n_master,
        "from_zip": n_zip,
        "from_alias": n_alias,
        "from_fuzzy": n_fuzz,
        "from_llm": n_llm,
        "unmapped": n_unmapped,
    }


__all__ = ["run"]
