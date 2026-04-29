"""Stage 3 - Hierarchy detection (reseller / parent vendor).

Pulls signals from:
- Master Sheet `Reseller (Y/N)` and `Resell_For` columns.
- Master Sheet `NotesFlags`.
- Coupa `Item` / `Desc.` for the vendor.
- Supporting Data `Tier 1 Vendors.Notes` for vendors on the gold list.

Hands those to `LLMClient.detect_hierarchy` and persists the verdict.
"""

from __future__ import annotations

import pandas as pd

from ..llm.client import LLMClient
from ..types import HierarchyContext
from .state import PipelineState


def _coupa_samples_for(coupa: pd.DataFrame, master_id: str, n: int = 5) -> list[str]:
    if "Master_ID" not in coupa.columns:
        return []
    df = coupa[coupa["Master_ID"].astype(str) == master_id]
    if df.empty:
        return []
    samples: list[str] = []
    for _, r in df.head(n).iterrows():
        item = str(r.get("Item", "") or "").strip()
        desc = str(r.get("Desc.", "") or "").strip()
        sup = str(r.get("Supplier Name", "") or "").strip()
        line = " | ".join(filter(None, [sup, item, desc]))
        if line:
            samples.append(line)
    return samples


def _tier1_notes_for(tier1: pd.DataFrame, canonical_name: str) -> str | None:
    if tier1.empty or "Tier 1 Vendor" not in tier1.columns:
        return None
    nm = canonical_name.lower().strip()
    for _, r in tier1.iterrows():
        if str(r.get("Tier 1 Vendor", "")).strip().lower() == nm:
            note = r.get("Notes")
            return None if pd.isna(note) else str(note)
    return None


def run(state: PipelineState, llm: LLMClient) -> None:
    inv_master_indexed = state.bundle.master_sheet.set_index("Master_ID")

    rows: list[dict] = []
    n_resellers = 0
    for cand in state.candidates.values():
        if cand.master_id in inv_master_indexed.index:
            ms_row = inv_master_indexed.loc[cand.master_id]
            if isinstance(ms_row, pd.DataFrame):
                ms_row = ms_row.iloc[0]
            notes_flags = (
                None if pd.isna(ms_row.get("NotesFlags")) else str(ms_row.get("NotesFlags"))
            )
            reseller_flag = (
                None
                if pd.isna(ms_row.get("Reseller (Y/N)"))
                else str(ms_row.get("Reseller (Y/N)"))
            )
            resell_for = (
                None if pd.isna(ms_row.get("Resell_For")) else str(ms_row.get("Resell_For"))
            )
        else:
            notes_flags = reseller_flag = resell_for = None

        ctx = HierarchyContext(
            master_id=cand.master_id,
            canonical_name=cand.canonical_name,
            notes_flags=notes_flags,
            reseller_flag=reseller_flag,
            resell_for=resell_for,
            coupa_item_desc_samples=_coupa_samples_for(state.bundle.coupa, cand.master_id),
            tier1_notes=_tier1_notes_for(state.bundle.tier1_gold, cand.canonical_name),
        )

        verdict = llm.detect_hierarchy(ctx)
        cand.hierarchy_verdict = verdict
        if verdict.is_reseller:
            n_resellers += 1

        rows.append(
            {
                "Master_ID": cand.master_id,
                "Canonical_Name": cand.canonical_name,
                "Reseller_Flag_Source": reseller_flag,
                "Is_Reseller_LLM": verdict.is_reseller,
                "Parent": verdict.parent,
                "Confidence": round(verdict.confidence, 2),
                "Rationale": verdict.rationale,
            }
        )

    state.hierarchy_df = pd.DataFrame(rows)
    state.stage_metrics["s3_hierarchy"] = {"clusters": len(rows), "resellers": n_resellers}


__all__ = ["run"]
