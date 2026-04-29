"""Stage 6 - Attribute enrichment.

Populates the 7 diagram-required columns on each VendorCandidate
(Location, Contract Date, Renewal Date, Termination Date, Contract Value,
Regulatory Exposure, Criticality) plus pass-through Master Sheet flags
(DORA ICT, Reseller, OSP, Risk Score, Panorays cols, Last Cyber Review,
In Scope).

Also surfaces a `Scope Conflicts` sheet: vendors marked `In Scope = N` but
with recent BC/Coupa activity (or vice-versa).

Also produces a `Duplicate Tools` candidate report grouping Coupa
`Item`/`Desc.` within the same canonical category.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

from ..config import (
    DORA_ICT_HINT_CATEGORIES,
    PAYONEER_EU_ENTITY_HINTS,
    RECENT_ACTIVITY_MONTHS,
)
from .state import PipelineState


def _safe(v) -> str | None:
    if v is None or pd.isna(v):
        return None
    s = str(v).strip()
    return s if s else None


def _coupa_2025_total_for(coupa: pd.DataFrame, master_id: str) -> float:
    if "Master_ID" not in coupa.columns or "PO Amount in $" not in coupa.columns:
        return 0.0
    df = coupa[coupa["Master_ID"].astype(str) == master_id].copy()
    if df.empty:
        return 0.0
    if "PO Created Date" in df.columns:
        df["PO Created Date"] = pd.to_datetime(df["PO Created Date"], errors="coerce")
        df = df[df["PO Created Date"].dt.year == 2025]
    return float(pd.to_numeric(df["PO Amount in $"], errors="coerce").fillna(0.0).sum())


def _coupa_dates_for(coupa: pd.DataFrame, master_id: str) -> tuple[str | None, str | None]:
    if "Master_ID" not in coupa.columns:
        return None, None
    df = coupa[coupa["Master_ID"].astype(str) == master_id]
    if df.empty:
        return None, None
    starts = pd.to_datetime(df.get("Services Start Date"), errors="coerce").dropna()
    ends = pd.to_datetime(df.get("Services End Date"), errors="coerce").dropna()
    s = starts.min().date().isoformat() if not starts.empty else None
    e = ends.max().date().isoformat() if not ends.empty else None
    return s, e


def _tier1_match(tier1: pd.DataFrame, name: str) -> dict | None:
    if tier1.empty or "Tier 1 Vendor" not in tier1.columns:
        return None
    nm = name.strip().lower()
    for _, r in tier1.iterrows():
        if str(r.get("Tier 1 Vendor", "")).strip().lower() == nm:
            return r.to_dict()
    return None


def run(state: PipelineState) -> None:
    inv_master_indexed = state.bundle.master_sheet.set_index("Master_ID")
    now = datetime.now()
    recent_cutoff = now - timedelta(days=RECENT_ACTIVITY_MONTHS * 30)

    coupa_recent_master_ids: set[str] = set()
    if (
        "Master_ID" in state.bundle.coupa.columns
        and "PO Created Date" in state.bundle.coupa.columns
    ):
        c = state.bundle.coupa.copy()
        c["PO Created Date"] = pd.to_datetime(c["PO Created Date"], errors="coerce")
        coupa_recent_master_ids = set(
            c[c["PO Created Date"] >= recent_cutoff]["Master_ID"].astype(str)
        )

    bc_recent_master_ids: set[str] = set()
    if (
        "Master_ID" in state.bundle.bc.columns
        and "Posting_Date" in state.bundle.bc.columns
    ):
        b = state.bundle.bc.dropna(subset=["Posting_Date"]).copy()
        bc_recent_master_ids = set(
            b[b["Posting_Date"] >= recent_cutoff]["Master_ID"].astype(str)
        )

    scope_conflicts: list[dict] = []

    for cand in state.candidates.values():
        mid = cand.master_id

        # Master Sheet pass-through
        if mid in inv_master_indexed.index:
            ms = inv_master_indexed.loc[mid]
            if isinstance(ms, pd.DataFrame):
                ms = ms.iloc[0]
            cand.dora_ict_flag = _safe(ms.get("DORA ICT (Y/N)"))
            cand.reseller_flag = _safe(ms.get("Reseller (Y/N)"))
            cand.osp_flag = _safe(ms.get("OSP (Y/N)"))
            cand.risk_score = _safe(ms.get("Risk Score"))
            cand.in_panorays_dd = _safe(ms.get("In Panorays DD?"))
            cand.in_panorays_cyber = _safe(ms.get("In Panorays Cyber?"))
            cand.last_cyber_review_date = _safe(ms.get("Last Cyber Review date"))
            cand.in_scope = _safe(ms.get("In Scope (Y/N/TBD)"))
            signing_entity = _safe(ms.get("Signing Entity"))
        else:
            signing_entity = None

        # 7 enrichment columns
        gold = _tier1_match(state.bundle.tier1_gold, cand.canonical_name)

        if gold:
            cand.location = _safe(gold.get("Jurisdiction"))
            cand.contract_value_usd = (
                None
                if pd.isna(gold.get("Expenses (2025)"))
                else float(gold.get("Expenses (2025)"))
            )
            cand.termination_date = _safe(gold.get("Expiration of Agreement"))
        else:
            cand.location = signing_entity

        if cand.contract_value_usd is None:
            cand.contract_value_usd = _coupa_2025_total_for(state.bundle.coupa, mid)

        c_start, c_end = _coupa_dates_for(state.bundle.coupa, mid)
        if cand.contract_date is None:
            cand.contract_date = c_start
        if cand.termination_date is None:
            cand.termination_date = c_end
        cand.renewal_date = cand.renewal_date or c_end

        # Regulatory Exposure: trust DORA flag if Y; else heuristic
        if cand.dora_ict_flag == "Y":
            cand.regulatory_exposure = "DORA ICT (confirmed)"
        elif (
            cand.category in DORA_ICT_HINT_CATEGORIES
            and signing_entity
            and any(h.lower() in signing_entity.lower() for h in PAYONEER_EU_ENTITY_HINTS)
        ):
            cand.regulatory_exposure = "DORA ICT (heuristic - EU entity + ICT category)"
        else:
            cand.regulatory_exposure = "Out of scope (heuristic)"

        # Criticality: prefer Tiering_Form Process Class (auto) if any; else
        # infer from category-bulk-tier (Tier 1/2 -> Critical).
        cand.criticality = None  # filled by S7 from answers

        # Scope conflict detection
        recent = (mid in coupa_recent_master_ids) or (mid in bc_recent_master_ids)
        if cand.in_scope == "N" and recent:
            scope_conflicts.append(
                {
                    "Master_ID": mid,
                    "Canonical_Name": cand.canonical_name,
                    "Conflict": "marked OUT of scope but has recent activity",
                    "In_Scope": cand.in_scope,
                    "Recent_BC": mid in bc_recent_master_ids,
                    "Recent_Coupa": mid in coupa_recent_master_ids,
                }
            )
        elif cand.in_scope == "Y" and not recent:
            scope_conflicts.append(
                {
                    "Master_ID": mid,
                    "Canonical_Name": cand.canonical_name,
                    "Conflict": "marked IN scope but no recent activity",
                    "In_Scope": cand.in_scope,
                    "Recent_BC": False,
                    "Recent_Coupa": False,
                }
            )

    state.scope_conflicts_df = pd.DataFrame(scope_conflicts)

    # Duplicate-tools report: same canonical category, multiple vendors, $$$
    dup_rows: list[dict] = []
    by_cat: dict[str, list] = {}
    for cand in state.candidates.values():
        if cand.category:
            by_cat.setdefault(cand.category, []).append(cand)
    for cat, cands in by_cat.items():
        if len(cands) < 2:
            continue
        total = sum((c.contract_value_usd or 0.0) for c in cands)
        if total <= 0:
            continue
        dup_rows.append(
            {
                "Category": cat,
                "Vendor_Count": len(cands),
                "Total_2025_Spend_USD": round(total, 2),
                "Vendors": ", ".join(c.canonical_name for c in cands[:8])
                + (" ..." if len(cands) > 8 else ""),
            }
        )
    state.duplicate_tools_df = (
        pd.DataFrame(dup_rows)
        .sort_values("Total_2025_Spend_USD", ascending=False)
        .reset_index(drop=True)
        if dup_rows
        else pd.DataFrame()
    )

    state.stage_metrics["s6_enrich"] = {
        "scope_conflicts": len(scope_conflicts),
        "duplicate_tool_clusters": len(dup_rows),
    }


__all__ = ["run"]
