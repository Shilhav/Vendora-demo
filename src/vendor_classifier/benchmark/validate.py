"""Benchmark validation against the human-curated ground truth.

Sources:
- Inventory `Tiering_Form` (388 filled rows, all 4 tiers).
- Supporting Data `Tier 1 Vendors` (18 ICT gold-list vendors, all Tier 1).

Compared against `final_proposal` on each VendorCandidate. Emits a
`Benchmark` sheet with `expected_tier`, `predicted_tier`, `match`, plus a
confusion matrix and per-tier accuracy.
"""

from __future__ import annotations

import pandas as pd

from ..stages.state import PipelineState
from ..types import Tier


_TIER_TEXT_TO_INT = {"tier 1": 1, "tier 2": 2, "tier 3": 3, "tier 4": 4}


def _parse_tier(v) -> Tier | None:
    if v is None or pd.isna(v):
        return None
    t = _TIER_TEXT_TO_INT.get(str(v).strip().lower())
    return t  # type: ignore[return-value]


def build_ground_truth(state: PipelineState) -> dict[str, Tier]:
    """Map Master_ID -> expected_tier from the workbooks."""
    truth: dict[str, Tier] = {}

    # Tier 1 ICT gold list (canonical name match against current Master Sheet).
    if not state.bundle.tier1_gold.empty:
        ms_lookup = (
            state.bundle.master_sheet.set_index(
                state.bundle.master_sheet["Master_Vendor_Name"].astype(str).str.strip().str.lower()
            )["Master_ID"].to_dict()
        )
        for _, r in state.bundle.tier1_gold.iterrows():
            nm = str(r.get("Tier 1 Vendor", "")).strip().lower()
            mid = ms_lookup.get(nm)
            if mid:
                truth[mid] = 1  # type: ignore[assignment]

    # Tiering_Form: prefer Vendor ID; else fall back to Vendor Name.
    tf = state.bundle.tiering_form
    if not tf.empty:
        ms_lookup_name = (
            state.bundle.master_sheet.set_index(
                state.bundle.master_sheet["Master_Vendor_Name"].astype(str).str.strip().str.lower()
            )["Master_ID"].to_dict()
        )
        for _, r in tf.iterrows():
            t = _parse_tier(r.get("Calculated Tier"))
            if t is None:
                continue
            mid = None
            vid = r.get("Vendor ID")
            if vid is not None and not pd.isna(vid) and str(vid).strip():
                mid = str(vid).strip()
            if mid is None:
                nm = str(r.get("Vendor Name", "")).strip().lower()
                mid = ms_lookup_name.get(nm)
            if mid and mid not in truth:
                truth[mid] = t  # type: ignore[assignment]

    return truth


def evaluate(state: PipelineState) -> pd.DataFrame:
    truth = build_ground_truth(state)
    rows: list[dict] = []
    for cand in state.candidates.values():
        expected = truth.get(cand.master_id)
        if expected is None:
            continue
        rows.append(
            {
                "Master_ID": cand.master_id,
                "Canonical_Name": cand.canonical_name,
                "Expected_Tier": expected,
                "Predicted_Tier": cand.final_proposal,
                "Bulk_Tier": cand.bulk_tier,
                "Rules_Tier": cand.rules_tier,
                "LLM_Tier": cand.llm_tier,
                "Match": cand.final_proposal == expected,
            }
        )
    df = pd.DataFrame(rows)
    state.benchmark_df = df
    if df.empty:
        state.stage_metrics["benchmark"] = {
            "ground_truth_rows": 0,
            "matched": 0,
            "accuracy": 0.0,
        }
        return df

    matched = int(df["Match"].sum())
    state.stage_metrics["benchmark"] = {
        "ground_truth_rows": len(df),
        "matched": matched,
        "accuracy": round(matched / len(df), 3),
        "tier1_accuracy": (
            round(float(df[df["Expected_Tier"] == 1]["Match"].mean()), 3)
            if (df["Expected_Tier"] == 1).any()
            else 0.0
        ),
    }
    return df


def confusion_matrix(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    return (
        pd.crosstab(
            df["Expected_Tier"],
            df["Predicted_Tier"],
            rownames=["Expected"],
            colnames=["Predicted"],
            dropna=False,
        )
        .reindex(index=[1, 2, 3, 4], columns=[1, 2, 3, 4], fill_value=0)
    )


__all__ = ["build_ground_truth", "evaluate", "confusion_matrix"]
